"""Veritabanı olmadan denenebilen parçalar, özellikle SQL Server'a özgü kod yolları.

Burada SQL Server yok; pyodbc'nin döndürdüğü gerçek hata metinleri ve sahte bir
bağlantı ile SQL Server yolu denenir.
"""
import datetime as dt
import time
from decimal import Decimal

import pytest

from app import guvenlik, migrate
from app.db import Islem, _deger
from app.hatalar import cevir
from app.tablolar import TANIMLAR, Alan, deger_donustur, donustur

S = "[Microsoft][ODBC Driver 18 for SQL Server][SQL Server]"


# ---------- SQL Server hata metinlerinin çevirisi ----------

@pytest.mark.parametrize("metin, beklenen", [
    (f"[23000] {S}Violation of UNIQUE KEY constraint 'uq_atama_isci'. Cannot insert duplicate key in "
     "object 'dbo.TblVardiyaAtama'. The duplicate key value is (2026-12-14, 1, 2). (2627)",
     "Bu işçi bu tarih ve vardiyada zaten bir makineye atanmış."),
    (f"[23000] {S}Violation of UNIQUE KEY constraint 'UQ__TblMakin__3F9B6E1A2B3C4D5E'. Cannot insert "
     "duplicate key in object 'dbo.TblMakine'. The duplicate key value is (Mk 100). (2627)",
     "Makine kodu zaten kayıtlı."),
    (f"[23000] {S}Violation of UNIQUE KEY constraint 'UQ__TblIsci__ABC'. Cannot insert duplicate key in "
     "object 'dbo.TblIsci'. The duplicate key value is (00123). (2627)",
     "Sicil no zaten kayıtlı."),
    (f"[23000] {S}The INSERT statement conflicted with the FOREIGN KEY constraint \"fk_atama_pres\". "
     "The conflict occurred in database \"SoyluUretim\", table \"dbo.TblMakine\". (547)",
     "Seçilen makine bir pres değil."),
    (f"[23000] {S}The INSERT statement conflicted with the FOREIGN KEY constraint \"FK__TblIsciVa__makin__4AB8\". "
     "The conflict occurred in database \"SoyluUretim\", table \"dbo.TblMakine\", column 'makine_kodu'. (547)",
     "Makine kodu: seçilen değer kayıtlı değil."),
    (f"[23000] {S}The DELETE statement conflicted with the REFERENCE constraint \"fk_atama_pres\". "
     "The conflict occurred in database \"SoyluUretim\", table \"dbo.TblVardiyaAtama\", column 'pres_id'. (547)",
     "Bu kayıt başka kayıtlarda kullanıldığı için silinemez."),
    (f"[23000] {S}The INSERT statement conflicted with the CHECK constraint \"CK__TblIsciVa__adet__3B75\". "
     "The conflict occurred in database \"SoyluUretim\", table \"dbo.TblIsciVardiyaKayit\", column 'adet'. (547)",
     "Adet: girilen değer geçersiz."),
    (f"[23000] {S}The INSERT statement conflicted with the CHECK constraint \"ck_makine_tur_alanlari\". "
     "The conflict occurred in database \"SoyluUretim\", table \"dbo.TblMakine\". (547)",
     "Preste pres türü ve tonaj, CNC'de CNC türü dolu olmalı; diğer alanlar boş kalmalı."),
    (f"[42000] {S}İşçinin operatör türü atanan makineyle uyuşmuyor. (50000) "
     f"{S}The transaction ended in the trigger. The batch has been aborted. (3609)",
     "İşçinin operatör türü atanan makineyle uyuşmuyor."),
    (f"[23000] {S}Cannot insert the value NULL into column 'makine_kodu', table "
     "'SoyluUretim.dbo.TblMakine'; column does not allow nulls. INSERT fails. (515)",
     "Makine kodu boş bırakılamaz."),
    (f"[22001] {S}String or binary data would be truncated in table 'SoyluUretim.dbo.TblMakine', "
     "column 'makine_kodu'. Truncated value: 'Mk'. (2628)",
     "Makine kodu: girilen değer çok uzun."),
])
def test_sql_server_hata_cevirisi(metin, beklenen):
    assert cevir(Exception(metin)).mesaj == beklenen


def test_bilinmeyen_hata_500_ve_ic_ayrinti_gostermez():
    h = cevir(Exception(f"[08S01] {S}Communication link failure"))
    assert h.durum == 500 and "Communication" not in h.mesaj


# ---------- SQL Server bağlantı yolu (sahte pyodbc) ----------

class SahteImlec:
    def __init__(self):
        self.sql = None
        self.description = None
        self.rowcount = 1
        self._kume = 0

    def execute(self, sql, params):
        self.sql, self.params = sql, params

    def nextset(self):
        # INSERT'in kendi sonucu yok (NOCOUNT); ikinci küme SELECT id FROM @t
        self._kume += 1
        self.description = [("id",)]
        return True

    def fetchone(self):
        return (42,)


class SahteBaglanti:
    def __init__(self):
        self.imlec = SahteImlec()

    def cursor(self):
        return self.imlec


def test_mssql_ekle_trigger_uyumlu_sql_ve_id():
    con = SahteBaglanti()
    yeni = Islem(con, "mssql").ekle("TblVardiyaAtama", {"tarih": "2026-12-14", "isci_id": 2})
    assert yeni == 42
    sql = con.imlec.sql
    assert "OUTPUT INSERTED.id INTO @t" in sql and "SET NOCOUNT ON" in sql
    assert con.imlec.params == ("2026-12-14", 2)


