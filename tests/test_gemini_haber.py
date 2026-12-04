import json
import unittest
from datetime import date

import requests

from borsa import dosya, gemini, haberler, temel, uret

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


    def test_uzun_donem_alanlari(self):
        kayit = self.kayit(uzun_vade="Uzun.", uzun_guven="yuksek", uzun_haberler=[3, 4, 99])
        sonuc = gemini.sonucu_dogrula([kayit], {"A": 2}, {"A": 4})["A"]
        self.assertEqual((sonuc["haberler"], sonuc["uzun_haberler"], sonuc["uzun_guven"]),
                         ([1], [3, 4], "orta"))
        bos = gemini.sonucu_dogrula([self.kayit(uzun_haberler=[1])], {"A": 2}, {"A": 4})["A"]
        self.assertEqual((bos["uzun_vade"], bos["uzun_haberler"], bos["uzun_guven"]), ("", [], "dusuk"))


class Puan(unittest.TestCase):
    def puan(self, deger, artilar=("a",), rakamli=("A",), haber=2):
        kayit = {"kod": "A", "ozet": "Açıklama.", "puan": deger, "artilar": list(artilar), "eksiler": ["e"]}
        return gemini.sonucu_dogrula([kayit], {"A": haber}, rakamli=set(rakamli))["A"]["puan"]

    def test_gecerli_puan(self):
        self.assertEqual(self.puan(9), 9)
        self.assertEqual(self.puan(0, artilar=()), 0)

    def test_gecersiz_puan_yok_sayilir(self):
        for deger in (11, -1, 7.5, "8", None, True):
            self.assertIsNone(self.puan(deger), deger)

    def test_dayanagi_zayif_puan_tavana_cekilir(self):
        self.assertEqual(self.puan(9, rakamli=()), 5)           # şirket rakamı yok
        self.assertEqual(self.puan(9, rakamli=(), haber=0), 4)  # haber de yok
        self.assertEqual(self.puan(9, artilar=()), 6)           # neden alınacağı söylenmemiş

    def test_zeki_modelin_gorusu_hakki_dolmusken_korunur(self):
        ayar = dosya.ayarlari_oku()["yapay_zeka"]
        simdi = uret.datetime(2026, 12, 5, 12, tzinfo=uret.timezone.utc)
        kayit = {"puan": 5, "model": ayar["modeller"][0], "zaman": "2026-12-05T06:00:00+00:00",
                 "degisim_1g": -2.0}
        hisse = {"degisim": {"1g": -2.0}}
        self.assertTrue(uret.gorus_gerekli(kayit, hisse, ayar, simdi, ana_model_acik=True))
        self.assertFalse(uret.gorus_gerekli(kayit, hisse, ayar, simdi, ana_model_acik=False))
        yedek = {**kayit, "model": ayar["modeller"][-1]}
        self.assertTrue(uret.gorus_gerekli(yedek, hisse, ayar, simdi, ana_model_acik=False))
        self.assertTrue(uret.gorus_gerekli(kayit, {"degisim": {"1g": -9.0}}, ayar, simdi, ana_model_acik=False))
        eski_bicim = {k: v for k, v in kayit.items() if k != "puan"}
        self.assertTrue(uret.gorus_gerekli(eski_bicim, hisse, ayar, simdi, ana_model_acik=False))


class SirketRakamlari(unittest.TestCase):
    BILGI = {"currency": "TRY", "financialCurrency": "TRY", "trailingPE": 5.25, "priceToBook": 0.8,
             "profitMargins": 0.123, "freeCashflow": 353249984, "numberOfAnalystOpinions": 2,
             "targetMeanPrice": 40.0, "dividendYield": 0.0}

    def test_okunur_bicim(self):
        r = temel.duzenle(self.BILGI)
        self.assertEqual(r["Fiyat/kazanç (F/K)"], "5,2")
        self.assertEqual(r["Net kâr marjı"], "%12,3")
        self.assertEqual(r["Serbest nakit akışı"], "353,2 milyon TRY")
        self.assertNotIn("Analistlerin ortalama hedef fiyatı", r)  # 3'ten az analist
        self.assertNotIn("Temettü verimi", r)

    def test_para_birimi_karisiksa_yaniltici_oran_atilir(self):
        r = temel.duzenle({**self.BILGI, "financialCurrency": "USD"})
        self.assertNotIn("Fiyat/kazanç (F/K)", r)
        self.assertNotIn("Piyasa değeri/defter değeri (PD/DD)", r)
        self.assertEqual(r["Serbest nakit akışı"], "353,2 milyon USD")


class EskiHaberler(unittest.TestCase):
    def test_her_yil_ayri_aranir(self):
        def oge(baslik, tarih):
            return (f"<item><title>{baslik}</title><link>https://ornek.test/x</link>"
                    f"<pubDate>{tarih} 08:00:00 GMT</pubDate></item>")

        xml = "<rss><channel>" + "".join([
            oge("2026 olayı", "Mon, 02 Mar 2026"), oge("A hisse yorumu ve teknik analiz", "Tue, 03 Mar 2026"),
            oge("2025 olayı", "Mon, 03 Mar 2025"), oge("2024 olayı", "Mon, 04 Mar 2024"),
            oge("Son hafta olayı", "Tue, 01 Dec 2026")]) + "</channel></rss>"

        class Oturum:
            sorgular = []

            def get(self, adres, params, timeout):
                self.sorgular.append(params["q"])
                return type("C", (), {"content": xml, "raise_for_status": lambda self: None})()

        oturum = Oturum()
        liste = haberler.eski_haberler("tr", {"kod": "A"}, {}, date(2026, 12, 4), oturum=oturum)
        self.assertEqual([h["baslik"] for h in liste], ["2026 olayı", "2025 olayı", "2024 olayı"])
        self.assertEqual(len(oturum.sorgular), 3)
        self.assertIn("before:2026-09-05", oturum.sorgular[0])
        self.assertIn("after:2023-12-05", oturum.sorgular[2])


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

    def test_dusunme_duzeyi_yalniz_isaretli_modele_gider(self):
        oturum = Oturum(Cevap(429), basarili([]))
        analist = gemini.Analist("k", ["birinci", "ikinci"], 0, oturum, uyu=lambda s: None,
                                 dusunme={"birinci": "high"})
        analist.sor("soru")
        ayarlar = [i[1]["json"]["generationConfig"] for i in oturum.istekler]
        self.assertEqual(ayarlar[0]["thinkingConfig"], {"thinkingLevel": "high"})
        self.assertNotIn("thinkingConfig", ayarlar[1])
        self.assertFalse(analist.acik("birinci"))
        self.assertTrue(analist.acik("ikinci"))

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
