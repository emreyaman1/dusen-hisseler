"""İnternet sitesinin hazır dosyalarını üretir; GitHub Pages bunları yayınlar.

    python -m borsa.yayin

Fiyatları çeker, saklanan geçmiş eskidiyse yeniler, sıradaki hisseler için yapay
zekâ görüşü alır ve siteyi yayin/ klasörüne yazar. Görüşler, istek sayacı ve son
başarılı veri onbellek/ klasöründe saklanır; sonraki çalışma kaldığı yerden devam
eder. Sonucu bu bilgisayarda görmek için:

    python -m http.server 8765 --bind 127.0.0.1 --directory yayin
"""
import argparse
import shutil
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import dosya, gemini, grafik, hesap, piyasalar, referans, tavsiye, uret

SITE = dosya.KOK / "site"
ZEKI_ONBELLEK = dosya.KOK / "onbellek_zeki"  # sabırlı görevin (borsa.zeki) yazdıkları
SAYFALAR = ("index.html", "stil.css", "grafik.js", "uygulama.js")
GORUS_SAKLAMA = timedelta(days=3)  # listeden çıkan hissenin görüşü sonsuza dek tutulmaz
ESKI_VERI = "Fiyat verisi son denemede alınamadı; eldeki son veri gösteriliyor."
BUYUK_SIRKET, BUYUK_DONEMLER, BUYUK_ADET = 100, ("1a", "3a", "1y"), 10


def yaz(mesaj):
    print(f"{datetime.now(timezone.utc):%H:%M:%S} {mesaj}", flush=True)


def buyuk_dusenler(veri):
    """En büyük şirketler içinde en çok düşenler.

    Genel listeleri çoğunlukla küçük ve oynak hisseler doldurur; "En büyük 100
    şirket" süzgecinde de açıklama görünsün diye büyükler ayrıca eklenir.
    """
    buyukler = veri["hisseler"][:BUYUK_SIRKET]  # piyasa değerine göre sıralı gelir
    return [hesap.en_cok_dusenler(buyukler, d, BUYUK_ADET) for d in BUYUK_DONEMLER]


def listedekiler(veri):
    """Görüş alınacak hisseler, sırasıyla.

    Sayfa açılınca görünen 1 günlük liste önce gelir; sonra büyük şirketlerin ve
    diğer dönemlerin birincileri, ikincileri... Kota az kalsa da her listenin başı dolar.
    """
    kodlar = list(veri["listeler"]["1g"])
    diger = buyuk_dusenler(veri) + [veri["listeler"][d] for d in hesap.DONEMLER if d != "1g"]
    for sira in range(max(map(len, diger), default=0)):
        kodlar += [liste[sira] for liste in diger if sira < len(liste)]
    return list(dict.fromkeys(kodlar))


def gorus_sirasi(veri, gorusler, zeki_model):
    """Hiç görüşü olmayanlar, sonra diğer modellerin yazdıkları, sonra en eskiler."""
    def anahtar(kod):
        g = gorusler.get(kod)
        return (False,) if not g else (True, g.get("model") == zeki_model, g["zaman"])
    return sorted(listedekiler(veri), key=anahtar)


def gorusleri_al(uretici, en_cok_paket, sure_dk, saat=time.monotonic):
    """Piyasaları sırayla dolaşıp Gemini'ye en çok `en_cok_paket` kez sorar."""
    bitis = saat() + sure_dk * 60
    paket = alinan = 0
    while paket < en_cok_paket:
        once = paket
        for piyasa in list(uretici.veri):
            if (paket >= en_cok_paket or saat() >= bitis
                    or not uretici.analist.hazir() or not uretici.kota_var()):
                break
            sira = gorus_sirasi(uretici.veri[piyasa], uretici.gorusler[piyasa],
                                uretici.yz["zeki_model"])
            if not uretici.bekleyenler(piyasa, sira):
                continue
            paket += 1
            try:
                alinan += uretici.yz_adimi(piyasa, sira)
            except Exception as hata:  # görüş alınamasa da fiyatlar yayınlanır
                uretici.gunluk(f"[{piyasa}] görüş alınırken hata: {type(hata).__name__}: {hata}")
        if paket == once:
            break
    return alinan


