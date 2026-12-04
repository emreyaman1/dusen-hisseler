"""Şirketin temel rakamları (Yahoo Finance).

Yapay zekâ puanı yalnız haber başlıklarına değil bu rakamlara da dayanır; aynı
rakamlar sayfada gösterilir ki kullanıcı puanı denetleyebilsin.
"""
from datetime import datetime, timezone

import yfinance as yf


def _sayi(x, basamak=1):
    return f"{x:,.{basamak}f}".replace(",", " ").replace(".", ",")


def _tutar(x, birim):
    for bolen, ad in ((1e9, "milyar"), (1e6, "milyon")):
        if abs(x) >= bolen:
            return f"{_sayi(x / bolen)} {ad} {birim}"
    return f"{_sayi(x, 0)} {birim}"


def duzenle(bilgi, simdi=None):
    """Yahoo'nun şirket bilgisinden okunur adlı rakamlar; olmayanlar atlanır."""
    para = bilgi.get("currency") or ""
    mali_para = bilgi.get("financialCurrency") or para
    # Bilanço başka para birimindeyse Yahoo'nun fiyata bölerek bulduğu oranlar yanlış çıkabiliyor.
    karisik = mali_para != para
    sonuc = {}

    def ekle(ad, alan, bicim, kosul=lambda x: True):
        x = bilgi.get(alan)
        if isinstance(x, (int, float)) and x == x and kosul(x):
            sonuc[ad] = bicim(x)

    olagan = lambda x: 0 < x < 1000
    if not karisik:
        ekle("Fiyat/kazanç (F/K)", "trailingPE", _sayi, olagan)
        ekle("Piyasa değeri/defter değeri (PD/DD)", "priceToBook", _sayi, olagan)
    ekle("Beklenen kâra göre F/K", "forwardPE", _sayi, olagan)
    yuzde = lambda x: f"%{_sayi(x * 100)}"
    ekle("Net kâr marjı", "profitMargins", yuzde, lambda x: x != 0)
    ekle("Özsermaye kârlılığı", "returnOnEquity", yuzde)
    ekle("Yıllık gelir büyümesi", "revenueGrowth", yuzde)
    ekle("Yıllık kâr büyümesi", "earningsGrowth", yuzde)
    ekle("Borç/özsermaye", "debtToEquity", lambda x: f"%{_sayi(x)}")
    ekle("Cari oran (kısa vadeli borcu ödeme gücü)", "currentRatio", lambda x: _sayi(x, 2))
    tutar = lambda x: _tutar(x, mali_para)
    ekle("Serbest nakit akışı", "freeCashflow", tutar)
    ekle("Eldeki nakit", "totalCash", tutar)
    ekle("Toplam borç", "totalDebt", tutar)
    ekle("Temettü verimi", "dividendYield", lambda x: f"%{_sayi(x)}", lambda x: x > 0)
    analist = bilgi.get("numberOfAnalystOpinions") or 0
    if analist >= 3:
        sonuc["İzleyen analist sayısı"] = str(analist)
        ekle("Analistlerin ortalama hedef fiyatı", "targetMeanPrice", lambda x: f"{_sayi(x, 2)} {para}")
        ekle("Analist ortalaması (1 güçlü al, 5 güçlü sat)", "recommendationMean", lambda x: _sayi(x, 1))
    if bilgi.get("fiftyTwoWeekLow") and bilgi.get("fiftyTwoWeekHigh"):
        sonuc["52 haftalık en düşük ve en yüksek"] = (
            f'{_sayi(bilgi["fiftyTwoWeekLow"], 2)} – {_sayi(bilgi["fiftyTwoWeekHigh"], 2)} {para}')
    bilanco = bilgi.get("earningsTimestampStart")
    an = (simdi or datetime.now(timezone.utc)).timestamp()
    if bilanco and bilanco > an:
        sonuc["Sıradaki bilanço açıklaması"] = f"{datetime.fromtimestamp(bilanco, timezone.utc):%Y-%m-%d}"
    return sonuc


def rakamlar(sembol):
    """Alınamazsa boş sözlük döner; görüş rakamsız da istenebilir."""
    try:
        return duzenle(yf.Ticker(sembol).info)
    except Exception:
        return {}
