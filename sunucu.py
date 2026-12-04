"""Siteyi kendi bilgisayarında çalıştırır ve verileri güncel tutar.

    python sunucu.py

Adres yalnızca bu bilgisayardan açılır: http://127.0.0.1:8765
"""
import argparse
import json
import sys
import threading
import time
import webbrowser
from datetime import datetime, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from borsa import gemini, piyasalar, uret

SITE = uret.KOK / "site"


def yaz(mesaj):
    print(f"{datetime.now():%H:%M:%S} {mesaj}", flush=True)


class Motor:
    """Arka planda fiyatları ve yapay zekâ görüşlerini tazeler."""

    def __init__(self, uretici, fiyat_dakika):
        self.uretici = uretici
        self.aralik = fiyat_dakika * 60
        self.yenile = threading.Event()
        self.hatalar = {}

    def baslat(self):
        for dongu in (self._fiyat_dongusu, self._yz_dongusu):
            threading.Thread(target=dongu, daemon=True).start()

    def _fiyat_dongusu(self):
        while True:
            for piyasa in piyasalar.PIYASALAR:
                try:
                    self.uretici.veri_guncelle(piyasa)
                    self.hatalar.pop(piyasa, None)
                except Exception as hata:  # bağlantı kopsa da program açık kalsın
                    yaz(f"[{piyasa}] veri alınamadı: {type(hata).__name__}: {hata}")
                    self.hatalar[piyasa] = "Fiyat verisi alınamadı; birazdan yeniden denenecek."
            self.yenile.wait(60 if self.hatalar else self.aralik)
            self.yenile.clear()

    def _yz_dongusu(self):
        while True:
            alinan = 0
            for piyasa in piyasalar.PIYASALAR:
                try:
                    alinan += self.uretici.yz_adimi(piyasa)
                except Exception as hata:
                    yaz(f"[{piyasa}] görüş alınırken hata: {type(hata).__name__}: {hata}")
            if not alinan:
                time.sleep(20)

    def tek_gorus(self, piyasa, kod):
        """Kullanıcının düğmeyle istediği tek hisse. (durum kodu, cevap)"""
        veri = self.uretici.veri.get(piyasa)
        if not veri or kod not in {h["kod"] for h in veri["hisseler"]}:
            return 404, {"hata": "Hisse bulunamadı ya da veriler henüz hazır değil."}
        eski = self.uretici.gorusler[piyasa].get(kod)
        if eski:
            yas = datetime.now(timezone.utc) - datetime.fromisoformat(eski["zaman"])
            if yas.total_seconds() < 600:  # art arda basınca kota boşa harcanmasın
                return 200, {"gorus": eski}
        try:
            sonuc = self.uretici.gorus_al(piyasa, [kod])
        except gemini.YzHatasi as hata:
            return 503, {"hata": str(hata)}
        except Exception as hata:
            yaz(f"[{piyasa}] {kod}: {type(hata).__name__}: {hata}")
            return 500, {"hata": "Görüş alınırken beklenmeyen bir hata oldu."}
        if kod not in sonuc:
            return 502, {"hata": "Gemini bu hisse için cevap vermedi; tekrar deneyin."}
        return 200, {"gorus": self.uretici.gorusler[piyasa][kod]}


class Istek(SimpleHTTPRequestHandler):
    def __init__(self, *args, motor, **kwargs):
        self.motor = motor
        super().__init__(*args, directory=str(SITE), **kwargs)

    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def list_directory(self, path):
        self.send_error(404)

    def _yerel_adres(self):
        """Başka bir internet sitesinin bu programa istek yollamasını engeller."""
        port = self.server.server_address[1]
        return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def _json(self, kod, veri):
        govde = json.dumps(veri, ensure_ascii=False).encode()
        self.send_response(kod)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(govde)))
        self.end_headers()
        self.wfile.write(govde)

    def do_GET(self):
        if not self._yerel_adres():
            return self.send_error(403)
        if self.path.split("?")[0] == "/api/durum":
            return self._json(200, {"yerel": True, "hatalar": self.motor.hatalar,
                                    "anahtar_var": bool(self.motor.uretici.analist.anahtar)})
        super().do_GET()

    def do_HEAD(self):
        if not self._yerel_adres():
            return self.send_error(403)
        super().do_HEAD()

    def do_POST(self):
        # X-Dusen başlığını yalnızca bu sitenin kendi sayfası ekleyebilir.
        if not self._yerel_adres() or self.headers.get("X-Dusen") != "1":
            return self.send_error(403)
        if self.path == "/api/yenile":
            self.motor.yenile.set()
            return self._json(202, {"tamam": True})
        if self.path != "/api/gorus":
            return self.send_error(404)
        try:
            uzunluk = int(self.headers.get("Content-Length", 0))
            if not 0 < uzunluk <= 1000:
                raise ValueError
            istek = json.loads(self.rfile.read(uzunluk))
            piyasa, kod = str(istek["piyasa"]), str(istek["kod"])
        except (ValueError, KeyError, TypeError):
            return self._json(400, {"hata": "Geçersiz istek."})
        self._json(*self.motor.tek_gorus(piyasa, kod))


def sunucu_kur(motor, port):
    return ThreadingHTTPServer(("127.0.0.1", port), partial(Istek, motor=motor))


def main(argv=None):
    sys.stdout.reconfigure(errors="replace")  # eski Windows pencerelerinde hata vermesin
    ayarlar = uret.ayarlari_oku()
    ayristirici = argparse.ArgumentParser(description="Düşen Hisseler sitesini çalıştırır.")
    ayristirici.add_argument("--port", type=int, default=ayarlar["port"])
    ayristirici.add_argument("--tarayici-acma", action="store_true")
    secenek = ayristirici.parse_args(argv)

    motor = Motor(uret.Uretici(ayarlar, yaz=yaz), ayarlar["fiyat_yenileme_dakika"])
    try:
        sunucu = sunucu_kur(motor, secenek.port)
    except OSError:
        print(f"{secenek.port} numaralı kapı dolu. Program zaten açık olabilir; "
              f"tarayıcıda http://127.0.0.1:{secenek.port} adresini deneyin.")
        return 1
    adres = f"http://127.0.0.1:{secenek.port}"
    yaz(f"Site hazır: {adres}   (kapatmak için bu pencereyi kapatın)")
    if not motor.uretici.analist.anahtar:
        yaz(motor.uretici.analist.hata)
    motor.baslat()
    if not secenek.tarayici_acma:
        webbrowser.open(adres)
    try:
        sunucu.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
