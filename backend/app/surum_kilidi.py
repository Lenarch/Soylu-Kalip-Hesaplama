"""Eski sunucu sürümü yeni veritabanıyla açılmasın.

Veritabanı, üzerinde çalışmış en yeni API sürümünü hatırlar (TblSunucuSurumu). Daha eski bir sürüm kurulup
başlatılırsa sunucu açılmaz; daha yeni sürüm başlayınca kayıt kendiliğinden güncellenir.
"""
import logging
import re

from . import API_SURUMU
from .db import Islem, Veritabani

log = logging.getLogger("soylu.surum")


class EskiSurum(RuntimeError):
    pass


def surum_sayisi(surum) -> tuple[int, ...]:
    if not re.fullmatch(r"[0-9]{1,6}(\.[0-9]{1,6}){0,3}", str(surum or "").strip()):
        raise ValueError(f"Sürüm numarası geçersiz: {surum!r}")
    t = [int(x) for x in str(surum).strip().split(".")]
    return tuple(t + [0] * (4 - len(t)))


def _tablo_var(db: Islem) -> bool:
    if db.lehce == "sqlite":
        return bool(db.tek("SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'TblSunucuSurumu'"))
    return db.tek("SELECT OBJECT_ID(N'dbo.TblSunucuSurumu', N'U') AS nesne")["nesne"] is not None


def denetle(vt: Veritabani, surum: str = API_SURUMU) -> None:
    with vt.islem() as db:
        if not _tablo_var(db):
            log.warning("TblSunucuSurumu tablosu yok; sunucu sürümü denetlenmedi (db/kurulum_sqlexpress.sql'i çalıştır).")
            return
        kayit = db.tek("SELECT surum FROM TblSunucuSurumu WHERE id = 1")
        if not kayit:
            db.calistir("INSERT INTO TblSunucuSurumu (id, surum) VALUES (1, ?)", [surum])
        elif surum_sayisi(kayit["surum"]) > surum_sayisi(surum):
            mesaj = (f"Sunucu açılmadı: bu sürüm ({surum}) eski. Veritabanı daha yeni bir sürümle ({kayit['surum']}) "
                     "çalışmış. En son sunucu sürümünü kur.")
            log.error(mesaj)
            raise EskiSurum(mesaj)
        elif surum_sayisi(kayit["surum"]) < surum_sayisi(surum):
            db.calistir("UPDATE TblSunucuSurumu SET surum = ? WHERE id = 1", [surum])
