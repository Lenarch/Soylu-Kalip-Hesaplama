"""Veritabanı erişimi. Gerçekte SQL Server (pyodbc), testlerde SQLite.

Her istek için bir `Islem` açılır: hata yoksa sonunda kaydedilir (commit),
hata olursa hiçbir değişiklik kalmaz (rollback).
"""
import datetime as dt
import json
import logging
import sqlite3
from contextlib import contextmanager
from decimal import Decimal
from typing import Any, Iterator

from fastapi import Depends

from . import config
from .hatalar import (GeciciHata, KaydaKapaliHata, KilitlenmeHata, SemaEskiHata, VeriHatasi, YerYokHata, cevir, gecici_mi, kayda_kapali_mi,
                      sema_eski_mi, sql_uzunluk, yer_yok_mu)


log = logging.getLogger("soylu.db")

# Bir satırın kilidi en çok bu kadar beklenir. Sınır yokken SSMS'te yarım bırakılan tek bir işlem, bekleyen
# istekler biriktikçe bütün sunucuyu donduruyordu. Süre dolunca kullanıcı "yeniden dene" mesajı görür.
KILIT_BEKLEME_MS = 5000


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

    @contextmanager
    def _hata_cevir(self):
        """Sürücü hatalarını kullanıcıya gösterilebilir hataya çevirir. Satırlar okunurken de gerekir: SQL Server
        kilitlenmeyi (deadlock) bazen execute'ta değil ilk satır okunurken bildirir."""
        try:
            yield
        except VeriHatasi:
            raise
        except OverflowError:   # sürücüye sığmayan çok büyük sayı (ör. id=10**20)
            raise VeriHatasi("Girilen sayı çok büyük.") from None
        except Exception as e:  # sqlite3.Error, pyodbc.Error
            if _surucu_hatasi(e):
                if gecici_mi(e):    # kullanıcı yalnız "yeniden dene" görür; asıl sebep günlükte kalsın
                    log.warning("Geçici veritabanı hatası: %s", e)
                    raise (KilitlenmeHata if str(e.args[0]).startswith("40001") else GeciciHata)() from e
                if yer_yok_mu(e):
                    log.error("Veritabanında yer kalmadı: %s", e)
                    raise YerYokHata() from e
                if kayda_kapali_mi(e):
                    log.error("Veritabanı kayda kapalı: %s", e)
                    raise KaydaKapaliHata() from e
                if sema_eski_mi(e):
                    log.error("Veritabanı güncel değil, db/kurulum_sqlexpress.sql'i çalıştır: %s", e)
                    raise SemaEskiHata() from e
                hata = cevir(e)
                if hata.durum >= 500:   # tanınmayan hata: ekranda genel mesaj çıkar, sebebi günlükte kalsın
                    log.error("Beklenmeyen veritabanı hatası: %s", e)
                raise hata from e
            raise

    def _calistir(self, sql: str, params=()):
        cur = self.con.cursor()
        with self._hata_cevir():
            cur.execute(sql, tuple(params))
        return cur

    def sorgu(self, sql: str, params=()) -> list[dict]:
        cur = self._calistir(sql, params)
        adlar = [c[0] for c in cur.description]
        with self._hata_cevir():
            satirlar = cur.fetchall()
        return [{a: _deger(v) for a, v in zip(adlar, satir)} for satir in satirlar]

    def tek(self, sql: str, params=()) -> dict | None:
        satirlar = self.sorgu(sql, params)
        return satirlar[0] if satirlar else None

    def calistir(self, sql: str, params=()) -> int:
        return self._calistir(sql, params).rowcount

    def _sigma_kontrol(self, tablo: str, veri: dict) -> None:
        """Emoji içeren metin sütuna sığmazsa sürücüye hiç verilmez. SQL Server hata mesajında metni keserken emojiyi
        ortadan bölüyor, pyodbc de bu mesajı okurken çöküyordu: tek istek bütün sunucuyu kapatıyordu."""
        if self.lehce == "sqlite":
            return
        for ad, v in veri.items():
            if isinstance(v, str) and any(c > "\uffff" for c in v):
                bayt = self.tek("SELECT COL_LENGTH(?, ?) AS n", [tablo, ad])["n"]      # NVARCHAR(MAX): -1
                if bayt is not None and 0 <= bayt < 2 * sql_uzunluk(v):
                    raise VeriHatasi(f"Metin çok uzun (en fazla {bayt // 2} karakter; emoji iki karakter sayılır).")

    def ekle(self, tablo: str, veri: dict) -> int:
        self._sigma_kontrol(tablo, veri)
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
        with self._hata_cevir():
            while cur.description is None and cur.nextset():
                pass
            return int(cur.fetchone()[0])

    def yazma_kilidi(self) -> None:
        """Oku-denetle-yaz adımları arasına başka bir yazan girmesin.
        SQLite (demo/test): Python'un sqlite3'ü işlemi ilk yazmada başlatır, öncesindeki okumalar işlem dışında
        kalır; aynı anda iki istek aynı denetimi geçebiliyordu (ör. tek açık iş kuralı). BEGIN IMMEDIATE ile
        yazanlar sıraya girer. SQL Server'da sorgular kendi kilit ipucunu (UPDLOCK, HOLDLOCK) kullanır."""
        if self.lehce == "sqlite" and not self.con.in_transaction:
            self.con.execute("BEGIN IMMEDIATE")

    def sira(self, ad: str) -> None:
        """Aynı `ad`ı isteyen işlemler sıraya girer (işlem bitince sıra geçer). Oku-denetle-yaz işlerinde satır/aralık
        kilitleri SQL Server'da birbirini bekleyip kilitlenebiliyordu (deadlock); tek adlı kilitte bu olmaz."""
        if self.lehce == "sqlite":
            return self.yazma_kilidi()
        r = self.tek("SET NOCOUNT ON; DECLARE @r INT; EXEC @r = sp_getapplock @Resource = ?, @LockMode = 'Exclusive', "
                     "@LockTimeout = 10000; SELECT @r AS r", [ad])
        if r["r"] < 0:      # 10 sn'de sıra gelmedi
            raise GeciciHata()

    def satir_kilidi(self, tablo: str, kayit_id: int) -> None:
        """Düzeltilecek satır okunmadan önce kilitlenir (işlem bitince kalkar): denetim ile yazma arasında başkası
        aynı satırı değiştiremez. Okuyanları bekletmez. Sıra: işçi, makine, iş kaydı."""
        if self.lehce == "sqlite":
            return self.yazma_kilidi()
        self.tek(f"SELECT id FROM {tablo} WITH (UPDLOCK, ROWLOCK) WHERE id = ?", [kayit_id])

    def satirlari_kilitle(self, tablo: str, idler: list[int]) -> None:
        """satir_kilidi'nin toplu hâli. Kilitler hep küçük id'den büyüğe alınır (iki toplu işlem birbirini kilitlemesin).
        Tek seferde en çok birkaç yüz id verilir: 5.000 kilitte SQL Server bütün tabloyu kilitler."""
        if self.lehce == "sqlite":
            return self.yazma_kilidi()
        alt, p = self.gecici_idler("kilit", json.dumps(idler))
        self.sorgu(f"SELECT t.id FROM ({alt}) i INNER LOOP JOIN {tablo} t WITH (UPDLOCK, ROWLOCK) ON t.id = i.id "
                   "ORDER BY i.id OPTION (MAXDOP 1)", p)

    def guncelle(self, tablo: str, kayit_id: int, veri: dict) -> int:
        if not veri:
            return 0
        self._sigma_kontrol(tablo, veri)
        atama = ", ".join(f"{k} = ?" for k in veri)
        return self.calistir(f"UPDATE {tablo} SET {atama} WHERE id = ?", [*veri.values(), kayit_id])

    def id_listesi(self) -> str:
        """`x IN (...)` içine: JSON listesi olarak verilen TEK parametre (SQL Server'ın 2100 parametre sınırına takılmaz)."""
        return "SELECT value FROM json_each(?)" if self.lehce == "sqlite" else "SELECT CAST(value AS INT) FROM OPENJSON(?)"

    def gecici_idler(self, ad: str, idler_json: str) -> tuple[str, list]:
        """`x IN (...)` içine uzun id listesi: SQL Server'da indeksli geçici tablo (5.000 id'yi bir milyon satırla
        karşılaştırmak OPENJSON ile saniyeler sürüyordu). (alt sorgu, parametreler) döner; ad kodda sabittir."""
        if self.lehce == "sqlite":
            return self.id_listesi(), [idler_json]
        self.calistir(f"DROP TABLE IF EXISTS #{ad}")
        self.calistir(f"CREATE TABLE #{ad} (id INT PRIMARY KEY)")
        self.calistir(f"INSERT INTO #{ad} (id) SELECT DISTINCT CAST(value AS INT) FROM OPENJSON(?)", [idler_json])
        return f"SELECT id FROM #{ad}", []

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
        try:
            return self._mssql_baglan(pyodbc)
        except pyodbc.Error:
            # SQL Server yeniden başladıysa havuzda bekleyen eski bağlantı kopuk olabilir: bir kez daha dene.
            try:
                return self._mssql_baglan(pyodbc)
            except pyodbc.Error as e:
                log.error("Veritabanına bağlanılamadı: %s", e)
                raise GeciciHata() from e

    def _mssql_baglan(self, pyodbc):
        con = pyodbc.connect(self.cs, autocommit=False)
        # Havuzdan dönen bağlantıda sınır sıfırlanır; her seferinde yeniden verilir (0,2 ms).
        con.execute(f"SET LOCK_TIMEOUT {KILIT_BEKLEME_MS}")
        return con

    @contextmanager
    def islem(self) -> Iterator[Islem]:
        con = self.baglan()
        try:
            yield Islem(con, self.lehce)
            try:
                con.commit()
            except Exception as e:
                if _surucu_hatasi(e):
                    log.error("Kayıt kesinleştirilemedi: %s", e)
                    raise GeciciHata() from e
                raise
        except BaseException:
            try:
                con.rollback()
            except Exception as e:      # bağlantı koptu: SQL Server yarım işlemi kendisi geri alır
                if not _surucu_hatasi(e):
                    raise
            raise
        finally:
            con.close()


vt = Veritabani(config.DB_BAGLANTI)


def get_db() -> Iterator[Islem]:
    """FastAPI bağımlılığı."""
    with vt.islem() as db:
        yield db


# scope="function": kayıt, cevap GÖNDERİLMEDEN önce kesinleşir (commit). FastAPI'nin varsayılanında önce cevap gider;
# commit o anda başarısız olursa işçi "İşin kapatıldı" görür ama kayıt olmazdı.
DB = Depends(get_db, scope="function")
