"""Güncel fiyatları, saklanan geçmişi ve yapay zekâ görüşlerini birleştirir.

Komut satırından deneme (yapay zekâsız):  python -m borsa.uret
"""
import argparse
import sys
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from . import dosya, gemini, haberler, hesap, piyasalar, referans, tavsiye, temel


def simdi_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def bugun(piyasa):
    """Borsanın bulunduğu yerdeki tarih."""
    return datetime.now(ZoneInfo(piyasalar.PIYASALAR[piyasa]["saat_dilimi"])).date()


def eksik_is_gunu(son_gun, gun):
    """İki gün arasında (ikisi de hariç) kalan hafta içi gün sayısı."""
    ilk = pd.Timestamp(son_gun) + pd.Timedelta(days=1)
    return max(int(np.busday_count(ilk.date(), pd.Timestamp(gun).date())), 0)


def gorus_gerekli(kayit, hisse, ayar, simdi=None):
    """Bu hisse için yeni görüş istenmeli mi?

    En zeki modelin yazdığı görüş daha uzun süre tutulur; üzerine daha zayıf bir
    modelin görüşü hemen yazılmasın.
    """
    if not kayit:
        return True
    eski, yeni = kayit.get("degisim_1g"), hisse["degisim"].get("1g")
    # Fiyat görüş alındıktan sonra belirgin biçimde daha da düştüyse yenile.
    if eski is not None and yeni is not None and eski - yeni >= ayar["yeniden_sor_puan"]:
        return True
    simdi = simdi or datetime.now(timezone.utc)
    yas = (simdi - datetime.fromisoformat(kayit["zaman"])).total_seconds() / 3600
    zeki = kayit.get("model") == ayar["zeki_model"]
    return yas >= ayar["zeki_gorus_saat" if zeki else "gecerlilik_saat"]


