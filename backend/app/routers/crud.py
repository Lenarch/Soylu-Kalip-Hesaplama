"""tablolar.TANIMLAR'daki her tablo için otomatik uç noktalar.

GET    <url>          liste (referanslar için <alan>_ad sütunuyla)
GET    <url>/{id}     tek kayıt
POST   <url>          ekle          (Tanim.yazabilen: amir ve müdür)
PUT    <url>/{id}     düzelt        (aynı)
DELETE <url>/{id}     sil           (aynı)

Ek: PUT /tanimlar/makine/{id}/tek-acik-is  (amir ve müdür) makinede aynı anda tek açık iş ayarı.
    GET /tanimlar/kalip-takili, PUT /tanimlar/kalip/{id}/takili  (amir ve müdür) kalıbın takılı olduğu pres.
"""
from fastapi import APIRouter, Body, Depends, HTTPException

from .. import islem_kaydi
from ..db import Islem, get_db
from ..guvenlik import AMIR_MUDUR, rol
from ..hatalar import VeriHatasi
from ..tablolar import TANIMLAR, Tanim, donustur


def _liste_sql(t: Tanim) -> str:
    secim = ["t.id"] + [f"t.{a}" for a in t.alanlar]
    birlesim = []
    for i, (a, f) in enumerate(t.alanlar.items()):
        if f.referans:
            hedef = TANIMLAR[f.referans[0]]
            birlesim.append(f"LEFT JOIN {hedef.tablo} r{i} ON r{i}.id = t.{a}")
            secim.append(f"r{i}.{f.referans[1]} AS {a}_ad")
    sira = ", ".join(f"t.{p.strip()}" for p in t.sirala.split(","))
    return f"SELECT {', '.join(secim)} FROM {t.tablo} t {' '.join(birlesim)}", sira


def router_olustur(t: Tanim) -> APIRouter:
    r = APIRouter(prefix=t.url, tags=[t.baslik])
    secim_sql, sira = _liste_sql(t)
    YAZAR = rol(*t.yazabilen)

    def _getir(db: Islem, kayit_id: int) -> dict:
        kayit = db.tek(f"{secim_sql} WHERE t.id = ?", [kayit_id])
        if not kayit:
            raise HTTPException(404, "Kayıt bulunamadı.")
        return kayit

    @r.get("", dependencies=[Depends(AMIR_MUDUR)])
    def liste(db: Islem = Depends(get_db)):
        return db.sorgu(f"{secim_sql} ORDER BY {sira}")

    @r.get("/{kayit_id}", dependencies=[Depends(AMIR_MUDUR)])
    def tek(kayit_id: int, db: Islem = Depends(get_db)):
        return _getir(db, kayit_id)

    @r.post("", status_code=201)
    def ekle(veri: dict = Body(...), k: dict = Depends(YAZAR), db: Islem = Depends(get_db)):
        temiz = donustur(t, veri, tam=True)
        yeni_id = db.ekle(t.tablo, temiz)
        islem_kaydi.yaz(db, t.tablo, yeni_id, "EKLE", yeni=temiz, kullanici_id=k["id"])
        return _getir(db, yeni_id)

    @r.put("/{kayit_id}")
    def duzelt(kayit_id: int, veri: dict = Body(...), k: dict = Depends(YAZAR),
               db: Islem = Depends(get_db)):
        eski = _getir(db, kayit_id)
        temiz = donustur(t, veri, tam=False)
        e, y = islem_kaydi.fark(eski, temiz)
        if y:
            db.guncelle(t.tablo, kayit_id, y)
            islem_kaydi.yaz(db, t.tablo, kayit_id, "DUZELT", e, y, kullanici_id=k["id"])
        return _getir(db, kayit_id)

    @r.delete("/{kayit_id}", status_code=204)
    def sil(kayit_id: int, k: dict = Depends(YAZAR), db: Islem = Depends(get_db)):
        eski = _getir(db, kayit_id)
        try:
            db.calistir(f"DELETE FROM {t.tablo} WHERE id = ?", [kayit_id])
        except VeriHatasi:
            raise VeriHatasi("Bu kayıt başka kayıtlarda kullanıldığı için silinemez.") from None
        islem_kaydi.yaz(db, t.tablo, kayit_id, "SIL", eski=eski, kullanici_id=k["id"])

    return r


def _makine_ayar_router() -> APIRouter:
    """Vardiya amiri ve üretim müdürü, bir makinede aynı anda birden fazla kişinin
    iş açıp açamayacağını değiştirebilir (makinenin diğer alanlarını değil)."""
    r = APIRouter(prefix="/tanimlar/makine", tags=["Makineler"])

    @r.put("/{kayit_id}/tek-acik-is")
    def tek_acik_is(kayit_id: int, tek_acik_is: bool = Body(..., embed=True), k: dict = Depends(AMIR_MUDUR),
                    db: Islem = Depends(get_db)):
        eski = db.tek("SELECT id, makine_kodu, tek_acik_is FROM TblMakine WHERE id = ?", [kayit_id])
        if not eski:
            raise HTTPException(404, "Kayıt bulunamadı.")
        yeni = {"tek_acik_is": 1 if tek_acik_is else 0}
        e, y = islem_kaydi.fark({"tek_acik_is": int(eski["tek_acik_is"])}, yeni)
        if y:
            db.guncelle("TblMakine", kayit_id, y)
            islem_kaydi.yaz(db, "TblMakine", kayit_id, "DUZELT", e, y, kullanici_id=k["id"])
        return {"id": kayit_id, "makine_kodu": eski["makine_kodu"], **yeni}

    return r


