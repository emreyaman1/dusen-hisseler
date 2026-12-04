import http.client
import json
import threading
import unittest

import sunucu


class SahteMotor:
    hatalar = {}

    class uretici:
        class analist:
            anahtar = "x"

    def __init__(self):
        self.yenile = threading.Event()
        self.sorulan = []

    def tek_gorus(self, piyasa, kod):
        self.sorulan.append((piyasa, kod))
        return 200, {"gorus": {}}


class Guvenlik(unittest.TestCase):
    def setUp(self):
        self.motor = SahteMotor()
        self.sunucu = sunucu.sunucu_kur(self.motor, 0)
        self.port = self.sunucu.server_address[1]
        threading.Thread(target=self.sunucu.serve_forever, daemon=True).start()
        self.addCleanup(self.sunucu.server_close)
        self.addCleanup(self.sunucu.shutdown)

    def istek(self, yontem, yol, basliklar=None, govde=None, host=None):
        baglanti = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        self.addCleanup(baglanti.close)
        basliklar = {"Host": host or f"127.0.0.1:{self.port}", **(basliklar or {})}
        baglanti.request(yontem, yol, body=govde, headers=basliklar)
        cevap = baglanti.getresponse()
        return cevap.status, cevap.read()

    def test_sayfa_ve_durum(self):
        self.assertEqual(self.istek("GET", "/")[0], 200)
        durum, govde = self.istek("GET", "/api/durum")
        self.assertTrue(json.loads(govde)["yerel"])

    def test_yabanci_adres_reddedilir(self):
        self.assertEqual(self.istek("GET", "/", host="kotu.test")[0], 403)

    def test_site_klasoru_disina_cikilamaz(self):
        for yol in ("/../sunucu.py", "/%2e%2e/sunucu.py", "/..%5csunucu.py", "/../ayarlar.json"):
            durum, govde = self.istek("GET", yol)
            self.assertNotEqual(durum, 200, yol)
            self.assertNotIn(b"import", govde, yol)

    def test_basliksiz_gorus_istegi_reddedilir(self):
        govde = json.dumps({"piyasa": "tr", "kod": "A"})
        self.assertEqual(self.istek("POST", "/api/gorus", govde=govde)[0], 403)
        self.assertEqual(self.motor.sorulan, [])
        self.assertEqual(self.istek("POST", "/api/gorus", {"X-Dusen": "1"}, govde)[0], 200)
        self.assertEqual(self.motor.sorulan, [("tr", "A")])

    def test_bozuk_istek(self):
        self.assertEqual(self.istek("POST", "/api/gorus", {"X-Dusen": "1"}, "bozuk")[0], 400)


if __name__ == "__main__":
    unittest.main()