class Uretici:
    def __init__(self, ayarlar, referans_klasoru=referans.KLASOR, onbellek=dosya.KOK / "onbellek",
                 analist=None, yaz=print, saat=time.monotonic):
        self.ayarlar = ayarlar
        self.yz = ayarlar["yapay_zeka"]
        self.referans_klasoru = Path(referans_klasoru)
        self.onbellek = Path(onbellek)
        self.analist = analist or gemini.Analist(
            gemini.anahtar_bul(), self.yz["modeller"], self.yz["istekler_arasi_saniye"], yaz=yaz,
            dusunme=self.yz["dusunme"])
        self.gunluk = yaz
        self.saat = saat
        self.kilit = threading.RLock()     # veri ve görüşler
        self.yz_kilidi = threading.Lock()  # aynı anda tek Gemini isteği
        self.referanslar = {p: self._referans_oku(p) for p in piyasalar.PIYASALAR}
        self.ham = {}   # piyasa -> (güncel liste, endeks)
        self.veri = {}  # piyasa -> sayfaya verilecek veri
        self._bellek = {p: {} for p in piyasalar.PIYASALAR}
        self.gorusler = {p: dosya.json_oku(self.onbellek / f"gorus_{p}.json", {})
                         for p in piyasalar.PIYASALAR}
        self._denendi = {}
        self._eski_haber = {}    # (piyasa, kod) -> (an, başlıklar); eski haber sık değişmez
        self._rakam = {}         # (piyasa, kod) -> (an, şirket rakamları)
        self._piyasa_haber = {}  # piyasa -> (an, genel başlıklar)
        self.istekler = deque()  # son 24 saatte Gemini'ye giden paketlerin zamanları

    # ---------- geçmiş ----------

    def _referans_oku(self, piyasa):
        adaylar = [dosya.json_oku(klasor / f"referans_{piyasa}.json")
                   for klasor in (self.referans_klasoru, self.onbellek)]
        return max(filter(None, adaylar), key=lambda a: (a["son_gun"], a["olusturma"]),
                   default=None)

    def referans_eskimis(self, piyasa):
        """Saklanan geçmiş yok ya da arada iki ve daha çok işlem günü eksik."""
        kayit = self.referanslar[piyasa]
        if not kayit:
            return True
        veri = self.veri.get(piyasa)
        gun = veri["islem_gunu"] if veri else bugun(piyasa)
        return eksik_is_gunu(kayit["son_gun"], gun) >= 2

    def referans_yenile(self, piyasa):
        yeni = referans.hazirla(piyasa, self.ayarlar, self.referanslar[piyasa], yaz=self.gunluk)
        referans.kaydet(self.onbellek / f"referans_{piyasa}.json", yeni)
        with self.kilit:
            self.referanslar[piyasa] = yeni
            self._bellek[piyasa] = {}
            if piyasa in self.ham:
                self._derle(piyasa)
        self.gunluk(f"[{piyasa}] geçmiş fiyatlar hazır (son gün {yeni['son_gun']}).")

    # ---------- güncel fiyat ----------

    def veri_guncelle(self, piyasa):
        anlik = piyasalar.anlik_liste(piyasa, self.ayarlar["piyasalar"][piyasa])
        try:
            endeks = piyasalar.endeks_anlik(piyasa)
        except Exception as hata:
            self.gunluk(f"[{piyasa}] endeks alınamadı: {type(hata).__name__}")
            endeks = None
        with self.kilit:
            if endeks is None and piyasa in self.ham:
                endeks = self.ham[piyasa][1]
            self.ham[piyasa] = (anlik, endeks)
            return self._derle(piyasa)

    def _derle(self, piyasa):
        anlik, endeks = self.ham[piyasa]
        veri = derle(piyasa, anlik, self.referanslar[piyasa], endeks,
                     self.ayarlar["liste_uzunlugu"], self._bellek[piyasa])
        self.veri[piyasa] = veri
        return veri

    # ---------- yapay zekâ görüşü ----------

    def kota_var(self):
        """Ücretsiz Gemini hakkı bir günde tükenmesin diye kendi sınırımız."""
        simdi = self.saat()
        with self.kilit:
            while self.istekler and simdi - self.istekler[0] >= 24 * 3600:
                self.istekler.popleft()
            son_saat = sum(1 for an in self.istekler if simdi - an < 3600)
            return son_saat < self.yz["saatlik_sinir"] and len(self.istekler) < self.yz["gunluk_sinir"]

    def bekleyenler(self, piyasa, kodlar):
        """`kodlar` içinden yeni görüşe ihtiyacı olanlar, verilen sırayla."""
        veri = self.veri.get(piyasa)
        if not veri:
            return []
        hisseler = {h["kod"]: h for h in veri["hisseler"]}
        simdi = self.saat()
        return [
            kod for kod in kodlar
            if kod in hisseler
            and gorus_gerekli(self.gorusler[piyasa].get(kod), hisseler[kod], self.yz)
            and simdi - self._denendi.get((piyasa, kod), -1e9) > 30 * 60
        ]

    def _haber_topla(self, piyasa, hisse):
        """(son haberler, 3 aydan eski haberler)"""
        dil = piyasalar.PIYASALAR[piyasa]["haber"]
        yakin = haberler.hisse_haberleri(
            piyasa, hisse, dil, self.yz["haber_gun"], self.yz["haber_sayisi"])
        eski = []
        # Uzun dönemde düşmemiş hisse için eski haber aramaya gerek yok.
        if any((hisse["degisim"].get(d) or 0) < 0 for d in hesap.UZUN_DONEMLER):
            anahtar = (piyasa, hisse["kod"])
            an, eski = self._eski_haber.get(anahtar, (None, []))
            if an is None or self.saat() - an > 24 * 3600:
                eski = haberler.eski_haberler(
                    piyasa, hisse, dil, bugun(piyasa), self.yz["eski_haber_sayisi"])
                if eski:
                    self._eski_haber[anahtar] = (self.saat(), eski)
            gorulen = {n["baslik"].casefold() for n in yakin}
            # Saklanan eski başlıklar süzgeç eklenmeden önce toplanmış olabilir.
            eski = [n for n in eski if n["baslik"].casefold() not in gorulen
                    and not tavsiye.baslik_uygunsuz(n["baslik"])]
        return yakin, eski

    def _rakam_al(self, piyasa, kod):
        an, kayit = self._rakam.get((piyasa, kod), (None, {}))
        if an is None or self.saat() - an > 24 * 3600:
            sembol = f"{kod}.IS" if piyasa == "tr" else kod
            yeni = temel.rakamlar(sembol)
            if yeni:
                self._rakam[piyasa, kod] = (self.saat(), yeni)
                kayit = yeni
        return kayit

    def _genel_haber(self, piyasa):
        an, liste = self._piyasa_haber.get(piyasa, (None, []))
        if an is None or self.saat() - an > 3600:
            liste = haberler.piyasa_haberleri(piyasa, piyasalar.PIYASALAR[piyasa]["haber"])
            self._piyasa_haber[piyasa] = (self.saat(), liste)
        return [f'- [{n["tarih"]}] {n["baslik"]} ({n["kaynak"]})' for n in liste]

    def gorus_al(self, piyasa, kodlar):
        """Verilen hisseler için haber toplar, Gemini'ye sorar, sonucu kaydeder."""
        bilgi = piyasalar.PIYASALAR[piyasa]
        with self.kilit:
            veri = self.veri[piyasa]
        hisseler = {h["kod"]: h for h in veri["hisseler"]}
        secilen = [hisseler[k] for k in kodlar if k in hisseler]
        if not secilen:
            return {}

        with ThreadPoolExecutor(max_workers=5) as havuz:
            bulunan = dict(zip((h["kod"] for h in secilen),
                               havuz.map(lambda h: self._haber_topla(piyasa, h), secilen)))
            rakamlar = dict(zip((h["kod"] for h in secilen),
                                havuz.map(lambda h: self._rakam_al(piyasa, h["kod"]), secilen)))

        def numarali(liste, ilk):
            return [f'{i}. [{n["tarih"]}] {n["baslik"]} ({n["kaynak"]})'
                    for i, n in enumerate(liste, ilk)]

        girdi = []
        for h in secilen:
            yakin, eski = bulunan[h["kod"]]
            girdi.append({
                "kod": h["kod"], "sirket": h["ad"], "sektor": h["sektor"] or "bilinmiyor",
                "fiyat": h["fiyat"], "degisim": gemini.donemleri_adlandir(h["degisim"]),
                "sektor_tipik_degisim": gemini.donemleri_adlandir(
                    veri["sektor_ortancalari"].get(h["sektor"], {})),
                "hacim_ortalamaya_orani": h["hacim_orani"],
                "sirket_rakamlari": rakamlar[h["kod"]] or "alınamadı",
                "verisi_supheli_donemler": [gemini.DONEM_ADLARI[d] for d in h["supheli"]],
                "haberler": numarali(yakin, 1),
                "eski_haberler": numarali(eski, len(yakin) + 1),
            })
        istem = gemini.istem_yaz(bilgi["ad"], veri["endeks"], girdi, f"{bugun(piyasa):%Y-%m-%d}",
                                 self._genel_haber(piyasa))

        with self.yz_kilidi:
            self.istekler.append(self.saat())
            cevap, model = self.analist.sor(istem)
        sonuc = gemini.sonucu_dogrula(
            cevap, {k: len(y) for k, (y, e) in bulunan.items()},
            {k: len(y) + len(e) for k, (y, e) in bulunan.items()})

        with self.kilit:
            for kod, gorus in sonuc.items():
                yakin, eski = bulunan[kod]
                tumu = yakin + eski
                numaralar = gorus.pop("haberler")
                uzun_numaralar = gorus.pop("uzun_haberler")
                self.gorusler[piyasa][kod] = {
                    **gorus, "model": model, "zaman": simdi_iso(), "rakamlar": rakamlar[kod],
                    "degisim_1g": hisseler[kod]["degisim"].get("1g"),
                    "haberler": [tumu[n - 1] for n in numaralar],
                    "uzun_haberler": [tumu[n - 1] for n in uzun_numaralar],
                    "diger_haberler": [n for i, n in enumerate(yakin, 1) if i not in numaralar][:4],
                }
            dosya.json_yaz(self.onbellek / f"gorus_{piyasa}.json", self.gorusler[piyasa])
        return sonuc

    def yz_adimi(self, piyasa, kodlar):
        """`kodlar` içinden sıradaki bir paket için görüş alır. Alınan görüş sayısını döndürür."""
        if not self.analist.hazir() or not self.kota_var():
            return 0
        paket = self.bekleyenler(piyasa, kodlar)[: self.yz["paket_boyutu"]]
        if not paket:
            return 0
        self.gunluk(f"[{piyasa}] Gemini'ye soruluyor: {', '.join(paket)}")
        try:
            sonuc = self.gorus_al(piyasa, paket)
        except gemini.YzHatasi as hata:
            self.gunluk(f"[{piyasa}] {hata}")
            return 0
        for kod in paket:
            if kod not in sonuc:
                self._denendi[(piyasa, kod)] = self.saat()
        self.gunluk(f"[{piyasa}] {len(sonuc)} görüş alındı.")
        return len(sonuc)

    # ---------- sayfaya verilen ----------

    def cikti(self, piyasa):
        """Sayfanın okuduğu veri; fiyatlar henüz çekilmediyse None."""
        with self.kilit:
            veri = self.veri.get(piyasa)
            if not veri:
                return None
            sonuc = dict(veri)
            kayitli = self.gorusler[piyasa]
            sonuc["gorusler"] = {
                h["kod"]: tavsiye.basliklari_sade(kayitli[h["kod"]])
                for h in veri["hisseler"]
                if h["kod"] in kayitli and not tavsiye.gorus_uygunsuz(kayitli[h["kod"]])
            }
            mesaj = self.analist.hata
            if not mesaj and not self.kota_var():
                mesaj = "Yapay zekâ için istek sınırımız doldu; görüşler bir süre sonra yenilenecek."
            sonuc["yz"] = {"anahtar_var": bool(self.analist.anahtar), "mesaj": mesaj,
                           "gecerlilik_saat": self.yz["gecerlilik_saat"],
                           "zeki_model": self.yz["zeki_model"],
                           "zeki_gorus_saat": self.yz["zeki_gorus_saat"]}
            return sonuc

    # ---------- çalışmalar arasında saklanan durum ----------

    def durum(self):
        """İstek sayacı, bekleme süreleri ve eski haberler. `saat` takvim saati olmalıdır."""
        simdi = self.saat()
        self.kota_var()  # 24 saati geçen istekleri atar
        return {
            "istekler": list(self.istekler),
            "denendi": [[*k, an] for k, an in self._denendi.items() if simdi - an < 30 * 60],
            "eski_haber": [[*k, an, liste] for k, (an, liste) in self._eski_haber.items()
                           if simdi - an < 24 * 3600],
            "rakam": [[*k, an, r] for k, (an, r) in self._rakam.items() if simdi - an < 24 * 3600],
            "kapali": {m: an for m, an in self.analist.kapali.items()
                       if simdi < an < float("inf")},
        }

    def durumu_yukle(self, durum):
        self.istekler = deque(durum.get("istekler", []))
        self._denendi = {(p, k): an for p, k, an in durum.get("denendi", [])}
        self._eski_haber = {(p, k): (an, liste) for p, k, an, liste in durum.get("eski_haber", [])}
        self._rakam = {(p, k): (an, r) for p, k, an, r in durum.get("rakam", [])}
        self.analist.kapali.update(durum.get("kapali", {}))


