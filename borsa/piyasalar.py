"""Yahoo Finance'ten hisse listesi, güncel fiyat ve geçmiş fiyat çekme.

Yahoo'nun resmî olmayan, ücretsiz verisi kullanılır (yfinance kütüphanesi).
Fiyatlar yaklaşık 15 dakika gecikmeli gelir.
"""
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf
from yfinance import EquityQuery

PIYASALAR = {
    "tr": {
        "ad": "Borsa İstanbul",
        "para": "TRY",
        "endeks": ("XU100.IS", "BIST 100"),
        "saat_dilimi": "Europe/Istanbul",
        "gun_sonu_saati": 19,  # yerel saat; bundan sonra günün kapanışı kesindir
        # Borsa İstanbul'da günlük fiyat sınırı %10'dur. Bundan büyük bir sıçrama
        # büyük olasılıkla bedelsiz sermaye artırımı / bölünme ya da veri hatasıdır.
        "gunluk_limit": 10.5,
        "haber": {"hl": "tr", "gl": "TR", "ceid": "TR:tr"},
    },
    "us": {
        "ad": "ABD Borsaları",
        "para": "USD",
        "endeks": ("^GSPC", "S&P 500"),
        "saat_dilimi": "America/New_York",
        "gun_sonu_saati": 17,
        "gunluk_limit": None,
        "haber": {"hl": "en-US", "gl": "US", "ceid": "US:en"},
    },
}

SEKTORLER = {
    "Technology": "Teknoloji",
    "Industrials": "Sanayi",
    "Financial Services": "Finans",
    "Basic Materials": "Hammadde",
    "Consumer Cyclical": "Tüketim (döngüsel)",
    "Consumer Defensive": "Tüketim (temel)",
    "Healthcare": "Sağlık",
    "Utilities": "Elektrik, gaz, su",
    "Real Estate": "Gayrimenkul",
    "Energy": "Enerji",
    "Communication Services": "İletişim",
}

SAYFA = 250


def _kosullar(piyasa, ayar):
    if piyasa == "tr":
        return [EquityQuery("eq", ["region", "tr"]), EquityQuery("eq", ["exchange", "IST"])]
    return [
        EquityQuery("eq", ["region", "us"]),
        EquityQuery("is-in", ["exchange", "NMS", "NYQ", "NGM", "ASE"]),
        EquityQuery("gt", ["intradaymarketcap", ayar["min_piyasa_degeri"]]),
    ]


def dene(islem, deneme=3, bekleme=5):
    for i in range(deneme):
        try:
            return islem()
        except Exception:
            if i == deneme - 1:
                raise
            time.sleep(bekleme * (i + 1))


def _tara(kosullar):
    sonuc = []
    for sayfa in range(20):
        cevap = dene(lambda: yf.screen(
            EquityQuery("and", kosullar), offset=sayfa * SAYFA, size=SAYFA,
            sortField="intradaymarketcap", sortAsc=False,
        ))
        satirlar = cevap.get("quotes", [])
        sonuc.extend(satirlar)
        if len(satirlar) < SAYFA:
            break
    return sonuc


def kod_yap(sembol):
    """Yahoo sembolünü ekranda görünen koda çevirir: THYAO.IS -> THYAO."""
    return sembol[:-3] if sembol.endswith(".IS") else sembol


def sembol_yap(piyasa, kod):
    """Ekranda görünen koddan Yahoo sembolü: THYAO -> THYAO.IS."""
    return f"{kod}.IS" if piyasa == "tr" else kod


def anlik_liste(piyasa, ayar):
    """Piyasadaki hisselerin güncel fiyat bilgisi."""
    hisseler = {}
    for q in _tara(_kosullar(piyasa, ayar)):
        sembol = q.get("symbol")
        fiyat = q.get("regularMarketPrice")
        if not sembol or not fiyat or not q.get("regularMarketTime"):
            continue
        ortalama = q.get("averageDailyVolume3Month") or 0
        if fiyat * ortalama < ayar["min_gunluk_islem"]:
            continue  # neredeyse hiç alınıp satılmayan hisseler listeyi bozar
        hisseler[sembol] = {
            "sembol": sembol,
            "kod": kod_yap(sembol),
            "ad": q.get("longName") or q.get("shortName") or kod_yap(sembol),
            "kisa_ad": q.get("shortName") or "",
            "fiyat": float(fiyat),
            "degisim_gun": q.get("regularMarketChangePercent"),
            "hacim": q.get("regularMarketVolume") or 0,
            "ortalama_hacim": ortalama,
            "piyasa_degeri": q.get("marketCap") or 0,
            "zaman": int(q["regularMarketTime"]),
            "gecikme_dk": q.get("exchangeDataDelayedBy"),
        }
    if not hisseler:
        raise RuntimeError("Yahoo'dan hisse listesi boş geldi")
    return hisseler