TAKILI_SQL = ("SELECT t.kalip_id, k.referans_id AS kalip, t.pres_id, m.makine_kodu AS pres, t.takilma_zamani "
              "FROM TblKalipTakili t JOIN TblKalip k ON k.id = t.kalip_id JOIN TblMakine m ON m.id = t.pres_id")


def kalip_kullanimda(db: Islem, kalip_id: int, makine_kodu: str) -> dict | None:
    """Makinede bu kalıbın parçasıyla (ya da parçası henüz seçilmemiş) açık iş varsa onu döndürür:
    kalıp o an kullanılıyor olabilir, sökülemez / başka makineye takılamaz."""
    return db.tek(
        "SELECT k.id, i.ad FROM TblIsciVardiyaKayit k JOIN TblIsci i ON i.SicilNo = k.sicil_no "
        "LEFT JOIN TblParca p ON p.kod = k.parca_kodu "
        "WHERE k.makine_kodu = ? AND k.kapanis_zamani IS NULL AND (k.parca_kodu IS NULL OR p.kalip_id = ?)",
        [makine_kodu, kalip_id])


def _kalip_takili_router() -> APIRouter:
    """Bir kalıp birden çok prese TANIMLANABİLİR (TblKalipPres) ama aynı anda tek makineye TAKILI olur
    (TblKalipTakili, kalip_id birincil anahtar). Başka prese takılınca öncekinden düşer; önceki makinede
    kalıbın açık işi varsa izin verilmez. Sadece tanımlı olduğu prese takılabilir."""
    r = APIRouter(prefix="/tanimlar", tags=["Kalıplar"])

    @r.get("/kalip-takili", dependencies=[Depends(AMIR_MUDUR)])
    def liste(db: Islem = Depends(get_db)):
        return db.sorgu(f"{TAKILI_SQL} ORDER BY k.referans_id")

    @r.put("/kalip/{kalip_id}/takili")
    def tak(kalip_id: int, pres_id: int | None = Body(None, embed=True), k: dict = Depends(AMIR_MUDUR),
            db: Islem = Depends(get_db)):
        kalip = db.tek("SELECT id, referans_id FROM TblKalip WHERE id = ?", [kalip_id])
        if not kalip:
            raise HTTPException(404, "Kalıp bulunamadı.")
        ad = kalip["referans_id"]
        eski = db.tek(f"{TAKILI_SQL} WHERE t.kalip_id = ?", [kalip_id])
        if pres_id is not None:
            makine = db.tek("SELECT id, makine_kodu, makine_turu FROM TblMakine WHERE id = ?", [pres_id])
            if not makine:
                raise VeriHatasi("Makine bulunamadı.", 404)
            if makine["makine_turu"] != "PRES":
                raise VeriHatasi(f"{makine['makine_kodu']} bir CNC; kalıp sadece prese takılabilir.")
            if not db.tek("SELECT id FROM TblKalipPres WHERE kalip_id = ? AND pres_id = ?", [kalip_id, pres_id]):
                raise VeriHatasi(f"{ad} kalıbı {makine['makine_kodu']} presine tanımlı değil. "
                                 "Önce kalıp–pres bağlantısını ekle.")
        if eski and eski["pres_id"] == pres_id:
            return eski
        if eski:
            kullanan = kalip_kullanimda(db, kalip_id, eski["pres"])
            if kullanan:
                raise VeriHatasi(f"{ad} kalıbı şu an {eski['pres']} makinesinde {kullanan['ad']} adına açık bir işte. "
                                 "İş kapanmadan kalıp sökülemez ya da başka makineye takılamaz.", 409)
            db.calistir("DELETE FROM TblKalipTakili WHERE kalip_id = ?", [kalip_id])
        yeni = None
        if pres_id is not None:
            db.calistir("INSERT INTO TblKalipTakili (kalip_id, pres_id) VALUES (?, ?)", [kalip_id, pres_id])
            yeni = db.tek(f"{TAKILI_SQL} WHERE t.kalip_id = ?", [kalip_id])
        islem_kaydi.yaz(db, "TblKalipTakili", kalip_id, "DUZELT" if eski and yeni else "EKLE" if yeni else "SIL",
                        eski={"kalip": ad, "pres": eski["pres"]} if eski else None,
                        yeni={"kalip": ad, "pres": yeni["pres"]} if yeni else None, kullanici_id=k["id"])
        return yeni or {"kalip_id": kalip_id, "kalip": ad, "pres_id": None, "pres": None,
                        "onceki": eski["pres"] if eski else None}

    return r


ROUTERLAR = [router_olustur(t) for t in TANIMLAR.values()] + [_makine_ayar_router(), _kalip_takili_router()]
