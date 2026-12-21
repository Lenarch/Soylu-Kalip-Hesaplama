"""Deneme modu: SQL Server olmadan, örnek veriyle API'yi ve işçi sayfasını açar.

Kullanım:  python demo.py
Her çalıştırmada demo.db sıfırdan kurulur. Gerçek veriye dokunmaz.
Amir/müdür girişi:  mudur / demo123   ve   amir / demo123
"""
import datetime as dt
import os
import re
import secrets
import sqlite3
import threading
import webbrowser
from pathlib import Path

BURASI = Path(__file__).resolve().parent
DB = BURASI / "demo.db"
PORT = int(os.environ.get("SOYLU_PORT", "8000"))


def kur() -> None:
    if DB.exists():
        DB.unlink()
    con = sqlite3.connect(DB)
    con.executescript((BURASI / "tests" / "schema_sqlite.sql").read_text(encoding="utf-8"))
    con.executescript(re.sub(r"\bN'", "'", (BURASI.parent / "db" / "seed.sql").read_text(encoding="utf-8")))
    bugun = dt.date.today().isoformat()
    # Formda atama önceden seçili gelsin diye bugüne de atama ekle
    con.execute("UPDATE TblVardiyaAtama SET tarih = ?", (bugun,))
    con.execute("UPDATE TblIsciVardiyaKayit SET vardiya_tarih = ?", (bugun,))
    con.commit()
    con.close()


def main() -> None:
    kur()
    os.environ["SOYLU_DB"] = f"sqlite:///{DB}"
    # Her çalıştırmada rastgele imza anahtarı: demo token'ı gerçek sunucuda asla geçmez
    # (sunucuda SOYLU_GIZLI tanımlı olsa bile onu kullanmaz).
    os.environ["SOYLU_GIZLI"] = secrets.token_hex(32)
    os.environ["SOYLU_BELGELER"] = "acik"   # demoda API belgesi açık (üretimde kapalı)
    os.environ.setdefault("SOYLU_GUNCELLEME", str(BURASI / "demo_guncellemeler"))

    from app.db import vt
    from app.guvenlik import sifre_ozeti
    with vt.islem() as db:
        for ad, rol in [("mudur", "MUDUR"), ("amir", "AMIR")]:
            db.ekle("TblKullanici", {"kullanici_adi": ad, "ad_soyad": ad.title(), "rol": rol,
                                     "sifre_ozeti": sifre_ozeti("demo123")})

    import uvicorn
    adres = f"http://localhost:{PORT}"
    print(f"\n  İşçi sayfası : {adres}/   (sicil: 00123, 00101 ya da 00150)")
    print(f"  API belgesi  : {adres}/docs   (giriş: mudur / demo123)")
    print("  Kapatmak için bu pencerede Ctrl+C.\n")
    threading.Timer(1.5, lambda: webbrowser.open(adres + "/")).start()
    uvicorn.run("app.main:app", host="0.0.0.0", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
