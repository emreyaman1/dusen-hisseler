"""Sayfadaki incelenebilir grafiklerin verisi.

Her hisse için ayrı küçük bir dosya yazılır: 3 yıllık günlük kapanışlar ve son bir
haftanın 15 dakikalık fiyatları. Tarayıcı yalnız baktığı hisselerin dosyasını indirir.

Günlük geçmiş büyük bir indirmedir; günde bir yenilenip onbellek_grafik/ klasöründe
saklanır. Gün içi fiyatlar her turda yeniden çekilir.
"""
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
from yfinance.data import YfData

from . import dosya, piyasalar, referans

KLASOR = dosya.KOK / "onbellek_grafik"
KOD = re.compile(r"[A-Z0-9.\-]+")  # dosya adına girebilecek hisse kodu
SPARK = "https://query1.finance.yahoo.com/v8/finance/spark"
SPARK_ADET = 20       # bir istekte en çok bu kadar hisse
YENILEME_SAAT = 6     # yeni kapanış beklenirken geçmişin en sık indirilme aralığı
DENEME_SAAT = 1       # gelmeyen hisse ya da başarısız indirme en erken bu kadar sonra denenir
EN_AZ_KAPSAM = 0.8    # hisselerin bu kadarı gelmezse geçmiş yenilenmiş sayılmaz


def beklenen_gun(piyasa, simdi):
    """Kapanışı kesinleşmiş olması gereken son hafta içi gün."""
    bilgi = piyasalar.PIYASALAR[piyasa]
    yerel = simdi.astimezone(ZoneInfo(bilgi["saat_dilimi"]))
    gun = pd.Timestamp(yerel.date())
    if yerel.hour < bilgi["gun_sonu_saati"]:
        gun -= pd.Timedelta(days=1)
    while gun.weekday() >= 5:
        gun -= pd.Timedelta(days=1)
    return f"{gun:%Y-%m-%d}"


def istenecekler(kayit, piyasa, kodlar, simdi):
    """Geçmişi şimdi indirilecek kodlar: hepsi, yalnız eksikler ya da hiçbiri."""
    if not kayit:
        return list(kodlar)

    def gecen_saat(alan):
        return (simdi - datetime.fromisoformat(kayit[alan])).total_seconds() / 3600

    if gecen_saat("denendi") < DENEME_SAAT:
        return []
    if kayit["son_gun"] < beklenen_gun(piyasa, simdi) and gecen_saat("olusturma") >= YENILEME_SAAT:
        return list(kodlar)
    return [k for k in kodlar if k not in kayit["hisseler"]]


def seriler(tablo):
    """Kapanış tablosundan kod -> {"g": gün numaraları (1970'ten), "k": kapanışlar}."""
    tablo = tablo[~tablo.index.duplicated(keep="last")].sort_index()
    sonuc = {}
    for sembol in tablo.columns:
        seri = tablo[sembol].dropna()
        if not seri.empty:
            sonuc[piyasalar.kod_yap(sembol)] = {
                "g": [int(g) for g in (seri.index - pd.Timestamp(0)).days],
                "k": [float(f"{x:.6g}") for x in seri],
            }
    return sonuc


def gecmis_guncelle(piyasa, kodlar, klasor, yaz=print, simdi=None):
    """Saklanan günlük kapanışları gerekiyorsa yeniler; hiç yoksa None döndürür."""
    simdi = simdi or datetime.now(timezone.utc)
    yol = Path(klasor) / f"gunluk_{piyasa}.json"
    kayit = dosya.json_oku(yol)
    istenen = istenecekler(kayit, piyasa, kodlar, simdi)
    if not istenen:
        return kayit
    yeni = {}
    try:
        yaz(f"[{piyasa}] grafik için {len(istenen)} hissenin günlük geçmişi indiriliyor...")
        baslangic = pd.Timestamp(simdi.date()) - pd.DateOffset(years=3, days=45)
        tablo, _ = piyasalar.gecmis([piyasalar.sembol_yap(piyasa, k) for k in istenen],
                                    f"{baslangic:%Y-%m-%d}")
        yeni = seriler(referans.tamamlanan_gunler(tablo, piyasa, simdi))
    except Exception as hata:  # eldeki geçmişle devam edilir
        yaz(f"[{piyasa}] grafik geçmişi alınamadı: {type(hata).__name__}: {hata}")
    eski = kayit["hisseler"] if kayit else {}
    # Bu kez gelmeyen hissenin eski çizgisi korunur; piyasa listesinden çıkanlar atılır.
    hisseler = {k: yeni.get(k) or eski[k] for k in kodlar if k in yeni or k in eski}
    if not hisseler:
        return None
    an = simdi.isoformat(timespec="seconds")
    yenilendi = not kayit or (len(istenen) == len(kodlar) and len(yeni) >= EN_AZ_KAPSAM * len(kodlar))
    if yenilendi:
        son = pd.Timestamp(0) + pd.Timedelta(days=max(s["g"][-1] for s in hisseler.values()))
        olusturma, son_gun = an, f"{son:%Y-%m-%d}"
    else:
        olusturma, son_gun = kayit["olusturma"], kayit["son_gun"]
    kayit = {"olusturma": olusturma, "denendi": an, "son_gun": son_gun, "hisseler": hisseler}
    dosya.json_yaz(yol, kayit)
    return kayit


