"""Ayarlar: önce ortam değişkenleri, sonra ayarlar.ini, sonra varsayılanlar."""
import configparser
import logging
import os
import secrets
import threading
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJE_DIR = BACKEND_DIR.parent



def ini_oku(yol) -> configparser.ConfigParser:
    """ayarlar.ini. Dosya yoksa varsayılanlar geçerlidir; var ama okunamıyorsa sunucu nedenini yazıp açılmaz
    (sessizce varsayılana, yani deneme veritabanına geçmesin). Not Defteri'nin bütün kayıt biçimleri okunur."""
    ini = configparser.ConfigParser(interpolation=None)     # şifredeki % işareti özel sayılmasın
    try:
        ham = Path(yol).read_bytes()
    except FileNotFoundError:
        return ini
    except OSError as e:
        raise SystemExit(f"{yol} okunamadı: {e}") from None
    try:
        if ham[:2] in (b"\xff\xfe", b"\xfe\xff"):
            metin = ham.decode("utf-16")
        else:
            try:
                metin = ham.decode("utf-8-sig")
            except UnicodeDecodeError:
                metin = ham.decode("cp1254")        # "ANSI" (Türkçe Windows)
        ini.read_string(metin, source=str(yol))
    except (configparser.Error, UnicodeDecodeError) as e:
        raise SystemExit(f"{yol} okunamadı, biçimi bozuk (ayarlar.ini.ornek ile karşılaştır): {e}") from None
    return ini


_TANINAN = {"veritabani": {"baglanti"},
            "sunucu": {"port", "adres", "belgeler"}}


def ayar_denetle(ini: configparser.ConfigParser, yol) -> None:
    """Yanlış yazılmış bölüm / ayar adı sessizce yok sayılmasın: baglanti
    yazılmamışsa sunucu fark edilmeden deneme veritabanına bağlanırdı. Dosya yoksa varsayılanlar geçerlidir."""
    if not Path(yol).exists():
        return
    for bolum in ini.sections():
        if bolum not in _TANINAN:
            raise SystemExit(f"{yol}: [{bolum}] bölümü tanınmıyor. Geçerli bölümler: {', '.join(_TANINAN)}")
        yabanci = sorted(set(ini[bolum]) - _TANINAN[bolum])
        if yabanci:
            raise SystemExit(f"{yol}: [{bolum}] bölümünde tanınmayan ayar: {', '.join(yabanci)}. "
                             f"Geçerli ayarlar: {', '.join(sorted(_TANINAN[bolum]))}")
    if not os.environ.get("SOYLU_DB") and not ini.get("veritabani", "baglanti", fallback="").strip():
        raise SystemExit(f"{yol}: [veritabani] bölümünde 'baglanti' yazılı değil (ayarlar.ini.ornek ile karşılaştır).")


_ini_yolu = os.environ.get("SOYLU_AYARLAR", BACKEND_DIR / "ayarlar.ini")
_ini = ini_oku(_ini_yolu)
ayar_denetle(_ini, _ini_yolu)


def _al(bolum: str, anahtar: str, ortam: str, varsayilan: str) -> str:
    return os.environ.get(ortam) or _ini.get(bolum, anahtar, fallback=varsayilan)


# Varsayılan: bu bilgisayardaki SQL Server Express, "soylu_test" deneme veritabanı (Windows girişi, şifre yok).
# Fabrikada ayarlar.ini'deki DATABASE gerçek veritabanının adıdır. SQLite: SOYLU_DB=sqlite:///dosya.db (testler, demo.py).
VARSAYILAN_DB = ("DRIVER={ODBC Driver 18 for SQL Server};SERVER=localhost\\SQLEXPRESS;DATABASE=soylu_test;"
                 "Trusted_Connection=yes;TrustServerCertificate=yes")
DB_BAGLANTI = _al("veritabani", "baglanti", "SOYLU_DB", VARSAYILAN_DB)


def port_oku(metin: str) -> int:
    if not (metin.strip().isdecimal() and 1 <= int(metin) <= 65535):
        raise SystemExit(f"ayarlar.ini [sunucu] port 1 ile 65535 arasında bir sayı olmalı: {metin!r}")
    return int(metin)


PORT = port_oku(_al("sunucu", "port", "SOYLU_PORT", "8000"))
KAPANIYOR = False      # sunucu kapanırken sunucu.py True yapar: bekleyen istekler hemen döner
# Dinlenen adres. Varsayılan yalnız bu bilgisayardır; bağlantı şifrelenmediği için ağa açmadan önce BENIOKU.md'ye bak.
ADRES = _al("sunucu", "adres", "SOYLU_ADRES", "127.0.0.1").strip()
MIGRATION_KLASORU = Path(os.environ.get("SOYLU_MIGRATIONS", PROJE_DIR / "db" / "migrations"))
TOKEN_SURESI_SAAT = 12
# API belgesi (/docs, /redoc, /openapi.json). Üretimde kapalı; demo ve testler açar.
BELGELER_ACIK = _al("sunucu", "belgeler", "SOYLU_BELGELER", "kapali").strip().lower() in ("acik", "açık", "1", "evet")
_anahtar_kilidi = threading.Lock()


def _anahtar_oku(yol: Path) -> str:
    try:
        metin = yol.read_bytes().decode("ascii", "ignore").strip("\0 \t\r\n")
    except FileNotFoundError:
        return ""
    return metin if len(metin) >= 32 else ""


def gizli_anahtar() -> bytes:
    """Token imzası için anahtar. İlk çalışmada üretilir ve dosyada saklanır. Dosya boş ya da yarım kalmışsa (elektrik
    kesintisi, dolu disk) yenisi üretilir: boş anahtarla imzalanan oturum dışarıdan taklit edilebilirdi."""
    if os.environ.get("SOYLU_GIZLI"):
        return os.environ["SOYLU_GIZLI"].encode()
    yol = BACKEND_DIR / "gizli_anahtar.txt"
    anahtar = _anahtar_oku(yol)
    if not anahtar:
        with _anahtar_kilidi:
            anahtar = _anahtar_oku(yol)
            if not anahtar:
                if yol.exists():
                    logging.getLogger("soylu").warning("%s boş ya da yarım; yeni anahtar üretildi, herkes yeniden giriş yapacak.", yol.name)
                anahtar = secrets.token_hex(32)
                gecici = yol.with_suffix(".yeni")
                with open(gecici, "w", encoding="ascii") as f:
                    f.write(anahtar)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(gecici, yol)
    return anahtar.encode()
