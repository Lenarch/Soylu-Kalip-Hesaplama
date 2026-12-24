"""İşçi sayfasını gerçek tarayıcıda dener (Playwright). Playwright kurulu değilse atlanır."""
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest
import vt_hazirla

sync_api = pytest.importorskip("playwright.sync_api")

BACKEND = Path(__file__).resolve().parent.parent


def _bos_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def sunucu(tmp_path_factory):
    yol = vt_hazirla.hazirla(tmp_path_factory.mktemp("tarayici") / "t.db")
    port = _bos_port()
    ortam = {**os.environ, "SOYLU_DB": yol, "SOYLU_GIZLI": "x"}
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)],
                         cwd=BACKEND, env=ortam, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    adres = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            urllib.request.urlopen(adres + "/saglik")
            break
        except OSError:
            time.sleep(0.1)
    yield adres, yol
    p.terminate()
    p.wait(5)


@pytest.fixture(scope="module")
def tarayici():
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as e:  # tarayıcı indirilmemişse
            pytest.skip(f"Chromium yok: {e}")
        yield b
        b.close()


def _is_ac(adres, sicil, makine):
    """Formdan geçmeden işçiye açık iş açar (zaten açıksa dokunmaz)."""
    veri = urllib.parse.urlencode({"sicil": sicil, "makine_kodu": makine}).encode()
    try:
        urllib.request.urlopen(adres + "/basla", veri)
    except urllib.error.HTTPError as e:
        assert e.code == 400  # açık işi zaten var


@pytest.fixture()
def sayfa(tarayici):
    s = tarayici.new_page(viewport={"width": 1280, "height": 800})
    yield s
    s.close()


def test_toplam_durus_canli(sunucu, sayfa):
    _is_ac(sunucu[0], "00123", "Mk 100")
    sayfa.goto(f"{sunucu[0]}/form?sicil=00123")
    sayfa.fill("input[name=pres_arizasi]", "20")
    sayfa.fill("input[name=kalip_degisimi]", "35")
    sayfa.fill("input[name=ara_olcum]", "-5")  # eksi sayılmaz
    assert sayfa.inner_text("#toplam") == "55"


def test_kapatirken_sadece_makinenin_parcalari(sunucu, sayfa):
    _is_ac(sunucu[0], "00123", "Mk 100")
    sayfa.goto(f"{sunucu[0]}/form?sicil=00123")
    assert sayfa.inner_text("#acik-makine") == "Mk 100"
    secenek = sayfa.eval_on_selector_all("input[name=parca_kodu]", "os => os.filter(o => o.value).map(o => o.value)")
    assert secenek == ["P-1001"]


def test_parca_aramasi_suzer(sunucu, sayfa):
    _is_ac(sunucu[0], "00123", "Mk 100")  # bu preste yalnız P-1001 çıkar
    sayfa.goto(f"{sunucu[0]}/form?sicil=00123")
    gorunen = lambda: sayfa.eval_on_selector_all(  # noqa: E731
        "#parca_listesi .makine", "ks => ks.filter(k => !k.hidden).map(k => k.querySelector('input').value)")
    assert gorunen() == ["P-1001"] and sayfa.locator("input[name=parca_kodu]:checked").count() == 0
    sayfa.click("button[type=submit]")  # parça seçmeden kapatılamaz
    assert sayfa.inner_text("#istemci-hata") == "Parça seç."
    assert sayfa.evaluate("document.activeElement.id") == "parca_ara"
    sayfa.fill("#parca_ara", "p 1001")  # tek eşleşme: seçilir
    assert gorunen() == ["P-1001"] and sayfa.is_checked("input[value='P-1001']")
    sayfa.press("#parca_ara", "Enter")
    assert sayfa.evaluate("document.activeElement.id") == "adet"
    sayfa.fill("#parca_ara", "zzz")
    assert sayfa.is_visible("#parca_yok")


def test_enter_sonraki_alana_gecer(sunucu, sayfa):
    _is_ac(sunucu[0], "00123", "Mk 100")
    sayfa.goto(f"{sunucu[0]}/form?sicil=00123")
    sayfa.fill("#adet", "100")
    sayfa.press("#adet", "Enter")
    assert sayfa.evaluate("document.activeElement.name") == "vardiya_basi_olcum"
    assert sayfa.url.endswith("/form?sicil=00123")  # gönderilmedi


