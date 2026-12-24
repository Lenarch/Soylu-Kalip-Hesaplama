"""Günlük vardiya ataması (amir). Makine seçilir; pres mi CNC mi, API kendisi ayırır."""
import datetime as dt

from fastapi import APIRouter, Body, Depends, HTTPException

from .. import islem_kaydi
from ..db import Islem, DB
from ..guvenlik import AMIR_MUDUR
from ..hatalar import VeriHatasi, tarih_param
from ..tablolar import Alan, deger_donustur, siralama_anahtari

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
def liste(tarih: str, _: dict = Depends(AMIR_MUDUR), db: Islem = DB):
    tarih = tarih_param(tarih) or ""
    return db.sorgu(f"{_SQL} WHERE a.tarih = ? ORDER BY v.sistem DESC, v.sira, m.makine_kodu", [tarih])


# Her vardiyada en az bu kadar usta olmalı. Yalnız uyarıdır, atamayı engellemez (usta işaretinin yetkisi yoktur).
EN_AZ_USTA = 2


def _uygunlar(db: Islem) -> dict[int, list[dict]]:
    """Makine id → atanabilen aktif işçiler (prese: o presin yetkisi olan pres operatörleri; CNC'ye: CNC operatörleri)."""
    cnc = db.sorgu("SELECT id, ad, SicilNo AS sicil_no, usta_mi FROM TblIsci WHERE operator_turu = 'CNC' AND aktif = 1")
    sonuc: dict[int, list[dict]] = {}
    for m in db.sorgu("SELECT id, makine_turu FROM TblMakine"):
        sonuc[m["id"]] = list(cnc) if m["makine_turu"] == "CNC" else []
    for y in db.sorgu("SELECT y.pres_id, i.id, i.ad, i.SicilNo AS sicil_no, i.usta_mi FROM TblIsciPres y "
                      "JOIN TblIsci i ON i.id = y.isci_id WHERE i.aktif = 1 AND i.operator_turu = 'PRES'"):
        sonuc.setdefault(y.pop("pres_id"), []).append(y)
    for liste_ in sonuc.values():
        liste_.sort(key=lambda i: siralama_anahtari(i["ad"]))
    return sonuc


@r.get("/gun")
def gun(tarih: str, sistem: str | None = None, _: dict = Depends(AMIR_MUDUR), db: Islem = DB):
    """Makineler ekranı: seçilen günün vardiya planı tek istekte. Makineler, takılı kalıpları, (bugünse) açık işleri,
    her makineye atanabilen işçiler, o günün atamaları ve her vardiyadaki usta sayısı (en az EN_AZ_USTA uyarısı)."""
    tarih = tarih_param(tarih)
    if not tarih:
        raise VeriHatasi("Tarih yaz (YYYY-AA-GG).")
    sistemler = [s["sistem"] for s in db.sorgu("SELECT DISTINCT sistem FROM TblVardiya")]
    sistemler.sort(key=lambda s: s != "3_VARDIYA")      # 3'lü düzen önce
    if sistem is not None and sistem not in sistemler:
        raise VeriHatasi("Bu vardiya düzeni tanımlı değil.")
    atamalar = db.sorgu(f"{_SQL} WHERE a.tarih = ? ORDER BY v.sira, i.ad", [tarih])
    if sistem is None:      # o gün atama yapılmış düzen; yoksa 3'lü
        sayac = {s: sum(a["sistem"] == s for a in atamalar) for s in sistemler}
        sistem = max(sistemler, key=lambda s: (sayac[s], s == "3_VARDIYA"), default=None)
    vardiyalar = db.sorgu("SELECT id, sira, baslangic, bitis FROM TblVardiya WHERE sistem = ? ORDER BY sira", [sistem])
    atamalar = [a for a in atamalar if a["sistem"] == sistem]
    takili = {t["pres_id"]: t["kalip"] for t in db.sorgu(
        "SELECT t.pres_id, k.referans_id AS kalip FROM TblKalipTakili t JOIN TblKalip k ON k.id = t.kalip_id")}
    acik: dict[str, list[dict]] = {}
    if tarih == dt.date.today().isoformat():
        for a in db.sorgu("SELECT k.makine_kodu, i.ad, k.sicil_no FROM TblIsciVardiyaKayit k "
                          "JOIN TblIsci i ON i.SicilNo = k.sicil_no WHERE k.kapanis_zamani IS NULL ORDER BY k.giris_zamani"):
            acik.setdefault(a.pop("makine_kodu"), []).append(a)
    uygun = _uygunlar(db)
    makineler = [{**m, "takili_kalip": takili.get(m["id"]), "acik_isler": acik.get(m["makine_kodu"], []),
                  "uygun_isciler": uygun.get(m["id"], [])}
                 for m in db.sorgu("SELECT id, makine_kodu, makine_turu FROM TblMakine")]
    makineler.sort(key=lambda m: (m["makine_turu"] != "PRES", siralama_anahtari(m["makine_kodu"])))
    usta_mi = {i["id"]: i["usta_mi"] for i in db.sorgu("SELECT id, usta_mi FROM TblIsci")}
    ustalar = []
    for v in vardiyalar:
        adlar = sorted({a["isci_ad"] for a in atamalar if a["vardiya_id"] == v["id"] and usta_mi.get(a["isci_id"])},
                       key=siralama_anahtari)
        ustalar.append({"vardiya_id": v["id"], "sayi": len(adlar), "adlar": adlar,
                        "atanan": len({a["isci_id"] for a in atamalar if a["vardiya_id"] == v["id"]})})
    return {"tarih": tarih, "sistem": sistem, "sistemler": sistemler, "vardiyalar": vardiyalar, "makineler": makineler,
            "atamalar": [{**a, "usta_mi": usta_mi.get(a["isci_id"], 0)} for a in atamalar],
            "ustalar": ustalar, "en_az_usta": EN_AZ_USTA}


