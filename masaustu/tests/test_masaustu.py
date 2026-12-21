"""Masaüstü uygulaması: istemci, köprü ve ekranlar gerçek API'ye (geçici SQLite) karşı denenir.

Çalıştırma (masaustu klasöründe):  python -m pytest tests
Ekran testleri Playwright ile Chromium'da çalışır; pywebview köprüsü sayfaya taklit
edilerek bağlanır, istekler yine Python'daki Kopru'dan geçer.
"""
import datetime as dt
import os
import re
import socket
import sqlite3
import sys
import threading
import time
from pathlib import Path

import pytest

MASAUSTU = Path(__file__).resolve().parents[1]
BACKEND = MASAUSTU.parent / "backend"
sys.path.insert(0, str(MASAUSTU))


@pytest.fixture(scope="module")
def sunucu(tmp_path_factory):
    """Örnek veriyle geçici veritabanı + gerçek API (uvicorn, ayrı iş parçacığı)."""
    yol = tmp_path_factory.mktemp("vt") / "test.db"
    os.environ["SOYLU_DB"] = f"sqlite:///{yol}"
    os.environ.setdefault("SOYLU_GIZLI", "test-anahtari")
    sys.path.insert(0, str(BACKEND))
    import uvicorn
    from app.db import vt
    from app.guvenlik import sifre_ozeti
    from app.main import app

    con = sqlite3.connect(yol)
    con.executescript((BACKEND / "tests" / "schema_sqlite.sql").read_text(encoding="utf-8"))
    con.executescript(re.sub(r"\bN'", "'", (BACKEND.parent / "db" / "seed.sql").read_text(encoding="utf-8")))
    for ad, rol in [("mudur", "MUDUR"), ("amir", "AMIR")]:
        con.execute("INSERT INTO TblKullanici (kullanici_adi, ad_soyad, sifre_ozeti, rol) VALUES (?,?,?,?)",
                    (ad, f"{ad.title()} Bey", sifre_ozeti("sifre123"), rol))
    # 12 saattir açık bir iş (Bugün ekranında uyarı çıkmalı)
    bas = (dt.datetime.now() - dt.timedelta(hours=12)).replace(microsecond=0)
    con.execute("INSERT INTO TblIsciVardiyaKayit (sicil_no, vardiya_tarih, giris_zamani, makine_kodu) "
                "VALUES ('00101', ?, ?, 'Mk 170')", (bas.date().isoformat(), bas.isoformat(sep=" ")))
    con.commit()
    con.close()
    vt.lehce, vt.yol = "sqlite", str(yol)

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=srv.run, daemon=True)
    t.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    yield f"127.0.0.1:{port}"
    srv.should_exit = True
    t.join(5)


@pytest.fixture()
def kopru(tmp_path):
    from uygulama import Kopru
    return Kopru(ayar_dosyasi=tmp_path / "ayar.json")


# ---------- istemci ve köprü ----------

def test_adres_duzelt():
    from istemci import adres_duzelt
    assert adres_duzelt(" 192.168.1.50:8000/ ") == "http://192.168.1.50:8000"
    assert adres_duzelt("https://x") == "https://x"


def test_giris_ve_istek(sunucu, kopru, tmp_path):
    assert kopru.istek("GET", "/tanimlar/makine")["durum"] == 401  # giriş yok
    y = kopru.giris(sunucu, "amir", "yanlis")
    assert y["durum"] == 401 and "hatalı" in y["veri"]["hata"]
    y = kopru.giris(sunucu, "amir", "sifre123")
    assert y["durum"] == 200 and y["veri"]["rol"] == "AMIR" and "token" not in y["veri"]
    makineler = kopru.istek("GET", "/tanimlar/makine")
    assert makineler["durum"] == 200 and {m["makine_kodu"] for m in makineler["veri"]} >= {"Mk 100", "Mk 170"}
    assert kopru.istek("GET", "/kayitlar", parametre={"onay_durumu": "BEKLIYOR", "adet": 5})["durum"] == 200
    # Sunucu adresi ve kullanıcı adı hatırlanır, şifre saklanmaz
    from uygulama import ayar_oku
    ayar = ayar_oku(tmp_path / "ayar.json")
    assert ayar == {"sunucu": f"http://{sunucu}", "kullanici_adi": "amir"}
    assert kopru.baslangic()["kullanici_adi"] == "amir"
    # Köprü başka adrese istek göndermez
    assert kopru.istek("GET", "http://baska.site/x")["durum"] == 400
    assert kopru.istek("GET", "//baska.site/x")["durum"] == 400
    kopru.cikis()
    assert kopru.istek("GET", "/tanimlar/makine")["durum"] == 401


def test_sunucu_yoksa_anlasilir_hata(kopru):
    y = kopru.giris("127.0.0.1:1", "amir", "x")
    assert y["durum"] == 0 and "bağlanılamadı" in y["veri"]["hata"]


# ---------- ekranlar (tarayıcıda) ----------

pw = pytest.importorskip("playwright.sync_api")

TAKLIT = """
window.pywebview = { api: {
  baslangic: () => window.k_baslangic(),
  giris: (s, k, p) => window.k_giris(s, k, p),
  istek: (y, yol, g, p) => window.k_istek(y, yol, g, p),
  cikis: () => window.k_cikis(),
}};
"""


