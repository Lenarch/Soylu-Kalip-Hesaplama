"""HTTPS: sertifika üretimi, ayar kontrolü ve gerçek bir TLS bağlantısı."""
import json
import socket
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request

import pytest

from conftest import BACKEND

pytest.importorskip("cryptography")
sys.path.insert(0, str(BACKEND))
import sertifika_olustur  # noqa: E402
from app import config  # noqa: E402


def test_sertifika_olusturulur_ve_ustune_yazilmaz(tmp_path):
    from cryptography import x509
    k = sertifika_olustur.olustur(["192.168.1.50", "soylu-sunucu"], klasor=tmp_path)
    s = x509.load_pem_x509_certificate((k / "sunucu.crt").read_bytes())
    san = s.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert "192.168.1.50" in [str(i) for i in san.get_values_for_type(x509.IPAddress)]
    assert {"soylu-sunucu", "localhost"} <= set(san.get_values_for_type(x509.DNSName))
    assert (k / "sunucu.key").read_bytes().startswith(b"-----BEGIN PRIVATE KEY")
    assert (k / "sunucu.cer").stat().st_size > 100
    eski = (k / "sunucu.key").read_bytes()
    with pytest.raises(SystemExit):
        sertifika_olustur.olustur(["192.168.1.50"], klasor=tmp_path)
    assert (k / "sunucu.key").read_bytes() == eski


def test_ssl_ayarlari(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SERTIFIKA", "")
    monkeypatch.setattr(config, "SERTIFIKA_ANAHTARI", "")
    assert config.ssl_ayarlari() == {}                     # ayar yoksa HTTP
    monkeypatch.setattr(config, "SERTIFIKA", str(tmp_path / "yok.crt"))
    with pytest.raises(SystemExit):                        # anahtar eksik: açılmaz
        config.ssl_ayarlari()
    monkeypatch.setattr(config, "SERTIFIKA_ANAHTARI", str(tmp_path / "yok.key"))
    with pytest.raises(SystemExit):                        # dosya yok: açılmaz
        config.ssl_ayarlari()
    k = sertifika_olustur.olustur(["127.0.0.1"], klasor=tmp_path / "s")
    monkeypatch.setattr(config, "SERTIFIKA", str(k / "sunucu.crt"))
    monkeypatch.setattr(config, "SERTIFIKA_ANAHTARI", str(k / "sunucu.key"))
    assert config.ssl_ayarlari() == {"ssl_certfile": str(k / "sunucu.crt"), "ssl_keyfile": str(k / "sunucu.key")}


def test_sunucu_https_ile_calisir(tmp_path, monkeypatch):
    import uvicorn
    from app.main import app
    k = sertifika_olustur.olustur(["127.0.0.1"], klasor=tmp_path)
    monkeypatch.setattr(config, "SERTIFIKA", str(k / "sunucu.crt"))
    monkeypatch.setattr(config, "SERTIFIKA_ANAHTARI", str(k / "sunucu.key"))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    sunucu = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning",
                                           lifespan="off", **config.ssl_ayarlari()))
    t = threading.Thread(target=sunucu.run, daemon=True)
    t.start()
    try:
        for _ in range(100):
            if sunucu.started:
                break
            time.sleep(0.05)
        guvenilir = ssl.create_default_context(cafile=str(k / "sunucu.crt"))
        govde = json.dumps({"kullanici_adi": "yok", "sifre": "x"}).encode()
        istek = urllib.request.Request(f"https://127.0.0.1:{port}/oturum/giris", data=govde,
                                       headers={"Content-Type": "application/json"}, method="POST")
        try:
            urllib.request.urlopen(istek, context=guvenilir, timeout=10)
        except urllib.error.HTTPError as e:   # şifreli bağlantı kuruldu, sunucu cevap verdi
            assert e.code in (401, 500)
        # Sertifikası tanınmayan istemci bağlanmaz (araya giren sahte sunucuya da bağlanmaz).
        with pytest.raises(urllib.error.URLError) as h:
            urllib.request.urlopen(f"https://127.0.0.1:{port}/", context=ssl.create_default_context(), timeout=10)
        assert "CERTIFICATE_VERIFY_FAILED" in str(h.value)
        # Şifresiz HTTP isteği kabul edilmez.
        with pytest.raises(Exception):
            urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5).read()
    finally:
        sunucu.should_exit = True
        t.join(timeout=10)
