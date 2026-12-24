"""Tek tıkla demo (demo_paket.py): ayrı bir süreçte gerçekten kurulur, masaüstü
köprüsüyle girilir ve beş "yakında" ekranının uçları cevap verir. Demo dosyaları yalnız verilen klasöre yazılır."""
import os
import socket
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
MASAUSTU = BACKEND.parent / "masaustu"

BETIK = r'''
import sys, threading, time, datetime as dt
from pathlib import Path
sys.path[:0] = [{backend!r}, {masaustu!r}]
import demo_paket as d
klasor, port = Path({klasor!r}), {port}
yol = d.hazirla(klasor, port)
assert yol["sunucu"] == f"http://127.0.0.1:{{port}}"                 # localhost her istekte 2 saniye bekletiyordu
d.ayar_yaz(yol["ayar"], yol["sunucu"])
import uvicorn
from app.main import app
srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
threading.Thread(target=srv.run, daemon=True).start()
for _ in range(200):
    if srv.started: break
    time.sleep(0.05)
from uygulama import Kopru
k = Kopru(ayar_dosyasi=yol["ayar"])
g = k.giris(yol["sunucu"], "mudur", "demo123")
assert g["durum"] == 200 and g["veri"]["rol"] == "MUDUR", g
bugun = dt.date.today().isoformat()
for adres, p in [("/atama/gun", {{"tarih": bugun}}), ("/tanimlar/kalip", None), ("/tanimlar/kalip-takili", None),
                 ("/tanimlar/parca-ozet", None), ("/tanimlar/isci", None), ("/kullanicilar", None),
                 ("/rapor/isci-aylik", {{"bas_ay": bugun[:7], "bit_ay": bugun[:7]}}),
                 ("/rapor/durus-kaynak", {{"bas": bugun, "bit": bugun}})]:
    r = k.istek("GET", adres, None, p)
    assert r["durum"] == 200, (adres, r)
plan = k.istek("GET", "/atama/gun", None, {{"tarih": bugun}})["veri"]
assert any(a["isci_ad"] == "Burak" for a in plan["atamalar"])                 # örnek atama bugüne taşındı
assert k.istek("GET", "/rapor/durus-kaynak", None, {{"bas": bugun, "bit": bugun}})["veri"]["toplam_dakika"] == 35
srv.should_exit = True
print("DEMO_TAMAM")
'''


def test_tek_tikla_demo_kurulur_ve_girilir(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    klasor = tmp_path / "demo"
    betik = BETIK.format(backend=str(BACKEND), masaustu=str(MASAUSTU), klasor=str(klasor), port=port)
    r = subprocess.run([sys.executable, "-c", betik], capture_output=True, text=True, encoding="utf-8", timeout=180,
                       env={k: v for k, v in os.environ.items() if not k.startswith("SOYLU_")})
    assert "DEMO_TAMAM" in r.stdout, r.stdout + r.stderr
    assert {"ayarlar.ini", "demo.db", "masaustu_demo.json"} <= {p.name for p in klasor.iterdir()}
