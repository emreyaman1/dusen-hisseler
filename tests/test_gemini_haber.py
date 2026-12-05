import json
import unittest
from datetime import date

import requests

from borsa import dosya, gemini, haberler, tavsiye, temel, uret, yayin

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


class TavsiyeYok(unittest.TestCase):
    def test_puan_ve_alim_gerekcesi_istenmez_ve_saklanmaz(self):
        alanlar = gemini.SEMA["items"]["properties"]
        for yasak in ("puan", "puan_gerekcesi", "artilar", "eksiler"):
            self.assertNotIn(yasak, alanlar)
        kayit = {"kod": "A", "ozet": "Açıklama.", "puan": 9, "artilar": ["alın"]}
        sonuc = gemini.sonucu_dogrula([kayit], {"A": 2})["A"]
        self.assertFalse({"puan", "artilar", "eksiler", "puan_gerekcesi"} & set(sonuc))

    def test_tavsiyeye_benzer_cumle_yayimlanmaz(self):
        kayit = {"kod": "A", "ozet": "Zarar açıklandı. Analistlerin hedef fiyat indirimi sürüyor.",
                 "nedenler": ["Aracı kurum hisse tavsiye notunu düşürdü.", "Satışlar geriledi."],
                 "uzun_vade": "Hissenin uzun vadede ucuz kalmaya devam ettiği belirtilmiştir.",
                 "uzun_guven": "orta", "uzun_haberler": [1], "dikkat": "Borç durumuna bakın."}
        sonuc = gemini.sonucu_dogrula([kayit], {"A": 2})["A"]
        self.assertEqual(sonuc["ozet"], "Zarar açıklandı.")
        self.assertEqual(sonuc["nedenler"], ["Satışlar geriledi."])
        self.assertEqual((sonuc["uzun_vade"], sonuc["uzun_haberler"]), ("", []))
        self.assertEqual(sonuc["dikkat"], "Borç durumuna bakın.")
        yalniz = {"kod": "A", "ozet": "Hisse için alım fırsatı doğdu."}
        self.assertEqual(gemini.sonucu_dogrula([yalniz], {"A": 2}), {})

    def test_olay_anlatan_cumle_silinmez(self):
        for cumle in ("Tüketiciler daha ucuz ürünlere yöneldi.",
                      "Kredi derecelendirme kuruluşu şirketin notunu indirdi.",
                      "Şirket Rekabet Kurumu'ndan satın alma onayı aldı.",
                      "FDA danışma kurulunun tavsiyesi bekleniyor."):
            self.assertEqual(tavsiye.ayikla(cumle), cumle)

    def test_tavsiye_basligi_suzulur(self):
        for baslik in ("ASELS için hedef fiyat açıklandı", "VESTEL HEDEF FİYATI düştü: Tavsiye TUT",
                       "Should You Buy Nvidia Shares?", "Needham cuts price target to $127",
                       "Goldman Sachs Just Called Micron Stock a Buy",
                       "T-Mobile Shares Fall After Wells Fargo Downgrade",
                       "Is Nike Stock a Bargain Heading Into 2027?"):
            self.assertTrue(tavsiye.baslik_uygunsuz(baslik), baslik)
        for baslik in ("Salesforce to buy Informatica for $8 billion", "Chip stocks sell-off deepens",
                       "Moody's downgrades Nike as China sales tumble",
                       "CEO sells $460,935 in stock", "Fitch Ratings, ZOREN kredi notunu güncelledi"):
            self.assertFalse(tavsiye.baslik_uygunsuz(baslik), baslik)
        rss = RSS.replace("Yeni haber", "Yeni haber: hedef fiyat yükseldi")
        self.assertEqual([h["baslik"] for h in haberler.ayristir(rss)], ["Eski haber"])

    def test_saklanan_uygunsuz_gorus_silinir_ve_basliklar_suzulur(self):
        zaman = uret.datetime.now(uret.timezone.utc).isoformat()
        kotu = {"ozet": "Hedef fiyat indirildi.", "zaman": zaman}
        iyi = {"ozet": "Zarar açıklandı.", "zaman": zaman,
               "haberler": [{"baslik": "Zarar büyüdü"}, {"baslik": "Hedef fiyat açıklandı"}]}

        dayanaksiz = {"ozet": "Satışlar geriledi.", "zaman": zaman,
                      "haberler": [{"baslik": "Should You Buy Nvidia Shares?"}]}
        analistli = {"ozet": "Analistlerin temkinli yaklaşımı etkili oldu.", "zaman": zaman}

        class Uretici:
            gorusler = {"tr": {"KOTU": kotu, "IYI": iyi, "DAYANAKSIZ": dayanaksiz,
                               "ANALISTLI": analistli}}

        yayin.eski_gorusleri_at(Uretici)
        self.assertEqual(list(Uretici.gorusler["tr"]), ["IYI"])
        self.assertEqual(tavsiye.basliklari_sade(iyi)["haberler"], [{"baslik": "Zarar büyüdü"}])
        self.assertEqual(len(iyi["haberler"]), 2)  # saklanan kayıt değişmez

    def test_zeki_modelin_gorusu_daha_uzun_tutulur(self):
        ayar = dosya.ayarlari_oku()["yapay_zeka"]
        simdi = uret.datetime(2026, 12, 5, 12, tzinfo=uret.timezone.utc)
        kayit = {"model": ayar["zeki_model"], "zaman": "2026-12-05T06:00:00+00:00", "degisim_1g": -2.0}
        hisse = {"degisim": {"1g": -2.0}}
        self.assertFalse(uret.gorus_gerekli(kayit, hisse, ayar, simdi))
        self.assertTrue(uret.gorus_gerekli({**kayit, "model": ayar["modeller"][0]}, hisse, ayar, simdi))
        self.assertTrue(uret.gorus_gerekli(kayit, {"degisim": {"1g": -9.0}}, ayar, simdi))


