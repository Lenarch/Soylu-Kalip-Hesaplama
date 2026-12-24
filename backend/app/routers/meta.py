"""Masaüstü uygulamasının ekranlarını kurmak için gereken tarifler."""
from fastapi import APIRouter, Depends

from .. import API_SURUMU
from ..db import DB, Islem
from ..durus import sebepler
from ..guvenlik import AMIR_MUDUR
from ..tablolar import OPERATOR_TURLERI, TANIMLAR
from .atama import EN_AZ_USTA

r = APIRouter(tags=["Meta"])


@r.get("/meta", dependencies=[Depends(AMIR_MUDUR)])
def meta(db: Islem = DB):
    return {
        "api_surumu": API_SURUMU,
        "durus_sebepleri": sebepler(db),
        "operator_turleri": OPERATOR_TURLERI,
        "makine_turleri": ["PRES", "CNC"],
        "onay_durumlari": ["BEKLIYOR", "ONAYLANDI", "DUZELTILDI"],
        "en_az_usta": EN_AZ_USTA,           # her vardiyada en az bu kadar usta (yalnız uyarı)
        "tanimlar": [t.meta() for t in TANIMLAR.values()],
    }


@r.get("/saglik")
def saglik():
    return {"durum": "calisiyor"}