def sektor_haritasi(piyasa, ayar):
    """sembol -> Türkçe sektör adı."""
    harita = {}
    for ingilizce, turkce in SEKTORLER.items():
        kosullar = _kosullar(piyasa, ayar) + [EquityQuery("eq", ["sector", ingilizce])]
        for q in _tara(kosullar):
            harita[q.get("symbol")] = turkce
    return harita


def _indir(semboller, **aralik):
    """(kapanış tablosu, {sembol: [(gün, bölünme oranı)]})"""
    tablo = dene(lambda: yf.download(
        semboller, interval="1d", auto_adjust=True, actions=True,
        threads=True, progress=False, multi_level_index=True, **aralik,
    ))
    if tablo is None or tablo.empty:
        return pd.DataFrame(), {}
    tablo.index = pd.to_datetime(tablo.index).tz_localize(None).normalize()
    kapanis = tablo["Close"].dropna(axis=1, how="all")
    bolunmeler = {}
    if "Stock Splits" in tablo.columns.get_level_values(0):
        for sembol, seri in tablo["Stock Splits"].items():
            olaylar = seri[seri.fillna(0) > 0]
            if not olaylar.empty:
                bolunmeler[sembol] = [(gun, float(oran)) for gun, oran in olaylar.items()]
    return kapanis, bolunmeler


def gecmis(semboller, baslangic, parca=100):
    """`baslangic` gününden bugüne günlük kapanışlar (bölünme ve temettüye göre düzeltilmiş).

    Kapanış tablosunda satırlar gün, sütunlar semboldür. İlk seferde
    gelmeyenler bir kez daha istenir. İkinci değer bölünme kayıtlarıdır.
    """
    semboller = list(semboller)
    sonuclar = [_indir(semboller[i:i + parca], start=baslangic)
                for i in range(0, len(semboller), parca)]
    eksik = set(semboller) - {s for kapanis, _ in sonuclar for s in kapanis.columns}
    if eksik and len(eksik) < len(semboller):
        time.sleep(3)
        sonuclar.append(_indir(sorted(eksik), start=baslangic))
    parcalar = [kapanis for kapanis, _ in sonuclar if not kapanis.empty]
    if not parcalar:
        raise RuntimeError("Yahoo'dan geçmiş fiyat gelmedi")
    bolunmeler = {s: v for _, b in sonuclar for s, v in b.items()}
    return pd.concat(parcalar, axis=1).sort_index(), bolunmeler


def endeks_anlik(piyasa):
    """Piyasa endeksinin son değeri: (gün, değer, günlük yüzde değişim).

    Günlük değişim Yahoo'nun anlık kotasyonundan alınır; günlük geçmiş listesinde
    bazen bir gün eksik olduğundan oradan hesaplanan değişim yanlış çıkabiliyor.
    """
    sembol = PIYASALAR[piyasa]["endeks"][0]
    try:
        k = dene(lambda: yf.Ticker(sembol).info)
        bolge = ZoneInfo(PIYASALAR[piyasa]["saat_dilimi"])
        gun = pd.Timestamp(datetime.fromtimestamp(k["regularMarketTime"], bolge).date())
        return gun, float(k["regularMarketPrice"]), float(k["regularMarketChangePercent"])
    except Exception:  # kotasyon gelmezse günlük geçmişe bakılır
        pass
    # download() yerine: geçmiş indirilirken aynı anda güvenle çağrılabilsin.
    seri = dene(lambda: yf.Ticker(sembol).history(period="5d", interval="1d"))["Close"].dropna()
    gun = pd.Timestamp(seri.index[-1]).tz_localize(None).normalize()
    return gun, float(seri.iloc[-1]), float((seri.iloc[-1] / seri.iloc[-2] - 1) * 100)
