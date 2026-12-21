"""İşçi web arayüzü: sicil no → işe başla (makine) → işi kapat ekranı (adet, duruş) → tamam.

İşçinin açık işi yoksa form "işe başla", varsa "işi kapat" olarak açılır.
Giriş ve kapanış zamanlarını sunucu yazar; formda saat ya da vardiya seçimi yoktur.

Sunucu tarafında HTML üretilir; tek küçük JS dosyası var. Eski bilgisayarda
da hızlı açılması için dışarıdan font, çerçeve, resim yüklenmez.
"""
import datetime as dt
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from .. import kayit_servisi as ks
from ..db import Islem, get_db
from ..durus import DURUS_SEBEPLERI
from ..hatalar import VeriHatasi

r = APIRouter(tags=["İşçi web"], include_in_schema=False)
sablon = Jinja2Templates(directory=Path(__file__).resolve().parent.parent / "templates")
_STATIK = Path(__file__).resolve().parent.parent / "static"


def _statik(ad: str) -> str:
    """/static/site.css?v=<değişme zamanı>: dosya değişince tarayıcı eski kopyayı kullanmaz."""
    return f"/static/{ad}?v={int((_STATIK / ad).stat().st_mtime)}"


sablon.env.globals["statik"] = _statik


def _saat_metni(zaman: str | None) -> str:
    """'2026-12-16 07:05:00' → '16.12.2026 07:05'"""
    if not zaman:
        return ""
    return dt.datetime.fromisoformat(str(zaman)).strftime("%d.%m.%Y %H:%M")


@r.get("/", response_class=HTMLResponse)
def sicil_ekrani(request: Request):
    return sablon.TemplateResponse(request, "sicil.html", {})


@r.post("/giris")
async def giris(request: Request, db: Islem = Depends(get_db)):
    form = await request.form()
    sicil = str(form.get("sicil", "")).strip()
    isci = ks.isci_bul(db, sicil) if sicil else None
    if not isci or not isci["aktif"]:
        hata = "Sicil no girin." if not sicil else f"{sicil} sicil numarasıyla kayıtlı bir işçi bulunamadı."
        return sablon.TemplateResponse(request, "sicil.html", {"hata": hata, "sicil": sicil}, status_code=400)
    return RedirectResponse(f"/form?sicil={isci['SicilNo']}", status_code=303)


def _form_sayfasi(request: Request, db: Islem, sicil: str, deger: dict, hata: str | None = None,
                  durum: int = 200, bilgi: str | None = None):
    isci = ks.isci_bul(db, sicil)
    if not isci or not isci["aktif"]:
        return RedirectResponse("/", status_code=303)
    acik = ks.acik_is(db, isci["SicilNo"])
    listeler = ks.form_listeleri(db, isci["SicilNo"], dt.date.today().isoformat())
    if not acik and not deger and listeler["atama"]:
        deger = {"makine_kodu": listeler["atama"]["makine_kodu"]}
    return sablon.TemplateResponse(request, "form.html", {
        "isci": isci, "acik": acik, "giris_metni": _saat_metni(acik["giris_zamani"]) if acik else "",
        "deger": deger, "hata": hata, "bilgi": bilgi, "sebepler": DURUS_SEBEPLERI, **listeler}, status_code=durum)


@r.get("/form", response_class=HTMLResponse)
def form_ekrani(request: Request, sicil: str, basladi: int = 0, db: Islem = Depends(get_db)):
    bilgi = None
    if basladi:
        acik = ks.acik_is(db, sicil)
        if acik:
            bilgi = (f"İşe başladın: {acik['makine_kodu']}, giriş {_saat_metni(acik['giris_zamani'])}. "
                     "İş bitince bu ekrandan \"İşi kapat\"a bas.")
    return _form_sayfasi(request, db, sicil, {}, bilgi=bilgi)


async def _form_oku(request: Request) -> tuple[str, dict]:
    form = {k: v for k, v in (await request.form()).items()}
    return form.pop("sicil", ""), form


@r.post("/basla", response_class=HTMLResponse)
async def basla(request: Request, db: Islem = Depends(get_db)):
    sicil, form = await _form_oku(request)
    try:
        ks.is_baslat(db, sicil, form)
    except VeriHatasi as e:
        db.con.rollback()
        return _form_sayfasi(request, db, sicil, form, e.mesaj, 400)
    # Sicil ekranına dönmez: işçi kendi "işi kapat" ekranında kalır, sicilini yeniden girmez.
    isci = ks.isci_bul(db, sicil)
    return RedirectResponse(f"/form?sicil={isci['SicilNo']}&basladi=1", status_code=303)


@r.post("/kapat", response_class=HTMLResponse)
async def kapat(request: Request, db: Islem = Depends(get_db)):
    sicil, form = await _form_oku(request)
    try:
        k = ks.is_kapat(db, sicil, form)
    except VeriHatasi as e:
        db.con.rollback()
        return _form_sayfasi(request, db, sicil, form, e.mesaj, 400)
    return sablon.TemplateResponse(request, "tamam.html", {
        "baslik": "İşin kapatıldı",
        "satir": f"{k['isci_ad']}, {k['makine_kodu']}, {k['adet']} adet, "
                 f"kapanış {_saat_metni(k['kapanis_zamani'])}."})