@pytest.fixture()
def sayfa(sunucu, kopru):
    with pw.sync_playwright() as p:
        tarayici = p.chromium.launch()
        s = tarayici.new_page(viewport={"width": 1280, "height": 820})
        hatalar = []
        s.on("pageerror", lambda e: hatalar.append(str(e)))
        s.expose_function("k_baslangic", lambda: {**kopru.baslangic(), "sunucu": sunucu})
        s.expose_function("k_giris", kopru.giris)
        s.expose_function("k_istek", kopru.istek)
        s.expose_function("k_cikis", kopru.cikis)
        s.add_init_script(TAKLIT)
        s.goto((MASAUSTU / "arayuz" / "index.html").as_uri())
        yield s
        assert not hatalar, hatalar
        tarayici.close()


def _giris(s, kullanici="amir", sifre="sifre123"):
    s.fill("#g_kullanici", kullanici)
    s.fill("#g_sifre", sifre)
    s.click("button[type=submit]")


def test_giris_hatasi_gosterilir(sayfa):
    _giris(sayfa, sifre="yanlis")
    pw.expect(sayfa.locator(".hata-kutu")).to_contain_text("hatalı")


def test_bugun_ekrani(sayfa):
    _giris(sayfa)
    pw.expect(sayfa.locator("header.ust h1")).to_have_text("Bugün")
    pw.expect(sayfa.locator("header.ust")).to_contain_text("Amir Bey")
    pw.expect(sayfa.locator(".uyari-serit:not(.usta-uyari)")).to_contain_text("Mk 170")          # 12 saattir açık iş
    pw.expect(sayfa.locator(".sayi").first).to_contain_text("1")               # açık iş sayısı
    pw.expect(sayfa.locator("section.kart", has_text="Şu an açık işler")).to_contain_text("Mehmet Yılmaz")
    pw.expect(sayfa.locator("section.kart", has_text="Son kapanan işler")).to_contain_text("1.200")
    pw.expect(sayfa.locator("section.kart", has_text="Boştaki makineler")).to_contain_text("Mk 100")
    pw.expect(sayfa.locator('nav.menu button[data-ekran="bugun"] .rozet')).to_have_text("1")
    # Henüz yapılmamış ekran düzgün bir not gösterir
    sayfa.click('nav.menu button[data-ekran="raporlar"]')
    pw.expect(sayfa.locator(".yer-tutucu")).to_contain_text("sıradaki parçada")


def test_amir_makine_ekler_duzenler_siler(sayfa):
    _giris(sayfa)
    sayfa.click('nav.menu button[data-ekran="tanim"]')
    pw.expect(sayfa.locator("table.t")).to_contain_text("Mk 170")
    # Ekle: eksik alan uyarısı, sonra başarı
    sayfa.click("text=+ Makine ekle")
    sayfa.fill("input[name=makine_kodu]", "Mk 200")
    sayfa.click("text=Makineyi ekle")
    pw.expect(sayfa.locator("aside .hata-kutu")).to_have_text("Pres türünü yaz.")
    sayfa.fill("input[name=pres_turu]", "Eksantrik")
    sayfa.fill("input[name=tonaj]", "200")
    sayfa.fill("input[name=bakim_periyodu_gun]", "30")
    sayfa.click("text=Makineyi ekle")
    satir = sayfa.locator("tr", has_text="Mk 200")
    pw.expect(satir).to_contain_text("200 ton")
    # Düzenle
    satir.locator("text=Düzenle").click()
    sayfa.fill("input[name=tonaj]", "250")
    sayfa.click("aside >> text=Kaydet")
    pw.expect(sayfa.locator("tr", has_text="Mk 200")).to_contain_text("250 ton")
    # Birden fazla işçi anahtarı
    anahtar = sayfa.locator("tr", has_text="Mk 200").locator("[role=switch]")
    pw.expect(anahtar).to_have_attribute("aria-checked", "false")
    anahtar.click()
    pw.expect(sayfa.locator("tr", has_text="Mk 200").locator("[role=switch]")).to_have_attribute("aria-checked", "true")
    # Arama
    sayfa.fill("input.ara", "mk-200")
    pw.expect(sayfa.locator("tbody tr")).to_have_count(1)
    sayfa.fill("input.ara", "")
    # Kayıtlı makine silinemez, yeni makine silinir
    sayfa.locator("tr", has=sayfa.locator("td", has_text=re.compile(r"^Mk 100$"))).locator("text=Sil").click()
    sayfa.click("text=Evet, sil")
    pw.expect(sayfa.locator("aside .hata-kutu")).to_contain_text("silinemez")
    sayfa.click("aside >> text=Vazgeç")
    sayfa.locator("tr", has_text="Mk 200").locator("text=Sil").click()
    sayfa.click("text=Evet, sil")
    pw.expect(sayfa.locator("tr", has_text="Mk 200")).to_have_count(0)


def test_cikis_giris_ekranina_doner(sayfa):
    """Sağ üstte ve menünün altında açık bir "Çıkış yap" var; ikisi de oturumu kapatıp giriş ekranına döner."""
    _giris(sayfa)
    pw.expect(sayfa.locator("header.ust h1")).to_have_text("Bugün")
    ust = sayfa.locator("header.ust button[data-cikis=ust]")
    pw.expect(ust).to_have_text("Çıkış yap")
    pw.expect(sayfa.locator("nav.menu .menu-kisi")).to_contain_text("Vardiya amiri")
    ust.click()
    pw.expect(sayfa.locator("#g_kullanici")).to_have_value("amir")
    pw.expect(sayfa.locator(".bilgi-kutu")).to_contain_text("oturum kapatıldı")
    pw.expect(sayfa.locator("#g_sifre")).to_have_value("")
    pw.expect(sayfa.locator("nav.menu")).to_have_count(0)
    assert _istek(sayfa, "GET", "/tanimlar/makine")["durum"] == 401        # anahtar silindi

    _giris(sayfa)                                                            # menüdeki düğme
    sayfa.locator("nav.menu button[data-ekran=simulasyon]").click()
    menu_cikis = sayfa.locator("nav.menu button[data-cikis=menu]")
    pw.expect(menu_cikis).to_be_in_viewport()
    menu_cikis.click()
    pw.expect(sayfa.locator(".bilgi-kutu")).to_be_visible()
    _giris(sayfa)                                                            # tekrar girişte Bugün'den başlar
    pw.expect(sayfa.locator("header.ust h1")).to_have_text("Bugün")
    pw.expect(sayfa.locator(".bilgi-kutu")).to_have_count(0)


