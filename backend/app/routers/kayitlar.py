"""Vardiya kayıtları: amir ve müdür için listeleme, düzeltme, onay."""
import asyncio
import datetime as dt
import threading
import time

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from .. import config, kayit_servisi as ks
from ..db import Islem, DB, vt
from ..guvenlik import AMIR_MUDUR, oturum
from ..hatalar import GeciciHata, tarih_param

r = APIRouter(prefix="/kayitlar", tags=["Vardiya kayıtları"])
ONAY_BEKLER = "onay_durumu IN ('BEKLIYOR', 'DUZELTILDI')"     # düzeltilen onaylı kayıt da yeniden onay bekler
BEKLEYEN_SQL = f"SELECT COUNT(*) AS sayi FROM TblIsciVardiyaKayit WHERE {ONAY_BEKLER} AND kapanis_zamani IS NOT NULL"


@r.get("")
def liste(bas: str | None = None, bit: str | None = None, makine_kodu: str | None = None,
          sicil_no: str | None = None, onay_durumu: str | None = None,
          sonra_id: int | None = Query(None, ge=0, le=2_147_483_647, description="Sadece bu id'den yeni kayıtlar"),
          acik: bool = Query(False, description="Sadece kapatılmamış (açık) işler"),
          kapali: bool = Query(False, description="Sadece kapanmış işler"),
          onay_bekleyen: bool = Query(False, description="Sadece kapanmış, onay bekleyen işler (düzeltilenler dahil)"),
          bilgi_bekleyen: bool = Query(False, description="Sadece otomatik kapanmış, bilgileri girilmemiş işler"),
          eski_once: bool = Query(False, description="En eski kayıtlar önce (varsayılan: en yeni önce)"),
          adet: int = Query(500, ge=1, le=5000), _: dict = Depends(AMIR_MUDUR), db: Islem = DB):
    kosul, p = [], []
    bas, bit = tarih_param(bas, "Başlangıç tarihi"), tarih_param(bit, "Bitiş tarihi")
    for sutun, deger, op in [("k.vardiya_tarih", bas, ">="), ("k.vardiya_tarih", bit, "<="),
                             ("k.makine_kodu", makine_kodu, "="), ("k.sicil_no", sicil_no, "="),
                             ("k.onay_durumu", onay_durumu, "="), ("k.id", sonra_id, ">")]:
        if deger not in (None, ""):
            kosul.append(f"{sutun} {op} ?")
            p.append(deger)
    if acik:
        kosul.append("k.kapanis_zamani IS NULL")
    if kapali:
        kosul.append("k.kapanis_zamani IS NOT NULL")
    if onay_bekleyen:
        kosul.append(f"k.{ONAY_BEKLER} AND k.kapanis_zamani IS NOT NULL")
    if bilgi_bekleyen:
        kosul.append("k.otomatik_kapandi = 1 AND k.parca_kodu IS NULL")
    where = f" WHERE {' AND '.join(kosul)}" if kosul else ""
    sira = "ORDER BY k.girilme_zamani, k.id" if eski_once else "ORDER BY k.girilme_zamani DESC, k.id DESC"
    # JSONResponse: satırlar zaten sade JSON; FastAPI'nin tek tek dönüştürmesi büyük listede en uzun adımdı
    return JSONResponse([{**x, "iz": ks.iz(x)} for x in ks.kayit_listesi(db, f"{ks.LISTE_SQL}{where} " + db.sinir(sira, adet), p)])


@r.get("/bekleyen-sayisi")
def bekleyen_sayisi(_: dict = Depends(AMIR_MUDUR), db: Islem = DB):
    """Onay bekleyen (kapanmış, onaylanmamış) kayıt sayısı. Liste 500/5000 ile sınırlı olduğu için
    sayılar listeden değil buradan alınır (çok kayıt birikince 500'de takılı kalmasın)."""
    return db.tek(BEKLEYEN_SQL)


@r.get("/son-kapanan")
def son_kapanan(_: dict = Depends(AMIR_MUDUR), db: Islem = DB):
    """Son 24 saatte kapanan iş sayısı ve üretilen parça sayısı (Bugün ekranı). Toplamı veritabanı alır: ekran bunun için
    5000 kaydı indiriyordu, hem yavaştı hem 5000'i aşan günlerde toplam eksik çıkıyordu.
    Bir iş 72 saat sürebilir, gece vardiyasında vardiya tarihi girişten bir gün öncedir: tarih 5 gün geriden (1 + 3 + 1) alınır."""
    simdi = dt.datetime.now().replace(microsecond=0)
    return db.tek("SELECT COUNT(*) AS kayit, COALESCE(SUM(CAST(adet AS BIGINT)), 0) AS adet FROM TblIsciVardiyaKayit "
                  "WHERE vardiya_tarih >= ? AND kapanis_zamani >= ?",
                  [(simdi.date() - dt.timedelta(days=5)).isoformat(), (simdi - dt.timedelta(hours=24)).isoformat(sep=" ")])