@r.get("/yetkisiz")
def yetkisiz(_: dict = Depends(AMIR_MUDUR), db: Islem = DB):
    """Pres yetkisi silinmiş (ya da hiç olmayan) işçilerin bugün ve sonrasındaki pres atamaları. Yetki silinince
    atama silinmez; Bugün ekranının üstünde uyarı olarak gösterilir."""
    return db.sorgu(f"{_SQL} WHERE a.pres_id IS NOT NULL AND a.tarih >= ? AND NOT EXISTS (SELECT 1 FROM TblIsciPres y "
                    "WHERE y.isci_id = a.isci_id AND y.pres_id = a.pres_id) ORDER BY i.ad, a.tarih, v.sira",
                    [dt.date.today().isoformat()])


def _aralik(tarih: str, bas: str, bit: str) -> tuple[dt.datetime, dt.datetime]:
    """Vardiyanın gerçek başlangıç ve bitişi; gece vardiyası ertesi güne taşar."""
    gun = dt.date.fromisoformat(str(tarih)[:10])
    b = dt.datetime.combine(gun, dt.time.fromisoformat(str(bas)[:5]))
    e = dt.datetime.combine(gun, dt.time.fromisoformat(str(bit)[:5]))
    return b, e if e > b else e + dt.timedelta(days=1)


def _cakisma_kontrol(db: Islem, isci: dict, tarih: str, vardiya_id: int) -> None:
    """Aynı işçiye saatleri çakışan iki vardiya verilemez (3'lü ve 2'li düzen arasında ve gece yarısını aşan
    vardiyada da). Art arda vardiya (07–15, sonra 15–23) çakışma sayılmaz."""
    v = db.tek("SELECT baslangic, bitis FROM TblVardiya WHERE id = ?", [vardiya_id])
    if not v:
        raise VeriHatasi("Vardiya bulunamadı.")
    b, e = _aralik(tarih, v["baslangic"], v["bitis"])
    db.sira("vardiya_atama")
    gun = dt.date.fromisoformat(tarih)
    for a in db.sorgu("SELECT a.tarih, a.vardiya_id, v.baslangic, v.bitis, m.makine_kodu "
                      "FROM TblVardiyaAtama a JOIN TblVardiya v ON v.id = a.vardiya_id "
                      "JOIN TblMakine m ON m.id = COALESCE(a.pres_id, a.cnc_id) WHERE a.isci_id = ? AND a.tarih BETWEEN ? AND ?",
                      [isci["id"], (gun - dt.timedelta(days=1)).isoformat(), (gun + dt.timedelta(days=1)).isoformat()]):
        if str(a["tarih"])[:10] == tarih and a["vardiya_id"] == vardiya_id:
            continue   # birebir aynı vardiya: veritabanı kendi mesajıyla (uq_atama_isci) engeller
        b2, e2 = _aralik(a["tarih"], a["baslangic"], a["bitis"])
        if b < e2 and b2 < e:
            raise VeriHatasi(f"{isci['ad']} bu saatlerde zaten atanmış: {b2:%d.%m.%Y %H:%M}–{e2:%H:%M}, {a['makine_kodu']}. "
                             "Aynı işçiye çakışan vardiya verilemez.")


@r.get("/uygun-isciler")
def uygun_isciler(makine_id: int, _: dict = Depends(AMIR_MUDUR), db: Islem = DB):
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
         makine_id: int = Body(...), k: dict = Depends(AMIR_MUDUR), db: Islem = DB):
    tarih = deger_donustur(Alan("Tarih", "tarih", True), tarih)
    m = db.tek("SELECT makine_turu, makine_kodu FROM TblMakine WHERE id = ?", [makine_id])
    if not m:
        raise VeriHatasi("Makine bulunamadı.")
    isci = db.tek("SELECT id, ad, aktif FROM TblIsci WHERE id = ?", [isci_id])
    if not isci:
        raise VeriHatasi("İşçi bulunamadı.")
    if not isci["aktif"]:
        raise VeriHatasi(f"{isci['ad']} pasif bir işçi; vardiyaya atanamaz.")
    if m["makine_turu"] == "PRES" and not db.tek(
            "SELECT id FROM TblIsciPres WHERE isci_id = ? AND pres_id = ?", [isci_id, makine_id]):
        raise VeriHatasi(f"Bu işçinin {m['makine_kodu']} presini kullanma yetkisi yok.")
    _cakisma_kontrol(db, isci, tarih, vardiya_id)
    veri = {"tarih": tarih, "vardiya_id": vardiya_id, "isci_id": isci_id,
            ("pres_id" if m["makine_turu"] == "PRES" else "cnc_id"): makine_id}
    yeni_id = db.ekle("TblVardiyaAtama", veri)
    islem_kaydi.yaz(db, "TblVardiyaAtama", yeni_id, "EKLE", yeni=veri, kullanici_id=k["id"])
    return db.tek(f"{_SQL} WHERE a.id = ?", [yeni_id])


@r.delete("/{atama_id}", status_code=204)
def sil(atama_id: int, k: dict = Depends(AMIR_MUDUR), db: Islem = DB):
    eski = db.tek(f"{_SQL} WHERE a.id = ?", [atama_id])
    if not eski:
        raise HTTPException(404, "Atama bulunamadı.")
    if not db.calistir("DELETE FROM TblVardiyaAtama WHERE id = ?", [atama_id]):   # aynı anda başkası sildi
        raise VeriHatasi("Atama bulunamadı.", 404)
    islem_kaydi.yaz(db, "TblVardiyaAtama", atama_id, "SIL", eski=eski, kullanici_id=k["id"])
