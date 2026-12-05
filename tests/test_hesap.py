import unittest
from unittest import mock
from datetime import datetime, timedelta, timezone

import pandas as pd

from borsa import hesap, piyasalar, referans, uret

GUNLER = pd.bdate_range("2026-06-01", "2026-12-03")
SON = pd.Timestamp("2026-12-04")


def seri(degerler=100.0):
    return pd.Series(degerler, index=GUNLER, dtype=float)


class DonemDegisimi(unittest.TestCase):
    def test_donem_basindaki_kapanisa_gore(self):
        k = seri()
        k[k.index <= "2026-11-27"] = 200.0
        self.assertAlmostEqual(hesap.donem_degisimi(k, SON, 100, "1h"), -50)
        self.assertAlmostEqual(hesap.donem_degisimi(k, SON, 100, "1a"), -50)

    def test_referans_gunu_eksikse_onceki_gun(self):
        k = seri()
        k["2026-11-27"] = float("nan")
        k["2026-11-26"] = 125.0
        self.assertAlmostEqual(hesap.donem_degisimi(k, SON, 100, "1h"), -20)

    def test_yeni_halka_arzda_deger_yok(self):
        k = seri()
        k[k.index < "2026-11-01"] = float("nan")
        self.assertIsNone(hesap.donem_degisimi(k, SON, 100, "3a"))
        self.assertIsNotNone(hesap.donem_degisimi(k, SON, 100, "1h"))


class SupheliVeri(unittest.TestCase):
    def test_fiyat_siniri_asilirsa_isaretlenir(self):
        k = seri()
        k[k.index < "2026-12-01"] = 500.0  # bir günde %80 düşüş: bedelsiz
        degisim, supheli = hesap.degisimler(k, SON, 100, -0.5, 10.5)
        self.assertEqual(supheli, ["1h", "1a", "3a"])
        self.assertAlmostEqual(degisim["1h"], -80)

    def test_arka_arkaya_taban_serisi_supheli_degil(self):
        k = seri()
        deger = 100.0
        for gun in GUNLER[-20:]:
            deger *= 0.9
            k[gun] = deger
        _, supheli = hesap.degisimler(k, SON, deger * 0.9, -10.0, 10.5)
        self.assertEqual(supheli, [])

    def test_eksik_veri_gunu_yanlis_alarm_vermez(self):
        k = seri()
        k["2026-12-02"] = float("nan")
        k["2026-12-03"] = 81.0  # iki günde iki kez %10
        _, supheli = hesap.degisimler(k, SON, 81.0, 0.0, 10.5)
        self.assertEqual(supheli, [])

    def test_bugunku_asiri_dusus_butun_donemleri_isaretler(self):
        _, supheli = hesap.degisimler(seri(), SON, 15, -85.0, 10.5)
        self.assertEqual(supheli, ["1g", "1h", "1a", "3a"])

    def test_sinirsiz_borsada_isaretlenmez(self):
        _, supheli = hesap.degisimler(seri(), SON, 15, -85.0, None)
        self.assertEqual(supheli, [])

    def test_duzeltilmemis_bolunme(self):
        k = seri(80.0)
        k[k.index >= "2026-11-17"] = 20.0
        gun = hesap.duzeltilmemis_bolunme(k, [(pd.Timestamp("2026-11-16"), 4.0)])
        self.assertEqual(gun, pd.Timestamp("2026-11-17"))
        _, supheli = hesap.degisimler(k, SON, 20.0, 0.0, None, gun)
        self.assertEqual(supheli, ["1a", "3a"])

    def test_duzeltilmis_bolunme_sorun_degil(self):
        self.assertIsNone(hesap.duzeltilmemis_bolunme(seri(), [(pd.Timestamp("2026-11-16"), 4.0)]))


class Siralama(unittest.TestCase):
    def hisse(self, kod, deger, supheli=()):
        return {"kod": kod, "sektor": "Finans", "supheli": list(supheli),
                "degisim": {d: deger for d in hesap.DONEMLER}}

    def test_en_cok_dusen_once_yukselen_ve_supheli_yok(self):
        liste = [self.hisse("A", -2), self.hisse("B", -9), self.hisse("C", 4),
                 self.hisse("D", -50, ["1g"]), self.hisse("E", None)]
        self.assertEqual(hesap.en_cok_dusenler(liste, "1g", 10), ["B", "A"])
        self.assertEqual(hesap.sektor_ortancalari(liste)["Finans"]["1g"], -2)


