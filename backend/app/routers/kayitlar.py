"""Vardiya kayıtları: amir ve müdür için listeleme, düzeltme, onay."""
from fastapi import APIRouter, Body, Depends, HTTPException, Query

from .. import kayit_servisi as ks
from ..db import Islem, get_db
from ..guvenlik import AMIR_MUDUR

r = APIRouter(prefix="/kayitlar", tags=["Vardiya kayıtları"])


@r.get("")
def liste(bas: str | None = None, bit: str | None = None, makine_kodu: str | None = None,
          sicil_no: str | None = None, onay_durumu: str | None = None,
          sonra_id: int | None = Query(None, ge=0, le=2_147_483_647, description="Sadece bu id'den yeni kayıtlar"),
          acik: bool = Query(False, description="Sadece kapatılmamış (açık) işler"),
          adet: int = Query(500, ge=1, le=5000), _: dict = Depends(AMIR_MUDUR), db: Islem = Depends(get_db)):
    kosul, p = [], []
    for sutun, deger, op in [("k.vardiya_tarih", bas, ">="), ("k.vardiya_tarih", bit, "<="),
                             ("k.makine_kodu", makine_kodu, "="), ("k.sicil_no", sicil_no, "="),
                             ("k.onay_durumu", onay_durumu, "="), ("k.id", sonra_id, ">")]:
        if deger not in (None, ""):
            kosul.append(f"{sutun} {op} ?")
            p.append(deger)
    if acik:
        kosul.append("k.kapanis_zamani IS NULL")
    where = f" WHERE {' AND '.join(kosul)}" if kosul else ""
    return db.sorgu(f"{ks.LISTE_SQL}{where} " + db.sinir("ORDER BY k.girilme_zamani DESC, k.id DESC", adet), p)


@r.get("/ozet")
def ozet(tarih: str, _: dict = Depends(AMIR_MUDUR), db: Islem = Depends(get_db)):
    """Bugün ekranının üstündeki sayılar."""
    return db.tek(
        "SELECT COUNT(*) AS kayit, "
        "COALESCE(SUM(CASE WHEN onay_durumu <> 'ONAYLANDI' THEN 1 ELSE 0 END), 0) AS onay_bekleyen, "
        "COALESCE(SUM(adet), 0) AS toplam_adet, COALESCE(SUM(toplam_durus), 0) AS toplam_durus "
        "FROM TblIsciVardiyaKayit WHERE vardiya_tarih = ?", [tarih])


@r.get("/uygun-parcalar")
def uygun_parcalar(makine_kodu: str, _: dict = Depends(AMIR_MUDUR), db: Islem = Depends(get_db)):
    """Kayıt düzeltmede önce makine seçilir; parça listesi bu uçtan, o makinede üretilebilenlerle gelir."""
    return ks.uygun_parcalar(db, makine_kodu)


@r.get("/{kayit_id}")
def tek(kayit_id: int, _: dict = Depends(AMIR_MUDUR), db: Islem = Depends(get_db)):
    kayit = ks.kayit_getir(db, kayit_id)
    if not kayit:
        raise HTTPException(404, "Kayıt bulunamadı.")
    return kayit


@r.put("/{kayit_id}")
def duzelt(kayit_id: int, veri: dict = Body(...), k: dict = Depends(AMIR_MUDUR),
           db: Islem = Depends(get_db)):
    return ks.amir_duzelt(db, kayit_id, veri, k["id"])


@r.post("/{kayit_id}/onayla")
def onayla(kayit_id: int, k: dict = Depends(AMIR_MUDUR), db: Islem = Depends(get_db)):
    return ks.onayla(db, kayit_id, k["id"])


@r.post("/onayla")
def toplu_onayla(idler: list[int] = Body(..., embed=True, max_length=5000), k: dict = Depends(AMIR_MUDUR),
                 db: Islem = Depends(get_db)):
    return [ks.onayla(db, i, k["id"]) for i in idler]


@r.get("/{kayit_id}/gecmis")
def gecmis(kayit_id: int, _: dict = Depends(AMIR_MUDUR), db: Islem = Depends(get_db)):
    return db.sorgu(
        "SELECT g.zaman, g.islem, g.eski_deger, g.yeni_deger, g.sicil_no, u.ad_soyad AS kullanici "
        "FROM TblIslemKaydi g LEFT JOIN TblKullanici u ON u.id = g.kullanici_id "
        "WHERE g.tablo = 'TblIsciVardiyaKayit' AND g.kayit_id = ? ORDER BY g.id", [kayit_id])
