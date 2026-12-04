import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from borsa import dosya, hesap, referans, uret

GUNLER = pd.bdate_range("2023-10-01", "2026-12-03")
SON = pd.Timestamp("2026-12-04")


def dalgali(tohum=1):
    rastgele = np.random.default_rng(tohum)
    return pd.Series(100 * np.cumprod(1 + rastgele.uniform(-0.03, 0.03, len(GUNLER))), index=GUNLER)


class UzunDonem(unittest.TestCase):
    def test_bir_iki_uc_yil(self):
        k = pd.Series(100.0, index=GUNLER)
        k[k.index <= "2023-12-04"] = 400.0
        k[(k.index > "2023-12-04") & (k.index <= "2024-12-04")] = 200.0
        for donem, beklenen in (("3y", -75), ("2y", -50), ("1y", 0)):
            self.assertAlmostEqual(hesap.donem_degisimi(k, SON, 100, donem), beklenen)

    def test_eksik_tek_gun_uzun_donemde_yanlis_alarm_vermez(self):
        k = pd.Series(100.0, index=GUNLER)
        k[k.index >= "2024-04-15"] = 86.0  # takvimde eksik bir gün gibi: %14
        self.assertEqual(hesap.uzun_supheliler(k, SON, 10.5), [])

    def test_bedelsiz_uzun_donemleri_isaretler(self):
        k = pd.Series(100.0, index=GUNLER)
        k[k.index < "2025-03-03"] = 200.0
        self.assertEqual(hesap.uzun_supheliler(k, SON, 10.5), ["2y", "3y"])

    def test_son_aylardaki_sorun_uzun_donemleri_de_bozar(self):
        k = pd.Series(100.0, index=GUNLER)
        k[k.index < "2026-11-02"] = 500.0
        _, supheli = hesap.degisimler(k, SON, 100, 0.0, 10.5, None, uzun_supheli=[])
        self.assertEqual(supheli, ["3a", "1y", "2y", "3y"])

    def test_sonradan_bolunme_fark_edilir(self):
        ozet = hesap.gecmis_ozeti(pd.Series(100.0, index=GUNLER), SON, None)
        self.assertTrue(hesap.olcek_uyumsuz(ozet, SON, 10.0, 0.0))    # 10'a bölünmüş
        self.assertFalse(hesap.olcek_uyumsuz(ozet, SON, 60.0, -40.0))  # gerçek düşüş


class Saklama(unittest.TestCase):
    def setUp(self):
        self.tablo = pd.DataFrame({"AAA": dalgali(1), "BBB": dalgali(2), "^GSPC": dalgali(3)})
        self.tablo.loc[self.tablo.index < "2025-06-01", "BBB"] = np.nan  # yeni halka arz
        self.veri = referans.olustur("us", ["AAA", "BBB"], self.tablo, {}, {"AAA": "Finans"})

    def test_seyrek_saklama_tam_veriyle_ayni_sonucu_verir(self):
        seyrek = referans.seyrek_tablo(self.veri)
        self.assertLess(len(seyrek), 140)  # 3 yıllık 800 yerine
        for gun in (SON, SON + pd.offsets.BDay(5)):  # dosya birkaç gün eskise de
            for sembol in ("AAA", "BBB"):
                tam = self.tablo[sembol]
                tam = tam.reindex(pd.bdate_range(GUNLER[0], gun - pd.Timedelta(days=1))).ffill(limit=7)
                for donem in ("1a", "3a", "1y", "2y", "3y"):
                    beklenen = hesap.donem_degisimi(self.tablo[sembol], gun, 100, donem)
                    bulunan = hesap.donem_degisimi(seyrek[sembol], gun, 100, donem)
                    if beklenen is None:
                        self.assertIsNone(bulunan, (sembol, donem))
                    else:
                        self.assertAlmostEqual(bulunan, beklenen, delta=0.1, msg=(sembol, donem, gun))

    def test_dosya_yazilip_okunur_ve_degisiklik_anlasilir(self):
        with tempfile.TemporaryDirectory() as klasor:
            yol = Path(klasor) / "referans_us.json"
            referans.kaydet(yol, self.veri)
            okunan = dosya.json_oku(yol)
            self.assertEqual(len(yol.read_text(encoding="utf-8").splitlines()), 5)
        self.assertEqual(okunan, self.veri)
        self.assertTrue(referans.ayni_icerik(okunan, {**self.veri, "olusturma": "sonra"}))
        self.assertFalse(referans.ayni_icerik(None, self.veri))

    def test_grafikler(self):
        g = referans.grafikler(self.veri)
        self.assertEqual(sorted(g["kisa"]), ["AAA", "BBB"])
        self.assertEqual(len(g["uzun"]["AAA"]), 60)
        self.assertLessEqual(len(g["kisa"]["AAA"]), 29)
        self.assertEqual(g["uzun_gunler"][40], "2025-12-03")  # son 20 nokta = 1 yıl
        self.assertIsNone(g["uzun"]["BBB"][0])
        self.assertIsNotNone(g["uzun"]["BBB"][-1])

    def test_bitmemis_gun_saklanmaz(self):
        tablo = pd.DataFrame({"A": [1.0, 2.0]}, index=pd.to_datetime(["2026-12-03", "2026-12-04"]))
        an = lambda saat: datetime(2026, 12, 4, saat, 0, tzinfo=timezone.utc)
        self.assertEqual(len(referans.tamamlanan_gunler(tablo, "tr", an(10))), 1)  # İstanbul 13.00
        self.assertEqual(len(referans.tamamlanan_gunler(tablo, "tr", an(17))), 2)  # İstanbul 20.00
        # Günlük iş 03.17 UTC'de çalışır: New York'ta önceki akşam, o gün bitmiştir.
        gece = datetime(2026, 12, 5, 3, 17, tzinfo=timezone.utc)
        self.assertEqual(len(referans.tamamlanan_gunler(tablo, "us", gece)), 2)

    def test_eskime_ve_eksik_gun(self):
        self.assertEqual(uret.eksik_is_gunu("2026-12-03", "2026-12-04"), 0)
        self.assertEqual(uret.eksik_is_gunu("2026-12-04", "2026-12-07"), 0)  # hafta sonu
        self.assertEqual(uret.eksik_is_gunu("2026-12-01", "2026-12-04"), 2)
        self.assertEqual(uret.eksik_is_gunu("2026-12-04", "2026-12-03"), 0)


