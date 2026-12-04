"""İnternet sitesi: sayfayı sunar, fiyatları ve yapay zekâ görüşlerini güncel tutar.

    python sunucu.py

Kendi bilgisayarında adres yalnızca bu bilgisayardan açılır (http://127.0.0.1:8765).
Render'da (ya da HERKESE_ACIK ortam değişkeni tanımlıysa) site herkese açık dinler;
SITE_SIFRESI tanımlıysa sayfa parola ister.
"""
import argparse
import base64
import binascii
import gzip
import hashlib
import hmac
import json
import os
import socket
import sys
import threading
import time
import webbrowser
from datetime import datetime, timezone
from http import HTTPStatus

from waitress import create_server

from borsa import dosya, gemini, piyasalar, uret

SITE = dosya.KOK / "site"
SAYFALAR = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/stil.css": ("stil.css", "text/css; charset=utf-8"),
    "/uygulama.js": ("uygulama.js", "text/javascript; charset=utf-8"),
}
GUVENLIK = [
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "no-referrer"),
    ("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; object-src 'none'; "
                                "base-uri 'none'; frame-ancestors 'none'"),
]
IZLEME_SURESI = 10 * 60  # son istekten bu kadar sonra "kimse bakmıyor" sayılır
EN_COK_ILGI = 25         # bir sayfanın aynı anda görüş isteyebileceği hisse sayısı


def yaz(mesaj):
    print(f"{datetime.now():%H:%M:%S} {mesaj}", flush=True)


class Paket:
    """Gönderilmeye hazır JSON: düz hali, sıkıştırılmış hali ve parmak izi."""

    def __init__(self, veri):
        self.govde = dosya.kompakt(veri).encode()
        self.sikisik = gzip.compress(self.govde, 5)
        self.etiket = f'W/"{hashlib.sha1(self.govde).hexdigest()[:16]}"'