def test_amir_unutulan_isi_bugunden_kapatir(sayfa):
    _giris(sayfa)
    sayfa.locator(".uyari-serit:not(.usta-uyari)").get_by_role("button", name="İşi kapat").click()
    pw.expect(sayfa.locator("header.ust h1")).to_have_text("İş kayıtları")
    panel = sayfa.locator("aside.panel")
    pw.expect(panel.locator("h2")).to_contain_text("İşi kapat")
    pw.expect(panel).to_contain_text("Mehmet Yılmaz")
    panel.locator("button[type=submit]").click()
    pw.expect(panel.locator(".hata-kutu")).to_have_text("Parça seç.")
    panel.locator("select[name=parca_kodu]").select_option("P-1001")
    panel.locator("input[name=adet]").fill("500")
    panel.locator("input[name=diger_durus]").fill("10")
    panel.locator("button[type=submit]").click()
    pw.expect(panel.locator(".hata-kutu")).to_have_text("Diğer duruş için sebep yaz.")
    panel.locator("input[name=diger_aciklama]").fill("Malzeme bekleme")
    panel.locator("input[name=pres_arizasi]").fill("15")
    pw.expect(panel).to_contain_text("25 dk")  # toplam duruş canlı hesaplanır
    panel.locator("button[type=submit]").click()
    satir = sayfa.locator("tbody tr", has_text="Mehmet Yılmaz")
    pw.expect(satir).to_contain_text("Bekliyor")
    pw.expect(satir).to_contain_text("500")
    pw.expect(satir.locator("text=Onayla")).to_be_visible()          # amir de onaylayabilir
    pw.expect(sayfa.locator("text=Bekleyenlerin hepsini onayla (2)")).to_be_visible()
    # Ayrıntı ve geçmiş: amirin kapattığı görünür
    satir.locator("button.baglanti").click()
    pw.expect(sayfa.locator("aside.panel")).to_contain_text("Malzeme bekleme")
    pw.expect(sayfa.locator("aside.panel")).to_contain_text("Amir Bey")
    # Bugün ekranında açık iş kalmadı
    sayfa.click('nav.menu button[data-ekran="bugun"]')
    pw.expect(sayfa.locator("section.kart", has_text="Şu an açık işler")).to_contain_text("Şu an açık iş yok.")
    pw.expect(sayfa.locator(".uyari-serit:not(.usta-uyari)")).to_have_count(0)


def test_mudur_onaylar_ve_duzeltir(sayfa):
    _giris(sayfa, "mudur")
    sayfa.click('nav.menu button[data-ekran="kayitlar"]')
    pw.expect(sayfa.locator("text=Bekleyenlerin hepsini onayla (2)")).to_be_visible()
    sayfa.click('[data-filtre="BEKLIYOR"]')
    pw.expect(sayfa.locator("tbody tr")).to_have_count(2)
    satir = sayfa.locator("tbody tr", has_text="Berkay")
    satir.locator("text=Onayla").click()
    pw.expect(sayfa.locator("tbody tr")).to_have_count(1)
    sayfa.click('[data-filtre="ONAYLANDI"]')
    satir = sayfa.locator("tbody tr", has_text="Berkay")
    satir.locator("button.baglanti").click()
    panel = sayfa.locator("aside.panel")
    pw.expect(panel).to_contain_text("Onaylayan: Mudur Bey")
    panel.locator("text=Düzelt").click()
    pw.expect(panel).to_contain_text("tekrar onaya düşer")
    panel.locator("input[name=adet]").fill("1100")
    panel.locator("button[type=submit]").click()
    pw.expect(sayfa.locator("tbody tr")).to_have_count(0)            # artık Onaylandı değil
    sayfa.click('[data-filtre="DUZELTILDI"]')
    sayfa.locator("tbody tr", has_text="Berkay").locator("button.baglanti").click()
    pw.expect(panel).to_contain_text("Adet: 1200 → 1100")
    # Toplu onay
    sayfa.click("text=Bekleyenlerin hepsini onayla (2)")
    sayfa.click('[data-filtre="ONAYLANDI"]')
    pw.expect(sayfa.locator("tbody tr")).to_have_count(2)


def test_amir_onaylar(sayfa):
    _giris(sayfa)
    sayfa.click('nav.menu button[data-ekran="kayitlar"]')
    sayfa.click('[data-filtre="DUZELTILDI"]')
    pw.expect(sayfa.locator("tbody tr")).to_have_count(0)
    sayfa.click('[data-filtre="ONAYLANDI"]')
    satir = sayfa.locator("tbody tr", has_text="Berkay")
    satir.locator("button.baglanti").click()
    pw.expect(sayfa.locator("aside.panel")).to_contain_text("Onaylayan: Mudur Bey")
    sayfa.locator("aside.panel").locator("text=Düzelt").click()
    sayfa.locator("aside.panel input[name=adet]").fill("1050")
    sayfa.locator("aside.panel button[type=submit]").click()
    sayfa.click('[data-filtre="DUZELTILDI"]')
    sayfa.locator("tbody tr", has_text="Berkay").locator("text=Onayla").click()
    sayfa.click('[data-filtre="ONAYLANDI"]')
    sayfa.locator("tbody tr", has_text="Berkay").locator("button.baglanti").click()
    pw.expect(sayfa.locator("aside.panel")).to_contain_text("Onaylayan: Amir Bey")


