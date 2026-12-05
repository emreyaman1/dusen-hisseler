import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

import pandas as pd

from borsa import grafik, piyasalar

ISTANBUL = ZoneInfo("Europe/Istanbul")


def an(gun, saat=12):
    return int(datetime(2026, 12, gun, saat, tzinfo=ISTANBUL).timestamp())


def utc(gun, saat):
    return datetime(2026, 12, gun, saat, tzinfo=timezone.utc)


def kayit(olusturma, son_gun="2026-12-03", denendi=None, kodlar=("AAA",)):
    return {"olusturma": olusturma.isoformat(), "denendi": (denendi or olusturma).isoformat(),
            "son_gun": son_gun, "hisseler": {k: {"g": [1], "k": [1.0]} for k in kodlar}}


class NeZamanIndirilir(unittest.TestCase):
    def test_beklenen_gun(self):
        self.assertEqual(grafik.beklenen_gun("tr", utc(4, 10)), "2026-12-03")  # seans sürüyor
        self.assertEqual(grafik.beklenen_gun("tr", utc(4, 17)), "2026-12-04")  # İstanbul 20.00
        self.assertEqual(grafik.beklenen_gun("tr", utc(6, 10)), "2026-12-04")  # pazar
        self.assertEqual(grafik.beklenen_gun("us", utc(7, 15)), "2026-12-04")  # pazartesi sabahı

    def test_istenecekler(self):
        kodlar = ["AAA", "BBB"]
        tam = kayit(utc(4, 1), kodlar=kodlar)
        self.assertEqual(grafik.istenecekler(None, "tr", kodlar, utc(4, 10)), kodlar)
        self.assertEqual(grafik.istenecekler(tam, "tr", kodlar, utc(4, 10)), [])  # yeni kapanış yok
        self.assertEqual(grafik.istenecekler(tam, "tr", kodlar, utc(4, 17)), kodlar)
        eksik = kayit(utc(4, 8))
        self.assertEqual(grafik.istenecekler(eksik, "tr", kodlar, utc(4, 10)), ["BBB"])
        yeni_denendi = kayit(utc(3, 1), denendi=utc(4, 17))
        self.assertEqual(grafik.istenecekler(yeni_denendi, "tr", kodlar, utc(4, 17)), [])


class GunlukGecmis(unittest.TestCase):
    def setUp(self):
        klasor = tempfile.TemporaryDirectory()
        self.addCleanup(klasor.cleanup)
        self.klasor = Path(klasor.name)

    def guncelle(self, kodlar, simdi, tablo=None, hata=None):
        with mock.patch.object(piyasalar, "gecmis", return_value=(tablo, {}), side_effect=hata) as sahte:
            return grafik.gecmis_guncelle("tr", kodlar, self.klasor, lambda m: None, simdi), sahte

    def test_indirilir_saklanir_ve_gelmeyenin_eskisi_korunur(self):
        gunler = pd.to_datetime(["2026-12-02", "2026-12-03"])
        tablo = pd.DataFrame({"AAA.IS": [10.0, 11.0], "BBB.IS": [None, 5.0]}, index=gunler)
        sonuc, _ = self.guncelle(["AAA", "BBB"], utc(4, 10), tablo)
        self.assertEqual(sonuc["son_gun"], "2026-12-03")
        self.assertEqual(sonuc["hisseler"]["AAA"]["k"], [10.0, 11.0])
        self.assertEqual(len(sonuc["hisseler"]["BBB"]["g"]), 1)
        gun = pd.Timestamp(0) + pd.Timedelta(days=sonuc["hisseler"]["BBB"]["g"][0])
        self.assertEqual(gun, pd.Timestamp("2026-12-03"))

        _, sahte = self.guncelle(["AAA", "BBB"], utc(4, 11))
        sahte.assert_not_called()  # saklanan hâlâ güncel

        hatali, _ = self.guncelle(["AAA", "BBB"], utc(4, 17), hata=RuntimeError("kapalı"))
        self.assertEqual(hatali["hisseler"], sonuc["hisseler"])
        self.assertEqual(hatali["son_gun"], "2026-12-03")  # yenilenmiş sayılmaz
        _, sahte = self.guncelle(["AAA", "BBB"], utc(4, 17))
        sahte.assert_not_called()  # başarısız denemenin hemen ardından yinelenmez

    def test_hic_veri_gelmezse_kayit_yazilmaz(self):
        sonuc, _ = self.guncelle(["AAA"], utc(4, 10), hata=RuntimeError("kapalı"))
        self.assertIsNone(sonuc)
        self.assertEqual(list(self.klasor.iterdir()), [])


class GunIci(unittest.TestCase):
    def test_gruplar_halinde_istenir_ve_alinamayan_grup_atlanir(self):
        kodlar = [f"H{i}" for i in range(25)]

        def indir(grup):
            if "H20.IS" in grup:
                raise OSError("yok")
            self.assertLessEqual(len(grup), grafik.SPARK_ADET)
            return {s: {"timestamp": [1, 2, 3], "close": [1.5, None, 2.0]} for s in grup}

        with mock.patch.object(piyasalar.time, "sleep"):
            sonuc = grafik.gun_ici("tr", kodlar, lambda m: None, indir)
        self.assertEqual(len(sonuc), 20)
        self.assertEqual(sonuc["H0"], [(1, 1.5), (3, 2.0)])

    def test_son_hafta_ve_son_gunun_basi(self):
        noktalar = [(an(1, 11) - 7 * 86400, 1), (an(3), 2), (an(4, 10), 3), (an(4, 11), 4)]
        secim, ilk = grafik.son_hafta(noktalar, ISTANBUL, "2026-12-04")
        self.assertEqual([f for _, f in secim], [2, 3, 4])
        self.assertEqual(ilk, 1)
        self.assertEqual(grafik.son_hafta([], ISTANBUL, "2026-12-04"), ([], 0))


class Dosyalar(unittest.TestCase):
    def test_hisse_basina_dosya(self):
        veri = {"islem_gunu": "2026-12-04", "hisseler": [{"kod": "CON"}, {"kod": "BOS"}, {"kod": "../x"}]}
        gecmis = {"hisseler": {"CON": {"g": [20000], "k": [1.0]}}}
        with tempfile.TemporaryDirectory() as klasor:
            adet = grafik.dosyalari_yaz(klasor, "us", veri, gecmis, {})
            yazilan = [p.relative_to(klasor).as_posix() for p in Path(klasor).rglob("*.json")]
            icerik = json.loads((Path(klasor) / "us" / "h_CON.json").read_text(encoding="utf-8"))
        self.assertEqual(adet, 1)
        self.assertEqual(yazilan, ["us/h_CON.json"])
        self.assertEqual(icerik, {"g": [20000], "k": [1.0], "i": [], "b": 0})


if __name__ == "__main__":
    unittest.main()