class Akis:
    """Akışlı cevabın yerine geçen sahte."""

    def __init__(self, durum, kayitlar=()):
        self.status_code = durum
        parcalar = [{"thought": True, "text": "düşünüyorum"}, {"text": json.dumps(list(kayitlar))}]
        self.satirlar = [b"data: " + json.dumps(
            {"candidates": [{"content": {"parts": [p]}}]}).encode() for p in parcalar]

    def iter_lines(self):
        return iter(self.satirlar)

    def close(self):
        pass


class Sabir(unittest.TestCase):
    AYAR = {"sure_dk": 110, "basaridan_sonra_dk": 20, "tek_bekleme_dk": 30,
            "mesgul_bekleme_dk": 5, "baglanti_bekleme_dk": 2, "kota_bekleme_dk": 30}

    def kur(self, *cevaplar):
        self.an = 0.0
        self.beklemeler = []

        def uyu(sn):
            self.beklemeler.append(sn)
            self.an += sn

        oturum = Oturum(*cevaplar)
        return gemini.SabirliAnalist("gizli-deger", "zeki", self.AYAR, {"zeki": "high"}, oturum,
                                     saat=lambda: self.an, uyu=uyu), oturum

    def test_mesgulse_bekleyip_yeniden_dener(self):
        analist, oturum = self.kur(Akis(503), requests.ConnectionError(), Akis(200, [1]))
        self.assertEqual(analist.sor("soru"), ([1], "zeki"))
        self.assertEqual(self.beklemeler, [300, 120])
        adres, ayrinti = oturum.istekler[-1]
        self.assertIn("streamGenerateContent", adres)
        self.assertNotIn("gizli-deger", adres)
        self.assertEqual(ayrinti["json"]["generationConfig"]["thinkingConfig"],
                         {"thinkingLevel": "high", "includeThoughts": True})
        self.assertLessEqual(analist.bitis - self.an, 20 * 60)  # ilk cevaptan sonra süre kısalır

    def test_iki_saate_yakin_sure_dolunca_birakir(self):
        analist, oturum = self.kur(*[Akis(503) for _ in range(40)])
        with self.assertRaises(gemini.YzHatasi):
            analist.sor("soru")
        self.assertEqual(self.an, 110 * 60)
        self.assertEqual(len(oturum.istekler), 22)
        self.assertFalse(analist.hazir())

    def test_reddedilirse_beklemez(self):
        analist, _ = self.kur(Akis(403))
        with self.assertRaises(gemini.YzHatasi):
            analist.sor("soru")
        self.assertEqual(self.beklemeler, [])
        self.assertFalse(analist.hazir())


class SirketRakamlari(unittest.TestCase):
    BILGI = {"currency": "TRY", "financialCurrency": "TRY", "trailingPE": 5.25, "priceToBook": 0.8,
             "profitMargins": 0.123, "freeCashflow": 353249984, "numberOfAnalystOpinions": 2,
             "targetMeanPrice": 40.0, "dividendYield": 0.0}

    def test_okunur_bicim(self):
        r = temel.duzenle(self.BILGI)
        self.assertEqual(r["Fiyat/kazanç (F/K)"], "5,2")
        self.assertEqual(r["Net kâr marjı"], "%12,3")
        self.assertEqual(r["Serbest nakit akışı"], "353,2 milyon TRY")
        self.assertNotIn("Temettü verimi", r)
        self.assertEqual(temel.duzenle({**self.BILGI, "profitMargins": -0.116})["Net kâr marjı"], "−%11,6")

    def test_analist_tavsiyesi_alinmaz(self):
        r = temel.duzenle({**self.BILGI, "numberOfAnalystOpinions": 20, "recommendationMean": 1.5})
        self.assertFalse([ad for ad in r if "nalist" in ad])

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
