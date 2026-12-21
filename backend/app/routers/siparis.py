"""Sipariş tekrarla: mevcut bir siparişi aynı müşteriyle, yeni teslim tarihiyle yeniden açar.

Bir sipariş = aynı sipariş no ve müşteriyi taşıyan satırlar (her satır bir parça + adet; TblSiparis).
POST /siparis/tekrarla  {kaynak_idler, siparis_no, teslim_tarihi, satirlar: [{parca_id, miktar}]}
  - Müşteri kaynaktan alınır, değiştirilemez. Parça / adet kullanıcının onayladığı hâliyle yazılır
    (arayüz kaynak satırları hazır getirir; kullanıcı değiştirebilir, satır ekleyip çıkarabilir).
  - Teslim tarihi zorunlu, bugünden önce olamaz. Sipariş tarihi bugündür.
  - Yeni sipariş no zorunlu ve kullanılmamış olmalı (yoksa satırlar başka bir siparişe karışır).
  - Hepsi tek işlemde yazılır; her satır işlem kaydına EKLE olarak geçer (kaynak sipariş bilgisiyle).
"""
import datetime as dt

from fastapi import APIRouter, Body, Depends

from .. import islem_kaydi
from ..db import Islem, get_db
from ..guvenlik import rol
from ..hatalar import VeriHatasi
from ..tablolar import TANIMLAR

r = APIRouter(prefix="/siparis", tags=["Siparişler"])
YAZAR = rol(*TANIMLAR["siparis"].yazabilen)
EN_COK_SATIR = 50
EN_COK_MIKTAR = 10_000_000


def _tamsayi(v, etiket: str) -> int:
    if isinstance(v, bool) or not isinstance(v, (int, str)):
        raise VeriHatasi(f"{etiket} tam sayı olmalı.")
    try:
        return int(str(v).strip())
    except ValueError:
        raise VeriHatasi(f"{etiket} tam sayı olmalı.") from None


@r.post("/tekrarla", status_code=201)
def tekrarla(v: dict = Body(...), k: dict = Depends(YAZAR), db: Islem = Depends(get_db)):
    idler = v.get("kaynak_idler")
    if not isinstance(idler, list) or not idler or len(idler) > EN_COK_SATIR:
        raise VeriHatasi("Tekrarlanacak siparişi seç.")
    idler = sorted({_tamsayi(i, "Sipariş satırı") for i in idler})
    kaynak = db.sorgu(f"SELECT id, siparis_no, musteri_id FROM TblSiparis WHERE id IN ({', '.join('?' for _ in idler)})", idler)
    if len(kaynak) != len(idler):
        raise VeriHatasi("Tekrarlanacak sipariş bulunamadı.", 404)
    musteriler = {s["musteri_id"] for s in kaynak}
    if len(musteriler) != 1:
        raise VeriHatasi("Seçilen satırlar aynı müşterinin olmalı.")
    musteri_id = musteriler.pop()

    tarih = v.get("teslim_tarihi")
    if not tarih:
        raise VeriHatasi("Teslim tarihi zorunlu.")
    try:
        teslim = dt.date.fromisoformat(str(tarih))
    except ValueError:
        raise VeriHatasi("Teslim tarihi geçersiz (YYYY-AA-GG).") from None
    bugun = dt.date.today()
    if teslim < bugun:
        raise VeriHatasi("Teslim tarihi bugünden önce olamaz.")

    no = str(v.get("siparis_no") or "").strip()
    if not no:
        raise VeriHatasi("Yeni sipariş no zorunlu.")
    if len(no) > 30:
        raise VeriHatasi("Sipariş no en çok 30 karakter olabilir.")
    if db.tek("SELECT id FROM TblSiparis WHERE siparis_no = ?", [no]):
        raise VeriHatasi(f"{no} numaralı sipariş zaten var. Başka bir numara yaz.", 409)

    satirlar = v.get("satirlar")
    if not isinstance(satirlar, list) or not satirlar:
        raise VeriHatasi("En az bir parça satırı olmalı.")
    if len(satirlar) > EN_COK_SATIR:
        raise VeriHatasi(f"En çok {EN_COK_SATIR} satır olabilir.")
    temiz, gorulen = [], set()
    for i, s in enumerate(satirlar, 1):
        if not isinstance(s, dict):
            raise VeriHatasi(f"{i}. satır geçersiz.")
        parca_id = _tamsayi(s.get("parca_id"), f"{i}. satırın parçası")
        miktar = _tamsayi(s.get("miktar"), f"{i}. satırın adedi")
        if not 0 < miktar <= EN_COK_MIKTAR:
            raise VeriHatasi(f"{i}. satırın adedi 1 ile 10.000.000 arasında olmalı.")
        parca = db.tek("SELECT id, kod FROM TblParca WHERE id = ?", [parca_id])
        if not parca:
            raise VeriHatasi(f"{i}. satırın parçası bulunamadı.")
        if parca_id in gorulen:
            raise VeriHatasi(f"{parca['kod']} iki satırda var; adetleri tek satırda topla.")
        gorulen.add(parca_id)
        temiz.append({"siparis_no": no, "musteri_id": musteri_id, "parca_id": parca_id, "miktar": miktar,
                      "siparis_tarihi": bugun.isoformat(), "teslim_tarihi": teslim.isoformat()})

    kaynak_no = kaynak[0]["siparis_no"]
    yeni_idler = []
    for satir in temiz:
        yeni_id = db.ekle("TblSiparis", satir)
        islem_kaydi.yaz(db, "TblSiparis", yeni_id, "EKLE",
                        yeni={**satir, "tekrar_kaynagi": {"siparis_no": kaynak_no, "idler": idler}}, kullanici_id=k["id"])
        yeni_idler.append(yeni_id)
    return db.sorgu(
        "SELECT s.id, s.siparis_no, s.musteri_id, s.parca_id, s.miktar, s.siparis_tarihi, s.teslim_tarihi, "
        "m.ad AS musteri_id_ad, p.kod AS parca_id_ad FROM TblSiparis s "
        "JOIN TblMusteri m ON m.id = s.musteri_id JOIN TblParca p ON p.id = s.parca_id "
        f"WHERE s.id IN ({', '.join('?' for _ in yeni_idler)}) ORDER BY s.id", yeni_idler)
