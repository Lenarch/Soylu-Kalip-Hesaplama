"""Ayarlar: önce ortam değişkenleri, sonra ayarlar.ini, sonra varsayılanlar."""
import configparser
import os
import secrets
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJE_DIR = BACKEND_DIR.parent

_ini = configparser.ConfigParser()
_ini.read(os.environ.get("SOYLU_AYARLAR", BACKEND_DIR / "ayarlar.ini"), encoding="utf-8")


def _al(bolum: str, anahtar: str, ortam: str, varsayilan: str) -> str:
    return os.environ.get(ortam) or _ini.get(bolum, anahtar, fallback=varsayilan)


DB_BAGLANTI = _al("veritabani", "baglanti", "SOYLU_DB", "sqlite:///" + str(BACKEND_DIR / "yerel.db"))
PORT = int(_al("sunucu", "port", "SOYLU_PORT", "8000"))
GUNCELLEME_KLASORU = Path(_al("guncelleme", "klasor", "SOYLU_GUNCELLEME", str(PROJE_DIR / "guncellemeler")))
# Güncelleme paketlerinin imzasını doğrulayan Ed25519 açık anahtarı (base64). Boşsa güncelleme dağıtılmaz.
GUNCELLEME_ACIK_ANAHTAR = _al("guncelleme", "acik_anahtar", "SOYLU_GUNCELLEME_ANAHTAR", "").strip()
MIGRATION_KLASORU = Path(os.environ.get("SOYLU_MIGRATIONS", PROJE_DIR / "db" / "migrations"))
TOKEN_SURESI_SAAT = 12
# API belgesi (/docs, /redoc, /openapi.json). Üretimde kapalı; demo ve testler açar.
BELGELER_ACIK = _al("sunucu", "belgeler", "SOYLU_BELGELER", "kapali").strip().lower() in ("acik", "açık", "1", "evet")
# HTTPS: ikisi de doluysa sunucu HTTPS ile açılır (bkz. deploy/SUNUCU_KURULUMU.md).
SERTIFIKA = _al("sunucu", "sertifika", "SOYLU_SERTIFIKA", "").strip()
SERTIFIKA_ANAHTARI = _al("sunucu", "sertifika_anahtari", "SOYLU_SERTIFIKA_ANAHTARI", "").strip()


def gizli_anahtar() -> bytes:
    """Token imzası için anahtar. İlk çalışmada üretilir ve dosyada saklanır."""
    if os.environ.get("SOYLU_GIZLI"):
        return os.environ["SOYLU_GIZLI"].encode()
    yol = BACKEND_DIR / "gizli_anahtar.txt"
    if not yol.exists():
        yol.write_text(secrets.token_hex(32), encoding="utf-8")
    return yol.read_text(encoding="utf-8").strip().encode()


def ssl_ayarlari() -> dict:
    """uvicorn.run(...) için HTTPS ayarları. Sertifika verilmemişse boş döner (HTTP).
    Biri verilip öteki eksikse ya da dosya yoksa sunucu açılmaz: yanlışlıkla şifresiz çalışmasın."""
    if not SERTIFIKA and not SERTIFIKA_ANAHTARI:
        return {}
    if not SERTIFIKA or not SERTIFIKA_ANAHTARI:
        raise SystemExit("ayarlar.ini [sunucu]: 'sertifika' ve 'sertifika_anahtari' birlikte yazılmalı.")
    for yol in (SERTIFIKA, SERTIFIKA_ANAHTARI):
        if not Path(yol).is_file():
            raise SystemExit(f"Sertifika dosyası bulunamadı: {yol}")
    return {"ssl_certfile": SERTIFIKA, "ssl_keyfile": SERTIFIKA_ANAHTARI}
