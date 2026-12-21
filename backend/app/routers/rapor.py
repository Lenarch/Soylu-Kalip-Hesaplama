"""Raporlar. Tarihler 'YYYY-MM-DD'; bas ve bit dahil."""
import datetime as dt

import re

from fastapi import APIRouter, Body, Depends, Query

from ..db import Islem, get_db
from ..durus import DURUS_SEBEPLERI, DURUS_SUTUNLARI
from ..guvenlik import AMIR_MUDUR
from ..hatalar import VeriHatasi
from .. import makine_is_yuku as mi
from .. import simulasyon as sim

r = APIRouter(prefix="/rapor", tags=["Raporlar"], dependencies=[Depends(AMIR_MUDUR)])

_TOPLAMLAR = ", ".join(f"COALESCE(SUM({s}), 0) AS {s}" for s in DURUS_SUTUNLARI)


@r.get("/durus")
def durus(bas: str, bit: str, db: Islem = Depends(get_db)):
    """Makine bazında her duruş sebebinin toplam dakikası."""
    satirlar = db.sorgu(
        f"SELECT makine_kodu, COUNT(*) AS kayit, COALESCE(SUM(adet), 0) AS adet, {_TOPLAMLAR}, "
        "COALESCE(SUM(toplam_durus), 0) AS toplam_durus FROM TblIsciVardiyaKayit "
        "WHERE vardiya_tarih BETWEEN ? AND ? GROUP BY makine_kodu ORDER BY toplam_durus DESC", [bas, bit])
    genel = {s: sum(x[s] for x in satirlar) for s in DURUS_SUTUNLARI}
    sebepler = sorted(({"ad": s, "etiket": e, "dakika": genel[s]} for s, e in DURUS_SEBEPLERI),
                      key=lambda x: -x["dakika"])
    return {"makineler": satirlar, "sebepler": sebepler}


@r.get("/uretim")
def uretim(bas: str, bit: str, db: Islem = Depends(get_db)):
    return db.sorgu(
        "SELECT k.makine_kodu, k.parca_kodu, p.ad AS parca_ad, COUNT(*) AS kayit, "
        "COALESCE(SUM(k.adet), 0) AS adet, COALESCE(SUM(k.toplam_durus), 0) AS toplam_durus "
        "FROM TblIsciVardiyaKayit k LEFT JOIN TblParca p ON p.kod = k.parca_kodu "
        "WHERE k.vardiya_tarih BETWEEN ? AND ? GROUP BY k.makine_kodu, k.parca_kodu, p.ad "
        "ORDER BY k.makine_kodu, adet DESC", [bas, bit])


@r.get("/isci")
def isci(bas: str, bit: str, db: Islem = Depends(get_db)):
    return db.sorgu(
        "SELECT k.sicil_no, i.ad, COUNT(*) AS vardiya, COALESCE(SUM(k.adet), 0) AS adet, "
        "COALESCE(SUM(k.toplam_durus), 0) AS toplam_durus "
        "FROM TblIsciVardiyaKayit k JOIN TblIsci i ON i.SicilNo = k.sicil_no "
        "WHERE k.vardiya_tarih BETWEEN ? AND ? GROUP BY k.sicil_no, i.ad ORDER BY adet DESC", [bas, bit])


@r.get("/bakim")
def bakim(gun: int = 7, db: Islem = Depends(get_db)):
    """Bakımı geçmiş ya da önümüzdeki `gun` gün içinde gelen makineler."""
    bugun = dt.date.today()
    sonuc = []
    for m in db.sorgu("SELECT id, makine_kodu, makine_turu, son_bakim_tarihi, bakim_periyodu_gun "
                      "FROM TblMakine WHERE son_bakim_tarihi IS NOT NULL AND bakim_periyodu_gun IS NOT NULL"):
        sonraki = dt.date.fromisoformat(m["son_bakim_tarihi"]) + dt.timedelta(days=m["bakim_periyodu_gun"])
        kalan = (sonraki - bugun).days
        if kalan <= gun:
            sonuc.append({**m, "sonraki_bakim": sonraki.isoformat(), "kalan_gun": kalan})
    return sorted(sonuc, key=lambda x: x["kalan_gun"])


@r.get("/makine-is-yuku/aylar")
def makine_is_yuku_aylar(db: Islem = Depends(get_db)):
    return mi.aylar(db)


def _ay_kontrol(ay) -> str:
    if not isinstance(ay, str) or not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", ay) or not 2000 <= int(ay[:4]) <= 2100:
        raise VeriHatasi("Ay YYYY-AA biçiminde olmalı (ör. 2026-12).")
    return ay


@r.get("/makine-is-yuku")
def makine_is_yuku(ay: str = Query(..., description="YYYY-AA, ör. 2026-12"),
                   bitis: str | None = Query(None, description="Aralığın son ayı (YYYY-AA); en çok 6 ay"),
                   db: Islem = Depends(get_db)):
    """Her makine için bastığı parça referansları; ayın (ya da ay aralığının) haftalarına göre adet, saat, doluluk."""
    try:
        return mi.makine_is_yuku(db, _ay_kontrol(ay), _ay_kontrol(bitis) if bitis else None)
    except ValueError as e:
        raise VeriHatasi(str(e))


def _senaryo(v: dict) -> tuple:
    aktarimlar = v.get("aktarimlar") or []
    if not isinstance(aktarimlar, list) or not all(isinstance(a, dict) for a in aktarimlar):
        raise VeriHatasi("Aktarımlar liste olmalı.")
    return _ay_kontrol(v.get("ay")), aktarimlar, v.get("setup_dk", 0)


@r.post("/simulasyon")
def simulasyon(v: dict = Body(...), db: Islem = Depends(get_db)):
    """İş aktarma senaryosu: önce / sonra makine yükleri. Hiçbir şey yazmaz."""
    return sim.simule(db, *_senaryo(v))


@r.post("/simulasyon/uygula/onizleme")
def simulasyon_uygula_onizleme(v: dict = Body(...), db: Islem = Depends(get_db)):
    """Onay ekranı: uygulanırsa veritabanında ne değişecek. Hiçbir şey yazmaz."""
    return sim.uygula_onizleme(db, *_senaryo(v))


@r.post("/simulasyon/uygula")
def simulasyon_uygula(v: dict = Body(...), k: dict = Depends(AMIR_MUDUR), db: Islem = Depends(get_db)):
    """Onaylanan senaryoyu gerçek pres atamalarına işler (onay=true ve önizlemedeki iz şart)."""
    return sim.uygula(db, *_senaryo(v), iz=str(v.get("iz") or ""), onay=v.get("onay") is True, kullanici_id=k["id"])