def test_bugun_usta_uyarisi(sayfa):
    """Çalışan (açık işi olan) usta 2'den azsa uyarı; kimse çalışmıyorsa uyarı yok. Sadece uyarıdır."""
    from app.db import vt
    con = sqlite3.connect(vt.yol)
    yedek = con.execute("SELECT * FROM TblIsciVardiyaKayit WHERE kapanis_zamani IS NULL").fetchall()
    sutunlar = [c[1] for c in con.execute("PRAGMA table_info(TblIsciVardiyaKayit)")]
    con.execute("DELETE FROM TblIsciVardiyaKayit WHERE kapanis_zamani IS NULL")
    simdi = dt.datetime.now().replace(microsecond=0)

    def ac(sicil, makine):
        con.execute("INSERT INTO TblIsciVardiyaKayit (sicil_no, vardiya_tarih, giris_zamani, makine_kodu) VALUES (?,?,?,?)",
                    (sicil, simdi.date().isoformat(), simdi.isoformat(sep=" "), makine))
        con.commit()
    try:
        con.commit()
        _giris(sayfa)
        uyari = sayfa.locator(".usta-uyari")
        pw.expect(sayfa.locator("section.kart", has_text="Şu an açık işler")).to_contain_text("Şu an açık iş yok.")
        pw.expect(uyari).to_have_count(0)                       # fabrika boş: uyarı yok
        ac("00123", "Mk 100")                                   # Berkay usta değil
        sayfa.click('nav.menu button[data-ekran="bugun"]')
        pw.expect(uyari).to_contain_text("Şu an çalışan usta: 0")
        ac("00101", "Mk 170")                                   # Mehmet Yılmaz usta
        sayfa.click('nav.menu button[data-ekran="bugun"]')
        pw.expect(uyari).to_contain_text("Şu an çalışan usta: 1")
        pw.expect(uyari).to_contain_text("Mehmet Yılmaz")
        pw.expect(sayfa.locator("section.kart", has_text="Şu an açık işler").locator("tbody tr", has_text="Mehmet Yılmaz")).to_contain_text("usta")
        con.execute("UPDATE TblIsci SET usta_mi = 1 WHERE SicilNo = '00123'")
        con.commit()
        sayfa.click('nav.menu button[data-ekran="bugun"]')
        pw.expect(sayfa.locator("section.kart", has_text="Şu an açık işler")).to_contain_text("Berkay")
        pw.expect(uyari).to_have_count(0)                       # 2 usta: uyarı kalkar
    finally:
        con.execute("UPDATE TblIsci SET usta_mi = 0 WHERE SicilNo = '00123'")
        con.execute("DELETE FROM TblIsciVardiyaKayit WHERE kapanis_zamani IS NULL")
        con.executemany(f"INSERT INTO TblIsciVardiyaKayit ({', '.join(sutunlar)}) VALUES ({', '.join('?' * len(sutunlar))})", yedek)
        con.commit()
        con.close()


def test_acik_is_onay_bekleyenlerde_sayilmaz(sayfa):
    _giris(sayfa)
    pw.expect(sayfa.locator("section.kart", has_text="Onay bekleyen kayıtlar")).to_be_visible()
    n = sayfa.evaluate("""async () => {
        const r = await window.pywebview.api.istek("GET", "/kayitlar", null, {onay_durumu: "BEKLIYOR", adet: 5000});
        return r.veri.filter(x => x.kapanis_zamani).length; }""")
    pw.expect(sayfa.locator(".sayi", has_text="Onay bekleyen kayıt").locator(".deger")).to_have_text(str(n))


def _istek(sayfa, yontem, yol, govde=None):
    return sayfa.evaluate("([y, p, g]) => window.pywebview.api.istek(y, p, g, null)", [yontem, yol, govde])


def test_kullanici_ve_rolu_sadece_mudur_yonetir(sayfa):
    """Amir müdürün yaptığı her şeyi yapar; tek istisna kullanıcı açmak ve rol vermek."""
    yeni = {"kullanici_adi": "yeni_mudur", "ad_soyad": "Yeni", "rol": "MUDUR", "sifre": "sifre123"}
    _giris(sayfa)                                                     # amir
    assert _istek(sayfa, "GET", "/kullanicilar")["durum"] == 403
    assert _istek(sayfa, "POST", "/kullanicilar", yeni)["durum"] == 403
    assert _istek(sayfa, "PUT", "/kullanicilar/2", {"rol": "MUDUR"})["durum"] == 403
    assert _istek(sayfa, "GET", "/tanimlar/kalip")["durum"] == 200   # diğer yetkiler duruyor
    sayfa.click("header.ust button[data-cikis=ust]")
    _giris(sayfa, "mudur")
    assert _istek(sayfa, "GET", "/kullanicilar")["durum"] == 200
    r = _istek(sayfa, "POST", "/kullanicilar", {**yeni, "rol": "AMIR"})
    assert r["durum"] == 201, r


