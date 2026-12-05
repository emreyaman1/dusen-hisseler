"""Bir hisse hakkındaki güncel haber başlıklarını Google Haberler'den toplar."""
import re
import xml.etree.ElementTree as ET
from datetime import timedelta, timezone
from email.utils import parsedate_to_datetime

import requests

from . import tavsiye

ADRES = "https://news.google.com/rss/search"

_SIRKET_EKLERI = re.compile(
    r"[,]?\s+(inc\.?|incorporated|corporation|corp\.?|company|co\.|ltd\.?|limited|plc|"
    r"n\.v\.|s\.a\.|ag|holdings?|group|class [abc]|common stock)\b.*$",
    re.IGNORECASE,
)


# Olay anlatmayan, her hisse için otomatik üretilen sayfa başlıkları.
_KALIP_BASLIK = re.compile(
    r"hisse (haberleri|yorumu)|teknik analiz|hedef fiyat 20\d\d|price prediction|stock price today",
    re.IGNORECASE,
)


def sade_ad(ad):
    return _SIRKET_EKLERI.sub("", ad).strip(" ,.&") or ad


def ayristir(xml, sirala=True):
    """Google Haberler RSS metnini haber listesine çevirir (yeniden eskiye).

    `sirala` kapalıysa Google'ın ilgi sırası korunur.
    """
    haberler = []
    for oge in ET.fromstring(xml).iter("item"):
        baslik = (oge.findtext("title") or "").strip()
        baglanti = (oge.findtext("link") or "").strip()
        kaynak = (oge.findtext("source") or "").strip()
        if kaynak and baslik.endswith(" - " + kaynak):
            baslik = baslik[: -len(kaynak) - 3].strip()
        try:
            tarih = parsedate_to_datetime(oge.findtext("pubDate")).astimezone(timezone.utc)
        except (TypeError, ValueError):
            continue
        # Hedef fiyat ya da al/sat tavsiyesi taşıyan başlık ne modele verilir ne gösterilir.
        if baslik and baglanti.startswith("https://") and not tavsiye.baslik_uygunsuz(baslik):
            haberler.append({
                "baslik": baslik, "kaynak": kaynak, "baglanti": baglanti,
                "tarih": tarih.strftime("%Y-%m-%d"),
            })
    if sirala:
        haberler.sort(key=lambda h: h["tarih"], reverse=True)
    return haberler


def _ara(sorgu, dil, oturum, sirala=True):
    cevap = oturum.get(ADRES, params={"q": sorgu, **dil}, timeout=20)
    cevap.raise_for_status()
    return ayristir(cevap.content, sirala)


def hisse_haberleri(piyasa, hisse, dil, gun=30, adet=8, oturum=None):
    """Haber alınamazsa boş liste döner; program durmaz."""
    oturum = oturum or requests.Session()
    if piyasa == "tr":
        sorgular = [f'"{hisse["kod"]}" hisse', f'"{sade_ad(hisse["kisa_ad"] or hisse["ad"])}"']
    else:
        sorgular = [f'"{sade_ad(hisse["ad"])}" stock', f'{hisse["kod"]} shares']
    toplam, gorulen = [], set()
    for sorgu in sorgular:
        try:
            bulunan = _ara(f"{sorgu} when:{gun}d", dil, oturum)
        except (requests.RequestException, ET.ParseError):
            continue
        for haber in bulunan:
            anahtar = haber["baslik"].casefold()
            if anahtar not in gorulen:
                gorulen.add(anahtar)
                toplam.append(haber)
        if len(toplam) >= adet:
            break  # ilk sorgu yetti, ikinciye gerek yok
    toplam.sort(key=lambda h: h["tarih"], reverse=True)
    return toplam[:adet]


def piyasa_haberleri(piyasa, dil, gun=3, adet=12, oturum=None):
    """Borsanın genel havasını anlatan son başlıklar; alınamazsa boş liste."""
    sorgu = '"borsa istanbul"' if piyasa == "tr" else '"stock market today"'
    try:
        return _ara(f"{sorgu} when:{gun}d", dil, oturum or requests.Session())[:adet]
    except (requests.RequestException, ET.ParseError):
        return []


def eski_haberler(piyasa, hisse, dil, bugun, adet=6, oturum=None):
    """3 aydan eski, en çok 3 yıl geriye giden başlıklar (uzun dönemli düşüş için).

    Her yıl ayrı aranır; yoksa sonuçlar yalnız son aylarda toplanır.
    """
    oturum = oturum or requests.Session()
    if piyasa == "tr":
        sorgu = f'"{hisse["kod"]}" hisse'
    else:
        sorgu = f'"{sade_ad(hisse["ad"])}" stock'
    yil = timedelta(days=365)
    sinirlar = [bugun - timedelta(days=90), bugun - yil, bugun - 2 * yil, bugun - 3 * yil]
    secilen, gorulen = [], set()
    for son, ilk in zip(sinirlar, sinirlar[1:]):
        aralik = f"after:{ilk:%Y-%m-%d} before:{son:%Y-%m-%d}"
        try:
            bulunan = _ara(f"{sorgu} {aralik}", dil, oturum, sirala=False)
        except (requests.RequestException, ET.ParseError):
            continue
        uygun = [h for h in bulunan
                 if f"{ilk:%Y-%m-%d}" <= h["tarih"] <= f"{son:%Y-%m-%d}"
                 and h["baslik"].casefold() not in gorulen
                 and not _KALIP_BASLIK.search(h["baslik"])]
        for haber in uygun[: max(adet // 3, 1)]:
            gorulen.add(haber["baslik"].casefold())
            secilen.append(haber)
    secilen.sort(key=lambda h: h["tarih"], reverse=True)
    return secilen
