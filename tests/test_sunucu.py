import base64
import gzip
import http.client
import io
import json
import threading
import unittest

from waitress import create_server

import sunucu


class SahteUretici:
    def __init__(self):
        self.veri = {}
        self.surum = {"tr": 0, "us": 0}
        self.gorusler = {"tr": {}, "us": {}}
        self.referanslar = {"tr": None, "us": None}
        self.analist = type("A", (), {"hata": None, "anahtar": "x"})()
        self.cekilen, self.sorulan = [], []
        self.kota = True

    def veri_guncelle(self, piyasa):
        self.cekilen.append(piyasa)
        self.veri[piyasa] = {"hisseler": [{"kod": "A"}, {"kod": "B"}]}
        self.surum[piyasa] += 1

    def cikti(self, piyasa, ilgi=()):
        veri = self.veri.get(piyasa)
        return veri and {**veri, "dolgu": "x" * 2000}

    def bekleyenler(self, piyasa, kodlar):
        return list(kodlar)

    def kota_var(self):
        return self.kota

    def gorus_al(self, piyasa, kodlar):
        self.sorulan.append((piyasa, kodlar[0]))
        self.gorusler[piyasa][kodlar[0]] = {"zaman": "2000-01-01T00:00:00+00:00"}
        return {kodlar[0]: {}}


class Temel(unittest.TestCase):
    sifre = None

    def setUp(self):
        self.an = 1000.0
        self.uretici = SahteUretici()
        self.motor = sunucu.Motor(self.uretici, 60, saat=lambda: self.an)
        self.uygulama = sunucu.Uygulama(self.motor, 8765, self.sifre)

    def istek(self, yontem, yol, basliklar=None, govde=b"", host="127.0.0.1:8765"):
        ortam = {"REQUEST_METHOD": yontem, "PATH_INFO": yol, "HTTP_HOST": host,
                 "CONTENT_LENGTH": str(len(govde)), "wsgi.input": io.BytesIO(govde)}
        for ad, deger in (basliklar or {}).items():
            ortam["HTTP_" + ad.upper().replace("-", "_")] = deger
        sonuc = {}

        def basla(durum, bas):
            sonuc.update(durum=int(durum.split()[0]), basliklar=dict(bas))

        sonuc["govde"] = b"".join(self.uygulama(ortam, basla))
        return sonuc

    def gonder(self, yol, veri, basliklar={"X-Dusen": "1"}):
        return self.istek("POST", yol, basliklar, json.dumps(veri).encode())


class Guvenlik(Temel):
    def test_sayfa_ve_guvenlik_basliklari(self):
        cevap = self.istek("GET", "/")
        self.assertEqual(cevap["durum"], 200)
        self.assertIn("default-src 'self'", cevap["basliklar"]["Content-Security-Policy"])

    def test_yabanci_adres_reddedilir_ama_saglik_cevap_verir(self):
        self.assertEqual(self.istek("GET", "/", host="kotu.test")["durum"], 403)
        self.assertEqual(self.istek("GET", "/saglik", host="kotu.test")["durum"], 200)

    def test_yalniz_izinli_dosyalar_okunur(self):
        for yol in ("/../sunucu.py", "/sunucu.py", "/ayarlar.json", "/..\\sunucu.py",
                    "/api/veri/xx", "/api/veri/../../ayarlar.json", "/onbellek/gorus_tr.json"):
            self.assertEqual(self.istek("GET", yol)["durum"], 404, yol)

    def test_basliksiz_istek_reddedilir(self):
        self.motor.fiyat_turu()
        veri = {"piyasa": "tr", "kod": "A"}
        self.assertEqual(self.gonder("/api/gorus", veri, {})["durum"], 403)
        self.assertEqual(self.uretici.sorulan, [])
        self.assertEqual(self.gonder("/api/gorus", veri)["durum"], 200)
        self.assertEqual(self.uretici.sorulan, [("tr", "A")])

    def test_bozuk_istekler(self):
        for govde in (b"bozuk", b"[1]", b'{"piyasa":"xx","kod":"A"}', b"x" * 3000, b""):
            cevap = self.istek("POST", "/api/gorus", {"X-Dusen": "1"}, govde)
            self.assertEqual(cevap["durum"], 400, govde[:20])

    def test_kota_dolunca_tek_gorus_istenmez(self):
        self.motor.fiyat_turu()
        self.uretici.kota = False
        self.assertEqual(self.gonder("/api/gorus", {"piyasa": "tr", "kod": "A"})["durum"], 429)
        self.assertEqual(self.uretici.sorulan, [])