def test_makine_is_yuku_ekrani(sayfa):
    """Her makine ayrı tablo; Haftalık ve Aylık görünüm; ay seçimi; makineye atlama."""
    _giris(sayfa)
    sayfa.locator("nav.menu button[data-ekran=isyuku]").click()
    pw.expect(sayfa.locator("header.ust h1")).to_have_text("Makine iş yükü")
    sayfa.select_option(AY_SECIM, "2026-12")
    kartlar = sayfa.locator("section.makine-kart")
    pw.expect(kartlar).to_have_count(3)
    mk100 = sayfa.locator("section.makine-kart[data-makine='Mk 100']")
    pw.expect(mk100.locator("thead")).to_contain_text("H51")
    pw.expect(mk100.locator("tbody tr").filter(has_text="P-1001")).to_contain_text("Braket")
    pw.expect(sayfa.locator("section.makine-kart[data-makine='Mk 170'] tbody")).to_contain_text("P-1002")
    pw.expect(mk100.locator("tfoot")).to_contain_text("Doluluk")
    sayfa.locator("button[data-gorunum=AYLIK]").click()
    pw.expect(mk100.locator("thead")).to_contain_text("Ay siparişi")
    pw.expect(mk100.locator("tbody tr").filter(has_text="P-1001")).to_contain_text("5.000")
    pw.expect(mk100.locator("thead")).not_to_contain_text("H51")
    # Başka ay: ‹ önceki ay düğmesi
    sayfa.get_by_role("button", name="Önceki ay").click()
    pw.expect(sayfa.locator(AY_SECIM)).to_have_value("2026-11")


def test_yan_menu_kaydirinca_sabit_kalir(sayfa):
    _giris(sayfa)
    sayfa.locator("nav.menu button[data-ekran=isyuku]").click()
    sayfa.select_option(AY_SECIM, "2026-12")
    pw.expect(sayfa.locator("section.makine-kart")).to_have_count(3)
    sayfa.evaluate("document.querySelector('#icerik').append(Object.assign(document.createElement('div'), {style: 'height:3000px'}))")  # uzun sayfa
    sayfa.evaluate("document.querySelector('main').scrollTo(0, 2000)")
    assert sayfa.evaluate("document.querySelector('main').scrollTop") > 1000
    assert sayfa.evaluate("document.querySelector('nav.menu').getBoundingClientRect().top") == 0
    pw.expect(sayfa.locator("nav.menu button[data-ekran=bugun]")).to_be_in_viewport()
    pw.expect(sayfa.locator(".yapiskan-ust")).to_be_in_viewport()          # ay / görünüm çubuğu da yerinde
    sayfa.locator("nav.menu button[data-ekran=kayitlar]").click()   # aşağıdayken de menü çalışır
    pw.expect(sayfa.locator("header.ust h1")).to_have_text("İş kayıtları")
    assert sayfa.evaluate("document.querySelector('main').scrollTop") == 0   # yeni ekran baştan açılır


def test_hafta_basliginda_tarih_araligi(sayfa):
    _giris(sayfa)
    sayfa.locator("nav.menu button[data-ekran=isyuku]").click()
    sayfa.select_option(AY_SECIM, "2026-12")
    th = sayfa.locator("section.makine-kart[data-makine='Mk 100'] thead th").filter(has_text="H49")
    pw.expect(th).to_contain_text("30 Kas–6 Ara")                     # ay geçen hafta
    pw.expect(sayfa.locator("section.makine-kart[data-makine='Mk 100'] thead")).to_contain_text("14–20 Ara")


