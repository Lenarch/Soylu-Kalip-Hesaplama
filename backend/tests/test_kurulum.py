"""Sunucu kurulum dosyaları: db/kurulum_sqlexpress.sql ve deploy/ betikleri.

Burada SQL Server yok. Kurulum SQL'inin schema.sql ile aynı tanımları taşıdığı
ve SQL Server'ın toplu iş (GO) kurallarına uyduğu metin üzerinden denetlenir.
PowerShell betikleri Windows'ta ayrıştırılır, yedek temizleme kuralı sahte dosyalarla denenir.
"""
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from app import migrate

PROJE = Path(__file__).resolve().parents[2]
SEMA = (PROJE / "db" / "schema.sql").read_text(encoding="utf-8")
KURULUM_YOLU = PROJE / "db" / "kurulum_sqlexpress.sql"
KURULUM = KURULUM_YOLU.read_text(encoding="utf-8-sig")
DEPLOY = PROJE / "deploy"
POWERSHELL = shutil.which("powershell")


def _girintisiz(metin: str) -> str:
    return "\n".join(s.strip() for s in metin.splitlines() if s.strip())


def test_kurulum_dosyasi_bom_ile_kaydedilmis():
    # SSMS BOM'suz UTF-8'i ANSI sanıp Türkçe mesajları bozabiliyor.
    assert KURULUM_YOLU.read_bytes().startswith(b"\xef\xbb\xbf")


def test_tablolar_schema_ile_birebir_ayni():
    sema_tablolari = re.findall(r"(CREATE TABLE (\w+) \(.*?\n\);)", SEMA, re.S)
    assert len(sema_tablolari) == 14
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
    assert not re.search(r"\b(DROP|DELETE|TRUNCATE|INSERT\s+INTO|UPDATE\s+\w+\s+SET)\b", kod, re.I)


@pytest.mark.skipif(not POWERSHELL, reason="PowerShell yok")
@pytest.mark.parametrize("ad", ["gece_yedegi.ps1", "gorevleri_kur.ps1"])
def test_powershell_betikleri_ayristirilir(ad):
    yol = DEPLOY / ad
    assert yol.read_bytes().startswith(b"\xef\xbb\xbf")  # Windows PowerShell 5.1 Türkçe için BOM ister
    komut = ("$t=$null;$e=$null;[System.Management.Automation.Language.Parser]::ParseFile("
             f"'{yol}',[ref]$t,[ref]$e)|Out-Null; $e.Count")
    sonuc = subprocess.run([POWERSHELL, "-NoProfile", "-Command", komut], capture_output=True, text=True)
    assert sonuc.stdout.strip() == "0", sonuc.stdout + sonuc.stderr


@pytest.mark.skipif(not POWERSHELL, reason="PowerShell yok")
def test_yedek_temizleme_en_az_yedi_yedek_birakir(tmp_path):
    simdi = time.time()
    for i in range(12):  # 0, 7, 14 ... 77 gün önce
        p = tmp_path / f"SoyluUretim_{i:02d}.bak"
        p.write_text("x")
        os.utime(p, (simdi - i * 7 * 86400,) * 2)
    baska = tmp_path / "baska_dosya.bak"
    baska.write_text("x")
    os.utime(baska, (simdi - 400 * 86400,) * 2)
    komut = (
        f"$Klasor='{tmp_path}'; $Veritabani='SoyluUretim'; $enAzKalan=7; "
        f"$ast=[System.Management.Automation.Language.Parser]::ParseFile('{DEPLOY / 'gece_yedegi.ps1'}',[ref]$null,[ref]$null); "
        "$ast.FindAll({$args[0] -is [System.Management.Automation.Language.FunctionDefinitionAst]},$true)"
        " | ForEach-Object { . ([scriptblock]::Create($_.Extent.Text)) }; "
        "$SaklaGun=30; Temizle $Klasor | Out-Null; "
        "(Get-ChildItem $Klasor -Filter 'SoyluUretim_*.bak').Count; "
        "$SaklaGun=1; Temizle $Klasor | Out-Null; "
        "(Get-ChildItem $Klasor -Filter 'SoyluUretim_*.bak').Count"
    )
    sonuc = subprocess.run([POWERSHELL, "-NoProfile", "-Command", komut], capture_output=True, text=True)
    # Hep en yeni 7 yedek kalır, SaklaGun ne olursa olsun.
    assert sonuc.stdout.split() == ["7", "7"], sonuc.stdout + sonuc.stderr
    assert baska.exists()  # başka dosyalara dokunmaz
    kalan = sorted(p.name for p in tmp_path.glob("SoyluUretim_*.bak"))
    assert kalan == [f"SoyluUretim_{i:02d}.bak" for i in range(7)]


def test_sunucu_baslat_ayarlardaki_portu_kullanir():
    bat = (DEPLOY / "sunucu_baslat.bat").read_text(encoding="utf-8")
    assert "config.PORT" in bat and "app.main:app" in bat
    assert "\ntimeout " not in bat  # görev altında timeout çalışmaz
    assert "goto dongu" in bat


def test_sunucu_baslat_https_ayarini_kullanir():
    bat = (DEPLOY / "sunucu_baslat.bat").read_text(encoding="utf-8")
    assert "**config.ssl_ayarlari()" in bat
    ornek = (DEPLOY.parent / "backend" / "ayarlar.ini.ornek").read_text(encoding="utf-8")
    sunucu = ornek.split("[sunucu]")[1].split("[guncelleme]")[0]
    assert "sertifika =" in sunucu and "sertifika_anahtari =" in sunucu and "belgeler =" in sunucu


def test_guncelleme_imza_anahtari_ayar_ornegi_ve_notta():
    ornek = (DEPLOY.parent / "backend" / "ayarlar.ini.ornek").read_text(encoding="utf-8")
    assert "acik_anahtar =" in ornek.split("[guncelleme]")[1]
    notu = (DEPLOY / "SUNUCU_KURULUMU.md").read_text(encoding="utf-8")
    assert "## 7b." in notu and "gömülü" in notu and "Kurmadan önce" in notu