class Motor:
    """Arka planda fiyatları, geçmişi ve yapay zekâ görüşlerini tazeler.

    Fiyatlar ve görüşler yalnızca sayfaya bakan biri varken yenilenir; böylece
    Yahoo boş yere yorulmaz ve ücretsiz Gemini kotası harcanmaz.
    """

    def __init__(self, uretici, fiyat_saniye, saat=time.monotonic):
        self.uretici = uretici
        self.aralik = fiyat_saniye
        self.saat = saat
        self.son_ziyaret = None
        self.fiyat_uyandir = threading.Event()
        self.yz_uyandir = threading.Event()
        self.hatalar = {}
        self.hazirlanan = set()  # geçmişi o an indirilen piyasalar
        self._fiyat_ani = {}     # piyasa -> sıradaki fiyat çekme anı
        self._gecmis_ani = {}    # piyasa -> sıradaki geçmiş denetimi
        self._ilgiler = {p: {} for p in piyasalar.PIYASALAR}  # kod -> (an, sıra)
        self._kilit = threading.Lock()
        self._tek_soru = threading.BoundedSemaphore(2)
        self._paketler = {}      # ad -> (anahtar, Paket)

    def baslat(self):
        for dongu in (self._fiyat_dongusu, self._gecmis_dongusu, self._yz_dongusu):
            threading.Thread(target=dongu, daemon=True).start()

    def ziyaret(self):
        bostaydi = not self.izleniyor()
        self.son_ziyaret = self.saat()
        if bostaydi:
            self.fiyat_uyandir.set()

    def izleniyor(self):
        return self.son_ziyaret is not None and self.saat() - self.son_ziyaret < IZLEME_SURESI

    # ---------- fiyat ----------

    def fiyat_turu(self):
        for piyasa in piyasalar.PIYASALAR:
            gerekli = piyasa not in self.uretici.veri or self.izleniyor()
            if not gerekli or self.saat() < self._fiyat_ani.get(piyasa, 0):
                continue
            basladi = self.saat()
            try:
                self.uretici.veri_guncelle(piyasa)
            except Exception as hata:  # bağlantı kopsa da site açık kalsın
                yaz(f"[{piyasa}] veri alınamadı: {type(hata).__name__}: {hata}")
                self.hatalar[piyasa] = "Fiyat verisi şu an alınamıyor; yeniden deneniyor."
                self._fiyat_ani[piyasa] = self.saat() + 30
            else:
                self.hatalar.pop(piyasa, None)
                self._fiyat_ani[piyasa] = basladi + self.aralik

    def _fiyat_dongusu(self):
        while True:
            self.fiyat_turu()
            self.fiyat_uyandir.wait(5)
            self.fiyat_uyandir.clear()

    # ---------- geçmiş ----------

    def gecmis_turu(self):
        """Saklanan geçmiş eskidiyse (günlük yenileme çalışmamışsa) kendisi indirir."""
        for piyasa in piyasalar.PIYASALAR:
            if (self.saat() < self._gecmis_ani.get(piyasa, 0)
                    or not self.uretici.referans_eskimis(piyasa)):
                continue
            self.hazirlanan.add(piyasa)
            try:
                self.uretici.referans_yenile(piyasa)
                self._gecmis_ani[piyasa] = self.saat() + 6 * 3600
            except Exception as hata:
                yaz(f"[{piyasa}] geçmiş alınamadı: {type(hata).__name__}: {hata}")
                self._gecmis_ani[piyasa] = self.saat() + 15 * 60
            finally:
                self.hazirlanan.discard(piyasa)

    def _gecmis_dongusu(self):
        while True:
            self.gecmis_turu()
            time.sleep(60)

    # ---------- yapay zekâ ----------

    def ilgi(self, piyasa, kodlar):
        """Ziyaretçinin o an ekranında gördüğü hisseler."""
        self.ziyaret()
        veri = self.uretici.veri.get(piyasa)
        if not veri:
            return
        bilinen = {h["kod"] for h in veri["hisseler"]}
        an = self.saat()
        with self._kilit:
            for sira, kod in enumerate(kodlar[:EN_COK_ILGI]):
                if kod in bilinen:
                    self._ilgiler[piyasa][kod] = (an, sira)
        self.yz_uyandir.set()

    def ilgili(self, piyasa):
        """Son 10 dakikada bakılan hisseler; en son bakılan listenin başı önce."""
        simdi = self.saat()
        with self._kilit:
            liste = self._ilgiler[piyasa]
            for kod in [k for k, (an, _) in liste.items() if simdi - an >= IZLEME_SURESI]:
                del liste[kod]
            return sorted(liste, key=lambda k: (-liste[k][0], liste[k][1]))

    def yz_turu(self):
        alinan = 0
        for piyasa in piyasalar.PIYASALAR:
            kodlar = self.ilgili(piyasa)
            if not kodlar:
                continue
            try:
                alinan += self.uretici.yz_adimi(piyasa, kodlar)
            except Exception as hata:
                yaz(f"[{piyasa}] görüş alınırken hata: {type(hata).__name__}: {hata}")
        return alinan

    def _yz_dongusu(self):
        while True:
            if not self.yz_turu():
                self.yz_uyandir.wait(10)
                self.yz_uyandir.clear()

    def tek_gorus(self, piyasa, kod):
        """Ziyaretçinin düğmeyle istediği tek hisse. (durum kodu, cevap)"""
        veri = self.uretici.veri.get(piyasa)
        if not veri or kod not in {h["kod"] for h in veri["hisseler"]}:
            return 404, {"hata": "Hisse bulunamadı ya da veriler henüz hazır değil."}
        eski = self.uretici.gorusler[piyasa].get(kod)
        if eski:
            yas = datetime.now(timezone.utc) - datetime.fromisoformat(eski["zaman"])
            if yas.total_seconds() < 600:  # art arda basınca kota boşa harcanmasın
                return 200, {"gorus": eski}
        if not self.uretici.kota_var():
            return 429, {"hata": "Yapay zekâ için istek sınırımız doldu; biraz sonra deneyin."}
        if not self._tek_soru.acquire(blocking=False):
            return 429, {"hata": "Şu an başka sorular yanıtlanıyor; bir dakika sonra deneyin."}
        try:
            sonuc = self.uretici.gorus_al(piyasa, [kod])
        except gemini.YzHatasi as hata:
            return 503, {"hata": str(hata)}
        except Exception as hata:
            yaz(f"[{piyasa}] {kod}: {type(hata).__name__}: {hata}")
            return 500, {"hata": "Görüş alınırken beklenmeyen bir hata oldu."}
        finally:
            self._tek_soru.release()
        if kod not in sonuc:
            return 502, {"hata": "Gemini bu hisse için cevap vermedi; tekrar deneyin."}
        return 200, {"gorus": self.uretici.gorusler[piyasa][kod]}

    # ---------- sayfaya verilen ----------

    def _paketli(self, ad, anahtar, uretim):
        eski = self._paketler.get(ad)
        if not eski or eski[0] != anahtar:
            eski = self._paketler[ad] = (anahtar, Paket(uretim()))
        return eski[1]

    def veri_paketi(self, piyasa):
        ilgi = self.ilgili(piyasa)
        hata, hazirlaniyor = self.hatalar.get(piyasa), piyasa in self.hazirlanan
        anahtar = (self.uretici.surum[piyasa], hata, hazirlaniyor, self.uretici.kota_var(),
                   self.uretici.analist.hata, len(self.uretici.bekleyenler(piyasa, ilgi)))

        def uretim():
            cikti = self.uretici.cikti(piyasa, ilgi)
            return {**(cikti or {}), "hazir": cikti is not None, "hata": hata,
                    "gecmis_hazirlaniyor": hazirlaniyor}

        return self._paketli(f"veri-{piyasa}", anahtar, uretim)

    def grafik_paketi(self, piyasa):
        kayit = self.uretici.referanslar[piyasa]
        return self._paketli(f"grafik-{piyasa}", kayit and kayit["olusturma"],
                             lambda: uret.referans.grafikler(kayit))


