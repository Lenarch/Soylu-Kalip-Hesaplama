"""Müşteriler ekranı: müşteri listesi (aramalı) ve müşteri profili (siparişleri).

GET /musteriler?ara=mavera           müşteriler + sipariş sayısı, son sipariş tarihi.
                                    Arama sunucuda yapılır; büyük/küçük harf ve Türkçe harf duyarsız,
                                    adın içinde geçen her müşteri bulunur ("mavera" → Mavera Bursa, Mavera Fransa).
GET /musteriler/{id}                tek müşteri + özet (sipariş satırı, toplam adet, ilk/son sipariş).
GET /musteriler/{id}/siparisler?once=<id>&adet=100
                                    müşterinin sipariş satırları, en yeni girilen önce, parti parti
                                    (kaydırdıkça sonraki parti: once = son gelen satırın id'si).
"""
from fastapi import APIRouter, Depends, HTTPException, Query

from ..db import Islem, DB
from ..guvenlik import AMIR_MUDUR
from ..tablolar import arama_anahtari, siralama_anahtari

r = APIRouter(prefix="/musteriler", tags=["Müşteriler"], dependencies=[Depends(AMIR_MUDUR)])
PARTI = 100


@r.get("")
def liste(ara: str = Query("", max_length=100), db: Islem = DB):
    musteriler = db.sorgu(
        "SELECT m.id, m.ad, COUNT(s.id) AS siparis_satiri, MAX(s.siparis_tarihi) AS son_siparis "
        "FROM TblMusteri m LEFT JOIN TblSiparis s ON s.musteri_id = m.id GROUP BY m.id, m.ad")
    aranan = arama_anahtari(ara)
    if aranan:
        musteriler = [m for m in musteriler if aranan in arama_anahtari(m["ad"])]
    return sorted(musteriler, key=lambda m: siralama_anahtari(m["ad"]))


@r.get("/{musteri_id}")
def tek(musteri_id: int, db: Islem = DB):
    m = db.tek("SELECT id, ad FROM TblMusteri WHERE id = ?", [musteri_id])
    if not m:
        raise HTTPException(404, "Müşteri bulunamadı.")
    ozet = db.tek("SELECT COUNT(*) AS siparis_satiri, COALESCE(SUM(CAST(miktar AS BIGINT)), 0) AS toplam_adet, "
                  "MIN(siparis_tarihi) AS ilk_siparis, MAX(siparis_tarihi) AS son_siparis "
                  "FROM TblSiparis WHERE musteri_id = ?", [musteri_id])
    return {**m, **ozet}


@r.get("/{musteri_id}/siparisler")
def siparisler(musteri_id: int, once: int | None = Query(None, ge=1), adet: int = Query(PARTI, ge=1, le=500),
               db: Islem = DB):
    if not db.tek("SELECT id FROM TblMusteri WHERE id = ?", [musteri_id]):
        raise HTTPException(404, "Müşteri bulunamadı.")
    kosul, p = "s.musteri_id = ?", [musteri_id]
    if once:
        kosul += " AND s.id < ?"
        p.append(once)
    satirlar = db.sorgu(
        "SELECT s.id, s.siparis_no, s.miktar, s.siparis_tarihi, s.teslim_tarihi, s.parca_id, "
        f"p.kod AS parca_kod, p.ad AS parca_ad FROM TblSiparis s JOIN TblParca p ON p.id = s.parca_id WHERE {kosul} "
        + db.sinir("ORDER BY s.id DESC", adet + 1), p)
    return {"satirlar": satirlar[:adet], "devami": len(satirlar) > adet}
