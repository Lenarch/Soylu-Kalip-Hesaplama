"""İlk müdür hesabını (ya da herhangi bir amir/müdür hesabını) oluşturur.

Kullanım:  python kullanici_ekle.py
Sonraki hesaplar masaüstü uygulamasından açılabilir.
"""
import getpass
import sys

from app.db import vt
from app.guvenlik import sifre_ozeti


def main() -> None:
    kullanici_adi = input("Kullanıcı adı: ").strip()
    ad_soyad = input("Ad soyad: ").strip()
    rol = input("Rol (AMIR / MUDUR): ").strip().upper()
    if rol not in ("AMIR", "MUDUR"):
        sys.exit("Rol AMIR ya da MUDUR olmalı.")
    sifre = getpass.getpass("Şifre (en az 6 karakter): ")
    if len(sifre) < 6 or sifre != getpass.getpass("Şifre tekrar: "):
        sys.exit("Şifreler uyuşmuyor ya da çok kısa.")
    with vt.islem() as db:
        yeni_id = db.ekle("TblKullanici", {"kullanici_adi": kullanici_adi, "ad_soyad": ad_soyad,
                                            "rol": rol, "sifre_ozeti": sifre_ozeti(sifre)})
    print(f"Hesap oluşturuldu (id {yeni_id}).")


if __name__ == "__main__":
    main()
