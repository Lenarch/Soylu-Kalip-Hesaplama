"""Günlük vardiya ataması (amir). Makine seçilir; pres mi CNC mi, API kendisi ayırır."""
from fastapi import APIRouter, Body, Depends, HTTPException

from .. import islem_kaydi
from ..db import Islem, get_db
from ..guvenlik import AMIR_MUDUR
from ..hatalar import VeriHatasi
from ..tablolar import Alan, deger_donustur

r = APIRouter(prefix="/atama", tags=["Vardiya atama"])

_SQL = (
    "SELECT a.id, a.tarih, a.vardiya_id, v.sistem, v.sira, v.baslangic, v.bitis, "
    "a.isci_id, i.ad AS isci_ad, i.SicilNo AS sicil_no, "
    "COALESCE(a.pres_id, a.cnc_id) AS makine_id, m.makine_kodu, m.makine_turu "
    "FROM TblVardiyaAtama a "
    "JOIN TblVardiya v ON v.id = a.vardiya_id "
    "JOIN TblIsci i ON i.id = a.isci_id "
    "JOIN TblMakine m ON m.id = COALESCE(a.pres_id, a.cnc_id)"
)


@r.get("")
def liste(tarih: str, _: dict = Depends(AMIR_MUDUR), db: Islem = Depends(get_db)):
    return db.sorgu(f"{_SQL} WHERE a.tarih = ? ORDER BY v.sistem DESC, v.sira, m.makine_kodu", [tarih])


@r.get("/uygun-isciler")
def uygun_isciler(makine_id: int, _: dict = Depends(AMIR_MUDUR), db: Islem = Depends(get_db)):
    """Seçilen makineye atanabilecek aktif işçiler (prese: yetkisi olanlar)."""
    m = db.tek("SELECT makine_turu FROM TblMakine WHERE id = ?", [makine_id])
    if not m:
        raise HTTPException(404, "Makine bulunamadı.")
    if m["makine_turu"] == "PRES":
        return db.sorgu(
            "SELECT i.id, i.ad, i.SicilNo AS sicil_no, i.usta_mi FROM TblIsci i "
            "JOIN TblIsciPres y ON y.isci_id = i.id WHERE y.pres_id = ? AND i.aktif = 1 ORDER BY i.ad",
            [makine_id])
    return db.sorgu("SELECT id, ad, SicilNo AS sicil_no, usta_mi FROM TblIsci "
                    "WHERE operator_turu = 'CNC' AND aktif = 1 ORDER BY ad")


@r.post("", status_code=201)
def ekle(tarih: str = Body(...), vardiya_id: int = Body(...), isci_id: int = Body(...),
         makine_id: int = Body(...), k: dict = Depends(AMIR_MUDUR), db: Islem = Depends(get_db)):
    tarih = deger_donustur(Alan("Tarih", "tarih", True), tarih)
    m = db.tek("SELECT makine_turu, makine_kodu FROM TblMakine WHERE id = ?", [makine_id])
    if not m:
        raise VeriHatasi("Makine bulunamadı.")
    if m["makine_turu"] == "PRES" and not db.tek(
            "SELECT id FROM TblIsciPres WHERE isci_id = ? AND pres_id = ?", [isci_id, makine_id]):
        raise VeriHatasi(f"Bu işçinin {m['makine_kodu']} presini kullanma yetkisi yok.")
    veri = {"tarih": tarih, "vardiya_id": vardiya_id, "isci_id": isci_id,
            ("pres_id" if m["makine_turu"] == "PRES" else "cnc_id"): makine_id}
    yeni_id = db.ekle("TblVardiyaAtama", veri)
    islem_kaydi.yaz(db, "TblVardiyaAtama", yeni_id, "EKLE", yeni=veri, kullanici_id=k["id"])
    return db.tek(f"{_SQL} WHERE a.id = ?", [yeni_id])


@r.delete("/{atama_id}", status_code=204)
def sil(atama_id: int, k: dict = Depends(AMIR_MUDUR), db: Islem = Depends(get_db)):
    eski = db.tek(f"{_SQL} WHERE a.id = ?", [atama_id])
    if not eski:
        raise HTTPException(404, "Atama bulunamadı.")
    db.calistir("DELETE FROM TblVardiyaAtama WHERE id = ?", [atama_id])
    islem_kaydi.yaz(db, "TblVardiyaAtama", atama_id, "SIL", eski=eski, kullanici_id=k["id"])