# ---- Anında haber: masaüstü "bildiğim sayı N" diye sorar, sunucu sayı DEĞİŞİNCE (ya da süre dolunca) cevap verir.
# Bekleyen kaç masaüstü olursa olsun veritabanına saniyede en çok bir sorgu gider; istek boyunca iş parçacığı ve
# veritabanı bağlantısı tutulmaz. Sayıyı veritabanından okuduğu için kaydı hangi yol değiştirirse değiştirsin görür.
_sayi_kilidi = threading.Lock()
_son_sayi: dict = {"anahtar": None, "zaman": 0.0, "sayi": 0}


def _guncel_sayi() -> int:
    anahtar = getattr(vt, "yol", None) or getattr(vt, "cs", None)
    # Sayıyı bir istek yenilerken diğerleri beklemez, son bilinen sayıyı alır. Yoksa iş kayıtları kilitliyken
    # (ör. SSMS'te yarım işlem) bekleyen ekranlar sunucunun bütün iş parçacıklarını doldurup onu donduruyordu.
    bilinen = _son_sayi["anahtar"] == anahtar
    if not _sayi_kilidi.acquire(timeout=0 if bilinen else 1):
        if bilinen:
            return _son_sayi["sayi"]
        raise GeciciHata()
    try:
        if _son_sayi["anahtar"] != anahtar or time.monotonic() - _son_sayi["zaman"] >= 0.9:
            with vt.islem() as db:
                sayi = db.tek(BEKLEYEN_SQL)["sayi"]
            _son_sayi.update(anahtar=anahtar, zaman=time.monotonic(), sayi=sayi)
        return _son_sayi["sayi"]
    finally:
        _sayi_kilidi.release()


def _izleyen_kontrol(authorization: str | None) -> None:
    with vt.islem() as db:
        if oturum(authorization, db)["rol"] not in ("AMIR", "MUDUR"):
            raise HTTPException(403, "Bu işlem için yetkiniz yok.")


@r.get("/bekleyen-izle")
async def bekleyen_izle(bilinen: int = -1, sure: int = Query(20, ge=0, le=25),
                        authorization: str | None = Header(default=None)):
    await run_in_threadpool(_izleyen_kontrol, authorization)
    bitis = time.monotonic() + sure
    while True:
        sayi = await run_in_threadpool(_guncel_sayi)
        if sayi != bilinen or time.monotonic() >= bitis or config.KAPANIYOR:
            return {"sayi": sayi}
        await asyncio.sleep(1)


@r.get("/ozet")
def ozet(tarih: str, _: dict = Depends(AMIR_MUDUR), db: Islem = DB):
    """Bugün ekranının üstündeki sayılar."""
    return db.tek(
        "SELECT COUNT(*) AS kayit, "
        f"COALESCE(SUM(CASE WHEN {ONAY_BEKLER} AND kapanis_zamani IS NOT NULL THEN 1 ELSE 0 END), 0) AS onay_bekleyen, "
        "COALESCE(SUM(CAST(adet AS BIGINT)), 0) AS toplam_adet, COALESCE(SUM(CAST(toplam_durus AS BIGINT)), 0) AS toplam_durus "
        "FROM TblIsciVardiyaKayit WHERE vardiya_tarih = ?", [tarih_param(tarih) or ""])


@r.get("/uygun-parcalar")
def uygun_parcalar(makine_kodu: str, _: dict = Depends(AMIR_MUDUR), db: Islem = DB):
    """Kayıt düzeltmede önce makine seçilir; parça listesi bu uçtan, o makinede üretilebilenlerle gelir."""
    return ks.uygun_parcalar(db, makine_kodu)


@r.get("/{kayit_id}")
def tek(kayit_id: int, _: dict = Depends(AMIR_MUDUR), db: Islem = DB):
    kayit = ks.kayit_getir(db, kayit_id)
    if not kayit:
        raise HTTPException(404, "Kayıt bulunamadı.")
    return {**kayit, "iz": ks.iz(kayit)}


@r.put("/{kayit_id}")
def duzelt(kayit_id: int, veri: dict = Body(...), k: dict = Depends(AMIR_MUDUR),
           db: Islem = DB):
    return ks.amir_duzelt(db, kayit_id, veri, k["id"])


@r.post("/{kayit_id}/onayla")
def onayla(kayit_id: int, iz: str | None = Body(None, embed=True), k: dict = Depends(AMIR_MUDUR), db: Islem = DB):
    return ks.onayla(db, kayit_id, k["id"], iz)


@r.post("/onayla")
def toplu_onayla(idler: list[int] = Body(..., embed=True, max_length=5000),
                 izler: dict[str, str] | None = Body(None, embed=True), k: dict = Depends(AMIR_MUDUR), db: Islem = DB):
    sonuc = ks.toplu_onayla(db, idler, k["id"], izler or {})
    return [sonuc[i] for i in idler]


@r.get("/{kayit_id}/gecmis")
def gecmis(kayit_id: int, _: dict = Depends(AMIR_MUDUR), db: Islem = DB):
    return db.sorgu(
        "SELECT g.zaman, g.islem, g.eski_deger, g.yeni_deger, g.sicil_no, u.ad_soyad AS kullanici "
        "FROM TblIslemKaydi g LEFT JOIN TblKullanici u ON u.id = g.kullanici_id "
        "WHERE g.tablo = 'TblIsciVardiyaKayit' AND g.kayit_id = ? ORDER BY g.id", [kayit_id])
