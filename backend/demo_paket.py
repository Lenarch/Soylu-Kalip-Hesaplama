"""Tek tıkla demo: örnek veriyle sunucuyu açar ve masaüstü uygulamasını başlatır.

Exe olarak (SoyluUretim-Demo-Baslat) ya da `python demo_paket.py` ile çalışır. Python kurulu olması gerekmez (exe).
- Bütün demo dosyaları bu bilgisayarın yerel klasöründe durur (%LOCALAPPDATA%\\SoyluUretimDemo); her açılışta sıfırdan
  kurulur. Paylaşılan klasöre anahtar ya da veritabanı yazılmaz.
- Gerçek sunucunun ayar dosyasına (%APPDATA%\\SoyluUretim\\masaustu.json) dokunulmaz: masaüstü ayrı demo ayarıyla açılır.
- Sunucu yalnız bu bilgisayardan erişilebilir (127.0.0.1). Gerçek ayarlar.ini, gerçek veritabanı okunmaz.
Giriş: mudur / demo123 ya da amir / demo123.
"""
import datetime as dt
import json
import os
import re
import secrets
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

DONMUS = getattr(sys, "frozen", False)
KAYNAK = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))      # exe içinde paketlenmiş dosyalar
EXE_KLASORU = Path(sys.executable).resolve().parent if DONMUS else Path(__file__).resolve().parent
SIFRE = "demo123"


def _sema_ve_ornek() -> tuple[str, str]:
    if DONMUS:
        return (KAYNAK / "demo_veri" / "schema_sqlite.sql").read_text(encoding="utf-8"), \
               (KAYNAK / "demo_veri" / "seed.sql").read_text(encoding="utf-8")
    return (KAYNAK / "tests" / "schema_sqlite.sql").read_text(encoding="utf-8"), \
           (KAYNAK.parent / "db" / "seed.sql").read_text(encoding="utf-8")


def bos_port(tercih: int = 8000) -> int:
    for p in [tercih, *range(8001, 8100)]:
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    raise RuntimeError("Boş port bulunamadı.")


def hazirla(klasor: Path, port: int) -> dict:
    """Demo klasörünü sıfırdan kurar ve sunucu ortamını ayarlar. Masaüstünün demo ayar dosyasının yolunu döner.
    (app modülleri bu fonksiyondan SONRA içe aktarılmalı: ayarları ortam değişkenlerinden okur.)"""
    klasor.mkdir(parents=True, exist_ok=True)
    for ad in ("demo.db", "masaustu_demo.json", "ayarlar.ini"):
        try:
            (klasor / ad).unlink()
        except FileNotFoundError:
            pass
    (klasor / "ayarlar.ini").write_text("; demo: gerçek ayarlar.ini okunmaz\n", encoding="utf-8")
    db = klasor / "demo.db"
    sema, ornek = _sema_ve_ornek()
    con = sqlite3.connect(db)
    con.executescript(sema)
    con.executescript(re.sub(r"\bN'", "'", ornek))
    bugun = dt.date.today().isoformat()
    con.execute("UPDATE TblVardiyaAtama SET tarih = ?", (bugun,))          # atama ve örnek iş bugüne
    con.execute("UPDATE TblIsciVardiyaKayit SET vardiya_tarih = ?, giris_zamani = ? || substr(giris_zamani, 11), "
                "kapanis_zamani = ? || substr(kapanis_zamani, 11)", (bugun, bugun, bugun))
    con.commit()
    con.close()
    os.environ.update({
        "SOYLU_AYARLAR": str(klasor / "ayarlar.ini"),
        "SOYLU_DB": f"sqlite:///{db}",
        "SOYLU_GIZLI": secrets.token_hex(32),            # her açılışta yeni: demo oturumu başka sunucuda geçmez
        "SOYLU_BELGELER": "kapali",
        "SOYLU_PORT": str(port),
    })
    return {"db": db, "ayar": klasor / "masaustu_demo.json", "sunucu": f"http://127.0.0.1:{port}"}     # localhost her istekte 2 saniye bekletiyordu


def ayar_yaz(ayar_yolu: Path, sunucu: str) -> None:
    """Demo kullanıcılarını ekler ve masaüstünün demo ayarını yazar."""
    from app.db import vt
    from app.guvenlik import sifre_ozeti
    with vt.islem() as db:
        for ad, rol, adsoyad in [("mudur", "MUDUR", "Demo Müdür"), ("amir", "AMIR", "Demo Amir")]:
            db.ekle("TblKullanici", {"kullanici_adi": ad, "ad_soyad": adsoyad, "rol": rol, "sifre_ozeti": sifre_ozeti(SIFRE)})
    ayar_yolu.write_text(json.dumps({"sunucu": sunucu, "kullanici_adi": "mudur"},
                                    ensure_ascii=False, indent=2), encoding="utf-8")


def masaustunu_ac(ayar_yolu: Path) -> subprocess.Popen | None:
    exe = sorted(EXE_KLASORU.glob("SoyluUretim-Masaustu-*.exe"))
    if not exe:
        print("  Masaüstü uygulaması bu klasörde bulunamadı (SoyluUretim-Masaustu-*.exe).")
        return None
    return subprocess.Popen([str(exe[-1])], env={**os.environ, "SOYLU_MASAUSTU_AYAR": str(ayar_yolu)}, cwd=str(EXE_KLASORU))


def main() -> None:
    klasor = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "SoyluUretimDemo"
    port = bos_port()
    yol = hazirla(klasor, port)
    if not DONMUS:
        sys.path.insert(0, str(KAYNAK))
    ayar_yaz(yol["ayar"], yol["sunucu"])
    import uvicorn
    from app.main import app
    sunucu = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=sunucu.run, daemon=True)
    t.start()
    for _ in range(200):
        if sunucu.started:
            break
        time.sleep(0.05)
    print("\n  SOYLU ÜRETİM TAKİP – DEMO")
    print(f"  Sunucu: {yol['sunucu']}  (yalnız bu bilgisayar; örnek veri, her açılışta sıfırlanır)")
    print(f"  Giriş : mudur / {SIFRE}   ya da   amir / {SIFRE}")
    print(f"  İşçi sayfası (tarayıcıda): {yol['sunucu']}/   sicil: 00123, 00101, 00150")
    print("  Demo dosyaları:", klasor)
    print("  Kapatmak için bu pencereyi kapatın.\n")
    masaustunu_ac(yol["ayar"])
    try:
        while t.is_alive():
            t.join(1)
    except KeyboardInterrupt:
        sunucu.should_exit = True


if __name__ == "__main__":
    main()
