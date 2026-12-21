"""HTTPS için sunucu sertifikası üretir (kendinden imzalı, fabrika iç ağı için).

Kullanım (sunucuda, backend klasöründe):
    .venv\\Scripts\\python sertifika_olustur.py 192.168.1.50
Birden çok IP ya da ad yazılabilir. Bilgisayar adı, localhost ve 127.0.0.1 kendiliğinden eklenir.

Üretilen dosyalar (backend\\sertifika\\):
    sunucu.key  özel anahtar: SADECE sunucuda kalır, kimseye verilmez
    sunucu.crt  sunucunun kullandığı sertifika (ayarlar.ini'ye yazılır)
    sunucu.cer  aynı sertifika, Windows'a / tabletlere "güvenilir" diye yüklemek için

Var olan anahtarın üzerine yazmaz (--yenile ile yazar). Ayrıntı: deploy/SUNUCU_KURULUMU.md, bölüm 9.
"""
import argparse
import datetime as dt
import ipaddress
import socket
import sys
from pathlib import Path

KLASOR = Path(__file__).resolve().parent / "sertifika"
GECERLILIK_GUN = 5 * 365


def _ad_mi_ip_mi(deger: str):
    from cryptography import x509
    try:
        return x509.IPAddress(ipaddress.ip_address(deger))
    except ValueError:
        return x509.DNSName(deger)


def olustur(adresler: list[str], klasor: Path = KLASOR, yenile: bool = False) -> Path:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    anahtar_yolu = klasor / "sunucu.key"
    if anahtar_yolu.exists() and not yenile:
        raise SystemExit(f"{anahtar_yolu} zaten var. Yenilemek için --yenile ekle.")
    klasor.mkdir(parents=True, exist_ok=True)

    adlar = list(dict.fromkeys([*adresler, socket.gethostname(), "localhost", "127.0.0.1"]))
    anahtar = ec.generate_private_key(ec.SECP256R1())
    ad = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, adlar[0]),
                    x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Soylu Kalip Uretim")])
    simdi = dt.datetime.now(dt.timezone.utc)
    sertifika = (
        x509.CertificateBuilder()
        .subject_name(ad).issuer_name(ad)
        .public_key(anahtar.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(simdi - dt.timedelta(minutes=5))
        .not_valid_after(simdi + dt.timedelta(days=GECERLILIK_GUN))
        .add_extension(x509.SubjectAlternativeName([_ad_mi_ip_mi(a) for a in adlar]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .sign(anahtar, hashes.SHA256())
    )
    anahtar_yolu.write_bytes(anahtar.private_bytes(serialization.Encoding.PEM,
                                                   serialization.PrivateFormat.PKCS8,
                                                   serialization.NoEncryption()))
    (klasor / "sunucu.crt").write_bytes(sertifika.public_bytes(serialization.Encoding.PEM))
    (klasor / "sunucu.cer").write_bytes(sertifika.public_bytes(serialization.Encoding.DER))
    return klasor


def main(argv=None):
    p = argparse.ArgumentParser(description="HTTPS sunucu sertifikası üretir.")
    p.add_argument("adresler", nargs="+", help="Sunucunun IP adres(ler)i ya da adı, ör. 192.168.1.50")
    p.add_argument("--yenile", action="store_true", help="Var olan anahtarın üzerine yaz")
    a = p.parse_args(argv)
    k = olustur(a.adresler, yenile=a.yenile)
    print(f"Hazır: {k}\\sunucu.crt, sunucu.key, sunucu.cer")
    print("ayarlar.ini [sunucu] bölümüne ekle:")
    print(f"  sertifika = {k / 'sunucu.crt'}")
    print(f"  sertifika_anahtari = {k / 'sunucu.key'}")
    print("Sonra sunucu.cer dosyasını amir/müdür bilgisayarlarına ve tabletlere yükle (kurulum notu, bölüm 9).")


if __name__ == "__main__":
    sys.exit(main())