class Uygulama:
    """Tarayıcıdan gelen istekleri cevaplar (WSGI uygulaması)."""

    def __init__(self, motor, yerel_port=None, sifre=None):
        """`yerel_port` verilirse yalnız bu bilgisayarın adresine yapılan istekler kabul edilir."""
        self.motor = motor
        self.yerel_adresler = (
            {f"127.0.0.1:{yerel_port}", f"localhost:{yerel_port}"} if yerel_port else None)
        self.sifre = sifre.encode() if sifre else None

    def __call__(self, ortam, basla):
        try:
            durum, basliklar, govde = self.cevapla(ortam)
        except Exception as hata:
            yaz(f"istek hatası: {type(hata).__name__}: {hata}")
            durum, basliklar, govde = self._metin(500, "Beklenmeyen bir hata oldu.")
        if durum != 304:
            basliklar.append(("Content-Length", str(len(govde))))
        basla(f"{durum} {HTTPStatus(durum).phrase}", basliklar + GUVENLIK)
        return [] if ortam["REQUEST_METHOD"] == "HEAD" else [govde]

    @staticmethod
    def _metin(durum, metin):
        return durum, [("Content-Type", "text/plain; charset=utf-8"),
                       ("Cache-Control", "no-store")], metin.encode()

    @staticmethod
    def _json(durum, veri):
        return durum, [("Content-Type", "application/json; charset=utf-8"),
                       ("Cache-Control", "no-store")], dosya.kompakt(veri).encode()

    def cevapla(self, ortam):
        yontem, yol = ortam["REQUEST_METHOD"], ortam.get("PATH_INFO") or "/"
        if yol == "/saglik":  # barındırma hizmetinin "ayakta mısın?" sorusu
            return self._metin(200, "tamam")
        # Başka bir internet sitesinin bilgisayardaki programa istek yollamasını engeller.
        if self.yerel_adresler and ortam.get("HTTP_HOST") not in self.yerel_adresler:
            return self._metin(403, "Bu adres kabul edilmiyor.")
        if self.sifre and not self._parola_dogru(ortam):
            durum, basliklar, govde = self._metin(401, "Parola gerekli.")
            basliklar.append(("WWW-Authenticate", 'Basic realm="Dusen Hisseler", charset="UTF-8"'))
            return durum, basliklar, govde
        if yontem in ("GET", "HEAD"):
            return self._getir(ortam, yol)
        if yontem == "POST":
            return self._gonder(ortam, yol)
        return self._metin(405, "Desteklenmeyen istek.")

    def _parola_dogru(self, ortam):
        """Kullanıcı adı önemsizdir; yalnız parola karşılaştırılır."""
        tur, _, deger = ortam.get("HTTP_AUTHORIZATION", "").partition(" ")
        if tur.lower() != "basic":
            return False
        try:
            _, ayrac, parola = base64.b64decode(deger, validate=True).partition(b":")
        except (binascii.Error, ValueError):
            return False
        return bool(ayrac) and hmac.compare_digest(parola, self.sifre)

    def _getir(self, ortam, yol):
        if yol in SAYFALAR:  # yalnız bu dosyalar verilir; başka yol okunamaz
            ad, tur = SAYFALAR[yol]
            return 200, [("Content-Type", tur), ("Cache-Control", "no-cache")], (SITE / ad).read_bytes()
        bolumler = yol.split("/")
        if (len(bolumler) == 4 and bolumler[1] == "api" and bolumler[2] in ("veri", "grafik")
                and bolumler[3] in piyasalar.PIYASALAR):
            self.motor.ziyaret()
            al = self.motor.veri_paketi if bolumler[2] == "veri" else self.motor.grafik_paketi
            paket = al(bolumler[3])
            basliklar = [("Content-Type", "application/json; charset=utf-8"),
                         ("Cache-Control", "private, no-cache"), ("ETag", paket.etiket),
                         ("Vary", "Accept-Encoding")]
            if ortam.get("HTTP_IF_NONE_MATCH") == paket.etiket:
                return 304, basliklar, b""
            if "gzip" in ortam.get("HTTP_ACCEPT_ENCODING", ""):
                return 200, basliklar + [("Content-Encoding", "gzip")], paket.sikisik
            return 200, basliklar, paket.govde
        return self._metin(404, "Sayfa bulunamadı.")

    def _gonder(self, ortam, yol):
        # X-Dusen başlığını başka bir sitenin sayfası bu adrese ekleyemez.
        if ortam.get("HTTP_X_DUSEN") != "1":
            return self._metin(403, "İstek reddedildi.")
        if yol not in ("/api/ilgi", "/api/gorus"):
            return self._metin(404, "Sayfa bulunamadı.")
        try:
            uzunluk = int(ortam.get("CONTENT_LENGTH") or 0)
            if not 0 < uzunluk <= 2000:
                raise ValueError
            istek = json.loads(ortam["wsgi.input"].read(uzunluk))
            piyasa = str(istek["piyasa"])
            if piyasa not in piyasalar.PIYASALAR:
                raise ValueError
            deger = ([str(k) for k in istek["kodlar"]] if yol == "/api/ilgi"
                     else str(istek["kod"]))
        except (ValueError, KeyError, TypeError):
            return self._json(400, {"hata": "Geçersiz istek."})
        if yol == "/api/ilgi":
            self.motor.ilgi(piyasa, deger)
            return self._json(200, {"tamam": True})
        return self._json(*self.motor.tek_gorus(piyasa, deger))


