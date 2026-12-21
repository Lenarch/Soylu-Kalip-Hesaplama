import os
import re
import sqlite3
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
os.environ.setdefault("SOYLU_GIZLI", "test-anahtari")
os.environ.setdefault("SOYLU_DB", "sqlite:///:memory:")
os.environ.setdefault("SOYLU_BELGELER", "acik")   # /docs testleri için; üretimde kapalı

from fastapi.testclient import TestClient  # noqa: E402

from app import config  # noqa: E402
from app.db import vt  # noqa: E402
from app.guvenlik import sifre_ozeti  # noqa: E402
from app.main import app  # noqa: E402

SEED = (BACKEND.parent / "db" / "seed.sql").read_text(encoding="utf-8")


@pytest.fixture()
def istemci(tmp_path, monkeypatch):
    yol = tmp_path / "test.db"
    con = sqlite3.connect(yol)
    con.executescript((BACKEND / "tests" / "schema_sqlite.sql").read_text(encoding="utf-8"))
    con.executescript(re.sub(r"\bN'", "'", SEED))
    for ad, rol in [("mudur", "MUDUR"), ("amir", "AMIR")]:
        con.execute("INSERT INTO TblKullanici (kullanici_adi, ad_soyad, sifre_ozeti, rol) VALUES (?,?,?,?)",
                    (ad, ad.title(), sifre_ozeti("sifre123"), rol))
    con.commit()
    con.close()
    monkeypatch.setattr(vt, "lehce", "sqlite")
    monkeypatch.setattr(vt, "yol", str(yol))
    monkeypatch.setattr(config, "GUNCELLEME_KLASORU", tmp_path / "guncellemeler")
    with TestClient(app) as c:
        yield c


def _token(c, ad):
    r = c.post("/oturum/giris", json={"kullanici_adi": ad, "sifre": "sifre123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture()
def mudur(istemci):
    return _token(istemci, "mudur")


@pytest.fixture()
def amir(istemci):
    return _token(istemci, "amir")
