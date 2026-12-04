"""Hisselerin dönem başlarındaki kapanışlarını saklayan "referans" dosyası.

Sunucu dakikada bir yalnızca güncel fiyatı çeker. Üç yıllık geçmişi her seferinde
indirmek hem yavaş olur hem Yahoo'yu boşuna yorar; bu yüzden geçmiş günde bir kez
indirilir ve yalnızca gereken günler saklanır.

    python -m borsa.referans        veri/referans_tr.json ve referans_us.json yazar
"""
import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from . import dosya, hesap, piyasalar

KLASOR = dosya.KOK / "veri"
PENCERE_GUN = 12     # dosya birkaç gün eskise de dönem başı bulunabilsin
SON_GUN_SAYISI = 80  # 1 hafta, 1 ay, 3 ay ve küçük grafik için günlük kapanışlar
GRAFIK_NOKTA = 60    # 3 yıllık çizgi; son 20 noktası 1 yıl, son 40'ı 2 yıl
ESIK_PAYI = 0.5      # gün içinde listeye giren hisseler geçmişsiz kalmasın
EN_AZ_KAPSAM = 0.8   # Yahoo hisselerin çoğunu vermezse eski dosya korunur


def sakli_gunler(takvim):
    """Son 80 gün ile 1, 2 ve 3 yıl önceki dönem başlarının çevresi."""
    son = takvim[-1]
    secim = takvim >= takvim[-min(SON_GUN_SAYISI, len(takvim))]
    pencere = pd.Timedelta(days=PENCERE_GUN)
    for donem in hesap.UZUN_DONEMLER:
        ref = hesap.referans_tarihi(son, donem)
        secim |= (takvim >= ref - pencere) & (takvim <= ref + pencere)
    return takvim[secim]


def grafik_gunleri(son_gun):
    """Son 3 yılın her birini eşit aralıklarla bölen günler (bugün hariç).

    Böylece 1, 2 ve 3 yıllık çizgiler tam dönem başından başlar.
    """
    sinirlar = [hesap.referans_tarihi(son_gun, d) for d in ("3y", "2y", "1y")] + [pd.Timestamp(son_gun)]
    adet = GRAFIK_NOKTA // 3
    return pd.DatetimeIndex([bas + (bitis - bas) / adet * i
                             for bas, bitis in zip(sinirlar, sinirlar[1:])
                             for i in range(adet)]).normalize()


def _yuvarla(seri):
    return [None if pd.isna(x) else float(f"{x:.5g}") for x in seri]


def olustur(piyasa, semboller, tablo, bolunmeler, sektor):
    """3 yıllık kapanış tablosundan saklanacak veriyi çıkarır."""
    bilgi = piyasalar.PIYASALAR[piyasa]
    endeks = bilgi["endeks"][0]
    tablo = tablo[~tablo.index.duplicated(keep="last")].sort_index()
    son = tablo.index[-1]
    gunler = sakli_gunler(tablo.index)
    grafik = grafik_gunleri(son)
    sakli = tablo.loc[gunler]
    ornek = tablo.ffill(limit=7).reindex(grafik, method="ffill")
    hisseler = {}
    for sembol in [*semboller, endeks]:
        if sembol not in tablo.columns or tablo[sembol].isna().all():
            continue
        hatali = hesap.duzeltilmemis_bolunme(tablo[sembol], bolunmeler.get(sembol, []))
        kayit = {"k": _yuvarla(sakli[sembol]), "u": _yuvarla(ornek[sembol])}
        if sembol != endeks:
            # Uzun dönemler ancak bütün günler eldeyken denetlenebilir.
            supheli = hesap.uzun_supheliler(
                tablo[sembol], son + pd.Timedelta(days=1), bilgi["gunluk_limit"], hatali)
            if supheli:
                kayit["s"] = supheli
        if hatali is not None:
            kayit["b"] = f"{hatali:%Y-%m-%d}"
        if sektor.get(sembol):
            kayit["e"] = sektor[sembol]
        hisseler[sembol] = kayit
    return {
        "piyasa": piyasa,
        "olusturma": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "son_gun": f"{son:%Y-%m-%d}",
        "gunler": [f"{g:%Y-%m-%d}" for g in gunler],
        "grafik_gunleri": [f"{g:%Y-%m-%d}" for g in grafik],
        "hisseler": hisseler,
    }


def seyrek_tablo(veri):
    """Saklanan veriyi satırları gün, sütunları sembol olan tabloya çevirir."""
    if not veri:
        return pd.DataFrame(index=pd.DatetimeIndex([]))
    return pd.DataFrame({s: k["k"] for s, k in veri["hisseler"].items()},
                        index=pd.to_datetime(veri["gunler"]), dtype=float)


