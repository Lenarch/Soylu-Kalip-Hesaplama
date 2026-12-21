"""Soylu Kalıp üretim API'si.

Çalıştırma (geliştirme):  uvicorn app.main:app --host 0.0.0.0 --port 8000
"""
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import MutableHeaders

from . import API_SURUMU, config, migrate
from .db import vt
from .hatalar import VeriHatasi
from .routers import atama, crud, guncelleme, isci_web, kayitlar, meta, oturum, rapor, siparis

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def baslangic(_app: FastAPI):
    migrate.uygula(vt)
    yield


# API belgesi üretimde kapalıdır (ayarlar.ini [sunucu] belgeler = acik ile açılır).
_belge = {} if config.BELGELER_ACIK else {"docs_url": None, "redoc_url": None, "openapi_url": None}
app = FastAPI(title="Soylu Kalıp Üretim API", version=API_SURUMU, lifespan=baslangic, **_belge)

for router in [isci_web.r, oturum.r, meta.r, kayitlar.r, atama.r, rapor.r, guncelleme.r, siparis.r, *crud.ROUTERLAR]:
    app.include_router(router)

app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")

# İşçi sayfası sadece kendi dosyalarını yükler; başka sitenin içine gömülemez.
_CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "frame-ancestors 'none'; form-action 'self'; base-uri 'none'")


_GIZLI_YOLLAR = ("/kayitlar", "/kullanicilar", "/oturum", "/tanimlar", "/rapor", "/atama", "/siparis")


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
                basliklar.setdefault("Referrer-Policy", "no-referrer")
                basliklar.setdefault("X-Frame-Options", "DENY")
                if basliklar.get("content-type", "").startswith("text/html") and not yol.startswith(("/docs", "/redoc")):
                    basliklar.setdefault("Content-Security-Policy", _CSP)
                if yol.startswith(_GIZLI_YOLLAR):
                    basliklar.setdefault("Cache-Control", "no-store")   # kişisel veri ara belleklerde kalmasın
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


app.add_middleware(GuvenlikBasliklari)
app.add_middleware(GovdeSiniri)   # en dışta: gövdeyi ilk o sayar


@app.exception_handler(VeriHatasi)
async def _veri_hatasi(_r: Request, e: VeriHatasi):
    return JSONResponse({"hata": e.mesaj}, status_code=e.durum)


@app.exception_handler(HTTPException)
async def _http_hatasi(_r: Request, e: HTTPException):
    return JSONResponse({"hata": e.detail}, status_code=e.status_code)


@app.exception_handler(RequestValidationError)
async def _dogrulama_hatasi(_r: Request, e: RequestValidationError):
    alanlar = ", ".join(str(h["loc"][-1]) for h in e.errors())
    return JSONResponse({"hata": f"Eksik ya da hatalı alan: {alanlar}"}, status_code=422)
