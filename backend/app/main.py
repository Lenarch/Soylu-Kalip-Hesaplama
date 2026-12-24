"""Soylu Kalıp üretim API'si.

Çalıştırma (geliştirme):  uvicorn app.main:app --port 8000
"""
import datetime
import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import MutableHeaders
from starlette.requests import ClientDisconnect

from . import API_SURUMU, config, kayit_servisi, migrate, surum_kilidi, tekrar
from .db import vt
from .hatalar import GeciciHata, KilitlenmeHata, VeriHatasi
from .routers import atama, crud, durus, isci_web, kayitlar, meta, musteri, oturum, rapor, siparis

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


class _SikIstekSuzgeci(logging.Filter):
    """Açık duran her ekran 20 saniyede bir bildirim sorar; günlük yalnız yeniden başlarken döndüğü için bu satırlar
    aylar içinde dosyayı şişirip gerçek hataları gizlerdi. Başarılı olanlar yazılmaz, hatalı olanlar yazılır."""
    YOLLAR = ("/kayitlar/bekleyen-izle", "/saglik")

    def filter(self, kayit: logging.LogRecord) -> bool:
        a = kayit.args      # uvicorn: (istemci, yöntem, yol, http sürümü, durum)
        return not (isinstance(a, tuple) and len(a) == 5 and a[4] == 200 and str(a[2]).split("?")[0] in self.YOLLAR)


logging.getLogger("uvicorn.access").addFilter(_SikIstekSuzgeci())

OTOMATIK_KAPATMA_SN = 60


def _otomatik_kapat() -> None:
    gunluk = logging.getLogger("soylu.otomatik")
    try:
        with vt.islem() as db:
            n = kayit_servisi.otomatik_kapat(db)
        if n:
            gunluk.info("%d iş 24 saat açık kaldığı için otomatik kapatıldı.", n)
    except Exception:   # veritabanı kısa süre kapalı olabilir; bir sonraki turda yeniden denenir
        gunluk.exception("Otomatik iş kapatma çalışmadı.")


async def _otomatik_kapatma_dongusu() -> None:
    while True:
        await asyncio.sleep(OTOMATIK_KAPATMA_SN)
        await run_in_threadpool(_otomatik_kapat)


@asynccontextmanager
async def baslangic(_app: FastAPI):
    surum_kilidi.denetle(vt)    # eski sunucu sürümü, yeni veritabanına dokunmadan durur
    migrate.uygula(vt)
    await run_in_threadpool(_otomatik_kapat)
    gorev = asyncio.create_task(_otomatik_kapatma_dongusu())
    try:
        yield
    finally:
        gorev.cancel()


# API belgesi üretimde kapalıdır (ayarlar.ini [sunucu] belgeler = acik ile açılır).
_belge = {} if config.BELGELER_ACIK else {"docs_url": None, "redoc_url": None, "openapi_url": None}
app = FastAPI(title="Soylu Kalıp Üretim API", version=API_SURUMU, lifespan=baslangic, **_belge)

for router in [isci_web.r, oturum.r, meta.r, kayitlar.r, atama.r, rapor.r, durus.r, siparis.r, siparis.stok_r, musteri.r, *crud.ROUTERLAR]:
    app.include_router(router)

app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")

# İşçi sayfası sadece kendi dosyalarını yükler; başka sitenin içine gömülemez.
_CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "frame-ancestors 'none'; form-action 'self'; base-uri 'none'")




class GuvenlikBasliklari:
    """Her cevaba güvenlik başlıklarını ekler. Saf ASGI: isteği ayrı görevde okumaz, böylece
    gövde sınırının 413 hatası olduğu gibi iletilir."""

    def __init__(self, uygulama):
        self.uygulama = uygulama

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.uygulama(scope, receive, send)
        yol = scope.get("path", "")

        async def gonder(mesaj):
            if mesaj["type"] == "http.response.start":
                basliklar = MutableHeaders(scope=mesaj)
                basliklar.setdefault("X-Content-Type-Options", "nosniff")
                basliklar["X-Sunucu-Saati"] = datetime.datetime.now().isoformat(timespec="milliseconds")   # masaüstü bunu kullanır
                basliklar.setdefault("Referrer-Policy", "no-referrer")
                basliklar.setdefault("X-Frame-Options", "DENY")
                if basliklar.get("content-type", "").startswith("text/html") and not yol.startswith(("/docs", "/redoc")):
                    basliklar.setdefault("Content-Security-Policy", _CSP)
                # Kişisel veri ara belleklerde kalmasın. İşçi sayfaları hariç: orada geri tuşu "formu yeniden gönder" uyarısı verirdi.
                if not yol.startswith("/static/") and not basliklar.get("content-type", "").startswith("text/html"):
                    basliklar.setdefault("Cache-Control", "no-store")
            await send(mesaj)

        await self.uygulama(scope, receive, gonder)