def verileri_guncelle(uretici):
    """Güncel fiyatları çeker; saklanan geçmiş eskidiyse yeniden indirir."""
    for piyasa in piyasalar.PIYASALAR:
        try:
            uretici.veri_guncelle(piyasa)
        except Exception as hata:
            uretici.gunluk(f"[{piyasa}] veri alınamadı: {type(hata).__name__}: {hata}")
            continue
        if uretici.referans_eskimis(piyasa):
            try:
                uretici.referans_yenile(piyasa)
            except Exception as hata:  # eski geçmişle devam edilir
                uretici.gunluk(f"[{piyasa}] geçmiş alınamadı: {type(hata).__name__}: {hata}")


def piyasa_yaz(uretici, piyasa, hedef):
    """Bir borsanın dosyalarını yazar. Gösterilecek veri yoksa False döndürür."""
    saklanan = uretici.onbellek / f"son_{piyasa}.json"
    veri = uretici.cikti(piyasa)
    if veri:
        alinacak = listedekiler(veri)
        veri["yz"].update(bekleyen=sum(k not in veri["gorusler"] for k in alinacak),
                          gorus_alinacak=alinacak)
        veri.update(hazir=True, hata=None)
        dosya.json_yaz(saklanan, veri)
    else:
        veri = dosya.json_oku(saklanan)
        if veri:
            veri["hata"] = ESKI_VERI
    klasor = hedef / "veri"
    dosya.json_yaz(klasor / f"{piyasa}.json",
                   veri or {"hazir": False, "hata": "Fiyat verisi şu an alınamıyor."})
    return bool(veri)


def site_yaz(uretici, hedef):
    hedef = Path(hedef)
    hedef.mkdir(parents=True, exist_ok=True)
    for ad in SAYFALAR:
        shutil.copyfile(SITE / ad, hedef / ad)
    return [piyasa for piyasa in piyasalar.PIYASALAR if piyasa_yaz(uretici, piyasa, hedef)]


def grafikleri_yaz(uretici, hedef, piyasalar_, klasor):
    """Yayımlanacak her borsa için hisse grafiklerinin dosyalarını hazırlar."""
    for piyasa in piyasalar_:
        veri = dosya.json_oku(Path(hedef) / "veri" / f"{piyasa}.json")
        try:
            grafik.hazirla(piyasa, veri, Path(hedef) / "veri" / "grafik", klasor, uretici.gunluk)
        except Exception as hata:  # grafik hazırlanamasa da liste yayınlanır
            uretici.gunluk(f"[{piyasa}] grafikler hazırlanamadı: {type(hata).__name__}: {hata}")


def eski_gorusleri_at(uretici, simdi=None):
    """Süresi geçen ve tavsiyeye benzer ifade taşıyan görüşleri siler; yeniden sorulurlar."""
    sinir = (simdi or datetime.now(timezone.utc)) - GORUS_SAKLAMA
    for piyasa, gorusler in uretici.gorusler.items():
        for kod in [k for k, g in gorusler.items()
                    if datetime.fromisoformat(g["zaman"]) < sinir or tavsiye.gorus_uygunsuz(g)]:
            del gorusler[kod]