def derle(piyasa, anlik, kayitli, endeks, liste_uzunlugu, bellek=None):
    """Güncel fiyatlar ve saklanan geçmişten sitenin kullanacağı yapıyı oluşturur.

    `kayitli` referans verisidir (henüz yoksa None), `endeks` (gün, değer, günlük
    değişim) üçlüsüdür. `bellek`, aynı referansla art arda çağrılarda geçmişin
    yeniden hesaplanmasını önler.
    """
    bilgi = piyasalar.PIYASALAR[piyasa]
    bolge = ZoneInfo(bilgi["saat_dilimi"])
    bellek = {} if bellek is None else bellek
    if "tablo" not in bellek:
        bellek["tablo"] = referans.seyrek_tablo(kayitli)
    tablo = bellek["tablo"]
    kayitlar = kayitli["hisseler"] if kayitli else {}

    def ozet(sembol, gun, limit):
        if (sembol, gun) not in bellek:
            kayit = kayitlar.get(sembol, {})
            kapanis = tablo[sembol] if sembol in tablo else pd.Series(index=tablo.index, dtype=float)
            hatali = pd.Timestamp(kayit["b"]) if "b" in kayit else None
            bellek[sembol, gun] = hesap.gecmis_ozeti(kapanis, gun, limit, hatali, kayit.get("s", []))
        return bellek[sembol, gun]

    def yerel_gun(an):
        return pd.Timestamp(datetime.fromtimestamp(an, bolge).date())

    en_yeni = max(h["zaman"] for h in anlik.values())
    hisseler = []
    for sembol, h in anlik.items():
        if en_yeni - h["zaman"] > 7 * 86400:
            continue  # bir haftadır işlem görmeyen (durdurulmuş) hisse
        gun = yerel_gun(h["zaman"])
        gecmisi = ozet(sembol, gun, bilgi["gunluk_limit"])
        degisim, supheli = hesap.ozetten_degisim(
            gecmisi, h["fiyat"], h["degisim_gun"], bilgi["gunluk_limit"])
        if hesap.olcek_uyumsuz(gecmisi, gun, h["fiyat"], h["degisim_gun"]):
            supheli = [d for d in hesap.DONEMLER
                       if degisim[d] is not None and (d != "1g" or d in supheli)]
        hisseler.append({
            "kod": h["kod"], "ad": h["ad"], "kisa_ad": h["kisa_ad"],
            "sektor": kayitlar.get(sembol, {}).get("e", ""),
            "fiyat": h["fiyat"], "piyasa_degeri": h["piyasa_degeri"],
            "degisim": degisim, "supheli": supheli,
            "hacim_orani": round(h["hacim"] / h["ortalama_hacim"], 2) if h["ortalama_hacim"] else None,
        })
    hisseler.sort(key=lambda h: h["piyasa_degeri"], reverse=True)

    sembol, ad = bilgi["endeks"]
    endeks_bilgisi = {"ad": ad, "fiyat": None, "degisim": {}}
    if endeks:
        gun, deger, gunluk = endeks
        degisim, _ = hesap.ozetten_degisim(ozet(sembol, gun, None), deger, gunluk, None)
        endeks_bilgisi.update(fiyat=round(deger, 2), degisim=degisim)

    gecikmeler = [h["gecikme_dk"] for h in anlik.values() if h["gecikme_dk"] is not None]
    return {
        "piyasa": piyasa, "ad": bilgi["ad"], "para": bilgi["para"],
        "olusturma": simdi_iso(),
        "son_islem": datetime.fromtimestamp(en_yeni, timezone.utc).isoformat(timespec="seconds"),
        "islem_gunu": f"{yerel_gun(en_yeni):%Y-%m-%d}",
        "gecikme_dk": max(gecikmeler, default=15),
        "gecmis_gunu": kayitli["son_gun"] if kayitli else None,
        "grafik_surumu": kayitli["olusturma"] if kayitli else "",
        "endeks": endeks_bilgisi, "liste_uzunlugu": liste_uzunlugu,
        "listeler": {d: hesap.en_cok_dusenler(hisseler, d, liste_uzunlugu) for d in hesap.DONEMLER},
        "sektor_ortancalari": hesap.sektor_ortancalari(hisseler),
        "hisseler": hisseler,
    }


