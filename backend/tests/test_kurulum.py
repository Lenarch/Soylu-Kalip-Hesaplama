"""Veritabanı kurulum betiği: db/kurulum_sqlexpress.sql.

Burada SQL Server yok. Kurulum SQL'inin schema.sql ile aynı tanımları taşıdığı
ve SQL Server'ın toplu iş (GO) kurallarına uyduğu metin üzerinden denetlenir.
PowerShell betikleri Windows'ta ayrıştırılır, yedek temizleme kuralı sahte dosyalarla denenir.
"""
import re
import shutil
from pathlib import Path


from app import migrate

PROJE = Path(__file__).resolve().parents[2]
SEMA = (PROJE / "db" / "schema.sql").read_text(encoding="utf-8")
KURULUM_YOLU = PROJE / "db" / "kurulum_sqlexpress.sql"
KURULUM = KURULUM_YOLU.read_text(encoding="utf-8-sig")
POWERSHELL = shutil.which("powershell")


def _girintisiz(metin: str) -> str:
    return "\n".join(s.strip() for s in metin.splitlines() if s.strip())


def test_kurulum_dosyasi_bom_ile_kaydedilmis():
    # SSMS BOM'suz UTF-8'i ANSI sanıp Türkçe mesajları bozabiliyor.
    assert KURULUM_YOLU.read_bytes().startswith(b"\xef\xbb\xbf")


def test_tablolar_schema_ile_birebir_ayni():
    sema_tablolari = re.findall(r"(CREATE TABLE (\w+) \(.*?\n\);)", SEMA, re.S)
    assert len(sema_tablolari) == 18
    for blok, ad in sema_tablolari:
        assert f"IF OBJECT_ID(N'dbo.{ad}', N'U') IS NULL" in KURULUM, ad
        assert _girintisiz(blok) in _girintisiz(KURULUM), f"{ad} tanımı schema.sql'den farklı"


def test_tum_adli_nesneler_kurulumda_var():
    adlar = set(re.findall(r"CONSTRAINT (\w+)", SEMA))
    adlar |= set(re.findall(r"CREATE (?:UNIQUE )?INDEX (\w+)", SEMA))
    adlar |= set(re.findall(r"CREATE TRIGGER (\w+)", SEMA))
    assert "ck_kayit_parca" in adlar
    eksik = sorted(a for a in adlar if not re.search(rf"\b{a}\b", KURULUM))
    assert not eksik, eksik


def test_indeksler_ve_triggerlar_ayni():
    for ifade in re.findall(r"CREATE (?:UNIQUE )?INDEX [^;]*;", SEMA):
        assert ifade in KURULUM
    for govde in re.findall(r"CREATE TRIGGER (.*?\nEND;)", SEMA, re.S):
        assert "CREATE OR ALTER TRIGGER " + govde in KURULUM


def test_gecis_ck_kayit_parca_eski_veritabanina_eklenir():
    assert "sys.check_constraints" in KURULUM
    gecis = KURULUM.split("---------- 3) GEÇİŞ", 1)[1].split("\nGO", 1)[0]
    # Kurala uymayan kayıt varsa veri değiştirmeden durur, yoksa kısıtı güvenilir (WITH CHECK) ekler.
    assert "kapanis_zamani IS NOT NULL AND parca_kodu IS NULL" in gecis
    assert "RAISERROR" in gecis
    assert "WITH CHECK" in gecis and "ADD CONSTRAINT ck_kayit_parca" in gecis
    assert not re.search(r"\b(UPDATE|DELETE)\b", gecis.replace("SELECT * FROM", ""))


def test_toplu_is_kurallari():
    for parca in migrate.go_ile_bol(KURULUM):
        ifade = re.sub(r"/\*.*?\*/|--[^\n]*", "", parca, flags=re.S).strip()
        # CREATE TRIGGER toplu işin ilk ifadesi olmalı
        if "TRIGGER" in ifade:
            assert ifade.startswith("CREATE OR ALTER TRIGGER"), ifade[:80]
            assert ifade.count("CREATE OR ALTER TRIGGER") == 1
        # Veritabanı oluşturan toplu işte tablo oluşturulmamalı (USE henüz geçmedi)
        if "CREATE DATABASE" in ifade:
            assert "CREATE TABLE" not in ifade
    assert re.search(r"USE SoyluUretim;\s*GO", KURULUM)
    assert KURULUM.index("USE SoyluUretim;") < KURULUM.index("CREATE TABLE")


def test_kurulum_veri_silmez_ornek_veri_eklemez():
    kod = re.sub(r"/\*.*?\*/|--[^\n]*", "", KURULUM, flags=re.S)
    # Tek istisna: eski ck_kayit_parca kuralı kaldırılıp yeni hâliyle eklenir (veri silinmez)
    assert kod.count("DROP CONSTRAINT ck_kayit_parca") == 1
    kod = kod.replace("DROP CONSTRAINT ck_kayit_parca", "")
    # Hesaplanan sütun: formülü değişince aynı işlemde yeniden eklenir (içinde girilmiş veri yok)
    assert kod.count("DROP COLUMN toplam_durus") == 1
    kod = kod.replace("DROP COLUMN toplam_durus", "")
    # Duruş sebeplerinin ilk listesi örnek veri değil; yalnız liste boşken eklenir
    ilk_liste = "IF NOT EXISTS (SELECT 1 FROM TblDurusSebebi)\n    INSERT INTO TblDurusSebebi"
    assert kod.replace("\r\n", "\n").count(ilk_liste) == 1
    kod = kod.replace("\r\n", "\n").replace(ilk_liste, "")
    assert not re.search(r"\b(DROP|DELETE|TRUNCATE|INSERT\s+INTO|UPDATE\s+\w+\s+SET)\b", kod, re.I)


def test_her_kuralin_turkce_mesaji_var():
    """Veritabanına yeni kural eklenince kullanıcı "Girilen değerlerden biri geçersiz." gibi belirsiz bir yazı görmesin."""
    from app import hatalar
    adlar = set(re.findall(r"(?:CONSTRAINT|UNIQUE INDEX)\s+(\w+)", SEMA))
    ic = {"uq_makine_id_turu", "pk_kayit_durus"}      # kullanıcının girdiği bir değerle bozulamaz
    assert adlar - set(hatalar.KISITLAR) == ic


def test_kurulum_oturum_ayarlarini_kendisi_acar():
    """sqlcmd QUOTED_IDENTIFIER'ı kapalı başlatır; ayar verilmeyince 18 tablonun 10'u kuruluyordu."""
    bas = KURULUM[:KURULUM.index("CREATE TABLE")]
    for ayar in ("QUOTED_IDENTIFIER", "ANSI_NULLS", "ANSI_PADDING", "ANSI_WARNINGS", "ARITHABORT", "CONCAT_NULL_YIELDS_NULL"):
        assert re.search(rf"^SET {ayar} ON;", bas, re.M), ayar


