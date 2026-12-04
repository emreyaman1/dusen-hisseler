"""Ayar ve veri dosyalarını okuma-yazma."""
import json
import os
import time
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent


def ayarlari_oku(yol=KOK / "ayarlar.json"):
    return json.loads(Path(yol).read_text(encoding="utf-8"))


def json_oku(yol, varsayilan=None):
    try:
        return json.loads(Path(yol).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return varsayilan


def kompakt(veri):
    return json.dumps(veri, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def metin_yaz(yol, metin):
    """Yarım dosya okunmasın diye önce geçici dosyaya yazar."""
    yol = Path(yol)
    yol.parent.mkdir(parents=True, exist_ok=True)
    gecici = yol.with_suffix(".tmp")
    gecici.write_text(metin, encoding="utf-8", newline="\n")
    for deneme in range(5):
        try:
            os.replace(gecici, yol)
            return
        except PermissionError:  # Windows: dosya o an okunuyor olabilir
            time.sleep(0.2 * (deneme + 1))
    os.replace(gecici, yol)


def json_yaz(yol, veri):
    metin_yaz(yol, kompakt(veri))
