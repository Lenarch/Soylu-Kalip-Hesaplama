"""Masaüstü güncelleme paketlerinin imzası (Ed25519).

İmzalanan metin sürümü, dosya adını ve dosyanın SHA-256 özetini birlikte bağlar:
    "soylu-guncelleme-v1\\n<surum>\\n<dosya>\\n<sha256>"
Böylece imza başka bir dosyaya ya da başka bir sürüme taşınamaz.

Özel anahtar sadece sürümü hazırlayan bilgisayarda durur (guncelleme_imzala.py).
Sunucu ve masaüstü uygulaması yalnızca açık anahtarı bilir; açık anahtarla imza üretilemez.
"""
import base64
import binascii

ON_EK = "soylu-guncelleme-v1"


def imza_metni(surum: str, dosya: str, sha256: str) -> bytes:
    return f"{ON_EK}\n{surum}\n{dosya}\n{sha256.lower()}".encode("utf-8")


def acik_anahtar_yukle(metin: str):
    """Base64 ile yazılmış 32 baytlık Ed25519 açık anahtarı. Geçersizse ValueError."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        ham = base64.b64decode(metin.strip(), validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("Açık anahtar base64 değil.") from None
    if len(ham) != 32:
        raise ValueError("Açık anahtar 32 bayt olmalı (Ed25519).")
    return Ed25519PublicKey.from_public_bytes(ham)


def dogrula(acik_anahtar: str, surum: str, dosya: str, sha256: str, imza: str) -> bool:
    from cryptography.exceptions import InvalidSignature
    try:
        anahtar = acik_anahtar_yukle(acik_anahtar)
        anahtar.verify(base64.b64decode(str(imza), validate=True), imza_metni(str(surum), str(dosya), str(sha256)))
        return True
    except (ValueError, binascii.Error, InvalidSignature, TypeError):
        return False