def test_simulasyon_is_aktarma_ve_onay_ekrani(sayfa):
    _giris(sayfa)
    sayfa.locator("nav.menu button[data-ekran=simulasyon]").click()
    pw.expect(sayfa.locator("header.ust h1")).to_have_text("Simülasyon")
    sayfa.select_option(AY_SECIM, "2026-12")
    kart100 = sayfa.locator(".sim-makine[data-makine='Mk 100']")
    kart170 = sayfa.locator(".sim-makine[data-makine='Mk 170']")
    pw.expect(kart100).to_contain_text("8,0 sa")
    kart100.click()                                                    # kaynak makine
    satir = sayfa.locator("tr[data-parca='P-1001']")
    pw.expect(satir).to_contain_text("Braket")
    pw.expect(sayfa.locator("tr[data-parca='P-1002']")).to_have_count(0)   # Mk 100'de P-1002 yok
    # Sürükle-bırak: işi alternatif makinenin kartına bırak → hedef seçilir
    satir.drag_to(kart170)
    pw.expect(sayfa.locator(".sim-hedefler button[data-hedef='Mk 170']")).to_have_attribute("aria-pressed", "true")
    pw.expect(kart170).to_have_class(re.compile(r"\bhedef\b"))
    pw.expect(sayfa.locator(".sim-makine[data-makine='Mk 300']")).to_have_class(re.compile("soluk"))  # alternatif değil
    sayfa.fill("#sim-miktar", "50")                                     # birim: %
    pw.expect(sayfa.locator(".sim-ipucu")).to_contain_text(re.compile(r"= %50 = [\d.]+ adet"))
    pw.expect(sayfa.locator(".sim-etki")).not_to_contain_text("setup")     # setup şimdilik kapalı
    pw.expect(sayfa.locator(".sim-setup")).to_have_count(0)
    sayfa.get_by_role("button", name="Listeye ekle").click()
    pw.expect(sayfa.locator(".sim-ozet")).to_contain_text("1 aktarım")
    pw.expect(sayfa.locator(".sim-ozet")).not_to_contain_text("setup")
    pw.expect(kart100.locator(".fark")).to_contain_text(re.compile(r"^-"))   # önce / sonra yan yana, canlı
    pw.expect(kart170.locator(".fark")).to_contain_text(re.compile(r"^\+"))
    once = float(kart170.locator(".yuk-satir.once .yuk-deger").inner_text().split(" sa")[0].replace(",", "."))
    sonra = float(kart170.locator(".yuk-satir.sonra .yuk-deger").inner_text().split(" sa")[0].replace(",", "."))
    tasinan = float(kart100.locator(".fark").inner_text().split(" ")[0].replace(",", "."))
    assert abs(sonra - once + tasinan) < 0.11                           # sadece taşınan üretim saati
    pw.expect(sayfa.get_by_role("columnheader", name=re.compile("setup", re.I))).to_have_count(0)
    pw.expect(sayfa.locator("tr[data-aktarim='0']")).to_contain_text("%50")
    pw.expect(sayfa.locator(".sim-sonuc tbody tr")).to_have_count(2)    # sadece değişen makineler
    sayfa.locator("button[data-sonuc=HAFTALIK]").click()
    pw.expect(sayfa.locator(".sim-sonuc thead")).to_contain_text("14–20 Ara")
    # Birim değişimi: saat
    sayfa.locator("tr[data-parca='P-1001'] button[data-aktar='Mk 170']").click()
    sayfa.locator("button[data-birim=SAAT]").click()
    pw.expect(sayfa.locator(".sim-panel .not").first).to_contain_text("aktarılabilir %50")
    # Uygula: ayrı onay ekranı; onay kutusu işaretlenmeden düğme kapalı; Vazgeç hiçbir şey yazmaz
    sayfa.get_by_role("button", name="Kalanın tamamı").click()
    sayfa.get_by_role("button", name="Listeye ekle").click()
    pw.expect(sayfa.locator("tr[data-aktarim='0']")).to_contain_text("%100")
    sayfa.locator("button[data-uygula]").click()
    pencere = sayfa.get_by_role("dialog")
    pw.expect(pencere).to_contain_text("K-001 kalıbı Mk 100 presinden kaldırılacak")
    dugme = pencere.get_by_role("button", name="Onayla ve uygula")
    pw.expect(dugme).to_be_disabled()
    pencere.locator("#sim-onay").check()
    pw.expect(dugme).to_be_enabled()
    pencere.get_by_role("button", name="Vazgeç").click()
    pw.expect(sayfa.get_by_role("dialog")).to_have_count(0)
    s = _istek(sayfa, "GET", "/tanimlar/kalip_pres")["veri"]
    assert len(s) == 3                                                  # hiçbir bağlantı silinmedi


AY_SECIM = "select[aria-label=Ay], select[aria-label='Bitiş ayı']"   # Aylık: tek ay; Haftalık/Grafik: bitiş ayı


def test_haftalik_gorunum_ay_araligi(sayfa):
    _giris(sayfa)
    sayfa.locator("nav.menu button[data-ekran=isyuku]").click()
    sayfa.select_option(AY_SECIM, "2026-12")
    kart = sayfa.locator("section.makine-kart[data-makine='Mk 100']")
    pw.expect(sayfa.locator("select[aria-label='Başlangıç ayı']")).to_have_value("2026-10")   # varsayılan 3 ay
    pw.expect(kart.locator("tr.ay-satiri")).to_contain_text("Ekim 2026")
    pw.expect(kart.locator("tr.ay-satiri")).to_contain_text("Aralık 2026")
    pw.expect(kart.locator("thead")).to_contain_text("H40")
    pw.expect(kart.locator("thead")).to_contain_text("H53")
    pw.expect(sayfa.locator(".is-yuku-cubuk .aciklama")).to_contain_text("Ekim – Aralık 2026: 14 hafta")
    # kullanıcı istediği ayları seçer: son 4 ay
    sayfa.select_option("select[aria-label='Başlangıç ayı']", "2026-09")
    pw.expect(sayfa.locator(".aralik-ozet")).to_contain_text("4 ay")
    pw.expect(kart.locator("tr.ay-satiri")).to_contain_text("Eylül 2026")
    pw.expect(sayfa.locator(".is-yuku-cubuk .aciklama")).to_contain_text("Eylül – Aralık 2026")
    # tek ay: başlangıç = bitiş
    sayfa.select_option("select[aria-label='Başlangıç ayı']", "2026-12")
    pw.expect(kart.locator("tr.ay-satiri")).to_have_count(0)
    pw.expect(kart.locator("thead")).not_to_contain_text("H48")
    # bitiş başlangıçtan önce seçilirse başlangıç da oraya çekilir; 6 aydan uzunsa öbür uç kısalır
    sayfa.select_option("select[aria-label='Bitiş ayı']", "2026-11")
    pw.expect(sayfa.locator("select[aria-label='Başlangıç ayı']")).to_have_value("2026-11")
    sayfa.select_option("select[aria-label='Başlangıç ayı']", "2026-02")
    pw.expect(sayfa.locator("select[aria-label='Bitiş ayı']")).to_have_value("2026-07")
    pw.expect(sayfa.locator(".aralik-ozet")).to_contain_text("6 ay")
    sayfa.select_option("select[aria-label='Başlangıç ayı']", "2026-11")
    sayfa.select_option("select[aria-label='Bitiş ayı']", "2026-12")
    pw.expect(kart.locator("tr.ay-satiri")).to_contain_text("Kasım 2026")
    pw.expect(kart.locator("thead")).to_contain_text("H45")
    sayfa.locator("button[data-gorunum=AYLIK]").click()                 # aylık: tek ay
    pw.expect(sayfa.locator(".aralik")).to_have_count(0)
    pw.expect(sayfa.locator(".is-yuku-cubuk .aciklama")).to_contain_text("Aralık 2026: 5 hafta")


