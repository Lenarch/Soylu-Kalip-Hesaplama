"""Masaüstü uygulamasının otomatik güncellemesi.

Güncelleme klasöründe surum.json ve kurulum dosyası durur:
{
  "surum": "1.2.0",
  "zorunlu": false,
  "notlar": "Raporlara bakım takvimi eklendi.",
  "dosya": "SoyluUretim-1.2.0-kurulum.exe",
  "sha256": "<dosyanın SHA-256 özeti>",
  "imza": "<Ed25519 imzası, base64>"
}
surum.json'u sürümü hazırlayan bilgisayarda backend/guncelleme_imzala.py üretir.

Güvenlik kuralı: ayarlar.ini [guncelleme] acik_anahtar yazılı değilse, surum.json'da imza yoksa,
imza tutmuyorsa ya da dosyanın özeti surum.json'dakiyle aynı değilse sunucu güncellemeyi
DAĞITMAZ (503). Masaüstü güncelleyicisi de kurmadan önce imzayı kendi içine gömülü açık
anahtarla ayrıca doğrulamak zorundadır (deploy/SUNUCU_KURULUMU.md, bölüm 7b). Sunucunun
kontrolü ek bir önlemdir; asıl güvence istemcinin kendi doğrulamasıdır.
"""
import hashlib
import json
import logging

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from .. import config
from ..guncelleme_imza import dogrula

r = APIRouter(prefix="/guncelleme", tags=["Güncelleme"])
log = logging.getLogger("soylu.guncelleme")
_ozet_onbellek: dict[tuple[str, float, int], str] = {}


def _sha256(yol) -> str:
    st = yol.stat()
    anahtar = (str(yol), st.st_mtime, st.st_size)
    if anahtar not in _ozet_onbellek:
        h = hashlib.sha256()
        with open(yol, "rb") as f:
            for parca in iter(lambda: f.read(1 << 20), b""):
                h.update(parca)
        _ozet_onbellek.clear()
        _ozet_onbellek[anahtar] = h.hexdigest()
    return _ozet_onbellek[anahtar]


def _reddet(sebep: str):
    log.warning("Güncelleme dağıtılmadı: %s", sebep)
    raise HTTPException(503, f"Güncelleme dağıtılamıyor: {sebep}")


def _bilgi() -> tuple[dict, object]:
    """Doğrulanmış sürüm bilgisi ve kurulum dosyasının yolu."""
    yol = config.GUNCELLEME_KLASORU / "surum.json"
    if not yol.exists():
        raise HTTPException(404, "Yayınlanmış bir sürüm yok.")
    try:
        b = json.loads(yol.read_text(encoding="utf-8-sig"))
    except ValueError:
        _reddet("surum.json okunamadı.")
    if not isinstance(b, dict) or not all(isinstance(b.get(k), str) and b.get(k) for k in ("surum", "dosya")):
        _reddet("surum.json eksik.")
    dosya = (config.GUNCELLEME_KLASORU / b["dosya"]).resolve()
    if dosya.parent != config.GUNCELLEME_KLASORU.resolve() or not dosya.is_file():
        raise HTTPException(404, "Kurulum dosyası bulunamadı.")
    if not config.GUNCELLEME_ACIK_ANAHTAR:
        _reddet("imza anahtarı ayarlanmamış (ayarlar.ini [guncelleme] acik_anahtar).")
    if not b.get("imza") or not b.get("sha256"):
        _reddet("paket imzasız.")
    if str(b["sha256"]).lower() != _sha256(dosya):
        _reddet("dosya, imzalanan dosyayla aynı değil.")
    if not dogrula(config.GUNCELLEME_ACIK_ANAHTAR, b["surum"], b["dosya"], b["sha256"], b["imza"]):
        _reddet("imza geçersiz.")
    return b, dosya


@r.get("/son")
def son():
    b, _ = _bilgi()
    return {k: b.get(k) for k in ("surum", "zorunlu", "notlar", "dosya", "sha256", "imza")} | {
        "indir": "/guncelleme/indir"}


@r.get("/indir")
def indir():
    _, dosya = _bilgi()
    return FileResponse(dosya, filename=dosya.name, media_type="application/octet-stream")