def _spark(semboller):
    cevap = YfData().get(SPARK, params={"symbols": ",".join(semboller), "range": "5d",
                                        "interval": "15m"}, timeout=20)
    cevap.raise_for_status()
    return cevap.json()


def gun_ici(piyasa, kodlar, yaz=print, indir=_spark):
    """Son 5 işlem gününün 15 dakikalık fiyatları: kod -> [(saniye, fiyat)]."""
    semboller = [piyasalar.sembol_yap(piyasa, k) for k in kodlar]
    gruplar = [semboller[i:i + SPARK_ADET] for i in range(0, len(semboller), SPARK_ADET)]

    def al(grup):
        try:
            return piyasalar.dene(lambda: indir(grup), deneme=2, bekleme=2)
        except Exception:
            return None

    with ThreadPoolExecutor(max_workers=4) as havuz:
        cevaplar = list(havuz.map(al, gruplar))
    sonuc = {}
    for cevap in filter(None, cevaplar):
        for sembol, kayit in cevap.items():
            if not isinstance(kayit, dict):
                continue
            noktalar = [(int(an), float(f"{fiyat:.6g}")) for an, fiyat
                        in zip(kayit.get("timestamp") or [], kayit.get("close") or []) if fiyat]
            if noktalar:
                sonuc[piyasalar.kod_yap(sembol)] = noktalar
    gelmeyen = sum(c is None for c in cevaplar)
    if gelmeyen:
        yaz(f"[{piyasa}] gün içi fiyatların {gelmeyen}/{len(gruplar)} grubu alınamadı")
    return sonuc


def son_hafta(noktalar, bolge, islem_gunu):
    """(son bir haftanın noktaları, son işlem gününün ilk noktasının sırası)."""
    sinir = (pd.Timestamp(islem_gunu) - pd.Timedelta(days=7)).date()
    secim = [(n, datetime.fromtimestamp(n[0], bolge).date()) for n in noktalar]
    secim = [(n, gun) for n, gun in secim if gun > sinir]
    if not secim:
        return [], 0
    ilk = next(i for i, (_, gun) in enumerate(secim) if gun == secim[-1][1])
    return [n for n, _ in secim], ilk


def dosyalari_yaz(hedef, piyasa, veri, gecmis, gunici):
    """Hisse başına bir grafik dosyası yazar; yazılan dosya sayısını döndürür."""
    bolge = ZoneInfo(piyasalar.PIYASALAR[piyasa]["saat_dilimi"])
    gunluk = gecmis["hisseler"] if gecmis else {}
    adet = 0
    for hisse in veri["hisseler"]:
        kod = hisse["kod"]
        if not KOD.fullmatch(kod):
            continue
        seri = gunluk.get(kod, {"g": [], "k": []})
        noktalar, ilk = son_hafta(gunici.get(kod, []), bolge, veri["islem_gunu"])
        if seri["g"] or noktalar:
            # "h_" öneki: Windows'ta CON, PRN gibi kodlar dosya adı olamaz.
            dosya.json_yaz(Path(hedef) / piyasa / f"h_{kod}.json", {**seri, "i": noktalar, "b": ilk})
            adet += 1
    return adet


def hazirla(piyasa, veri, hedef, klasor=KLASOR, yaz=print):
    """Bir borsanın bütün grafik dosyalarını `hedef` klasörüne hazırlar."""
    kodlar = [h["kod"] for h in veri["hisseler"] if KOD.fullmatch(h["kod"])]
    gecmis = gecmis_guncelle(piyasa, kodlar, klasor, yaz)
    adet = dosyalari_yaz(hedef, piyasa, veri, gecmis, gun_ici(piyasa, kodlar, yaz))
    yaz(f"[{piyasa}] {adet} hissenin grafik dosyası yazıldı")
    return adet
