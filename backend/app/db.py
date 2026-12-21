"""Veritabanı erişimi. Gerçekte SQL Server (pyodbc), testlerde SQLite.

Her istek için bir `Islem` açılır: hata yoksa sonunda kaydedilir (commit),
hata olursa hiçbir değişiklik kalmaz (rollback).
"""
import datetime as dt
import sqlite3
from contextlib import contextmanager
from decimal import Decimal
from typing import Any, Iterator

from . import config
from .hatalar import VeriHatasi, cevir


def _deger(v: Any) -> Any:
    if isinstance(v, dt.datetime):
        return v.replace(microsecond=0).isoformat(sep=" ")
    if isinstance(v, dt.time):
        return v.strftime("%H:%M")
    if isinstance(v, dt.date):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    return v


class Islem:
    def __init__(self, baglanti, lehce: str):
        self.con = baglanti
        self.lehce = lehce

    def _calistir(self, sql: str, params=()):
        cur = self.con.cursor()
        try:
            cur.execute(sql, tuple(params))
        except VeriHatasi:
            raise
        except OverflowError:   # sürücüye sığmayan çok büyük sayı (ör. id=10**20)
            raise VeriHatasi("Girilen sayı çok büyük.") from None
        except Exception as e:  # sqlite3.Error, pyodbc.Error
            if _surucu_hatasi(e):
                raise cevir(e) from e
            raise
        return cur

    def sorgu(self, sql: str, params=()) -> list[dict]:
        cur = self._calistir(sql, params)
        adlar = [c[0] for c in cur.description]
        return [{a: _deger(v) for a, v in zip(adlar, satir)} for satir in cur.fetchall()]

    def tek(self, sql: str, params=()) -> dict | None:
        satirlar = self.sorgu(sql, params)
        return satirlar[0] if satirlar else None

    def calistir(self, sql: str, params=()) -> int:
        return self._calistir(sql, params).rowcount

    def ekle(self, tablo: str, veri: dict) -> int:
        sutunlar = ", ".join(veri)
        yer = ", ".join("?" for _ in veri)
        if self.lehce == "sqlite":
            cur = self._calistir(f"INSERT INTO {tablo} ({sutunlar}) VALUES ({yer}) RETURNING id", veri.values())
            return int(cur.fetchone()[0])
        # Trigger'lı tablolarda OUTPUT doğrudan kullanılamadığı için tablo değişkenine yazılır.
        cur = self._calistir(
            "SET NOCOUNT ON; DECLARE @t TABLE (id INT); "
            f"INSERT INTO {tablo} ({sutunlar}) OUTPUT INSERTED.id INTO @t VALUES ({yer}); "
            "SELECT id FROM @t;",
            veri.values(),
        )
        while cur.description is None and cur.nextset():
            pass
        return int(cur.fetchone()[0])

    def guncelle(self, tablo: str, kayit_id: int, veri: dict) -> int:
        if not veri:
            return 0
        atama = ", ".join(f"{k} = ?" for k in veri)
        return self.calistir(f"UPDATE {tablo} SET {atama} WHERE id = ?", [*veri.values(), kayit_id])

    def sinir(self, sql_order_by: str, adet: int) -> str:
        """ORDER BY ... + en fazla `adet` satır."""
        if self.lehce == "sqlite":
            return f"{sql_order_by} LIMIT {int(adet)}"
        return f"{sql_order_by} OFFSET 0 ROWS FETCH NEXT {int(adet)} ROWS ONLY"


def _surucu_hatasi(e: Exception) -> bool:
    if isinstance(e, sqlite3.Error):
        return True
    try:
        import pyodbc
        return isinstance(e, pyodbc.Error)
    except ImportError:
        return False


class Veritabani:
    def __init__(self, baglanti: str):
        if baglanti.startswith("sqlite:///"):
            self.lehce = "sqlite"
            self.yol = baglanti[len("sqlite:///"):]
        else:
            self.lehce = "mssql"
            self.cs = baglanti

    def baglan(self):
        if self.lehce == "sqlite":
            # Her istek kendi bağlantısını açar; FastAPI bağımlılığı başka iş parçacığında kurulabilir.
            con = sqlite3.connect(self.yol, check_same_thread=False)
            con.execute("PRAGMA foreign_keys = ON")
            return con
        import pyodbc
        return pyodbc.connect(self.cs, autocommit=False)

    @contextmanager
    def islem(self) -> Iterator[Islem]:
        con = self.baglan()
        try:
            yield Islem(con, self.lehce)
            con.commit()
        except BaseException:
            con.rollback()
            raise
        finally:
            con.close()


vt = Veritabani(config.DB_BAGLANTI)


def get_db() -> Iterator[Islem]:
    """FastAPI bağımlılığı."""
    with vt.islem() as db:
        yield db