def zeki_gorusleri_kat(uretici, klasor):
    """Sabırlı görevin en zeki modelden aldığı görüşleri yerine koyar.

    Daha yeni olan zeki görüş her zaman alınır. Daha eski olsa da hâlâ geçerliyse
    (süresi dolmamış ve fiyat belirgin biçimde daha düşmemiş) diğer modelin
    yazdığının yerine geçer.
    """
    katilan = 0
    for piyasa, veri in uretici.veri.items():
        zeki = dosya.json_oku(Path(klasor) / f"gorus_{piyasa}.json", {})
        hisseler = {h["kod"]: h for h in veri["hisseler"]}
        gorusler = uretici.gorusler[piyasa]
        for kod, yeni in zeki.items():
            eski = gorusler.get(kod)
            # Uygunsuz görüş alınmaz; yoksa her turda yerine yazılıp yeniden silinirdi.
            if eski == yeni or tavsiye.gorus_uygunsuz(yeni):
                continue
            if (not eski or eski["zaman"] <= yeni["zaman"]
                    or (eski.get("model") != yeni.get("model") and kod in hisseler
                        and not uret.gorus_gerekli(yeni, hisseler[kod], uretici.yz))):
                gorusler[kod] = yeni
                katilan += 1
        if zeki:
            dosya.json_yaz(uretici.onbellek / f"gorus_{piyasa}.json", gorusler)
    return katilan


def calistir(uretici, hedef, en_cok_paket, sure_dk, zeki_onbellek=None, grafik_onbellek=None):
    """Bir güncelleme turu. Site yazıldıysa 0, hiç veri yoksa 1 döndürür."""
    durum_yolu = uretici.onbellek / "durum.json"
    uretici.durumu_yukle(dosya.json_oku(durum_yolu, {}))
    verileri_guncelle(uretici)
    if zeki_onbellek:
        uretici.gunluk(f"en zeki modelden {zeki_gorusleri_kat(uretici, zeki_onbellek)} görüş eklendi")
    eski_gorusleri_at(uretici)
    alinan = gorusleri_al(uretici, en_cok_paket, sure_dk)
    dosya.json_yaz(durum_yolu, uretici.durum())
    yazilan = site_yaz(uretici, hedef)
    if grafik_onbellek:
        grafikleri_yaz(uretici, hedef, yazilan, grafik_onbellek)
    uretici.gunluk(f"{alinan} yeni görüş; yayımlanacak veri: {', '.join(yazilan) or 'yok'}")
    # Hiç veri yoksa hata verilir; böylece yayındaki önceki site yerinde kalır.
    return 0 if yazilan else 1


def uretici_kur(ayarlar, onbellek):
    yz = ayarlar["yapay_zeka"]
    # Bekleme süreleri çalışmalar arasında saklandığı için takvim saati kullanılır.
    analist = gemini.Analist(gemini.anahtar_bul(), yz["modeller"], yz["istekler_arasi_saniye"],
                             saat=time.time, yaz=yaz, dusunme=yz["dusunme"])
    return uret.Uretici(ayarlar, onbellek=onbellek, analist=analist, yaz=yaz, saat=time.time)


def main(argv=None):
    ayarlar = dosya.ayarlari_oku()
    ayar = ayarlar["yayin"]
    ayristirici = argparse.ArgumentParser(description="Siteyi güncel veriyle hazırlar.")
    ayristirici.add_argument("--cikti", type=Path, default=dosya.KOK / "yayin")
    ayristirici.add_argument("--onbellek", type=Path, default=dosya.KOK / "onbellek")
    ayristirici.add_argument("--zeki-onbellek", type=Path, default=ZEKI_ONBELLEK)
    ayristirici.add_argument("--grafik-onbellek", type=Path, default=grafik.KLASOR)
    ayristirici.add_argument("--en-cok-paket", type=int, default=ayar["tur_basina_paket"],
                             help="bu turda Gemini'ye en çok kaç istek gitsin (0: hiç)")
    secenek = ayristirici.parse_args(argv)
    uretici = uretici_kur(ayarlar, secenek.onbellek)
    if not uretici.analist.anahtar:
        yaz(uretici.analist.hata)
    return calistir(uretici, secenek.cikti, secenek.en_cok_paket, ayar["sure_siniri_dk"],
                    secenek.zeki_onbellek, secenek.grafik_onbellek)


if __name__ == "__main__":
    sys.exit(main())
