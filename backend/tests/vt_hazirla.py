"""Testlerin veritabanı: varsayılan SQLite (geçici dosya), istenirse SQL Server.

SQL Server'a karşı:   set SOYLU_TEST_DB=soylu_test   (localhost\\SQLEXPRESS, Windows girişi)
DİKKAT: o veritabanındaki bütün satırlar her testte silinir; bu yüzden ad "soylu_test" ile başlamak zorundadır.
"""
import os
import re
import sqlite3
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
SEED = (BACKEND.parent / "db" / "seed.sql").read_text(encoding="utf-8")
TEST_DB = os.environ.get("SOYLU_TEST_DB", "").strip()
MSSQL = bool(TEST_DB)
_kuruldu = False


def baglanti(ad: str = TEST_DB) -> str:
    if not re.fullmatch(r"soylu_test\w*", ad):
        raise RuntimeError(f"Test veritabanının adı soylu_test ile başlamalı: {ad!r}")
    return ("DRIVER={ODBC Driver 18 for SQL Server};SERVER=localhost\\SQLEXPRESS;"
            f"DATABASE={ad};Trusted_Connection=yes;TrustServerCertificate=yes")


def _mssql_bosalt(con) -> None:
    cur = con.cursor()
    ad = cur.execute("SELECT DB_NAME()").fetchone()[0]
    assert ad.startswith("soylu_test"), ad          # yanlış veritabanı silinmesin
    tablolar = [t for (t,) in cur.execute("SELECT name FROM sys.tables WHERE name LIKE N'Tbl%'").fetchall()]
    kalan = tablolar
    while kalan:                                     # yabancı anahtar sırası: silinebilenden başla
        sonraki = []
        for t in kalan:
            try:
                cur.execute(f"DELETE FROM dbo.{t}")
            except Exception:
                sonraki.append(t)
        assert len(sonraki) < len(kalan), sonraki
        kalan = sonraki
    # Hiç satır görmemiş tabloda RESEED 0 ilk id'yi 0 yapar; yalnız kullanılmış olanlar sıfırlanır.
    for (t,) in cur.execute("SELECT OBJECT_NAME(c.object_id) FROM sys.identity_columns c JOIN sys.tables t "
                            "ON t.object_id = c.object_id WHERE c.last_value IS NOT NULL").fetchall():
        cur.execute(f"DBCC CHECKIDENT (N'dbo.{t}', RESEED, 0) WITH NO_INFOMSGS")


def hazirla(yol: Path, kullanicilar: list[tuple] = ()) -> str:
    """Boş şema + örnek veri + (kullanici_adi, ad_soyad, sifre_ozeti, rol) satırları. Bağlantı metnini döner."""
    ekle = "INSERT INTO TblKullanici (kullanici_adi, ad_soyad, sifre_ozeti, rol) VALUES (?,?,?,?)"
    if not MSSQL:
        con = sqlite3.connect(yol)
        con.executescript((BACKEND / "tests" / "schema_sqlite.sql").read_text(encoding="utf-8"))
        con.executescript(re.sub(r"\bN'", "'", SEED))
        for k in kullanicilar:
            con.execute(ekle, k)
        con.commit()
        con.close()
        return f"sqlite:///{yol}"
    global _kuruldu
    import pyodbc
    cs = baglanti()
    if not _kuruldu:
        sys.path.insert(0, str(BACKEND))
        import veritabani_kur
        veritabani_kur.kur(cs, yaz=lambda m: None)
        _kuruldu = True
    con = pyodbc.connect(cs, autocommit=True)
    try:
        _mssql_bosalt(con)
        cur = con.cursor()
        from app.durus import TEMEL_SEBEPLER      # kurulumun eklediği liste de silindi
        cur.executemany("INSERT INTO TblDurusSebebi (sutun, ad, kaynak) VALUES (?,?,?)", TEMEL_SEBEPLER)
        cur.execute(SEED)
        while cur.nextset():
            pass
        for k in kullanicilar:
            cur.execute(ekle, k)
    finally:
        con.close()
    return cs


def ayarla(vt, cs: str, ata=setattr) -> None:
    """Uygulamanın `vt` nesnesini bu veritabanına çevirir (ata: monkeypatch.setattr olabilir)."""
    if cs.startswith("sqlite:///"):
        ata(vt, "lehce", "sqlite")
        ata(vt, "yol", cs[len("sqlite:///"):])
    else:
        ata(vt, "lehce", "mssql")
        ata(vt, "cs", cs)


class Dogrudan:
    """Testin uygulamayı atlayıp veritabanına yazması için bağlantı (iki veritabanında da aynı kullanım).
    Her ifade hemen kaydedilir; açık işlem kalıp sunucuyu bekletmez."""

    def __init__(self, vt):
        if vt.lehce == "sqlite":
            self.con = sqlite3.connect(vt.yol, isolation_level=None)
        else:
            import pyodbc
            self.con = pyodbc.connect(vt.cs, autocommit=True)
        self.mssql = vt.lehce != "sqlite"

    def execute(self, sql: str, p=()):
        return self.con.execute(sql, tuple(p))

    def executemany(self, sql: str, satirlar) -> None:
        for s in satirlar:
            self.execute(sql, s)

    def ekle(self, sql: str, p=()) -> int:
        """INSERT; yeni satırın id'sini döner."""
        if not self.mssql:
            return self.execute(sql, p).lastrowid
        cur = self.execute(f"SET NOCOUNT ON; {sql}; SELECT CAST(SCOPE_IDENTITY() AS INT)", p)
        return cur.fetchone()[0]

    def close(self) -> None:
        self.con.close()
