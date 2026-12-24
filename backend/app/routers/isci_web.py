"""İşçi web arayüzü: sicil no → işe başla (makine) → işi kapat ekranı (adet, duruş) → tamam.

İşçinin açık işi yoksa form "işe başla", varsa "işi kapat" olarak açılır.
Giriş ve kapanış zamanlarını sunucu yazar; formda saat ya da vardiya seçimi yoktur.

Sunucu tarafında HTML üretilir; tek küçük JS dosyası var. Eski bilgisayarda
da hızlı açılması için dışarıdan font, çerçeve, resim yüklenmez.
"""
import datetime as dt
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from .. import kayit_servisi as ks
from ..db import Islem, DB
from ..durus import makinede
from ..hatalar import VeriHatasi

r = APIRouter(tags=["İşçi web"], include_in_schema=False)
sablon = Jinja2Templates(directory=Path(__file__).resolve().parent.parent / "templates")
_STATIK = Path(__file__).resolve().parent.parent / "static"


def _statik(ad: str) -> str:
    """/static/site.css?v=<değişme zamanı>: dosya değişince tarayıcı eski kopyayı kullanmaz."""
    return f"/static/{ad}?v={int((_STATIK / ad).stat().st_mtime)}"


sablon.env.globals["statik"] = _statik


SAYFALAR = ("/", "/giris", "/form", "/basla", "/kapat")


def gecici_hata_sayfasi(request: Request, mesaj: str):
    """Veritabanına ulaşılamayınca: sicil ekranı + uyarı. İşçi biraz sonra sicilini yeniden yazar."""
    return sablon.TemplateResponse(request, "sicil.html", {"hata": mesaj}, status_code=503)


def _saat_metni(zaman: str | None) -> str:
    """'2026-12-16 07:05:00' → '16.12.2026 07:05'"""
    if not zaman:
        return ""
    return dt.datetime.fromisoformat(str(zaman)).strftime("%d.%m.%Y %H:%M")


@r.get("/", response_class=HTMLResponse)
def sicil_ekrani(request: Request):
    return sablon.TemplateResponse(request, "sicil.html", {})


# Form okumak için uçlar async; veritabanı işi ise (sürücü bloklayıcı) iş parçacığında yapılır.
# Yoksa bir istek kilit beklerken (ör. aynı makinede eşzamanlı "Başla": UPDLOCK) bütün sunucu durur,
# kilidi tutan istek de bitemez: vardiya başında herkes aynı anda bastığında sunucu kilitleniyordu.
@r.post("/giris")
async def giris(request: Request, db: Islem = DB):
    form = await request.form()
    return await run_in_threadpool(_giris, request, db, form)


def _giris(request: Request, db: Islem, form):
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
    listeler = ks.form_listeleri(db, isci["SicilNo"], dt.datetime.now())
    if not acik and not deger and listeler["atama"]:
        deger = {"makine_kodu": listeler["atama"]["makine_kodu"]}
    sebepler = [(s["ad"], s["etiket"]) for s in makinede(db, acik["makine_kodu"], yalniz_takili=True) if s["uygun"]] if acik else []
    return sablon.TemplateResponse(request, "form.html", {
        "isci": isci, "acik": acik, "giris_metni": _saat_metni(acik["giris_zamani"]) if acik else "",
        "deger": deger, "hata": hata, "bilgi": bilgi, "sebepler": sebepler, **listeler}, status_code=durum)


@r.get("/form", response_class=HTMLResponse)
def form_ekrani(request: Request, sicil: str = "", basladi: str = "", db: Islem = DB):     # eksik/bozuk adres: sicil sayfasına döner
    bilgi = None
    if basladi:
        acik = ks.acik_is(db, sicil)
        if acik:
            bilgi = (f"İşe başladın: {acik['makine_kodu']}, giriş {_saat_metni(acik['giris_zamani'])}. "
                     "İş bitince bu ekrandan \"İşi kapat\"a bas.")
    return _form_sayfasi(request, db, sicil, {}, bilgi=bilgi)


async def _form_oku(request: Request) -> tuple[str, dict]:
    form = {k: v for k, v in (await request.form()).items()}
    # Sicil 5 karakterdir; SQL Server çok uzun metni sütunla karşılaştıramaz
    return str(form.pop("sicil", "")).strip()[:20], form


@r.post("/basla", response_class=HTMLResponse)
async def basla(request: Request, db: Islem = DB):
    sicil, form = await _form_oku(request)
    return await run_in_threadpool(_basla, request, db, sicil, form)


def _basla(request: Request, db: Islem, sicil: str, form: dict):
    try:
        ks.is_baslat(db, sicil, form)
    except VeriHatasi as e:
        db.con.rollback()
        # Ağ kesilip "Başla" tekrar gönderildiyse (ilk istek işi açmıştı): hata değil, başladı ekranı.
        acik = ks.acik_is(db, sicil)
        if acik and acik["makine_kodu"] == str(form.get("makine_kodu") or "").strip() and \
                dt.datetime.now() - dt.datetime.fromisoformat(str(acik["giris_zamani"])) <= dt.timedelta(minutes=10):
            return RedirectResponse(f"/form?sicil={acik['sicil_no']}&basladi=1", status_code=303)
        return _form_sayfasi(request, db, sicil, form, e.mesaj, 400)
    # Sicil ekranına dönmez: işçi kendi "işi kapat" ekranında kalır, sicilini yeniden girmez.
    isci = ks.isci_bul(db, sicil)
    return RedirectResponse(f"/form?sicil={isci['SicilNo']}&basladi=1", status_code=303)


@r.post("/kapat", response_class=HTMLResponse)
async def kapat(request: Request, db: Islem = DB):
    sicil, form = await _form_oku(request)
    return await run_in_threadpool(_kapat, request, db, sicil, form)


def _kapat(request: Request, db: Islem, sicil: str, form: dict):
    try:
        k = ks.is_kapat(db, sicil, form)
    except VeriHatasi as e:
        db.con.rollback()
        # Ağ kesilip "İşi kapat" tekrar gönderildiyse iş zaten kapanmıştır: "açık işin yok" hatası yerine onu göster.
        son = None if ks.acik_is(db, sicil) else ks.son_kapanan(db, sicil)
        if son:
            return sablon.TemplateResponse(request, "tamam.html", {
                "baslik": "İşin zaten kapatılmıştı",
                "satir": f"{son['isci_ad']}, {son['makine_kodu']}, {son['adet']} parça, "
                         f"kapanış {_saat_metni(son['kapanis_zamani'])}. Tekrar kapatmana gerek yok."})
        # Eski sayfanın sayıları yeni işin formuna taşınmaz
        return _form_sayfasi(request, db, sicil, {} if isinstance(e, ks.EskiSayfa) else form, e.mesaj, 400)
    return sablon.TemplateResponse(request, "tamam.html", {
        "baslik": "İşin kapatıldı",
        "satir": f"{k['isci_ad']}, {k['makine_kodu']}, {k['adet']} parça, "
                 f"kapanış {_saat_metni(k['kapanis_zamani'])}."})