def grafikler(veri):
    """Sayfadaki çizgi grafikler: hisse başına son 3 ay ve son 3 yıl."""
    if not veri:
        return {"surum": "", "uzun_gunler": [], "kisa": {}, "uzun": {}}
    tablo = seyrek_tablo(veri)
    endeks = piyasalar.PIYASALAR[veri["piyasa"]]["endeks"][0]
    semboller = [s for s in veri["hisseler"] if s != endeks]
    return {
        "surum": veri["olusturma"],
        "uzun_gunler": veri["grafik_gunleri"],
        "kisa": {piyasalar.kod_yap(s): hesap.mini_grafik(tablo[s]) for s in semboller},
        "uzun": {piyasalar.kod_yap(s): veri["hisseler"][s]["u"] for s in semboller},
    }


def tamamlanan_gunler(tablo, piyasa, simdi=None):
    """Henüz bitmemiş işlem gününün yarım fiyatı "kapanış" diye saklanmasın."""
    bilgi = piyasalar.PIYASALAR[piyasa]
    simdi = (simdi or datetime.now(timezone.utc)).astimezone(ZoneInfo(bilgi["saat_dilimi"]))
    if simdi.hour >= bilgi["gun_sonu_saati"]:
        return tablo
    return tablo[tablo.index < pd.Timestamp(simdi.date())]


def hazirla(piyasa, ayarlar, eski=None, yaz=print):
    """Yahoo'dan 3 yıllık geçmişi indirip referans verisini hazırlar."""
    ayar = dict(ayarlar["piyasalar"][piyasa])
    ayar["min_gunluk_islem"] *= ESIK_PAYI
    if "min_piyasa_degeri" in ayar:
        ayar["min_piyasa_degeri"] *= 0.9
    semboller = sorted(piyasalar.anlik_liste(piyasa, ayar))
    try:
        sektor = piyasalar.sektor_haritasi(piyasa, ayar)
    except Exception as hata:
        yaz(f"[{piyasa}] sektör bilgisi alınamadı: {type(hata).__name__}")
        sektor = {s: k["e"] for s, k in (eski or {}).get("hisseler", {}).items() if "e" in k}
    endeks = piyasalar.PIYASALAR[piyasa]["endeks"][0]
    baslangic = pd.Timestamp.now().normalize() - pd.DateOffset(years=3) - pd.Timedelta(days=45)
    yaz(f"[{piyasa}] {len(semboller)} hissenin 3 yıllık geçmişi indiriliyor...")
    tablo, bolunmeler = piyasalar.gecmis(semboller + [endeks], f"{baslangic:%Y-%m-%d}")
    tablo = tamamlanan_gunler(tablo, piyasa)
    gelen = sum(s in tablo.columns for s in semboller)
    if endeks not in tablo.columns or gelen < EN_AZ_KAPSAM * len(semboller):
        raise RuntimeError(f"Yahoo geçmişi eksik geldi ({gelen}/{len(semboller)} hisse)")
    return olustur(piyasa, semboller, tablo, bolunmeler, sektor)


def ayni_icerik(eski, yeni):
    """Hazırlanma saati dışında bir şey değişmemiş mi? (hafta sonu gibi)"""
    def oz(veri):
        return {k: v for k, v in veri.items() if k != "olusturma"}
    return bool(eski) and oz(eski) == oz(yeni)


def kaydet(yol, veri):
    """Her hisse ayrı satıra yazılır; git her gün yalnız değişen satırları saklasın."""
    bas = {k: v for k, v in veri.items() if k != "hisseler"}
    satirlar = ",\n".join(f"{dosya.kompakt(s)}:{dosya.kompakt(k)}"
                          for s, k in sorted(veri["hisseler"].items()))
    dosya.metin_yaz(yol, f'{dosya.kompakt(bas)[:-1]},"hisseler":{{\n{satirlar}\n}}}}\n')


def main(argv=None):
    ayristirici = argparse.ArgumentParser(description="Geçmiş fiyat referanslarını hazırlar.")
    ayristirici.add_argument("--piyasa", nargs="+", choices=list(piyasalar.PIYASALAR),
                             default=list(piyasalar.PIYASALAR))
    ayristirici.add_argument("--klasor", type=Path, default=KLASOR)
    secenek = ayristirici.parse_args(argv)
    ayarlar = dosya.ayarlari_oku()

    def yaz(mesaj):
        print(mesaj, flush=True)

    sorun = False
    for piyasa in secenek.piyasa:
        yol = secenek.klasor / f"referans_{piyasa}.json"
        eski = dosya.json_oku(yol)
        try:
            veri = hazirla(piyasa, ayarlar, eski, yaz)
        except Exception as hata:
            print(f"[{piyasa}] HATA: {type(hata).__name__}: {hata}", file=sys.stderr, flush=True)
            sorun = True
            continue
        if ayni_icerik(eski, veri):
            yaz(f"[{piyasa}] değişiklik yok (son gün {veri['son_gun']})")
        else:
            kaydet(yol, veri)
            yaz(f"[{piyasa}] {len(veri['hisseler'])} kayıt yazıldı, son gün {veri['son_gun']}")
    return 1 if sorun else 0


if __name__ == "__main__":
    sys.exit(main())
