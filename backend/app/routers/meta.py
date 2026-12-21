"""Masaüstü uygulamasının ekranlarını kurmak için gereken tarifler."""
from fastapi import APIRouter

from .. import API_SURUMU
from ..durus import DURUS_SEBEPLERI
from ..tablolar import OPERATOR_TURLERI, TANIMLAR

r = APIRouter(tags=["Meta"])


@r.get("/meta")
def meta():
    return {
        "api_surumu": API_SURUMU,
        "durus_sebepleri": [{"ad": a, "etiket": e} for a, e in DURUS_SEBEPLERI],
        "operator_turleri": OPERATOR_TURLERI,
        "makine_turleri": ["PRES", "CNC"],
        "onay_durumlari": ["BEKLIYOR", "ONAYLANDI", "DUZELTILDI"],
        "tanimlar": [t.meta() for t in TANIMLAR.values()],
    }


@r.get("/saglik")
def saglik():
    return {"durum": "calisiyor", "api_surumu": API_SURUMU}
