"""Şifre özeti, oturum anahtarı (token) ve rol kontrolü.

İşçiler sicil no ile girer, token kullanmaz. Amir ve müdür kullanıcı adı +
şifre ile giriş yapar ve her istekte token gönderir.
"""
import base64
import hashlib
import hmac
import json
import secrets
import threading
import time

from fastapi import Depends, Header, HTTPException

from . import config
from .db import Islem, DB
from .hatalar import VeriHatasi

_TEKRAR = 390_000


def sifre_ozeti(sifre: str) -> str:
    tuz = secrets.token_bytes(16)
    ozet = hashlib.pbkdf2_hmac("sha256", sifre.encode(), tuz, _TEKRAR)
    return f"pbkdf2_sha256${_TEKRAR}${base64.b64encode(tuz).decode()}${base64.b64encode(ozet).decode()}"


# Olmayan kullanıcıda da şifre özeti hesaplanır: cevap süresinden kullanıcı adının var olup
# olmadığı anlaşılmasın.
_SAHTE_OZET = sifre_ozeti("kullanilmayan-sahte-sifre")


def sifre_dogru(sifre: str, kayitli: str | None) -> bool:
    if not kayitli:
        kayitli = _SAHTE_OZET
        sifre_dogru(sifre, kayitli)
        return False
    try:
        _, tekrar, tuz, ozet = kayitli.split("$")
        yeni = hashlib.pbkdf2_hmac("sha256", sifre.encode(), base64.b64decode(tuz), int(tekrar))
        return hmac.compare_digest(yeni, base64.b64decode(ozet))
    except Exception:
        return False


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _b64c(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def sifre_izi(kayitli_ozet: str | None) -> str:
    """Kayıtlı şifre özetinden türetilen kısa iz. Şifre değişince (yeni tuz) iz de değişir;
    eski token'lardaki iz tutmaz ve o oturumlar hemen kapanır. Özetin kendisi token'a girmez."""
    return _b64(hmac.new(config.gizli_anahtar(), b"sifre:" + (kayitli_ozet or "").encode(),
                         hashlib.sha256).digest()[:12])


def token_uret(kullanici_id: int, rol: str, kayitli_ozet: str | None = None) -> str:
    govde = _b64(json.dumps({"id": kullanici_id, "rol": rol, "s": sifre_izi(kayitli_ozet),
                             "j": secrets.token_hex(16),      # oturumun kendi numarası: çıkışta bu iptal edilir
                             "son": int(time.time()) + config.TOKEN_SURESI_SAAT * 3600}).encode())
    imza = _b64(hmac.new(config.gizli_anahtar(), govde.encode(), hashlib.sha256).digest())
    return f"{govde}.{imza}"


def token_coz(token: str) -> dict | None:
    try:
        govde, imza = token.split(".")
        beklenen = _b64(hmac.new(config.gizli_anahtar(), govde.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(imza, beklenen):
            return None
        veri = json.loads(_b64c(govde))
        return veri if veri["son"] > time.time() else None
    except Exception:
        return None


def oturum(authorization: str | None = Header(default=None), db: Islem = DB) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Giriş yapmanız gerekiyor.")
    veri = token_coz(authorization[7:])
    if not veri:
        raise HTTPException(401, "Oturumunuz sona erdi, tekrar giriş yapın.")
    # Hesap kapatıldıysa, rolü ya da şifresi değiştiyse eski token hemen geçersiz olur (12 saat beklenmez).
    # Çıkış yapılmış oturumun anahtarı da geçmez (TblKapaliOturum).
    k = db.tek("SELECT rol, aktif, sifre_ozeti, (SELECT COUNT(*) FROM TblKapaliOturum WHERE anahtar = ?) AS kapali "
               "FROM TblKullanici WHERE id = ?", [str(veri.get("j")), veri.get("id")])
    if (not k or not k["aktif"] or k["kapali"] or not veri.get("j") or k["rol"] != veri.get("rol")
            or not hmac.compare_digest(str(veri.get("s", "")), sifre_izi(k["sifre_ozeti"]))):
        raise HTTPException(401, "Oturumunuz sona erdi, tekrar giriş yapın.")
    return veri


def oturumu_kapat(db: Islem, o: dict) -> None:
    """Çıkış: bu giriş anahtarı bir daha kullanılamaz. Süresi zaten dolmuş eski satırlar da temizlenir."""
    db.calistir("DELETE FROM TblKapaliOturum WHERE bitis < ?", [int(time.time())])
    try:
        db.calistir("INSERT INTO TblKapaliOturum (anahtar, bitis) VALUES (?, ?)", [o["j"], o["son"]])
    except VeriHatasi:
        pass        # aynı anda ikinci kez çıkış: anahtar zaten iptal


# ---- Kaba kuvvete karşı: aynı bilgisayardan aynı kullanıcı adına çok sayıda yanlış şifre ----
HATALI_SINIR = 10            # bu kadar yanlış denemeden sonra
KILIT_SANIYE = 5 * 60        # bu kadar süre giriş denenemez
_hatali: dict[tuple[str, str], list[float]] = {}
_kilit = threading.Lock()


def giris_kilitli_mi(ip: str, kullanici_adi: str) -> bool:
    anahtar, simdi = (ip, kullanici_adi.lower()), time.time()
    with _kilit:
        denemeler = [t for t in _hatali.get(anahtar, []) if simdi - t < KILIT_SANIYE]
        _hatali[anahtar] = denemeler
        return len(denemeler) >= HATALI_SINIR


# Sonucu henüz belli olmayan (şifresi denetlenen) girişler. Denetim ile sayma ayrı adımlar olunca aynı anda
# gönderilen 60 yanlış şifrenin hepsi denenebiliyordu (sınır 10). Sürenler de sınıra sayılır.
_suruyor: dict[tuple[str, str], int] = {}


def deneme_basla(ip: str, kullanici_adi: str) -> bool:
    """Giriş denemesine yer ayırır; kilitliyse (biten + süren denemeler sınırda) False."""
    anahtar, simdi = (ip, kullanici_adi.lower()), time.time()
    with _kilit:
        denemeler = [t for t in _hatali.get(anahtar, []) if simdi - t < KILIT_SANIYE]
        if denemeler:
            _hatali[anahtar] = denemeler
        else:
            _hatali.pop(anahtar, None)
        if len(denemeler) + _suruyor.get(anahtar, 0) >= HATALI_SINIR:
            return False
        _suruyor[anahtar] = _suruyor.get(anahtar, 0) + 1
        return True


def deneme_bitti(ip: str, kullanici_adi: str) -> None:
    anahtar = (ip, kullanici_adi.lower())
    with _kilit:
        kalan = _suruyor.get(anahtar, 0) - 1
        if kalan > 0:
            _suruyor[anahtar] = kalan
        else:
            _suruyor.pop(anahtar, None)


TAKIP_SINIRI = 10_000        # bellekte tutulan en fazla (bilgisayar, kullanıcı adı) çifti


def _takibi_temizle(simdi: float) -> None:
    """Bellek şişmesin diye sadece süresi dolmuş ve kilitli OLMAYAN kayıtlar silinir.
    Kilitli bir kayıt (son KILIT_SANIYE içinde HATALI_SINIR deneme) asla silinmez; böylece
    çok sayıda farklı kullanıcı adıyla deneme yapılarak kilit sıfırlanamaz."""
    for anahtar in list(_hatali):
        taze = [t for t in _hatali[anahtar] if simdi - t < KILIT_SANIYE]
        if taze:
            _hatali[anahtar] = taze
        else:
            del _hatali[anahtar]
    if len(_hatali) > TAKIP_SINIRI:   # hâlâ fazlaysa: kilitli olmayanlardan en eskiler gider
        acik = sorted((a for a, d in _hatali.items() if len(d) < HATALI_SINIR), key=lambda a: _hatali[a][-1])
        for anahtar in acik[: len(_hatali) - TAKIP_SINIRI]:
            del _hatali[anahtar]


def hatali_giris(ip: str, kullanici_adi: str) -> None:
    simdi = time.time()
    with _kilit:
        if len(_hatali) >= TAKIP_SINIRI:
            _takibi_temizle(simdi)
        _hatali.setdefault((ip, kullanici_adi.lower()), []).append(simdi)


def basarili_giris(ip: str, kullanici_adi: str) -> None:
    with _kilit:
        _hatali.pop((ip, kullanici_adi.lower()), None)


def rol(*izinli: str):
    """Kullanım: Depends(rol("MUDUR")) ya da Depends(rol("AMIR", "MUDUR"))."""
    def kontrol(k: dict = Depends(oturum)) -> dict:
        if k["rol"] not in izinli:
            raise HTTPException(403, "Bu işlem için yetkiniz yok.")
        return k
    return kontrol


AMIR_MUDUR = rol("AMIR", "MUDUR")
# Fabrikanın kararı (16.12.2026): amir, müdürün yaptığı her şeyi yapar; tek istisna
# kullanıcı yönetimi ve rol verme (sadece müdür). MUDUR sadece /kullanicilar uçlarında kullanılır.
MUDUR = rol("MUDUR")
