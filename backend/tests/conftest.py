import os
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
os.environ.setdefault("SOYLU_GIZLI", "test-anahtari")
os.environ.setdefault("SOYLU_DB", "sqlite:///:memory:")
os.environ.setdefault("SOYLU_BELGELER", "acik")   # /docs testleri için; üretimde kapalı

from fastapi.testclient import TestClient  # noqa: E402

from app.db import vt  # noqa: E402
from app.guvenlik import sifre_ozeti  # noqa: E402
from app.main import app  # noqa: E402
from app.routers import kayitlar  # noqa: E402
import vt_hazirla  # noqa: E402

# Özet hesabı bilerek yavaştır; her testte aynı iki hesap için bir kez hesaplanır.
KULLANICILAR = [(ad, ad.title(), sifre_ozeti("sifre123"), rol) for ad, rol in [("mudur", "MUDUR"), ("amir", "AMIR")]]


@pytest.fixture()
def istemci(tmp_path, monkeypatch):
    cs = vt_hazirla.hazirla(tmp_path / "test.db", KULLANICILAR)
    vt_hazirla.ayarla(vt, cs, lambda n, a, v: monkeypatch.setattr(n, a, v, raising=False))
    kayitlar._son_sayi["anahtar"] = None    # SQL Server'da veritabanı hep aynı: önceki testin sayısı kalmasın
    with TestClient(app, client=("127.0.0.1", 50000)) as c:
        yield c


def _token(c, ad):
    r = c.post("/oturum/giris", json={"kullanici_adi": ad, "sifre": "sifre123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture()
def burak_mk170(istemci):
    """Burak (00123) örnek veride yalnız Mk 100 yetkili; bu testte Mk 170 yetkisi de var."""
    with vt.islem() as db:
        db.ekle("TblIsciPres", {"isci_id": 2, "pres_id": 2})


@pytest.fixture()
def mudur(istemci):
    return _token(istemci, "mudur")


@pytest.fixture()
def amir(istemci):
    return _token(istemci, "amir")