def kapi_dolu(port):
    with socket.socket() as soket:
        soket.settimeout(0.5)
        return soket.connect_ex(("127.0.0.1", port)) == 0


def herkese_acik_mi(ortam):
    """İnternet barındırma hizmetinde miyiz?

    Yalnız PORT'a bakılmaz: bilgisayardaki bazı araçlar da PORT tanımlar ve site
    farkında olunmadan ağdaki herkese açılırdı.
    """
    return bool(ortam.get("RENDER") or ortam.get("HERKESE_ACIK"))


def main(argv=None):
    sys.stdout.reconfigure(errors="replace")  # eski Windows pencerelerinde hata vermesin
    ayarlar = dosya.ayarlari_oku()
    ayristirici = argparse.ArgumentParser(description="Düşen Hisseler sitesini çalıştırır.")
    ayristirici.add_argument("--port", type=int, default=ayarlar["port"])
    ayristirici.add_argument("--tarayici-acma", action="store_true")
    secenek = ayristirici.parse_args(argv)

    barinakta = herkese_acik_mi(os.environ)
    port = int(os.environ.get("PORT") or secenek.port)
    adres = f"http://127.0.0.1:{port}"
    if not barinakta and kapi_dolu(port):
        print(f"{port} numaralı kapı dolu. Program zaten açık olabilir; "
              f"tarayıcıda {adres} adresini deneyin.")
        return 1

    motor = Motor(uret.Uretici(ayarlar, yaz=yaz), ayarlar["fiyat_yenileme_saniye"])
    sifre = os.environ.get("SITE_SIFRESI", "").strip() or None
    sunucu = create_server(
        Uygulama(motor, None if barinakta else port, sifre),
        host="0.0.0.0" if barinakta else "127.0.0.1", port=port,
        threads=8, max_request_body_size=10_000)
    yaz(f"Site hazır: {adres}" if not barinakta else f"Site {port} numaralı kapıda dinliyor.")
    if barinakta and not sifre:
        yaz("SITE_SIFRESI tanımlı değil: site adresi bilen herkese açık.")
    if not motor.uretici.analist.anahtar:
        yaz(motor.uretici.analist.hata)
    motor.baslat()
    if not barinakta and not secenek.tarayici_acma:
        webbrowser.open(adres)
    try:
        sunucu.run()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
