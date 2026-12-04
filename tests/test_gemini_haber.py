import json
import unittest

import requests

from borsa import gemini, haberler

RSS = """<?xml version="1.0"?><rss><channel>
<item><title>Eski haber - Gazete</title><link>https://ornek.test/1</link>
<pubDate>Mon, 23 Nov 2026 08:00:00 GMT</pubDate><source url="x">Gazete</source></item>
<item><title>Yeni haber</title><link>https://ornek.test/2</link>
<pubDate>Wed, 02 Dec 2026 08:00:00 GMT</pubDate></item>
<item><title>Kötü bağlantı</title><link>javascript:alert(1)</link>
<pubDate>Wed, 02 Dec 2026 08:00:00 GMT</pubDate></item>
</channel></rss>"""


class Haberler(unittest.TestCase):
    def test_rss_okunur(self):
        liste = haberler.ayristir(RSS)
        self.assertEqual([h["baslik"] for h in liste], ["Yeni haber", "Eski haber"])
        self.assertEqual(liste[1]["kaynak"], "Gazete")

    def test_sirket_adi_sadelesir(self):
        self.assertEqual(haberler.sade_ad("Apple Inc."), "Apple")
        self.assertEqual(haberler.sade_ad("Hormel Foods Corporation"), "Hormel Foods")


class Dogrulama(unittest.TestCase):
    def kayit(self, **degisen):
        return {"kod": "A", "ozet": "Açıklama.", "nedenler": ["x"], "dayanak": "haber",
                "guven": "yuksek", "haberler": [1, 9], "dikkat": "y", **degisen}

    def test_olmayan_haber_numarasi_atilir(self):
        sonuc = gemini.sonucu_dogrula([self.kayit()], {"A": 2})
        self.assertEqual(sonuc["A"]["haberler"], [1])

    def test_haber_gosteremeyen_gorus_belirsiz_sayilir(self):
        sonuc = gemini.sonucu_dogrula([self.kayit(haberler=[])], {"A": 2})
        self.assertEqual((sonuc["A"]["dayanak"], sonuc["A"]["guven"]), ("belirsiz", "dusuk"))

    def test_istenmeyen_ve_bozuk_kayitlar_atilir(self):
        cevap = [self.kayit(kod="Z"), self.kayit(ozet=""), "metin"]
        self.assertEqual(gemini.sonucu_dogrula(cevap, {"A": 2}), {})
        self.assertEqual(gemini.sonucu_dogrula({"x": 1}, {"A": 2}), {})


class Cevap:
    def __init__(self, kod, govde=None):
        self.status_code, self.govde = kod, govde

    def json(self):
        return self.govde


def basarili(veri):
    return Cevap(200, {"candidates": [{"content": {"parts": [{"text": json.dumps(veri)}]}}]})


class Oturum:
    def __init__(self, *cevaplar):
        self.cevaplar, self.istekler = list(cevaplar), []

    def post(self, adres, **ayrinti):
        self.istekler.append((adres, ayrinti))
        cevap = self.cevaplar.pop(0)
        if isinstance(cevap, Exception):
            raise cevap
        return cevap


class Analist(unittest.TestCase):
    def kur(self, *cevaplar):
        oturum = Oturum(*cevaplar)
        return gemini.Analist("gizli-deger", ["birinci", "ikinci"], 0, oturum,
                              uyu=lambda s: None), oturum

    def test_kota_dolunca_siradaki_model(self):
        analist, oturum = self.kur(Cevap(429), basarili([1]))
        self.assertEqual(analist.sor("soru"), ([1], "ikinci"))
        self.assertIn("ikinci", oturum.istekler[1][0])

    def test_mesgulse_ve_gecikirse_yeniden_dener(self):
        analist, _ = self.kur(Cevap(503), requests.Timeout(), basarili([2]))
        self.assertEqual(analist.sor("soru")[1], "ikinci")

    def test_anahtar_adreste_degil_baslikta(self):
        analist, oturum = self.kur(basarili([]))
        analist.sor("soru")
        adres, ayrinti = oturum.istekler[0]
        self.assertNotIn("gizli-deger", adres)
        self.assertEqual(ayrinti["headers"]["x-goog-api-key"], "gizli-deger")

    def test_reddedilen_anahtar_mesajda_gorunmez(self):
        analist, _ = self.kur(Cevap(403))
        with self.assertRaises(gemini.YzHatasi) as yakalanan:
            analist.sor("soru")
        self.assertNotIn("gizli-deger", str(yakalanan.exception))
        self.assertFalse(analist.hazir())

    def test_anahtar_yoksa(self):
        analist = gemini.Analist(None, ["birinci"])
        self.assertFalse(analist.hazir())
        with self.assertRaises(gemini.YzHatasi):
            analist.sor("soru")

    def test_anahtar_adlari(self):
        self.assertEqual(gemini.anahtar_bul({"borsa_API_KEY": " a "}), "a")
        self.assertEqual(gemini.anahtar_bul({"GEMINI_API_KEY": "b"}), "b")
        self.assertIsNone(gemini.anahtar_bul({}))


if __name__ == "__main__":
    unittest.main()
