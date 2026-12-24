"""db/migrations/ altındaki numaralı .sql dosyalarını sırayla, bir kez uygular.

Dosya adları: 001_aciklama.sql, 002_aciklama.sql ... Hangi dosyaların
uygulandığı TblSemaSurumu tablosunda tutulur. Bir dosya yarıda hata verirse
o dosyanın hiçbir değişikliği kalmaz ve API açılmaz (hata mesajı günlüğe yazılır).
"""
import logging
import re

from . import config
from .db import Veritabani

log = logging.getLogger("soylu.migrate")


def go_ile_bol(metin: str) -> list[str]:
    """SSMS'teki gibi tek başına duran GO satırlarından böler, boş parçaları atar."""
    return [p for p in re.split(r"^\s*GO\s*;?\s*$", metin, flags=re.M | re.I) if p.strip()]


def migration_dosyalari(klasor) -> list:
    return sorted(p for p in klasor.glob("*.sql") if re.match(r"^\d{3}_", p.name))


def uygula(vt: Veritabani) -> list[str]:
    if vt.lehce != "mssql" or not config.MIGRATION_KLASORU.exists():
        return []
    dosyalar = migration_dosyalari(config.MIGRATION_KLASORU)
    uygulanan = []
    con = vt.baglan()
    try:
        cur = con.cursor()
        cur.execute("IF OBJECT_ID('TblSemaSurumu') IS NULL CREATE TABLE TblSemaSurumu ("
                    "dosya NVARCHAR(200) PRIMARY KEY, uygulanma DATETIME2(0) NOT NULL DEFAULT SYSDATETIME())")
        con.commit()
        yapilmis = {row[0] for row in cur.execute("SELECT dosya FROM TblSemaSurumu").fetchall()}
        for p in dosyalar:
            if p.name in yapilmis:
                continue
            log.info("Migration uygulanıyor: %s", p.name)
            try:
                for parca in go_ile_bol(p.read_text(encoding="utf-8-sig")):
                    cur.execute(parca)
                cur.execute("INSERT INTO TblSemaSurumu (dosya) VALUES (?)", p.name)
                con.commit()
            except Exception:
                con.rollback()
                log.exception("Migration başarısız: %s", p.name)
                raise
            uygulanan.append(p.name)
    finally:
        con.close()
    return uygulanan
