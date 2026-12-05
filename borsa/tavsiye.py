"""Tavsiyeye benzeyen ifadeleri ayıklar (hukuki risk).

Site al, sat ya da tut demez; hedef fiyat, analist notu ve "ucuz/pahalı"
değerlendirmesi yayımlamaz. Modele bu zaten söylenir, ama modelin uymadığı
cümleler ve üçüncü kişilerin bu tür haber başlıkları burada da süzülür.
"""
import re

# Yapay zekâ metninde aranır. "daha ucuz ürünler" ya da "kredi derecelendirme
# notu" gibi olay anlatan sözler bilerek dışarıda bırakılmıştır.
_METIN = re.compile(
    r"hedef fiyat|fiyat hedef|hedeflenen fiyat|hedef seviye"
    r"|\banalist|adil değer|aşırı değerle|değerleme uyarı"
    r"|aracı kurum\w*\b[^.!?]{0,80}\bnot\w*\s+(indir|düşür|yükselt|artır)"
    r"|\b(al|sat|tut|alım|satım|yatırım)\b[\"'”’)]*\s+tavsiye"
    r"|tavsiye\w*\s+(not|liste)"
    r"|alım fırsat"
    r"|\b(alınmalı|satılmalı|alınabilir|satılabilir)"
    r"|\b(hisse|değerleme)\w*\b[^.!?]{0,80}\b(ucuz|pahalı|cazip|iskontolu)\b"
    r"|\b(ucuz|pahalı|cazip|iskontolu)\s+(kal|görün|değerlen|fiyatlan)",
    re.IGNORECASE,
)

# Haber başlığında aranır. "Şirket X'i satın alacak" gibi haberler kalmalı; bu
# yüzden tek başına "buy" ya da "sell" aranmaz.
_BASLIK = re.compile(
    _METIN.pattern +
    r"|model portföy|hisse (öneri|tavsiye)|alınır mı|satılır mı|fiyat tahmin"
    r"|endeks\w* (üstü|üzeri|altı) getiri|endekse paralel"
    r"|price target|target price|price prediction|price forecast|stock forecasts?|price and forecast"
    r"|\b(fair|gf) value\b|\bvalue trap\b|\bbargain\b|\bvaluation\b|\bpriced (in|for)\b"
    r"|\bprice already pays\b|\bat this price\b|\bupside\b"
    r"|\b(buy|sell|hold|neutral)[\"']?\s+(rating|recommendation)|\b(stock|shares?) rating\b"
    r"|\b(rating|rated|reiterates?|maintains?)\b[^.?!]{0,40}\b(buy|sell|hold|neutral)\b"
    r"|\b(upgrade[sd]?|downgrade[sd]?)\b[^.?!]{0,60}\b(buy|sell|hold|neutral)\b"
    r"|\banalysts?\b[^.?!]{0,60}\b(rating|recommend|targets?\b|upgrades?|downgrades?|bullish|bearish|expects?)"
    r"|\b(stock|shares)\b[^.?!]{0,60}\b(upgrade|downgrade)[ds]?\b"
    r"|\b(gets|got|receives|on)\s+(a\s+|an\s+)?(new\s+)?(upgrade|downgrade)\b"
    r"|\brating (upgrade|downgrade|lowered|raised)|\b(starts?|initiat\w+|resum\w+)\b[^.?!]{0,30}\bcoverage\b"
    r"|\b(lowered expectations|issues? (optimistic|pessimistic) forecast)\b"
    r"|\b(outperform|underperform|overweight|underweight|equal[- ]?weight|market perform|sector perform)"
    r"|\b(under|over)valued\b|\bbuy list\b"
    r"|\bstocks?\s+(i['’]d\s+|to\s+|you should\s+)(buy|sell|hold|watch|avoid|own)\b"
    r"|\bshould\s+(you|i|investors)\s+(buy|sell|hold|avoid)\b|\bi(['’]d| would|['’]m)\s+(buy|sell)"
    r"|\b(is|are)\b[^?!]{0,70}\b(a|an)\s+(strong\s+)?(buy|sell|hold)\b"
    r"|\ba\s+(strong\s+)?buy\b|\bstrong\s+(buy|sell)\b|[-–—]\s*(buy|sell|hold)\s*$"
    r"|\b(time|reasons?)\s+to\s+(buy|sell)\b|\bbuy,?\s+(sell|or sell|hold)\b"
    r"|\bbuy(ing)? the dip\b|\b(better|smarter|best)\b[^.?!]{0,30}\b(buy|stock to (buy|hold))\b"
    r"|\btop\s+(stock\s+)?picks?\b",
    re.IGNORECASE,
)

_CUMLE = re.compile(r"(?<=[.!?])\s+")


def baslik_uygunsuz(baslik):
    return bool(_BASLIK.search(baslik))


def ayikla(metin):
    """Tavsiyeye benzeyen cümleleri metinden çıkarır; hiçbiri kalmazsa boş metin."""
    return " ".join(c for c in _CUMLE.split(metin.strip()) if c and not _METIN.search(c))


def gorus_uygunsuz(gorus):
    """Saklanan görüşte tavsiyeye benzeyen ifade var mı, ya da yalnız onlara mı dayanıyor?"""
    metinler = [gorus.get("ozet", ""), gorus.get("uzun_vade", ""), gorus.get("dikkat", ""),
                *gorus.get("nedenler", [])]
    if any(_METIN.search(m) for m in metinler):
        return True
    # Gösterdiği kaynakların hepsi tavsiye başlığıysa açıklama da onlardan çıkmıştır.
    return any(
        kaynaklar and all(baslik_uygunsuz(h["baslik"]) for h in kaynaklar)
        for kaynaklar in (gorus.get("haberler"), gorus.get("uzun_haberler")))


def basliklari_sade(gorus):
    """Görüşün kaynak listelerinden tavsiye başlıklarını çıkarılmış kopyası."""
    sonuc = dict(gorus)
    for alan in ("haberler", "uzun_haberler", "diger_haberler"):
        if alan in sonuc:
            sonuc[alan] = [h for h in sonuc[alan] if not baslik_uygunsuz(h["baslik"])]
    return sonuc
