"""SQL Server veritabanını kurar ya da günceller: db/kurulum_sqlexpress.sql'i SSMS olmadan çalıştırır.

Kullanım:
    python veritabani_kur.py                    ayarlardaki veritabanı (varsayılan: soylu_test)
    python veritabani_kur.py --ornek            + örnek veri ve mudur / amir hesapları (şifre: demo123)

Tekrar çalıştırmak zararsızdır; var olan veri silinmez. Örnek veri yalnız adı "soylu_test" ile başlayan,
boş bir deneme veritabanına eklenir.
"""
import argparse
import re

from app import config
from app.db import Veritabani
from app.migrate import go_ile_bol

DB_KLASORU = config.PROJE_DIR / "db"
DOSYADAKI_AD = "SoyluUretim"


def veritabani_adi(baglanti: str) -> str:
    m = re.search(r"(?:^|;)\s*DATABASE\s*=\s*\{?([^;}]+)", baglanti, re.I)
    ad = m.group(1).strip() if m else ""
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,100}", ad):
        raise SystemExit(f"Bağlantıda geçerli bir DATABASE adı yok: {ad!r}")
    return ad


def _calistir(cur, sql: str) -> list[str]:
    """Bir toplu işi sonuna kadar yürütür (RAISERROR sonraki sonuç kümesinde de gelebilir); PRINT mesajlarını döner."""
    cur.execute(sql)
    mesajlar = [m[1] for m in (cur.messages or [])]
    while cur.nextset():
        mesajlar += [m[1] for m in (cur.messages or [])]
    return [re.sub(r"^(\[[^\]]*\])+", "", m) for m in mesajlar]


def kur(baglanti: str, yaz=print) -> None:
    import pyodbc
    ad = veritabani_adi(baglanti)
    metin = (DB_KLASORU / "kurulum_sqlexpress.sql").read_text(encoding="utf-8-sig")
    metin = re.sub(rf"\b{DOSYADAKI_AD}\b", ad, metin)
    ana = re.sub(r"((?:^|;)\s*DATABASE\s*=\s*)\{?[^;}]+\}?", r"\1master", baglanti, flags=re.I)
    con = pyodbc.connect(ana, autocommit=True)   # CREATE DATABASE işlem (transaction) içinde çalışmaz
    try:
        cur = con.cursor()
        for parca in go_ile_bol(metin):
            for m in _calistir(cur, parca):
                yaz(m)
    finally:
        con.close()


def ornek_veri(baglanti: str, sifre: str = "demo123") -> bool:
    """Boş deneme veritabanına örnek veri ekler. Doluysa dokunmaz (False)."""
    from app.guvenlik import sifre_ozeti
    if not veritabani_adi(baglanti).startswith("soylu_test"):
        raise SystemExit("Örnek veri yalnız adı soylu_test ile başlayan deneme veritabanına eklenir.")
    with Veritabani(baglanti).islem() as db:
        if db.tek("SELECT COUNT(*) AS n FROM TblMakine")["n"]:
            return False
        _calistir(db.con.cursor(), (DB_KLASORU / "seed.sql").read_text(encoding="utf-8"))
        for ad, rol in [("mudur", "MUDUR"), ("amir", "AMIR")]:
            db.ekle("TblKullanici", {"kullanici_adi": ad, "ad_soyad": ad.title(), "rol": rol, "sifre_ozeti": sifre_ozeti(sifre)})
    return True


def main() -> None:
    a = argparse.ArgumentParser(description="SQL Server veritabanını kurar / günceller.")
    a.add_argument("--ornek", action="store_true", help="örnek veri ve deneme hesapları ekle (yalnız soylu_test…)")
    s = a.parse_args()
    if config.DB_BAGLANTI.startswith("sqlite"):
        raise SystemExit("Ayarlardaki veritabanı SQLite; bu araç SQL Server içindir.")
    print("Veritabanı:", veritabani_adi(config.DB_BAGLANTI))
    kur(config.DB_BAGLANTI)
    if s.ornek:
        print("Örnek veri eklendi." if ornek_veri(config.DB_BAGLANTI) else "Veritabanı boş değil; örnek veri eklenmedi.")


if __name__ == "__main__":
    from app import konsol
    konsol.hazirla()
    main()
