"""Bir hisse hakkındaki güncel haber başlıklarını Google Haberler'den toplar."""
import re
import xml.etree.ElementTree as ET
from datetime import timezone
from email.utils import parsedate_to_datetime

import requests

ADRES = "https://news.google.com/rss/search"

_SIRKET_EKLERI = re.compile(
    r"[,]?\s+(inc\.?|incorporated|corporation|corp\.?|company|co\.|ltd\.?|limited|plc|"
    r"n\.v\.|s\.a\.|ag|holdings?|group|class [abc]|common stock)\b.*$",
    re.IGNORECASE,
)


def sade_ad(ad):
    return _SIRKET_EKLERI.sub("", ad).strip(" ,.&") or ad


def ayristir(xml):
    """Google Haberler RSS metnini haber listesine çevirir (yeniden eskiye)."""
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
        if baslik and baglanti.startswith("https://"):
            haberler.append({
                "baslik": baslik, "kaynak": kaynak, "baglanti": baglanti,
                "tarih": tarih.strftime("%Y-%m-%d"),
            })
    haberler.sort(key=lambda h: h["tarih"], reverse=True)
    return haberler


def _ara(sorgu, dil, gun, oturum):
    cevap = oturum.get(ADRES, params={"q": f"{sorgu} when:{gun}d", **dil}, timeout=20)
    cevap.raise_for_status()
    return ayristir(cevap.content)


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
            bulunan = _ara(sorgu, dil, gun, oturum)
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