class GorusYenileme(unittest.TestCase):
    ayar = {"gecerlilik_saat": 2, "yeniden_sor_puan": 3.0, "zeki_model": "zeki", "zeki_gorus_saat": 24}

    def kayit(self, saat_once, degisim):
        an = datetime.now(timezone.utc) - timedelta(hours=saat_once)
        return {"zaman": an.isoformat(), "degisim_1g": degisim}

    def test_kurallar(self):
        hisse = {"degisim": {"1g": -6.0}}
        self.assertTrue(uret.gorus_gerekli(None, hisse, self.ayar))
        self.assertFalse(uret.gorus_gerekli(self.kayit(1, -5.0), hisse, self.ayar))
        self.assertTrue(uret.gorus_gerekli(self.kayit(2.1, -5.0), hisse, self.ayar))
        self.assertTrue(uret.gorus_gerekli(self.kayit(1, -2.0), hisse, self.ayar))


class Endeks(unittest.TestCase):
    KOTASYON = {"regularMarketTime": 1796397011, "regularMarketPrice": 110.0,
                "regularMarketChangePercent": 0.3}

    def sor(self, info, kapanislar):
        gunler = pd.to_datetime(["2026-12-01", "2026-12-04"]).tz_localize("Europe/Istanbul")
        ticker = mock.Mock(info=info)
        ticker.history.return_value = pd.DataFrame({"Close": kapanislar}, index=gunler)
        with mock.patch.object(piyasalar.yf, "Ticker", return_value=ticker),                 mock.patch.object(piyasalar, "_dene", lambda is_: is_()):
            return piyasalar.endeks_anlik("tr")

    def test_gunluk_degisim_kotasyondan_alinir(self):
        gun, deger, degisim = self.sor(self.KOTASYON, [112.0, 110.0])  # geçmişte gün eksik
        self.assertEqual((f"{gun:%Y-%m-%d}", deger, degisim), ("2026-12-04", 110.0, 0.3))

    def test_kotasyon_yoksa_gecmisten_hesaplanir(self):
        gun, deger, degisim = self.sor({}, [100.0, 110.0])
        self.assertEqual((deger, round(degisim, 2)), (110.0, 10.0))


class Derleme(unittest.TestCase):
    def test_islem_gormeyen_hisse_elenir_ve_listeler_olusur(self):
        an = int(datetime(2026, 12, 4, 12, tzinfo=timezone.utc).timestamp())

        def hisse(kod, zaman, degisim):
            return {"sembol": kod + ".IS", "kod": kod, "ad": kod, "kisa_ad": kod, "fiyat": 90.0,
                    "degisim_gun": degisim, "hacim": 5, "ortalama_hacim": 10,
                    "piyasa_degeri": 1, "zaman": zaman, "gecikme_dk": 15}

        anlik = {"A.IS": hisse("A", an, -3.0), "B.IS": hisse("B", an - 30 * 86400, -9.0)}
        tablo = pd.DataFrame({"A.IS": seri(), "XU100.IS": seri()})
        kayitli = referans.olustur("tr", ["A.IS"], tablo, {}, {"A.IS": "Finans"})
        veri = uret.derle("tr", anlik, kayitli, (SON, 110.0, 1.5), 20)
        self.assertEqual([h["kod"] for h in veri["hisseler"]], ["A"])
        self.assertEqual(veri["listeler"]["1g"], ["A"])
        self.assertEqual(veri["hisseler"][0]["hacim_orani"], 0.5)
        self.assertEqual(veri["hisseler"][0]["degisim"]["1h"], -10.0)
        self.assertEqual(veri["hisseler"][0]["sektor"], "Finans")
        self.assertEqual(veri["endeks"]["degisim"]["1h"], 10.0)

    def test_gecmis_hazir_degilken_gunluk_liste_calisir(self):
        an = int(datetime(2026, 12, 4, 12, tzinfo=timezone.utc).timestamp())
        anlik = {"A.IS": {"sembol": "A.IS", "kod": "A", "ad": "A", "kisa_ad": "A", "fiyat": 90.0,
                          "degisim_gun": -3.0, "hacim": 5, "ortalama_hacim": 10,
                          "piyasa_degeri": 1, "zaman": an, "gecikme_dk": 15}}
        veri = uret.derle("tr", anlik, None, None, 20)
        self.assertEqual(veri["listeler"]["1g"], ["A"])
        self.assertIsNone(veri["hisseler"][0]["degisim"]["1y"])
        self.assertIsNone(veri["gecmis_gunu"])


if __name__ == "__main__":
    unittest.main()
