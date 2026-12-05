import json
import re
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from borsa import dosya, gemini, haberler, hesap, piyasalar, referans, temel, uret, yayin, zeki

ANAHTAR = "gizli-deneme-anahtari"


def haber(baslik):
    return {"baslik": baslik, "kaynak": "k", "baglanti": "https://x.test", "tarih": "2026-01-01"}


def anlik(piyasa, ayar):
    an = int(datetime.now(timezone.utc).timestamp())
    return {kod: {"sembol": kod, "kod": kod, "ad": kod, "kisa_ad": kod, "fiyat": fiyat,
                  "degisim_gun": degisim, "hacim": 10, "ortalama_hacim": 10,
                  "piyasa_degeri": 100 - i, "zaman": an, "gecikme_dk": 15}
            for i, (kod, fiyat, degisim) in enumerate([("AAA", 9.0, -5.0), ("BBB", 8.0, -2.0)])}


class SahteAnalist(gemini.Analist):
    def __init__(self, model="model-x"):
        super().__init__(ANAHTAR, [model], 0, saat=lambda: 5000.0)
        self.istemler = []

    def sor(self, istem):
        self.istemler.append(istem)
        kodlar = re.findall(r'"kod": "(\w+)"', istem)
        return [{"kod": k, "ozet": "Özet.", "nedenler": [], "dayanak": "piyasa", "guven": "dusuk",
                 "haberler": [], "dikkat": "d", "uzun_vade": "", "uzun_guven": "dusuk",
                 "uzun_haberler": []} for k in kodlar], self.modeller[0]


class Sira(unittest.TestCase):
    def veri(self):
        listeler = {d: [] for d in hesap.DONEMLER}
        listeler.update({"1g": ["A", "B"], "1h": ["C", "A"], "1a": ["D", "E"]})
        return {"listeler": listeler, "hisseler": []}

    def test_once_bir_gunluk_liste_sonra_digerlerinin_basi(self):
        self.assertEqual(yayin.listedekiler(self.veri()), ["A", "B", "C", "D", "E"])

    def test_gorusu_olmayan_sonra_yedegin_sonra_en_eski(self):
        def gorus(saat, model):
            return {"zaman": f"2026-12-05T{saat}:00:00+00:00", "model": model}

        gorusler = {"A": gorus("10", "yedek"), "C": gorus("08", "zeki"), "B": gorus("09", "zeki")}
        self.assertEqual(yayin.gorus_sirasi(self.veri(), gorusler, "zeki"), ["D", "E", "A", "C", "B"])

    def test_buyuk_sirketlerin_dusenleri_de_aciklanir(self):
        veri = self.veri()
        veri["hisseler"] = [{"kod": "DEV", "degisim": dict.fromkeys(hesap.DONEMLER, -3.0), "supheli": []}]
        self.assertIn("DEV", yayin.listedekiler(veri))


