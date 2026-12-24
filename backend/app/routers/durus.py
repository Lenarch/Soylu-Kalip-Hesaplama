"""Duruş sebepleri listesi: vardiya amiri ve müdür ekler, düzenler, kaldırır. Silme yoktur; eski kayıtlarda okunsun diye
sebep yalnız listeden kaldırılır."""
from fastapi import APIRouter, Body, Depends, HTTPException

from .. import durus, islem_kaydi
from ..db import Islem, DB
from ..guvenlik import AMIR_MUDUR
from ..hatalar import VeriHatasi
from ..tablolar import Alan, Tanim, ad_anahtari, degisen, donustur

r = APIRouter(prefix="/durus-sebepleri", tags=["Duruş sebepleri"])
SEBEP = Tanim("durus_sebebi", "TblDurusSebebi", "Duruş sebepleri", {
    "ad": Alan("Sebep", zorunlu=True, uzunluk=60),
    "kaynak": Alan("Kaynak", "secim", True, secenekler=list(durus.KAYNAKLAR)),
    "makine_id": Alan("Makine", "referans"),
    "kalip_id": Alan("Kalıp", "referans"),
    "aktif": Alan("Açık", "bool"),
})


def _kontrol(db: Islem, s: dict, kayit_id: int | None = None) -> None:
    makine = kalip = None
    if s["makine_id"] is not None:
        makine = db.tek("SELECT makine_kodu FROM TblMakine WHERE id = ?", [s["makine_id"]])
        if not makine:
            raise VeriHatasi("Seçilen makine kayıtlı değil.")
    if s["kalip_id"] is not None:
        kalip = db.tek("SELECT referans_id FROM TblKalip WHERE id = ?", [s["kalip_id"]])
        if not kalip:
            raise VeriHatasi("Seçilen kalıp kayıtlı değil.")
    if makine and kalip and not db.tek("SELECT id FROM TblKalipPres WHERE kalip_id = ? AND pres_id = ?", [s["kalip_id"], s["makine_id"]]):
        raise VeriHatasi(f"{kalip['referans_id']} kalıbı {makine['makine_kodu']} makinesine takılamaz; bu sebep hiç görünmezdi.")
    for x in db.sorgu("SELECT id, ad, aktif, makine_id, kalip_id FROM TblDurusSebebi"):
        if x["id"] != kayit_id and ad_anahtari(x["ad"]) == ad_anahtari(s["ad"]) and \
                (x["makine_id"], x["kalip_id"]) == (s["makine_id"], s["kalip_id"]):
            raise VeriHatasi(f"\"{x['ad']}\" sebebi zaten var" + ("." if x["aktif"] else "; kaldırılmış, listeden yeniden açabilirsin."))


def _tek(db: Islem, kayit_id: int) -> dict:
    return next(s for s in durus.sebepler(db) if s["id"] == kayit_id)


@r.get("")
def liste(makine_kodu: str | None = None, _: dict = Depends(AMIR_MUDUR), db: Islem = DB):
    """makine_kodu verilirse her sebepte "uygun": o makinedeki işe yazılabilir mi."""
    return durus.makinede(db, makine_kodu, yalniz_takili=False) if makine_kodu else durus.sebepler(db)


@r.post("", status_code=201)
def ekle(veri: dict = Body(...), k: dict = Depends(AMIR_MUDUR), db: Islem = DB):
    temiz = {"makine_id": None, "kalip_id": None, "aktif": 1, **donustur(SEBEP, veri, tam=True)}
    db.sira("durus_sebebi")     # aynı anda iki kişi aynı sebebi ekleyemesin
    _kontrol(db, temiz)
    yeni_id = db.ekle(SEBEP.tablo, temiz)
    islem_kaydi.yaz(db, SEBEP.tablo, yeni_id, "EKLE", yeni=temiz, kullanici_id=k["id"])
    return _tek(db, yeni_id)


@r.put("/{kayit_id}")
def duzelt(kayit_id: int, veri: dict = Body(...), k: dict = Depends(AMIR_MUDUR), db: Islem = DB):
    db.sira("durus_sebebi")
    eski = db.tek("SELECT id, ad, kaynak, makine_id, kalip_id, aktif, sutun FROM TblDurusSebebi WHERE id = ?", [kayit_id])
    if not eski:
        raise HTTPException(404, "Duruş sebebi bulunamadı.")
    if eski["sutun"] == durus.DIGER:
        raise VeriHatasi("\"Diğer\" değiştirilemez: listede olmayan olaylar için her zaman açık kalır.")
    e, y = islem_kaydi.fark(eski, donustur(SEBEP, degisen(SEBEP, veri, eski), tam=False))
    if y:
        _kontrol(db, {**eski, **y}, kayit_id)
        db.guncelle(SEBEP.tablo, kayit_id, y)
        islem_kaydi.yaz(db, SEBEP.tablo, kayit_id, "DUZELT", e, y, kullanici_id=k["id"])
    return _tek(db, kayit_id)
