"""İlk müdür hesabını (ya da herhangi bir amir/müdür hesabını) oluşturur.

Kullanım:  python kullanici_ekle.py
Sonraki hesaplar masaüstü uygulamasından açılabilir.
"""
import getpass
import re
import sys

from app.db import vt
from app.guvenlik import sifre_ozeti
from app.hatalar import GeciciHata, VeriHatasi


def _veritabani() -> str:
    if vt.lehce == "sqlite":
        return vt.yol
    m = re.search(r"(?:^|;)\s*DATABASE\s*=\s*\{?([^;}]+)", vt.cs, re.I)
    return m.group(1).strip() if m else "?"


def main() -> None:
    print("Veritabanı:", _veritabani())     # ayarlar.ini unutulursa hesap deneme veritabanına açılır; görünsün
    kullanici_adi = input("Kullanıcı adı: ").strip()
    ad_soyad = input("Ad soyad: ").strip()
    if not kullanici_adi or not ad_soyad:
        sys.exit("Kullanıcı adı ve ad soyad boş bırakılamaz.")
    rol = input("Rol (AMIR / MUDUR): ").strip().upper()
    if rol not in ("AMIR", "MUDUR"):
        sys.exit("Rol AMIR ya da MUDUR olmalı.")
    sifre = getpass.getpass("Şifre (en az 6 karakter): ")
    if len(sifre) < 6 or sifre != getpass.getpass("Şifre tekrar: "):
        sys.exit("Şifreler uyuşmuyor ya da çok kısa.")
    try:
        with vt.islem() as db:
            yeni_id = db.ekle("TblKullanici", {"kullanici_adi": kullanici_adi, "ad_soyad": ad_soyad,
                                                "rol": rol, "sifre_ozeti": sifre_ozeti(sifre)})
    except VeriHatasi as e:
        sys.exit(f"Hesap oluşturulmadı: {e.mesaj}")
    except UnicodeEncodeError:
        sys.exit("Hesap oluşturulmadı: metinde geçersiz bir karakter var.")
    except GeciciHata:
        sys.exit("Hesap oluşturulmadı: veritabanına bağlanılamadı. SQL Server çalışıyor mu, ayarlar.ini'deki DATABASE doğru mu?")
    print(f"Hesap oluşturuldu (id {yeni_id}).")


if __name__ == "__main__":
    from app import konsol
    konsol.hazirla()
    main()