GOVDE_SINIRI = 1_000_000   # 1 MB: en büyük meşru istek birkaç KB'tır


class _GovdeCokBuyuk(HTTPException):
    def __init__(self):
        super().__init__(413, "İstek çok büyük.")


class GovdeSiniri:
    """İstek gövdesini gerçekten okunan bayt sayısıyla sınırlar. Content-Length yazmayan
    (parça parça / chunked) isteklerde de çalışır: sınır aşılınca okuma kesilir, 413 döner."""

    def __init__(self, uygulama, sinir: int = GOVDE_SINIRI):
        self.uygulama, self.sinir = uygulama, sinir

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.uygulama(scope, receive, send)
        basliklar = dict(scope.get("headers") or [])
        uzunluk = basliklar.get(b"content-length")
        if uzunluk is not None and (not uzunluk.isdigit() or int(uzunluk) > self.sinir):
            return await self._reddet(send)
        okunan, basladi = 0, False

        async def say():
            nonlocal okunan
            mesaj = await receive()
            if mesaj["type"] == "http.request":
                okunan += len(mesaj.get("body", b""))
                if okunan > self.sinir:
                    raise _GovdeCokBuyuk()
            return mesaj

        async def gonder(mesaj):
            nonlocal basladi
            if mesaj["type"] == "http.response.start":
                basladi = True
            await send(mesaj)

        try:
            await self.uygulama(scope, say, gonder)
        except _GovdeCokBuyuk:
            if not basladi:
                await self._reddet(send)

    @staticmethod
    async def _reddet(send):
        await JSONResponse({"hata": "İstek çok büyük."}, status_code=413)({"type": "http"}, None, send)


app.add_middleware(tekrar.KilitTekrari)   # en içte
app.add_middleware(GuvenlikBasliklari)
app.add_middleware(GovdeSiniri)   # gövdeyi ilk o sayar


@app.exception_handler(VeriHatasi)
async def _veri_hatasi(_r: Request, e: VeriHatasi):
    return JSONResponse({"hata": e.mesaj}, status_code=e.durum)


@app.exception_handler(GeciciHata)
async def _gecici_hata(istek: Request, e: GeciciHata):
    if isinstance(e, KilitlenmeHata) and "soylu_kilit" in istek.scope:
        istek.scope["soylu_kilit"]["kilitlendi"] = True
    if istek.url.path in isci_web.SAYFALAR:     # işçi sayfası: JSON değil, okunur ekran
        return isci_web.gecici_hata_sayfasi(istek, e.mesaj)
    return JSONResponse({"hata": e.mesaj}, status_code=503)


@app.exception_handler(ClientDisconnect)
async def _istemci_gitti(_r: Request, _e: ClientDisconnect):
    return Response(status_code=499)    # tabletin ağı koptu: cevabı okuyan yok, günlüğe hata dökümü yazılmasın


@app.exception_handler(UnicodeEncodeError)
async def _bozuk_karakter(_r: Request, _e: UnicodeEncodeError):
    return JSONResponse({"hata": "Metinde geçersiz bir karakter var."}, status_code=400)


@app.exception_handler(HTTPException)
async def _http_hatasi(_r: Request, e: HTTPException):
    return JSONResponse({"hata": e.detail}, status_code=e.status_code)


@app.exception_handler(RequestValidationError)
async def _dogrulama_hatasi(_r: Request, e: RequestValidationError):
    alanlar = ", ".join(str(h["loc"][-1]) for h in e.errors())
    return JSONResponse({"hata": f"Eksik ya da hatalı alan: {alanlar}"}, status_code=422)