def test_makinesiz_ise_baslanmaz(sunucu, sayfa):
    sayfa.goto(f"{sunucu[0]}/form?sicil=00150")
    assert sayfa.locator("input[name=vardiya_id]").count() == 0  # vardiya seçimi yok
    assert sayfa.locator("input[name=makine_kodu]:checked").count() == 0  # 00150'nin ataması yok
    istekler = []
    sayfa.on("request", lambda r: istekler.append(r.url) if r.method == "POST" else None)
    sayfa.click("button[type=submit]")
    assert sayfa.inner_text("#istemci-hata") == "Makine seç."
    assert istekler == []


def test_makine_aramasi_suzer(sunucu, sayfa):
    sayfa.goto(f"{sunucu[0]}/form?sicil=00150")
    gorunen = lambda: sayfa.eval_on_selector_all(  # noqa: E731
        ".makine", "ks => ks.filter(k => !k.hidden).map(k => k.dataset.kod)")
    assert gorunen() == ["Mk 100", "Mk 170", "Mk 300"]
    sayfa.fill("#makine_ara", "1")
    assert gorunen() == ["Mk 100", "Mk 170"]
    assert sayfa.locator("input[name=makine_kodu]:checked").count() == 0  # iki eşleşme: seçmez
    sayfa.fill("#makine_ara", "mk 100")
    assert gorunen() == ["Mk 100"] and sayfa.is_checked("input[value='Mk 100']")
    sayfa.fill("#makine_ara", "999")
    assert gorunen() == ["Mk 100"]  # seçili olan gizlenmez
    assert sayfa.is_visible("#makine_yok")
    sayfa.fill("#makine_ara", "")
    sayfa.click("text=Mk 300")  # dokunarak seçme
    sayfa.fill("#makine_ara", "mk 10")  # başka makine tek eşleşme: eski seçim gizlenir
    assert gorunen() == ["Mk 100"] and sayfa.is_checked("input[value='Mk 100']")
    sayfa.fill("#makine_ara", "")
    sayfa.click("text=Mk 300")
    assert sayfa.is_checked("input[value='Mk 300']")


def test_tam_akis_ve_cift_tiklama(sunucu, sayfa):
    adres, yol = sunucu
    istekler = []
    sayfa.on("request", lambda r: istekler.append(r.url) if r.method == "POST" and "/giris" not in r.url else None)

    sayfa.goto(adres + "/")  # gelince: işe başla
    sayfa.fill("#sicil", "00101")
    sayfa.press("#sicil", "Enter")
    sayfa.wait_for_url("**/form?sicil=00101")
    sayfa.fill("#makine_ara", "MK-170")  # tek eşleşme kendiliğinden seçilir
    assert sayfa.is_checked("input[name=makine_kodu][value='Mk 170']")
    sayfa.dblclick("button[type=submit]")
    sayfa.wait_for_selector("text=İşe başladın")
    assert len(istekler) == 1
    assert "/form?sicil=00101" in sayfa.url  # sicil yeniden sorulmaz, kendi ekranında kalır

    sayfa.fill("#parca_ara", "1002")
    sayfa.fill("#adet", "640")
    sayfa.fill("input[name=destacker_ayari]", "12")
    sayfa.dblclick("button[type=submit]")
    sayfa.wait_for_selector("text=İşin kapatıldı")
    assert len(istekler) == 2

    from app.db import Veritabani
    with Veritabani(yol).islem() as db:
        satir = db.tek("SELECT makine_kodu, adet, toplam_durus, giris_zamani, kapanis_zamani "
                       "FROM TblIsciVardiyaKayit WHERE sicil_no = '00101'")
    assert (satir["makine_kodu"], satir["adet"], satir["toplam_durus"]) == ("Mk 170", 640, 12)
    assert satir["giris_zamani"] and satir["kapanis_zamani"] >= satir["giris_zamani"]


def test_sayfa_hafif_ve_disariya_istek_yok(sunucu, sayfa):
    boyut, disari = [0], []
    def cevap(r):
        if not r.url.startswith(sunucu[0]):
            disari.append(r.url)
        else:
            boyut[0] += len(r.body())
    sayfa.on("response", cevap)
    sayfa.goto(f"{sunucu[0]}/form?sicil=00123")
    sayfa.wait_for_load_state("networkidle")
    assert disari == []
    assert boyut[0] < 40_000, f"{boyut[0]} bayt"


def test_klavye_odagi_gorunur(sunucu, sayfa):
    sayfa.goto(sunucu[0] + "/")
    assert sayfa.evaluate("document.activeElement.id") == "sicil"
    stil = sayfa.eval_on_selector("#sicil", "e => getComputedStyle(e).outlineStyle")
    assert stil != "none"


def test_dar_ekranda_tasma_yok(sunucu, tarayici):
    s = tarayici.new_page(viewport={"width": 390, "height": 844})
    s.goto(f"{sunucu[0]}/form?sicil=00123")
    genislik = s.evaluate("document.documentElement.scrollWidth")
    s.close()
    assert genislik <= 390