class SahteAnalist:
    anahtar, hata = "x", None

    def __init__(self):
        self.istemler = []

    def hazir(self):
        return True

    def acik(self, model):
        return True

    def sor(self, istem):
        self.istemler.append(istem)
        return [{"kod": "AAA", "ozet": "Özet.", "nedenler": [], "dayanak": "haber", "guven": "orta",
                 "haberler": [1], "dikkat": "d", "uzun_vade": "Uzun.", "uzun_guven": "yuksek",
                 "uzun_haberler": [2]}], "model-x"


class GorusAkisi(unittest.TestCase):
    def setUp(self):
        self.klasor = tempfile.TemporaryDirectory()
        self.addCleanup(self.klasor.cleanup)
        ayarlar = dosya.ayarlari_oku()
        ayarlar["yapay_zeka"].update(saatlik_sinir=2, gunluk_sinir=3)
        self.an = 1000.0
        self.uretici = uret.Uretici(ayarlar, self.klasor.name, self.klasor.name, SahteAnalist(),
                                    yaz=lambda m: None, saat=lambda: self.an)
        haber = lambda b: {"baslik": b, "kaynak": "k", "baglanti": "https://x.test", "tarih": "2026-01-01"}
        self.uretici._haber_topla = lambda piyasa, h: ([haber("yeni")], [haber("eski")])
        self.uretici._rakam_al = lambda piyasa, kod: {}
        self.uretici._genel_haber = lambda piyasa: []
        hisse = {"kod": "AAA", "ad": "A", "sektor": "Finans", "fiyat": 1.0, "hacim_orani": 1,
                 "degisim": {"1g": -5.0, "1y": -40.0}, "supheli": []}
        self.uretici.veri["us"] = {"hisseler": [hisse], "sektor_ortancalari": {},
                                   "endeks": {"ad": "E", "degisim": {}}}

    def test_gorus_kaydedilir_ve_uzun_donem_eski_haberi_gosterir(self):
        self.assertEqual(self.uretici.yz_adimi("us", ["AAA", "YOK"]), 1)
        kayit = self.uretici.gorusler["us"]["AAA"]
        self.assertEqual(kayit["uzun_vade"], "Uzun.")
        self.assertEqual(kayit["uzun_guven"], "orta")
        self.assertEqual([n["baslik"] for n in kayit["haberler"]], ["yeni"])
        self.assertEqual([n["baslik"] for n in kayit["uzun_haberler"]], ["eski"])
        self.assertIn("son 1 yıl", self.uretici.analist.istemler[0])
        self.assertEqual(self.uretici.bekleyenler("us", ["AAA"]), [])  # 2 saat geçerli
        self.assertIn("AAA", self.uretici.cikti("us")["gorusler"])

    def test_istek_siniri(self):
        self.uretici.istekler.extend([self.an, self.an])
        self.assertFalse(self.uretici.kota_var())
        self.assertEqual(self.uretici.yz_adimi("us", ["AAA"]), 0)
        self.an += 3601
        self.assertTrue(self.uretici.kota_var())
        self.uretici.istekler.append(self.an)
        self.assertFalse(self.uretici.kota_var())  # günlük sınır
        self.an += 25 * 3600
        self.assertTrue(self.uretici.kota_var())


if __name__ == "__main__":
    unittest.main()
