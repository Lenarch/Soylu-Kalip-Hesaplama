"""Amir/müdür girişi ve kullanıcı yönetimi."""
from fastapi import APIRouter, Body, Depends, HTTPException, Request

from .. import islem_kaydi
from ..db import Islem, get_db
from ..guvenlik import (MUDUR, basarili_giris, giris_kilitli_mi, hatali_giris, oturum, sifre_dogru,
                        sifre_ozeti, token_uret)
from ..hatalar import VeriHatasi

r = APIRouter(tags=["Oturum"])

_KULLANICI = "SELECT id, kullanici_adi, ad_soyad, rol, aktif FROM TblKullanici"


@r.post("/oturum/giris")
def giris(request: Request, kullanici_adi: str = Body(...), sifre: str = Body(...), db: Islem = Depends(get_db)):
    ip, ad = request.client.host if request.client else "?", kullanici_adi.strip()
    if giris_kilitli_mi(ip, ad):
        raise HTTPException(429, "Çok fazla hatalı deneme. 5 dakika sonra tekrar deneyin.")
    k = db.tek("SELECT id, ad_soyad, rol, aktif, sifre_ozeti FROM TblKullanici WHERE kullanici_adi = ?", [ad])
    if not sifre_dogru(sifre, k["sifre_ozeti"] if k else None) or not k["aktif"]:
        hatali_giris(ip, ad)
        raise HTTPException(401, "Kullanıcı adı ya da şifre hatalı.")
    basarili_giris(ip, ad)
    return {"token": token_uret(k["id"], k["rol"], k["sifre_ozeti"]), "rol": k["rol"], "ad_soyad": k["ad_soyad"],
            "id": k["id"]}


@r.get("/oturum/ben")
def ben(o: dict = Depends(oturum), db: Islem = Depends(get_db)):
    k = db.tek(f"{_KULLANICI} WHERE id = ?", [o["id"]])
    if not k or not k["aktif"]:
        raise HTTPException(401, "Hesap kapalı.")
    return k


@r.post("/oturum/sifre")
def sifre_degistir(eski: str = Body(...), yeni: str = Body(...), o: dict = Depends(oturum),
                   db: Islem = Depends(get_db)):
    k = db.tek("SELECT sifre_ozeti FROM TblKullanici WHERE id = ?", [o["id"]])
    if not k or not sifre_dogru(eski, k["sifre_ozeti"]):
        raise HTTPException(400, "Mevcut şifre hatalı.")
    if len(yeni) < 6:
        raise VeriHatasi("Yeni şifre en az 6 karakter olmalı.")
    yeni_ozet = sifre_ozeti(yeni)
    db.guncelle("TblKullanici", o["id"], {"sifre_ozeti": yeni_ozet})
    islem_kaydi.yaz(db, "TblKullanici", o["id"], "DUZELT", yeni={"sifre": "değiştirildi"},
                    kullanici_id=o["id"])
    # Şifre değişince bu kullanıcının bütün eski oturumları kapanır; değiştiren kişi yeni token'la devam eder.
    return {"tamam": True, "token": token_uret(o["id"], o["rol"], yeni_ozet)}


@r.get("/kullanicilar", dependencies=[Depends(MUDUR)])
def kullanicilar(db: Islem = Depends(get_db)):
    return db.sorgu(f"{_KULLANICI} ORDER BY ad_soyad")


@r.post("/kullanicilar", status_code=201)
def kullanici_ekle(kullanici_adi: str = Body(...), ad_soyad: str = Body(...), rol: str = Body(...),
                   sifre: str = Body(...), k: dict = Depends(MUDUR), db: Islem = Depends(get_db)):
    if rol not in ("AMIR", "MUDUR"):
        raise VeriHatasi("Rol AMIR ya da MUDUR olmalı.")
    if not kullanici_adi.strip() or not ad_soyad.strip():
        raise VeriHatasi("Kullanıcı adı ve ad soyad boş bırakılamaz.")
    if len(sifre) < 6:
        raise VeriHatasi("Şifre en az 6 karakter olmalı.")
    yeni_id = db.ekle("TblKullanici", {"kullanici_adi": kullanici_adi.strip(), "ad_soyad": ad_soyad.strip(),
                                        "rol": rol, "sifre_ozeti": sifre_ozeti(sifre)})
    islem_kaydi.yaz(db, "TblKullanici", yeni_id, "EKLE",
                    yeni={"kullanici_adi": kullanici_adi, "rol": rol}, kullanici_id=k["id"])
    return db.tek(f"{_KULLANICI} WHERE id = ?", [yeni_id])


@r.put("/kullanicilar/{kid}")
def kullanici_duzelt(kid: int, veri: dict = Body(...), k: dict = Depends(MUDUR),
                     db: Islem = Depends(get_db)):
    eski = db.tek(f"{_KULLANICI} WHERE id = ?", [kid])
    if not eski:
        raise HTTPException(404, "Kullanıcı bulunamadı.")
    guncel = {}
    if "ad_soyad" in veri:
        guncel["ad_soyad"] = str(veri["ad_soyad"]).strip()
        if not guncel["ad_soyad"]:
            raise VeriHatasi("Ad soyad boş bırakılamaz.")
    if "rol" in veri:
        if veri["rol"] not in ("AMIR", "MUDUR"):
            raise VeriHatasi("Rol AMIR ya da MUDUR olmalı.")
        guncel["rol"] = veri["rol"]
    if "aktif" in veri:
        guncel["aktif"] = 1 if veri["aktif"] else 0
    if veri.get("sifre"):
        if len(veri["sifre"]) < 6:
            raise VeriHatasi("Şifre en az 6 karakter olmalı.")
        guncel["sifre_ozeti"] = sifre_ozeti(veri["sifre"])
    db.guncelle("TblKullanici", kid, guncel)
    kayit = {a: ("değiştirildi" if a == "sifre_ozeti" else v) for a, v in guncel.items()}
    islem_kaydi.yaz(db, "TblKullanici", kid, "DUZELT", yeni=kayit, kullanici_id=k["id"])
    return db.tek(f"{_KULLANICI} WHERE id = ?", [kid])