def test_kesik_agda_dugme_kilitli_kalmaz(sunucu, sayfa):
    """Debug turu 2: cevap gelmezse (ağ koptu) düğme "Gönderiliyor"da sonsuza dek kilitli kalıyordu;
    işçi sayfayı yenilemeyi bilmiyorsa işi kapatamıyordu. Artık 15 sn sonra "Tekrar gönder" olur.
    (Tekrar gönderimin ikinci kayıt açmadığını test_eszamanli.py dener.)"""
    adres, _ = sunucu
    sayfa.clock.install()
    sayfa.goto(adres + "/form?sicil=00150")
    sayfa.locator("input[name=makine_kodu]").first.check()
    # İstek yola çıkmış ama cevap gelmemiş gibi: gönderim burada durdurulur (form.js'in işinden sonra)
    sayfa.evaluate("() => document.getElementById('kayit').addEventListener('submit', (e) => e.preventDefault())")
    sayfa.locator("button[type=submit]").click()
    durum = "() => { const b = document.querySelector('button[type=submit]'); return [b.disabled, b.textContent]; }"
    assert sayfa.evaluate(durum) == [True, "Gönderiliyor"]           # çift dokunma yine engelli
    sayfa.clock.run_for(5000)
    assert sayfa.evaluate(durum) == [True, "Gönderiliyor"]
    sayfa.clock.run_for(11000)
    assert sayfa.evaluate(durum) == [False, "Tekrar gönder"]


def test_enter_butun_alanlari_sirayla_gezer_son_alanda_gonderir(sunucu, sayfa):
    _is_ac(sunucu[0], "00123", "Mk 100")
    sayfa.goto(f"{sunucu[0]}/form?sicil=00123")
    istekler = []
    sayfa.on("request", lambda r: istekler.append(r.url) if r.method == "POST" else None)
    adlar = sayfa.eval_on_selector_all("#adet, .durus-giris, #diger_aciklama", "es => es.map(e => e.name)")
    assert adlar[0] == "adet" and adlar[-1] == "diger_durus" and len(adlar) > 5
    sayfa.focus("#adet")
    gezilen = ["adet"]
    for _ in adlar[1:]:
        sayfa.keyboard.press("Enter")
        gezilen.append(sayfa.evaluate("document.activeElement.name"))
    assert gezilen == adlar and sayfa.locator("#istemci-hata").count() == 0     # arada gönderilmedi
    sayfa.keyboard.press("Enter")                                               # son alan: gönderir, parça seçili değil
    assert sayfa.inner_text("#istemci-hata") == "Parça seç."
    assert sayfa.get_attribute("#istemci-hata", "role") == "alert"
    assert istekler == []


def test_hatadan_sonra_toplam_durus_dogru_acilir(sunucu, sayfa):
    """Sunucu formu hatayla geri gönderince yazılan dakikalar duruyor; toplam da 0'dan değil onlardan başlamalı."""
    _is_ac(sunucu[0], "00123", "Mk 100")
    sayfa.goto(f"{sunucu[0]}/form?sicil=00123")
    sayfa.fill("#parca_ara", "1001")
    sayfa.fill("#adet", "-5")
    sayfa.fill("input[name=pres_arizasi]", "20")
    sayfa.fill("input[name=kalip_degisimi]", "15")
    with sayfa.expect_navigation():
        sayfa.click("button[type=submit]")
    assert sayfa.locator(".hata.kutu").count() == 1
    assert sayfa.input_value("input[name=pres_arizasi]") == "20"
    assert sayfa.inner_text("#toplam") == "35"


def test_geri_donunce_dugme_yeniden_acilir(sunucu, sayfa):
    """Tarayıcı "Geri"de sayfayı kilitli düğmeyle getirir (pageshow): düğme açılmalı, eski sayaç yazısını değiştirmemeli."""
    sayfa.clock.install()
    sayfa.goto(f"{sunucu[0]}/form?sicil=00150")
    sayfa.locator("input[name=makine_kodu]").first.check()
    sayfa.evaluate("() => document.getElementById('kayit').addEventListener('submit', (e) => e.preventDefault())")
    sayfa.click("button[type=submit]")
    durum = "() => { const b = document.querySelector('button[type=submit]'); return [b.disabled, b.textContent]; }"
    assert sayfa.evaluate(durum) == [True, "Gönderiliyor"]
    sayfa.evaluate("() => window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }))")
    assert sayfa.evaluate(durum) == [False, "İşe başla"]
    sayfa.clock.run_for(16000)
    assert sayfa.evaluate(durum) == [False, "İşe başla"]
