"""Verileri toplayıp sitenin okuduğu dosyaları (site/data/*.json) üretir.

Komut satırından:  python -m borsa.uret
"""
import argparse
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from . import gemini, haberler, hesap, piyasalar

KOK = Path(__file__).resolve().parent.parent


def ayarlari_oku(yol=KOK / "ayarlar.json"):
    return json.loads(Path(yol).read_text(encoding="utf-8"))


def json_oku(yol, varsayilan):
    try:
        return json.loads(Path(yol).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return varsayilan


def json_yaz(yol, veri):
    """Yarım dosya okunmasın diye önce geçici dosyaya yazar."""
    yol = Path(yol)
    yol.parent.mkdir(parents=True, exist_ok=True)
    gecici = yol.with_suffix(".tmp")
    gecici.write_text(json.dumps(veri, ensure_ascii=False, separators=(",", ":"), allow_nan=False),
                      encoding="utf-8")
    for deneme in range(5):
        try:
            os.replace(gecici, yol)
            return
        except PermissionError:  # Windows: dosya o an okunuyor olabilir
            time.sleep(0.2 * (deneme + 1))
    os.replace(gecici, yol)


def simdi_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def gorus_gerekli(kayit, hisse, ayar, simdi=None):
    """Bu hisse için yeni görüş istenmeli mi?"""
    if not kayit:
        return True
    simdi = simdi or datetime.now(timezone.utc)
    yas = (simdi - datetime.fromisoformat(kayit["zaman"])).total_seconds() / 3600
    if yas >= ayar["gecerlilik_saat"]:
        return True
    eski, yeni = kayit.get("degisim_1g"), hisse["degisim"].get("1g")
    # Fiyat görüş alındıktan sonra belirgin biçimde daha da düştüyse yenile.
    return eski is not None and yeni is not None and eski - yeni >= ayar["yeniden_sor_puan"]


class Uretici:
    def __init__(self, ayarlar, veri_klasoru=KOK / "site" / "data",
                 onbellek=KOK / "onbellek", analist=None, yaz=print):
        self.ayarlar = ayarlar
        self.yz = ayarlar["yapay_zeka"]
        self.veri_klasoru = Path(veri_klasoru)
        self.onbellek = Path(onbellek)
        self.analist = analist or gemini.Analist(
            gemini.anahtar_bul(), self.yz["modeller"], self.yz["istekler_arasi_saniye"], yaz=yaz)
        self.gunluk = yaz
        self.kilit = threading.RLock()     # veri ve görüş dosyaları
        self.yz_kilidi = threading.Lock()  # aynı anda tek Gemini isteği
        self.veri = {}
        self.gorusler = {p: json_oku(self.onbellek / f"gorus_{p}.json", {})
                         for p in piyasalar.PIYASALAR}
        self._gecmis = {}
        self._denendi = {}

    # ---------- fiyat verisi ----------

    def _gecmis_al(self, piyasa, semboller):
        an, veri = self._gecmis.get(piyasa, (0, None))
        omur = self.ayarlar["gecmis_yenileme_dakika"] * 60
        if veri is None or time.monotonic() - an > omur:
            self.gunluk(f"[{piyasa}] geçmiş fiyatlar indiriliyor ({len(semboller)} hisse)...")
            veri = piyasalar.gecmis(semboller)
            self._gecmis[piyasa] = (time.monotonic(), veri)
        return veri

    def _sektorler(self, piyasa):
        yol = self.onbellek / f"sektor_{piyasa}.json"
        kayit = json_oku(yol, {})
        if time.time() - kayit.get("an", 0) < 24 * 3600:
            return kayit["harita"]
        try:
            harita = piyasalar.sektor_haritasi(piyasa, self.ayarlar["piyasalar"][piyasa])
        except Exception as hata:
            self.gunluk(f"[{piyasa}] sektör bilgisi alınamadı: {type(hata).__name__}")
            return kayit.get("harita", {})
        json_yaz(yol, {"an": time.time(), "harita": harita})
        return harita

    def _endeks(self, piyasa):
        sembol, ad = piyasalar.PIYASALAR[piyasa]["endeks"]
        try:
            seri = piyasalar.gecmis([sembol])[0][sembol].dropna()
        except Exception as hata:
            self.gunluk(f"[{piyasa}] endeks alınamadı: {type(hata).__name__}")
            return {"ad": ad, "fiyat": None, "degisim": {}}
        fiyat, gun = float(seri.iloc[-1]), seri.index[-1]
        degisim, _ = hesap.degisimler(seri, gun, fiyat, None, None)
        return {"ad": ad, "fiyat": round(fiyat, 2), "degisim": degisim}

    def veri_guncelle(self, piyasa):
        bilgi = piyasalar.PIYASALAR[piyasa]
        anlik = piyasalar.anlik_liste(piyasa, self.ayarlar["piyasalar"][piyasa])
        # Endeks de istenir: Yahoo bir günü hisselerde atlasa bile işlem günü takvimi eksilmez.
        tablo, bolunmeler = self._gecmis_al(piyasa, sorted(anlik) + [bilgi["endeks"][0]])
        sektor = self._sektorler(piyasa)
        veri = derle(piyasa, anlik, tablo, sektor, self._endeks(piyasa),
                     self.ayarlar["liste_uzunlugu"], bolunmeler)
        with self.kilit:
            self.veri[piyasa] = veri
            self.yayinla(piyasa)
        self.gunluk(f"[{piyasa}] {bilgi['ad']}: {len(veri['hisseler'])} hisse güncellendi.")
        return veri

    # ---------- yapay zekâ görüşü ----------

    def bekleyenler(self, piyasa):
        """Listelerde olup yeni görüşe ihtiyacı olan hisseler, önem sırasıyla."""
        veri = self.veri.get(piyasa)
        if not veri:
            return []
        hisseler = {h["kod"]: h for h in veri["hisseler"]}
        simdi = time.monotonic()
        return [
            kod for kod in hesap.oncelik_sirasi(veri["listeler"])
            if gorus_gerekli(self.gorusler[piyasa].get(kod), hisseler[kod], self.yz)
            and simdi - self._denendi.get((piyasa, kod), -1e9) > 30 * 60
        ]

    def gorus_al(self, piyasa, kodlar):
        """Verilen hisseler için haber toplar, Gemini'ye sorar, sonucu kaydeder."""
        bilgi = piyasalar.PIYASALAR[piyasa]
        with self.kilit:
            veri = self.veri[piyasa]
        hisseler = {h["kod"]: h for h in veri["hisseler"]}
        secilen = [hisseler[k] for k in kodlar if k in hisseler]
        if not secilen:
            return {}

        def topla(h):
            return haberler.hisse_haberleri(
                piyasa, h, bilgi["haber"], self.yz["haber_gun"], self.yz["haber_sayisi"])

        with ThreadPoolExecutor(max_workers=5) as havuz:
            bulunan = dict(zip((h["kod"] for h in secilen), havuz.map(topla, secilen)))

        girdi = [{
            "kod": h["kod"], "sirket": h["ad"], "sektor": h["sektor"] or "bilinmiyor",
            "fiyat": h["fiyat"], "degisim": gemini.donemleri_adlandir(h["degisim"]),
            "sektor_tipik_degisim": gemini.donemleri_adlandir(
                veri["sektor_ortancalari"].get(h["sektor"], {})),
            "hacim_ortalamaya_orani": h["hacim_orani"],
            "verisi_supheli_donemler": [gemini.DONEM_ADLARI[d] for d in h["supheli"]],
            "haberler": [f'{i}. [{n["tarih"]}] {n["baslik"]} ({n["kaynak"]})'
                         for i, n in enumerate(bulunan[h["kod"]], 1)],
        } for h in secilen]
        istem = gemini.istem_yaz(bilgi["ad"], veri["endeks"], girdi,
                                 datetime.now(ZoneInfo(bilgi["saat_dilimi"])).strftime("%Y-%m-%d"))

        with self.yz_kilidi:
            cevap, model = self.analist.sor(istem)
        sonuc = gemini.sonucu_dogrula(cevap, {k: len(v) for k, v in bulunan.items()})

        with self.kilit:
            for kod, gorus in sonuc.items():
                numaralar = gorus.pop("haberler")
                self.gorusler[piyasa][kod] = {
                    **gorus, "model": model, "zaman": simdi_iso(),
                    "degisim_1g": hisseler[kod]["degisim"].get("1g"),
                    "haberler": [bulunan[kod][n - 1] for n in numaralar],
                    "diger_haberler": [n for i, n in enumerate(bulunan[kod], 1)
                                       if i not in numaralar][:4],
                }
            json_yaz(self.onbellek / f"gorus_{piyasa}.json", self.gorusler[piyasa])
            self.yayinla(piyasa)
        return sonuc

    def yz_adimi(self, piyasa):
        """Sıradaki bir paket hisse için görüş alır. Alınan görüş sayısını döndürür."""
        if not self.analist.hazir():
            return 0
        paket = self.bekleyenler(piyasa)[: self.yz["paket_boyutu"]]
        if not paket:
            return 0
        self.gunluk(f"[{piyasa}] Gemini'ye soruluyor: {', '.join(paket)}")
        try:
            sonuc = self.gorus_al(piyasa, paket)
        except gemini.YzHatasi as hata:
            self.gunluk(f"[{piyasa}] {hata}")
            with self.kilit:
                self.yayinla(piyasa)
            return 0
        for kod in paket:
            if kod not in sonuc:
                self._denendi[(piyasa, kod)] = time.monotonic()
        self.gunluk(f"[{piyasa}] {len(sonuc)} görüş alındı.")
        return len(sonuc)

    # ---------- yayın ----------

    def yayinla(self, piyasa):
        with self.kilit:
            veri = self.veri.get(piyasa)
            if not veri:
                return
            cikti = dict(veri)
            cikti["gorusler"] = {
                h["kod"]: self.gorusler[piyasa][h["kod"]]
                for h in veri["hisseler"] if h["kod"] in self.gorusler[piyasa]
            }
            cikti["yz"] = {"anahtar_var": bool(self.analist.anahtar),
                           "mesaj": self.analist.hata,
                           "bekleyen": len(self.bekleyenler(piyasa))}
            json_yaz(self.veri_klasoru / f"{piyasa}.json", cikti)


def derle(piyasa, anlik, tablo, sektor, endeks, liste_uzunlugu, bolunmeler=None):
    """Ham fiyat verisinden sitenin kullanacağı yapıyı oluşturur."""
    bilgi = piyasalar.PIYASALAR[piyasa]
    bolge = ZoneInfo(bilgi["saat_dilimi"])
    en_yeni = max(h["zaman"] for h in anlik.values())
    hisseler = []
    for sembol, h in anlik.items():
        if en_yeni - h["zaman"] > 7 * 86400:
            continue  # bir haftadır işlem görmeyen (durdurulmuş) hisse
        gun = pd.Timestamp(datetime.fromtimestamp(h["zaman"], bolge).date())
        kapanis = tablo[sembol] if sembol in tablo.columns else pd.Series(index=tablo.index, dtype=float)
        hatali = hesap.duzeltilmemis_bolunme(kapanis, (bolunmeler or {}).get(sembol, []))
        degisim, supheli = hesap.degisimler(
            kapanis, gun, h["fiyat"], h["degisim_gun"], bilgi["gunluk_limit"], hatali)
        hisseler.append({
            "kod": h["kod"], "ad": h["ad"], "kisa_ad": h["kisa_ad"],
            "sektor": sektor.get(sembol, ""),
            "fiyat": h["fiyat"], "piyasa_degeri": h["piyasa_degeri"],
            "degisim": degisim, "supheli": supheli,
            "hacim_orani": round(h["hacim"] / h["ortalama_hacim"], 2) if h["ortalama_hacim"] else None,
            "grafik": hesap.mini_grafik(kapanis, gun, h["fiyat"]),
        })
    hisseler.sort(key=lambda h: h["piyasa_degeri"], reverse=True)
    gecikmeler = [h["gecikme_dk"] for h in anlik.values() if h["gecikme_dk"] is not None]
    return {
        "piyasa": piyasa, "ad": bilgi["ad"], "para": bilgi["para"],
        "olusturma": simdi_iso(),
        "son_islem": datetime.fromtimestamp(en_yeni, timezone.utc).isoformat(timespec="seconds"),
        "gecikme_dk": max(gecikmeler, default=15),
        "endeks": endeks, "liste_uzunlugu": liste_uzunlugu,
        "listeler": {d: hesap.en_cok_dusenler(hisseler, d, liste_uzunlugu) for d in hesap.DONEMLER},
        "sektor_ortancalari": hesap.sektor_ortancalari(hisseler),
        "hisseler": hisseler,
    }


def main(argv=None):
    ayristirici = argparse.ArgumentParser(description="Düşen hisse verilerini üretir.")
    ayristirici.add_argument("--piyasa", nargs="+", choices=list(piyasalar.PIYASALAR),
                             default=list(piyasalar.PIYASALAR))
    ayristirici.add_argument("--en-cok-paket", type=int, default=20,
                             help="Bir çalıştırmada en fazla Gemini isteği")
    secenek = ayristirici.parse_args(argv)
    uretici = Uretici(ayarlari_oku(), yaz=lambda m: print(m, flush=True))

    basarili = []
    for piyasa in secenek.piyasa:
        try:
            uretici.veri_guncelle(piyasa)
            basarili.append(piyasa)
        except Exception as hata:
            print(f"[{piyasa}] HATA: {type(hata).__name__}: {hata}", file=sys.stderr, flush=True)
    if not basarili:
        return 1

    paket = 0
    ilerleme = True
    while ilerleme and paket < secenek.en_cok_paket:
        ilerleme = False
        for piyasa in basarili:  # sırayla: kota biterse iki piyasa da pay almış olsun
            if paket < secenek.en_cok_paket and uretici.yz_adimi(piyasa):
                paket += 1
                ilerleme = True
    if not uretici.analist.anahtar:
        print(uretici.analist.hata)
    return 0


if __name__ == "__main__":
    sys.exit(main())