class YayinTuru(unittest.TestCase):
    def setUp(self):
        klasor = tempfile.TemporaryDirectory()
        self.addCleanup(klasor.cleanup)
        self.kok = Path(klasor.name)
        self.hedef = self.kok / "yayin"
        self.an = 5000.0
        yamalar = [
            mock.patch.object(piyasalar, "anlik_liste", anlik),
            mock.patch.object(piyasalar, "endeks_anlik", side_effect=OSError("yok")),
            mock.patch.object(referans, "hazirla", side_effect=RuntimeError("geçmiş yok")),
            mock.patch.object(uret.Uretici, "_haber_topla", lambda s, p, h: ([haber("y")], [])),
            mock.patch.object(haberler, "piyasa_haberleri", lambda *a, **k: [haber("genel")]),
            mock.patch.object(temel, "rakamlar", lambda sembol: {"Fiyat/kazanç (F/K)": "5,0"}),
        ]
        for yama in yamalar:
            yama.start()
            self.addCleanup(yama.stop)

    def uretici(self, analist=None):
        return uret.Uretici(dosya.ayarlari_oku(), self.kok / "veri", self.kok / "onbellek",
                            analist or SahteAnalist(), yaz=lambda m: None, saat=lambda: self.an)

    def oku(self, ad):
        return json.loads((self.hedef / "veri" / ad).read_text(encoding="utf-8"))

    def test_site_ve_gorusler_yazilir(self):
        uretici = self.uretici()
        self.assertEqual(yayin.calistir(uretici, self.hedef, 6, 5), 0)
        for ad in yayin.SAYFALAR:
            self.assertTrue((self.hedef / ad).is_file(), ad)
        veri = self.oku("tr.json")
        self.assertTrue(veri["hazir"])
        self.assertEqual(veri["listeler"]["1g"], ["AAA", "BBB"])
        self.assertEqual(sorted(veri["gorusler"]), ["AAA", "BBB"])
        self.assertEqual(veri["yz"]["bekleyen"], 0)
        self.assertEqual(veri["yz"]["gorus_alinacak"], ["AAA", "BBB"])
        self.assertNotIn('"puan"', (self.hedef / "veri" / "tr.json").read_text(encoding="utf-8"))
        self.assertEqual(veri["gorusler"]["AAA"]["rakamlar"], {"Fiyat/kazanç (F/K)": "5,0"})
        self.assertIn("genel", uretici.analist.istemler[0])
        self.assertEqual(self.oku("grafik_us.json")["surum"], "")
        self.assertEqual(len(uretici.analist.istemler), 2)  # borsa başına bir paket

    def test_anahtar_yayimlanan_dosyalara_girmez(self):
        yayin.calistir(self.uretici(), self.hedef, 6, 5)
        for yol in [*self.hedef.rglob("*"), *(self.kok / "onbellek").rglob("*")]:
            if yol.is_file():
                self.assertNotIn(ANAHTAR, yol.read_text(encoding="utf-8"), yol.name)

    def test_sonraki_tur_gorusu_ve_istek_sayacini_hatirlar(self):
        yayin.calistir(self.uretici(), self.hedef, 6, 5)
        self.an += 60
        ikinci = self.uretici()
        yayin.calistir(ikinci, self.hedef, 6, 5)
        self.assertEqual(ikinci.analist.istemler, [])  # görüşler hâlâ geçerli
        self.assertEqual(len(ikinci.istekler), 2)
        self.assertEqual(sorted(self.oku("us.json")["gorusler"]), ["AAA", "BBB"])

    def test_en_zeki_modelin_gorusu_yedegin_yerine_gecer(self):
        ayarlar = dosya.ayarlari_oku()
        zeki_model = ayarlar["yapay_zeka"]["zeki_model"]
        zeki_klasoru = self.kok / "onbellek_zeki"
        yayin.calistir(self.uretici(), self.hedef, 6, 5, zeki_klasoru)  # önce yedek model yazar
        self.assertEqual(self.oku("tr.json")["gorusler"]["AAA"]["model"], "model-x")
        sabirli = uret.Uretici(ayarlar, self.kok / "veri", zeki_klasoru, SahteAnalist(zeki_model),
                               yaz=lambda m: None, saat=lambda: self.an)
        self.assertEqual(zeki.calis(sabirli, 6), 4)  # iki borsada ikişer hisse
        self.assertEqual(len(sabirli.analist.istemler), 2)
        sonraki = self.uretici()
        yayin.calistir(sonraki, self.hedef, 6, 5, zeki_klasoru)
        self.assertEqual(self.oku("tr.json")["gorusler"]["AAA"]["model"], zeki_model)
        self.assertEqual(sonraki.analist.istemler, [])  # zeki görüş geçerliyken yedeğe sorulmaz

    def test_paket_siniri(self):
        uretici = self.uretici()
        yayin.calistir(uretici, self.hedef, 1, 5)
        self.assertEqual(len(uretici.analist.istemler), 1)
        self.assertEqual(self.oku("us.json")["yz"]["bekleyen"], 2)

    def test_anahtarsiz_da_site_yazilir(self):
        analist = gemini.Analist(None, ["model-x"])
        self.assertEqual(yayin.calistir(self.uretici(analist), self.hedef, 6, 5), 0)
        veri = self.oku("tr.json")
        self.assertFalse(veri["yz"]["anahtar_var"])
        self.assertEqual(veri["gorusler"], {})

    def test_veri_alinamazsa_son_basarili_veri_kalir(self):
        yayin.calistir(self.uretici(), self.hedef, 0, 5)
        with mock.patch.object(piyasalar, "anlik_liste", side_effect=RuntimeError("kapalı")):
            self.assertEqual(yayin.calistir(self.uretici(), self.hedef, 0, 5), 0)
        veri = self.oku("tr.json")
        self.assertEqual(veri["hata"], yayin.ESKI_VERI)
        self.assertEqual(veri["listeler"]["1g"], ["AAA", "BBB"])

    def test_hic_veri_yoksa_hata_kodu(self):
        with mock.patch.object(piyasalar, "anlik_liste", side_effect=RuntimeError("kapalı")):
            self.assertEqual(yayin.calistir(self.uretici(), self.hedef, 0, 5), 1)
        self.assertFalse(self.oku("tr.json")["hazir"])


if __name__ == "__main__":
    unittest.main()
