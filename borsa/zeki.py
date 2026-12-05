"""En zeki modelden sabırla görüş alır; fiyat yayınından ayrı çalışır.

    python -m borsa.zeki

En zeki model sık sık meşguldür; onu beklemek fiyat listesini geciktirmesin diye bu
iş ayrıdır. Aldığı görüşleri onbellek_zeki/ klasörüne yazar; yayın işi (borsa.yayin)
onları geçerli oldukları sürece diğer modellerin yazdıklarının yerine koyar.
"""
import argparse
import sys
import time
from pathlib import Path

from . import dosya, gemini, uret, yayin


def siradaki(uretici):
    """Görüşü eksik ya da eskimiş (borsa, hisse sırası); en az görüşü olan borsa önce."""
    adaylar = []
    for piyasa, veri in uretici.veri.items():
        sira = yayin.gorus_sirasi(veri, uretici.gorusler[piyasa], uretici.yz["zeki_model"])
        if uretici.bekleyenler(piyasa, sira):
            adaylar.append((piyasa, sira))
    return min(adaylar, key=lambda a: len(uretici.gorusler[a[0]]), default=None)


def calis(uretici, en_cok_paket):
    """Süre ve paket sınırı içinde görüş alır; alınan görüş sayısını döndürür."""
    durum_yolu = uretici.onbellek / "durum.json"
    uretici.durumu_yukle(dosya.json_oku(durum_yolu, {}))
    yayin.eski_gorusleri_at(uretici)
    alinan = 0
    for _ in range(en_cok_paket):
        if not (uretici.analist.hazir() and uretici.kota_var()):
            break
        yayin.verileri_guncelle(uretici)  # uzun beklemeden sonra güncel fiyatla sorulur
        secim = siradaki(uretici)
        if not secim:
            break
        alinan += uretici.yz_adimi(*secim)
        dosya.json_yaz(durum_yolu, uretici.durum())
    return alinan


def main(argv=None):
    ayarlar = dosya.ayarlari_oku()
    ayar, yz = ayarlar["zeki"], ayarlar["yapay_zeka"]
    ayristirici = argparse.ArgumentParser(description="En zeki modelden sabırla görüş alır.")
    ayristirici.add_argument("--onbellek", type=Path, default=yayin.ZEKI_ONBELLEK)
    secenek = ayristirici.parse_args(argv)
    analist = gemini.SabirliAnalist(
        gemini.anahtar_bul(), yz["zeki_model"], ayar, yz["dusunme"], yaz=yayin.yaz)
    if not analist.anahtar:
        yayin.yaz(analist.hata)
        return 0
    uretici = uret.Uretici(ayarlar, onbellek=secenek.onbellek, analist=analist,
                           yaz=yayin.yaz, saat=time.time)
    yayin.yaz(f"en zeki modelden {calis(uretici, ayar['en_cok_paket'])} yeni görüş")
    # Modelin meşgul olması hata sayılmaz; anahtarın ya da modelin reddedilmesi sayılır.
    return 1 if analist.kapali.get(yz["zeki_model"]) == float("inf") else 0


if __name__ == "__main__":
    sys.exit(main())