def test_siparis_tekrarla_onay_penceresiyle(sayfa):
    """Tekrarla: aynı müşteri/parça/adet hazır gelir; teslim tarihi zorunlu; düzenleyip onaylayınca kaydedilir."""
    import datetime as dt
    _giris(sayfa)
    sayfa.locator("nav.menu button[data-ekran=siparis]").click()
    pw.expect(sayfa.locator("header.ust h1")).to_have_text("Siparişler ve stok")
    satir = sayfa.locator("tr[data-siparis='PO-5501|1']")
    pw.expect(satir).to_contain_text("P-1001 × 5.000")
    once = _istek(sayfa, "GET", "/siparis")["veri"]
    satir.get_by_role("button", name="Tekrarla").click()
    pencere = sayfa.get_by_role("dialog")
    pw.expect(pencere).to_contain_text("Siparişi tekrarla – PO-5501")
    pw.expect(pencere.locator("#tk-no")).to_have_value(re.compile(r"^PO-5501-T\d+$"))
    pw.expect(pencere.locator("[data-satir]")).to_have_count(1)
    pw.expect(pencere.get_by_label("1. satır adet")).to_have_value("5000")
    kaydet = pencere.get_by_role("button", name="Siparişi oluştur")
    pw.expect(kaydet).to_be_disabled()                                   # teslim tarihi yok
    pw.expect(pencere.locator(".tk-ozet")).to_contain_text("Teslim tarihini seç")
    teslim = (dt.date.today() + dt.timedelta(days=7)).isoformat()
    pencere.locator("#tk-teslim").fill(teslim)
    pw.expect(kaydet).to_be_enabled()
    # Düzenle: adet değiştir, parça ekle
    pencere.get_by_label("1. satır adet").fill("6000")
    pencere.get_by_role("button", name="+ Parça ekle").click()
    pw.expect(kaydet).to_be_disabled()                                   # yeni satır boş
    pencere.get_by_label("2. satır parça").select_option(label="P-1002 · Bağlantı sacı")
    pencere.get_by_label("2. satır adet").fill("250")
    pw.expect(pencere.locator(".tk-ozet")).to_contain_text("P-1001 × 6.000, P-1002 × 250")
    pw.expect(pencere.locator(".tk-ozet")).to_contain_text("farklı")
    pw.expect(pencere.locator(".tk-ozet")).not_to_contain_text("null")
    assert _istek(sayfa, "GET", "/siparis")["veri"] == once               # onaya kadar hiçbir şey yazılmadı
    no = pencere.locator("#tk-no").input_value()
    kaydet.click()
    pw.expect(sayfa.get_by_role("dialog")).to_have_count(0)
    yeni = sayfa.locator(f"tr[data-siparis='{no}|1']")
    pw.expect(yeni).to_have_class(re.compile("yeni-satir"))
    pw.expect(yeni).to_contain_text("P-1002 × 250")
    kayit = [s for s in _istek(sayfa, "GET", "/siparis")["veri"] if s["siparis_no"] == no]
    assert sorted((s["parca_id_ad"], s["miktar"], s["teslim_tarihi"]) for s in kayit) == \
        [("P-1001", 6000, teslim), ("P-1002", 250, teslim)]
    # Vazgeç: hiçbir şey yazılmaz
    sayi = len(_istek(sayfa, "GET", "/siparis")["veri"])
    satir.get_by_role("button", name="Tekrarla").click()
    sayfa.get_by_role("dialog").get_by_role("button", name="Vazgeç").click()
    assert len(_istek(sayfa, "GET", "/siparis")["veri"]) == sayi


def test_kalip_tek_makineye_takili(sayfa):
    """Makine tanımları: takılı kalıp tek makinede. Başka prese takınca öncekinden düşer; sadece tanımlı kalıplar listelenir."""
    _giris(sayfa)
    sayfa.locator("nav.menu button[data-ekran=tanim]").click()
    hucre = lambda kod: sayfa.locator(f"td[data-takili='{kod}']")
    pw.expect(hucre("Mk 100")).to_contain_text("K-001")
    pw.expect(hucre("Mk 170")).to_contain_text("K-002")
    pw.expect(hucre("Mk 300")).to_have_text("–")                                   # CNC: kalıp takılmaz
    secim = sayfa.get_by_label("Mk 170: kalıp tak")
    pw.expect(secim.locator("option")).to_have_text(["Kalıp tak…", "K-001 (Mk 100'den sökülür)"])   # sadece tanımlılar
    secim.select_option(label="K-001 (Mk 100'den sökülür)")
    pw.expect(hucre("Mk 170")).to_contain_text("K-001")
    pw.expect(hucre("Mk 100")).to_contain_text("Takılı değil")                     # birincisinden düştü
    takili = _istek(sayfa, "GET", "/tanimlar/kalip-takili")["veri"]
    assert sorted((t["kalip"], t["pres"]) for t in takili) == [("K-001", "Mk 170"), ("K-002", "Mk 170")]
    hucre("Mk 170").locator("button[data-sok='K-001']").click()
    pw.expect(hucre("Mk 170").locator(".takili-kalip")).to_have_text(["K-002Sök"])
    sayfa.get_by_label("Mk 100: kalıp tak").select_option(label="K-001")
    pw.expect(hucre("Mk 100")).to_contain_text("K-001")