class Parola(Temel):
    sifre = "uzun-bir-deneme-parolasi"

    def basligi(self, parola):
        return {"Authorization": "Basic " + base64.b64encode(f"ben:{parola}".encode()).decode()}

    def test_parola_istenir(self):
        cevap = self.istek("GET", "/")
        self.assertEqual(cevap["durum"], 401)
        self.assertIn("Basic", cevap["basliklar"]["WWW-Authenticate"])
        self.assertEqual(self.istek("GET", "/", self.basligi("yanlis"))["durum"], 401)
        self.assertEqual(self.istek("GET", "/", {"Authorization": "Basic ???"})["durum"], 401)
        self.assertEqual(self.istek("GET", "/", self.basligi(self.sifre))["durum"], 200)
        self.assertEqual(self.istek("GET", "/api/veri/tr")["durum"], 401)
        self.assertEqual(self.istek("GET", "/saglik")["durum"], 200)


class Yenileme(Temel):
    def test_fiyat_yalniz_bakan_varken_ve_dakikada_bir(self):
        self.motor.fiyat_turu()  # ilk açılış
        self.assertEqual(self.uretici.cekilen, ["tr", "us"])
        self.an += 120
        self.motor.fiyat_turu()  # kimse bakmıyor
        self.assertEqual(len(self.uretici.cekilen), 2)
        self.istek("GET", "/api/veri/tr")
        self.motor.fiyat_turu()
        self.assertEqual(len(self.uretici.cekilen), 4)
        self.an += 30
        self.motor.fiyat_turu()
        self.assertEqual(len(self.uretici.cekilen), 4)
        self.an += 31
        self.motor.fiyat_turu()
        self.assertEqual(len(self.uretici.cekilen), 6)

    def test_veri_sikistirilir_ve_degismediyse_yeniden_gonderilmez(self):
        self.assertFalse(json.loads(self.istek("GET", "/api/veri/tr")["govde"])["hazir"])
        self.motor.fiyat_turu()
        cevap = self.istek("GET", "/api/veri/tr", {"Accept-Encoding": "gzip"})
        self.assertTrue(json.loads(gzip.decompress(cevap["govde"]))["hazir"])
        etiket = cevap["basliklar"]["ETag"]
        self.assertEqual(self.istek("GET", "/api/veri/tr", {"If-None-Match": etiket})["durum"], 304)
        self.an += 61
        self.motor.fiyat_turu()
        self.uretici.veri["tr"]["hisseler"].append({"kod": "C"})
        self.uretici.surum["tr"] += 1
        self.assertEqual(self.istek("GET", "/api/veri/tr", {"If-None-Match": etiket})["durum"], 200)

    def test_ilgi_ekrandaki_hisseleri_hatirlar(self):
        self.motor.fiyat_turu()
        self.assertEqual(self.gonder("/api/ilgi", {"piyasa": "tr", "kodlar": ["B", "A", "YOK"]})["durum"], 200)
        self.assertEqual(self.motor.ilgili("tr"), ["B", "A"])
        self.an += 11 * 60
        self.assertEqual(self.motor.ilgili("tr"), [])


class Barindirma(unittest.TestCase):
    def test_yalniz_port_tanimliysa_aga_acilmaz(self):
        self.assertFalse(sunucu.herkese_acik_mi({"PORT": "8765"}))
        self.assertTrue(sunucu.herkese_acik_mi({"RENDER": "true"}))
        self.assertTrue(sunucu.herkese_acik_mi({"HERKESE_ACIK": "1"}))


class GercekSunucu(unittest.TestCase):
    def test_waitress_ile_calisir(self):
        motor = sunucu.Motor(SahteUretici(), 60)
        gercek = create_server(sunucu.Uygulama(motor), host="127.0.0.1", port=0)
        threading.Thread(target=gercek.run, daemon=True).start()
        self.addCleanup(gercek.close)
        self.addCleanup(gercek.task_dispatcher.shutdown)  # önce işçiler dursun
        baglanti = http.client.HTTPConnection("127.0.0.1", gercek.effective_port, timeout=5)
        self.addCleanup(baglanti.close)
        baglanti.request("GET", "/")
        cevap = baglanti.getresponse()
        self.assertEqual(cevap.status, 200)
        self.assertIn("Düşen Hisseler", cevap.read().decode())


if __name__ == "__main__":
    unittest.main()