def main(argv=None):
    ayristirici = argparse.ArgumentParser(description="Güncel veriyi çekip özetini yazar.")
    ayristirici.add_argument("--piyasa", nargs="+", choices=list(piyasalar.PIYASALAR),
                             default=list(piyasalar.PIYASALAR))
    ayristirici.add_argument("--referans-klasoru", type=Path, default=referans.KLASOR)
    secenek = ayristirici.parse_args(argv)
    uretici = Uretici(dosya.ayarlari_oku(), referans_klasoru=secenek.referans_klasoru,
                      analist=gemini.Analist(None, []), yaz=lambda m: print(m, flush=True))
    sorun = False
    for piyasa in secenek.piyasa:
        try:
            veri = uretici.veri_guncelle(piyasa)
        except Exception as hata:
            print(f"[{piyasa}] HATA: {type(hata).__name__}: {hata}", file=sys.stderr, flush=True)
            sorun = True
            continue
        print(f"{veri['ad']}: {len(veri['hisseler'])} hisse, geçmiş {veri['gecmis_gunu']}, "
              f"son işlem {veri['son_islem']}, {veri['endeks']['ad']} {veri['endeks']['degisim']}")
        hisseler = {h["kod"]: h for h in veri["hisseler"]}
        for donem, liste in veri["listeler"].items():
            supheli = sum(donem in h["supheli"] for h in veri["hisseler"])
            ilk = ", ".join(f"{k} {hisseler[k]['degisim'][donem]}" for k in liste[:4])
            print(f"  {donem}: {ilk}  (şüpheli {supheli})")
    return 1 if sorun else 0


if __name__ == "__main__":
    sys.exit(main())