def test_simulasyonda_cnc_ye_ve_tanimsiz_prese_aktarilamaz(sayfa):
    _giris(sayfa)
    sayfa.locator("nav.menu button[data-ekran=simulasyon]").click()
    sayfa.select_option(AY_SECIM, "2026-12")
    kart100 = sayfa.locator(".sim-makine[data-makine='Mk 100']")
    kart300 = sayfa.locator(".sim-makine[data-makine='Mk 300']")
    kart100.click()
    satir = sayfa.locator("tr[data-parca='P-1001']")
    pw.expect(satir.locator("[data-aktar]")).to_have_text(["→ Mk 170"])      # sadece kalıbın tanımlı olduğu pres
    satir.drag_to(kart300)                                                    # CNC'ye bırak: kabul edilmez
    pw.expect(sayfa.locator(".sim-hedefler button[data-hedef='Mk 300']")).to_have_count(0)
    pw.expect(kart300).to_have_class(re.compile("soluk"))
    pw.expect(kart300).to_have_attribute("title", re.compile("aktarılamaz: CNC"))
    pw.expect(sayfa.locator(".sim-hedefler button[data-hedef]")).to_have_text([re.compile("Mk 170")])
    r = _istek(sayfa, "POST", "/rapor/simulasyon",
               {"ay": "2026-12", "aktarimlar": [{"kaynak": "Mk 100", "parca": "P-1001", "hedef": "Mk 300", "oran": 1}]})
    assert r["durum"] == 400 and "CNC'ye aktarılamaz" in r["veri"]["hata"]


def test_makine_is_yuku_grafigi(sayfa):
    """Eski uygulamadaki Grafik sekmesi: makine başına yük sütunu, doluluğa göre renk, kapasite çizgisi, dönem seçimi."""
    _giris(sayfa)
    sayfa.locator("nav.menu button[data-ekran=isyuku]").click()
    sayfa.select_option(AY_SECIM, "2026-12")
    sayfa.locator("button[data-gorunum=GRAFIK]").click()
    pw.expect(sayfa.locator(".grafik-kart h2")).to_contain_text("toplamı")
    sutunlar = sayfa.locator(".g-sutun")
    pw.expect(sutunlar).to_have_count(3)                                     # her makine bir sütun
    saatler = [float(re.search(r": ([\d.,]+) saat", sutunlar.nth(i).get_attribute("aria-label")).group(1)
                     .replace(".", "").replace(",", ".")) for i in range(3)]
    assert saatler == sorted(saatler, reverse=True)                          # en yüklü solda
    # Aralık 2026 tek ay: Mk 100 H51'de 8,03 saat; kapasite girilmemişse renk "yok", girilmişse duruma göre
    sayfa.select_option("select[aria-label='Grafik dönemi']", "H:H51")
    pw.expect(sayfa.locator(".grafik-kart h2")).to_contain_text("H51 · 14–20 Ara")
    mk100 = sayfa.locator(".g-sutun[data-makine='Mk 100']")
    pw.expect(mk100).to_have_attribute("aria-label", re.compile(r"^Mk 100: 8,0 saat"))
    mk100.hover()
    pw.expect(sayfa.locator(".grafik-ipucu")).to_contain_text("Yük: 8,0 sa")
    durum = mk100.get_attribute("data-durum")
    assert durum in ("iyi", "uyari", "asim", "yok")
    if durum != "yok":
        pw.expect(mk100.locator(".g-kap")).to_have_count(1)                   # kapasite çizgisi
        pw.expect(mk100.locator(".g-deger")).to_have_text(re.compile(r"^%"))
    # Müşteri filtresi: yalnız o müşterinin sipariş ettiği parçalar (Örnek Otomotiv → P-1001; C-2001 siparişsiz)
    sayfa.select_option("select[aria-label=Müşteri]", label="Örnek Otomotiv")
    pw.expect(sayfa.locator(".grafik-kart h2")).to_contain_text("Örnek Otomotiv")
    pw.expect(mk100).to_have_attribute("aria-label", re.compile(r"^Mk 100: 8,0 saat"))
    pw.expect(sayfa.locator(".g-sutun[data-makine='Mk 300']")).to_have_attribute("aria-label", re.compile(r"^Mk 300: 0(,0)? saat"))
    sayfa.select_option("select[aria-label=Müşteri]", "")
    sayfa.get_by_label("Sadece %85 üstü").check()
    for g in sayfa.locator(".g-sutun").all():
        assert g.get_attribute("data-durum") in ("uyari", "asim")
    sayfa.get_by_label("Sadece %85 üstü").uncheck()
    sayfa.locator("button[data-gorunum=HAFTALIK]").click()
    pw.expect(sayfa.locator("section.makine-kart").first).to_be_visible()   # tablo görünümü yerinde


def test_bugun_ekraninda_bu_hafta_makine_yuku(sayfa):
    import datetime as dt
    _giris(sayfa)
    kart = sayfa.locator(".bugun-yuk")
    pw.expect(kart).to_contain_text("Bu hafta makine yükü")
    hafta = f"H{dt.date.today().isocalendar()[1]}"
    pw.expect(kart.locator(".bugun-yuk-not")).to_contain_text(hafta)
    pw.expect(kart.locator(".g-sutun")).to_have_count(len(_istek(sayfa, "GET", "/tanimlar/makine")["veri"]))
    kart.get_by_role("button", name="Grafikte aç").click()
    pw.expect(sayfa.locator("header.ust h1")).to_have_text("Makine iş yükü")
    pw.expect(sayfa.locator("button[data-gorunum=GRAFIK]")).to_have_attribute("aria-pressed", "true")
    pw.expect(sayfa.locator("select[aria-label='Grafik dönemi']")).to_have_value(f"H:{hafta}")
