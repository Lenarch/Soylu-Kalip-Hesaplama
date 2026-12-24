"""Amir/müdür girişi ve kullanıcı yönetimi."""
from fastapi import APIRouter, Body, Depends, HTTPException, Request

from .. import islem_kaydi
from ..db import Islem, DB
from ..guvenlik import (MUDUR, basarili_giris, deneme_basla, deneme_bitti, hatali_giris, oturum, oturumu_kapat,
                        sifre_dogru, sifre_ozeti, token_uret)
from ..hatalar import VeriHatasi

r = APIRouter(tags=["Oturum"])

_KULLANICI = "SELECT id, kullanici_adi, ad_soyad, rol, aktif FROM TblKullanici"


@r.post("/oturum/giris")
def giris(request: Request, kullanici_adi: str = Body(...), sifre: str = Body(...), db: Islem = DB):
    ip, ad = request.client.host if request.client else "?", kullanici_adi.strip()
    if not deneme_basla(ip, ad):
        raise HTTPException(429, "Çok fazla hatalı deneme. 5 dakika sonra tekrar deneyin.")
    try:
        k = db.tek("SELECT id, ad_soyad, rol, aktif, sifre_ozeti FROM TblKullanici WHERE kullanici_adi = ?", [ad[:200]])
        if not sifre_dogru(sifre, k["sifre_ozeti"] if k else None) or not k["aktif"]:
            hatali_giris(ip, ad)
            raise HTTPException(401, "Kullanıcı adı ya da şifre hatalı.")
        basarili_giris(ip, ad)
    finally:
        deneme_bitti(ip, ad)
    return {"token": token_uret(k["id"], k["rol"], k["sifre_ozeti"]), "rol": k["rol"], "ad_soyad": k["ad_soyad"],
            "id": k["id"]}


@r.post("/oturum/cikis")
def cikis(o: dict = Depends(oturum), db: Islem = DB):
    oturumu_kapat(db, o)
    return {"tamam": True}


@r.get("/oturum/ben")
def ben(o: dict = Depends(oturum), db: Islem = DB):
    k = db.tek(f"{_KULLANICI} WHERE id = ?", [o["id"]])
    if not k or not k["aktif"]:
        raise HTTPException(401, "Hesap kapalı.")
    return k


@r.post("/oturum/sifre")
def sifre_degistir(eski: str = Body(...), yeni: str = Body(...), o: dict = Depends(oturum),
                   db: Islem = DB):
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
def kullanicilar(db: Islem = DB):
    return db.sorgu(f"{_KULLANICI} ORDER BY ad_soyad")


@r.post("/kullanicilar", status_code=201)
def kullanici_ekle(kullanici_adi: str = Body(...), ad_soyad: str = Body(...), rol: str = Body(...),
                   sifre: str = Body(...), k: dict = Depends(MUDUR), db: Islem = DB):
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
                     db: Islem = DB):
    db.sira("kullanici")    # iki müdür aynı anda birbirini kapatırsa hiç müdür kalmasın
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
        if not isinstance(veri["aktif"], (bool, int)) or veri["aktif"] not in (0, 1):
            raise VeriHatasi("Aktif alanı doğru ya da yanlış (true / false) olmalı.")
        guncel["aktif"] = int(veri["aktif"])
    if veri.get("sifre"):
        if not isinstance(veri["sifre"], str):
            raise VeriHatasi("Şifre yazı olmalı.")
        if len(veri["sifre"]) < 6:
            raise VeriHatasi("Şifre en az 6 karakter olmalı.")
        guncel["sifre_ozeti"] = sifre_ozeti(veri["sifre"])
    # Son aktif müdür kendini (ya da başkası onu) pasif yapamaz / amirliğe düşüremez: kimse kullanıcı yönetemez hâle gelir.
    if eski["rol"] == "MUDUR" and eski["aktif"] and (guncel.get("rol", "MUDUR") != "MUDUR" or guncel.get("aktif", 1) == 0):
        kalan = db.tek("SELECT COUNT(*) AS n FROM TblKullanici WHERE rol = 'MUDUR' AND aktif = 1 AND id <> ?", [kid])["n"]
        if not kalan:
            raise VeriHatasi("Son aktif müdür hesabı pasif yapılamaz ya da amir yapılamaz. Önce başka bir müdür hesabı ekle.")
    e, y = islem_kaydi.fark({**eski, "aktif": int(eski["aktif"])}, guncel)
    if y:
        db.guncelle("TblKullanici", kid, y)
        if "sifre_ozeti" in y:      # özet geçmişe yazılmaz
            e.pop("sifre_ozeti")
            y["sifre_ozeti"] = "değiştirildi"
        islem_kaydi.yaz(db, "TblKullanici", kid, "DUZELT", e, y, kullanici_id=k["id"])
    return db.tek(f"{_KULLANICI} WHERE id = ?", [kid])