def test_mssql_sinir_ve_sqlite_sinir():
    assert Islem(None, "mssql").sinir("ORDER BY id", 10) == "ORDER BY id OFFSET 0 ROWS FETCH NEXT 10 ROWS ONLY"
    assert Islem(None, "sqlite").sinir("ORDER BY id", 10) == "ORDER BY id LIMIT 10"


def test_pyodbc_tipleri_jsona_donusur():
    assert _deger(dt.time(7, 0, 0)) == "07:00"
    assert _deger(dt.date(2026, 12, 14)) == "2026-12-14"
    assert _deger(dt.datetime(2026, 12, 14, 7, 5, 9, 123)) == "2026-12-14 07:05:09"
    assert _deger(Decimal("12.5")) == 12.5


# ---------- Migration ----------

def test_go_ile_bol():
    metin = "ALTER TABLE A ADD x INT;\nGO\n\ngo ;\nCREATE TRIGGER t ON A AFTER INSERT AS SELECT 1;\n  GO  \n"
    parcalar = migrate.go_ile_bol(metin)
    assert len(parcalar) == 2 and parcalar[1].strip().startswith("CREATE TRIGGER")


def test_go_kelime_icinde_bolmez():
    assert len(migrate.go_ile_bol("SELECT 'GO' AS x;\nSELECT 1 AS GOAL;")) == 1


def test_migration_dosya_sirasi(tmp_path):
    for ad in ["010_c.sql", "002_b.sql", "001_a.sql", "notlar.sql", "BENIOKU.txt"]:
        (tmp_path / ad).write_text("SELECT 1", encoding="utf-8")
    assert [p.name for p in migrate.migration_dosyalari(tmp_path)] == ["001_a.sql", "002_b.sql", "010_c.sql"]


# ---------- Şifre ve token ----------

def test_sifre_ozeti():
    o = guvenlik.sifre_ozeti("gizli123")
    assert "gizli123" not in o
    assert guvenlik.sifre_dogru("gizli123", o) and not guvenlik.sifre_dogru("gizli124", o)
    assert guvenlik.sifre_ozeti("gizli123") != o  # her seferinde farklı tuz
    assert not guvenlik.sifre_dogru("x", "bozuk-kayit")


def test_token_degistirilemez():
    t = guvenlik.token_uret(1, "AMIR")
    assert guvenlik.token_coz(t)["rol"] == "AMIR"
    govde, imza = t.split(".")
    sahte = guvenlik._b64(guvenlik.json.dumps({"id": 1, "rol": "MUDUR", "son": 9999999999}).encode())
    assert guvenlik.token_coz(f"{sahte}.{imza}") is None


def test_token_suresi_dolar(monkeypatch):
    t = guvenlik.token_uret(1, "AMIR")
    monkeypatch.setattr(time, "time", lambda: 10**12)
    assert guvenlik.token_coz(t) is None


# ---------- Alan doğrulama ----------

@pytest.mark.parametrize("alan, girdi, beklenen", [
    (Alan("Saat", "saat"), "7:00", "07:00"),
    (Alan("Saat", "saat"), "07:30:00", "07:30"),
    (Alan("Tarih", "tarih"), "2026-12-14", "2026-12-14"),
    (Alan("Sayı", "tamsayi"), " 15 ", 15),
    (Alan("Evet", "bool"), "on", 1),
    (Alan("Evet", "bool"), "", 0),
    (Alan("Metin"), "  Mk 100 ", "Mk 100"),
    (Alan("Metin"), "", None),
])
def test_deger_donustur(alan, girdi, beklenen):
    assert deger_donustur(alan, girdi) == beklenen


@pytest.mark.parametrize("alan, girdi, parca", [
    (Alan("Saat", "saat"), "25:00", "geçersiz"),
    (Alan("Saat", "saat"), "yedi", "geçersiz"),
    (Alan("Tarih", "tarih"), "14.12.2026", "geçersiz"),
    (Alan("Sayı", "tamsayi"), "on beş", "geçersiz"),
    (Alan("Sayı", "tamsayi"), "1.5", "geçersiz"),
    (Alan("Tür", "secim", secenekler=["PRES", "CNC"]), "LAZER", "PRES, CNC"),
    (Alan("Kod", uzunluk=5), "123456", "en fazla 5"),
    (Alan("Ad", zorunlu=True), "   ", "boş bırakılamaz"),
])
def test_deger_donustur_hatalari(alan, girdi, parca):
    from app.hatalar import VeriHatasi
    with pytest.raises(VeriHatasi) as e:
        deger_donustur(alan, girdi)
    assert parca in e.value.mesaj


def test_kismi_duzeltmede_zorunlu_alan_istenmez():
    assert donustur(TANIMLAR["makine"], {"tonaj": "200"}, tam=False) == {"tonaj": 200}


def test_her_tanimin_referansi_gecerli():
    for t in TANIMLAR.values():
        for ad, f in t.alanlar.items():
            if f.referans:
                hedef = TANIMLAR[f.referans[0]]
                assert f.referans[1] in hedef.alanlar, f"{t.ad}.{ad}"
