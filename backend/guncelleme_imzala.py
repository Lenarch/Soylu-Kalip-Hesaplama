"""Masaüstü güncelleme paketini imzalar ve surum.json'u yazar.

SUNUCUDA DEĞİL, sürümü hazırlayan bilgisayarda çalıştırılır. Özel anahtar o bilgisayardan
çıkmaz (sunucuya, e-postaya, OneDrive'a, USB'ye kopyalanmaz).

1) Bir kez, anahtar üret:
     python guncelleme_imzala.py anahtar-uret C:\\GizliAnahtarlar\\guncelleme_ozel.key
   Ekrana yazılan AÇIK anahtarı:
     - sunucuda ayarlar.ini [guncelleme] acik_anahtar = ... satırına,
     - masaüstü uygulamasının koduna (güncelleyicinin gömülü açık anahtarı) yaz.
2) Her sürümde imzala:
     python guncelleme_imzala.py imzala C:\\GizliAnahtarlar\\guncelleme_ozel.key ^
         dist\\SoyluUretim-1.2.0-kurulum.exe 1.2.0 --notlar "..." [--zorunlu]
   Kurulum dosyasının yanına surum.json yazılır; ikisini sunucunun guncellemeler klasörüne kopyala.
"""
import argparse
import base64
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from app.guncelleme_imza import imza_metni  # noqa: E402


def anahtar_uret(yol: Path) -> str:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    if yol.exists():
        raise SystemExit(f"{yol} zaten var; üzerine yazılmaz (eski sürümler o anahtarla imzalı).")
    ozel = Ed25519PrivateKey.generate()
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_bytes(ozel.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                       serialization.NoEncryption()))
    acik = ozel.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(acik).decode()


def imzala(anahtar_yolu: Path, kurulum: Path, surum: str, notlar: str = "", zorunlu: bool = False) -> Path:
    from cryptography.hazmat.primitives import serialization
    ozel = serialization.load_pem_private_key(anahtar_yolu.read_bytes(), password=None)
    sha = hashlib.sha256(kurulum.read_bytes()).hexdigest()
    imza = base64.b64encode(ozel.sign(imza_metni(surum, kurulum.name, sha))).decode()
    hedef = kurulum.parent / "surum.json"
    hedef.write_text(json.dumps({"surum": surum, "zorunlu": zorunlu, "notlar": notlar, "dosya": kurulum.name,
                                 "sha256": sha, "imza": imza}, ensure_ascii=False, indent=2), encoding="utf-8")
    return hedef


def main(argv=None):
    p = argparse.ArgumentParser(description="Güncelleme paketini imzalar.")
    alt = p.add_subparsers(dest="komut", required=True)
    a = alt.add_parser("anahtar-uret")
    a.add_argument("ozel_anahtar", type=Path)
    i = alt.add_parser("imzala")
    i.add_argument("ozel_anahtar", type=Path)
    i.add_argument("kurulum", type=Path)
    i.add_argument("surum")
    i.add_argument("--notlar", default="")
    i.add_argument("--zorunlu", action="store_true")
    g = p.parse_args(argv)
    if g.komut == "anahtar-uret":
        print("Açık anahtar (sunucu ayarlar.ini ve masaüstü uygulamasına yaz):")
        print(anahtar_uret(g.ozel_anahtar))
        print(f"Özel anahtar: {g.ozel_anahtar}  (bu bilgisayardan çıkarma, yedeğini güvenli yerde tut)")
    else:
        print(f"Yazıldı: {imzala(g.ozel_anahtar, g.kurulum, g.surum, g.notlar, g.zorunlu)}")


if __name__ == "__main__":
    sys.exit(main())
