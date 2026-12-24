"""Masaüstü uygulaması: istemci, köprü ve ekranlar gerçek API'ye (geçici SQLite; SOYLU_TEST_DB=soylu_test ise SQL Server) karşı denenir.

Çalıştırma (masaustu klasöründe):  python -m pytest tests
Ekran testleri Playwright ile Chromium'da çalışır; pywebview köprüsü sayfaya taklit
edilerek bağlanır, istekler yine Python'daki Kopru'dan geçer.
"""
import datetime as dt
import os
import re
import socket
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
    os.environ.setdefault("SOYLU_GIZLI", "test-anahtari")
    sys.path[:0] = [str(BACKEND), str(BACKEND / "tests")]
    import uvicorn
    import vt_hazirla
    from app.db import vt
    from app.guvenlik import sifre_ozeti
    from app.main import app

    cs = vt_hazirla.hazirla(yol, [(ad, f"{ad.title()} Bey", sifre_ozeti("sifre123"), rol)
                                  for ad, rol in [("mudur", "MUDUR"), ("amir", "AMIR")]])
    vt_hazirla.ayarla(vt, cs)
    # 12 saattir açık bir iş (Bugün ekranında uyarı çıkmalı)
    bas = (dt.datetime.now() - dt.timedelta(hours=12)).replace(microsecond=0)
    with vt.islem() as db:
        db.calistir("INSERT INTO TblIsciVardiyaKayit (sicil_no, vardiya_tarih, giris_zamani, makine_kodu) "
                    "VALUES ('00101', ?, ?, 'Mk 170')", [bas.date().isoformat(), bas.isoformat(sep=" ")])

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

def test_cok_parcali_makinede_ilk_100_satir_gelir_kalani_dugmeyle(sayfa):
    """Binlerce parçalı makinede ekran 3 saniyede geliyordu: önce en çok saat tutan 100 parça, kalanı düğmeyle."""
    from app.db import vt
    with vt.islem() as db:
        kalip = db.tek("SELECT id FROM TblKalip WHERE referans_id = 'K-001'")["id"]
        gun = dt.date.today().isoformat()
        for i in range(130):
            db.ekle("TblParca", {"kod": f"COK-{i:03d}", "ad": "Çok", "kalip_id": kalip})
            db.ekle("TblIsciVardiyaKayit", {"sicil_no": "00123", "vardiya_tarih": gun, "giris_zamani": f"{gun} 00:00:00",
                    "kapanis_zamani": f"{gun} 02:{i % 60:02d}:00", "makine_kodu": "Mk 100", "parca_kodu": f"COK-{i:03d}", "adet": 5})
    try:
        _giris(sayfa)
        sayfa.click("button[data-ekran=isyuku]")
        k = sayfa.locator("section.makine-kart[data-makine='Mk 100']")
        pw.expect(k.locator("tbody tr")).to_have_count(100)
        toplam = k.locator("tfoot tr").first.inner_text()
        k.locator("[data-parcalar=ISLI]").click()
        pw.expect(k.locator("[data-parcalar=ILK]")).to_be_visible()
        assert k.locator("tbody tr").count() >= 130 and k.locator("tfoot tr").first.inner_text() == toplam
        k.locator("[data-parcalar=ILK]").click()
        pw.expect(k.locator("tbody tr")).to_have_count(100)
        sayfa.click("button[data-ekran=simulasyon]")
        sayfa.click(".sim-makine[data-makine='Mk 100']")
        pw.expect(sayfa.locator("tr[data-parca]")).to_have_count(100)
        sayfa.click("[data-tum-isler]")
        pw.expect(sayfa.locator("[data-tum-isler]")).to_have_count(0)
        assert sayfa.locator("tr[data-parca]").count() >= 130
    finally:
        with vt.islem() as db:
            db.calistir("DELETE FROM TblIsciVardiyaKayit WHERE parca_kodu LIKE 'COK-%'")
            db.calistir("DELETE FROM TblParca WHERE kod LIKE 'COK-%'")


def test_varsayilan_sunucu_adresi_bekletmez(kopru):
    """localhost Windows'ta önce ::1'i dener; sunucu yalnız 127.0.0.1'i dinlediği için her istek 2 saniye sürüyordu."""
    assert kopru.baslangic()["sunucu"] == "http://127.0.0.1:8000"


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
        s.expose_function("k_bos_yazi", lambda m: hatalar.append("ekrana boş değer yazıldı: " + m))
        s.add_init_script(BOS_YAZI)
        s.expose_function("k_baslangic", lambda: {**kopru.baslangic(), "sunucu": sunucu})
        s.expose_function("k_giris", kopru.giris)
        s.expose_function("k_istek", kopru.istek)
        s.expose_function("k_cikis", kopru.cikis)
        s.add_init_script(TAKLIT)
        s.goto((MASAUSTU / "arayuz" / "index.html").as_uri())
        yield s
        assert not hatalar, hatalar
        tarayici.close()


# append / replaceChildren boş değeri ekrana "null" diye yazar; hangi test olursa olsun yakalansın.
BOS_YAZI = """for (const ad of ['append', 'prepend', 'replaceChildren', 'replaceWith']) {
  const asil = Element.prototype[ad];
  Element.prototype[ad] = function (...k) {
    if (k.some((x) => x === null || x === undefined || x === false || (typeof x === 'string' && /\\b(undefined|NaN)\\b|\\[object /.test(x))))
      window.k_bos_yazi(ad + ' ' + (this.className || this.tagName));
    return asil.apply(this, k);
  };
}"""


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
    # Menüde "yakında" ekran kalmadı
    pw.expect(sayfa.locator("nav.menu button.yakinda")).to_have_count(0)


def test_amir_makine_ekler_duzenler_silme_mudurde(sayfa):
    """Fabrikanın kararı: amir makine ekler ve düzenler; makineyi yalnız müdür siler."""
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
    # Amir silme düğmesi görmez (sunucu da 403 verir)
    pw.expect(sayfa.locator("tbody").get_by_role("button", name="Sil", exact=True)).to_have_count(0)
    pw.expect(sayfa.locator(".arac-cubugu .aciklama")).to_contain_text("yalnız üretim müdürü silebilir")
    mid = next(m["id"] for m in _istek(sayfa, "GET", "/tanimlar/makine")["veri"] if m["makine_kodu"] == "Mk 200")
    assert _istek(sayfa, "DELETE", f"/tanimlar/makine/{mid}")["durum"] == 403
    sayfa.click("header.ust button[data-cikis=ust]")
    _giris(sayfa, "mudur")
    sayfa.click('nav.menu button[data-ekran="tanim"]')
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
    satir = sayfa.locator("tbody tr", has_text="Burak")
    satir.locator("text=Onayla").click()
    pw.expect(sayfa.locator("tbody tr")).to_have_count(1)
    sayfa.click('[data-filtre="ONAYLANDI"]')
    satir = sayfa.locator("tbody tr", has_text="Burak")
    satir.locator("button.baglanti").click()
    panel = sayfa.locator("aside.panel")
    pw.expect(panel).to_contain_text("Onaylayan: Mudur Bey")
    panel.get_by_role("button", name="Düzelt", exact=True).click()
    pw.expect(panel).to_contain_text("tekrar onaya düşer")
    panel.locator("input[name=adet]").fill("1100")
    panel.locator("button[type=submit]").click()
    pw.expect(sayfa.locator("tbody tr")).to_have_count(0)            # artık Onaylandı değil
    sayfa.click('[data-filtre="DUZELTILDI"]')
    sayfa.locator("tbody tr", has_text="Burak").locator("button.baglanti").click()
    pw.expect(panel).to_contain_text("Parça sayısı: 1200 → 1100")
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
    satir = sayfa.locator("tbody tr", has_text="Burak")
    satir.locator("button.baglanti").click()
    pw.expect(sayfa.locator("aside.panel")).to_contain_text("Onaylayan: Mudur Bey")
    sayfa.locator("aside.panel").get_by_role("button", name="Düzelt", exact=True).click()
    sayfa.locator("aside.panel input[name=adet]").fill("1050")
    sayfa.locator("aside.panel button[type=submit]").click()
    sayfa.click('[data-filtre="DUZELTILDI"]')
    sayfa.locator("tbody tr", has_text="Burak").locator("text=Onayla").click()
    sayfa.click('[data-filtre="ONAYLANDI"]')
    sayfa.locator("tbody tr", has_text="Burak").locator("button.baglanti").click()
    pw.expect(sayfa.locator("aside.panel")).to_contain_text("Onaylayan: Amir Bey")


def test_bugun_usta_uyarisi(sayfa):
    """Çalışan (açık işi olan) usta 2'den azsa uyarı; kimse çalışmıyorsa uyarı yok. Sadece uyarıdır."""
    from app.db import vt
    import vt_hazirla
    con = vt_hazirla.Dogrudan(vt)
    sutunlar = ["sicil_no", "vardiya_tarih", "giris_zamani", "makine_kodu"]
    yedek = con.execute(f"SELECT {', '.join(sutunlar)} FROM TblIsciVardiyaKayit WHERE kapanis_zamani IS NULL").fetchall()
    con.execute("DELETE FROM TblIsciVardiyaKayit WHERE kapanis_zamani IS NULL")
    simdi = dt.datetime.now().replace(microsecond=0)

    def ac(sicil, makine):
        con.execute("INSERT INTO TblIsciVardiyaKayit (sicil_no, vardiya_tarih, giris_zamani, makine_kodu) VALUES (?,?,?,?)",
                    (sicil, simdi.date().isoformat(), simdi.isoformat(sep=" "), makine))
    try:
        _giris(sayfa)
        uyari = sayfa.locator(".usta-uyari")
        pw.expect(sayfa.locator("section.kart", has_text="Şu an açık işler")).to_contain_text("Şu an açık iş yok.")
        pw.expect(uyari).to_have_count(0)                       # fabrika boş: uyarı yok
        ac("00123", "Mk 100")                                   # Burak usta değil
        sayfa.click('nav.menu button[data-ekran="bugun"]')
        pw.expect(uyari).to_contain_text("Şu an çalışan usta: 0")
        ac("00101", "Mk 170")                                   # Mehmet Yılmaz usta
        sayfa.click('nav.menu button[data-ekran="bugun"]')
        pw.expect(uyari).to_contain_text("Şu an çalışan usta: 1")
        pw.expect(uyari).to_contain_text("Mehmet Yılmaz")
        pw.expect(sayfa.locator("section.kart", has_text="Şu an açık işler").locator("tbody tr", has_text="Mehmet Yılmaz")).to_contain_text("usta")
        con.execute("UPDATE TblIsci SET usta_mi = 1 WHERE SicilNo = '00123'")
        sayfa.click('nav.menu button[data-ekran="bugun"]')
        pw.expect(sayfa.locator("section.kart", has_text="Şu an açık işler")).to_contain_text("Burak")
        pw.expect(uyari).to_have_count(0)                       # 2 usta: uyarı kalkar
    finally:
        con.execute("UPDATE TblIsci SET usta_mi = 0 WHERE SicilNo = '00123'")
        con.execute("DELETE FROM TblIsciVardiyaKayit WHERE kapanis_zamani IS NULL")
        con.executemany(f"INSERT INTO TblIsciVardiyaKayit ({', '.join(sutunlar)}) VALUES ({', '.join('?' * len(sutunlar))})", yedek)
        con.close()


def test_acik_is_onay_bekleyenlerde_sayilmaz(sayfa):
    _giris(sayfa)
    pw.expect(sayfa.locator("section.kart", has_text="Onay bekleyen kayıtlar")).to_be_visible()
    n = sayfa.evaluate("""async () => {
        const r = await window.pywebview.api.istek("GET", "/kayitlar", null, {adet: 5000});
        return r.veri.filter(x => x.kapanis_zamani && x.onay_durumu !== "ONAYLANDI").length; }""")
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
    # Yalnız işi olan parçalar; gerisi düğmeyle açılır, yine düğmeyle gizlenir
    mk300 = sayfa.locator("section.makine-kart[data-makine='Mk 300']")      # bu makinede hiçbir test iş kapatmaz
    pw.expect(mk300).to_contain_text("1 parça referansı")
    pw.expect(mk300).to_contain_text("kapanmış iş yok")
    pw.expect(mk300.locator("tbody tr")).to_have_count(0)
    mk300.get_by_role("button", name="işi olmayan 1 parçayı da göster").click()
    pw.expect(mk300.locator("tbody tr")).to_have_count(1)
    pw.expect(mk300.locator("tbody")).to_contain_text("C-2001")
    pw.expect(mk300.locator("[data-parcalar]")).to_be_focused()
    mk300.get_by_role("button", name="Yalnız işi olan parçaları göster").click()
    pw.expect(mk300.locator("tbody tr")).to_have_count(0)
    pw.expect(mk100.locator("tbody tr").filter(has_text="P-1001")).to_contain_text("Braket")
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
    pw.expect(sayfa.locator(".sim-ipucu")).to_contain_text(re.compile(r"= %50 = [\d.]+ parça"))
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
    assert "[object" not in sayfa.locator(".sim-sonuc").inner_text()
    hafta = sayfa.locator(".sim-sonuc thead .hafta-grup").count()
    assert sayfa.locator(".sim-sonuc tbody tr").first.locator("td").count() == 3 + 3 * hafta   # makine, kapasite, fark + haftalar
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
    pw.expect(pencere.get_by_label("1. satır parça sayısı")).to_have_value("5000")
    kaydet = pencere.get_by_role("button", name="Siparişi oluştur")
    pw.expect(kaydet).to_be_disabled()                                   # teslim tarihi yok
    pw.expect(pencere.locator(".tk-ozet")).to_contain_text("Teslim tarihini seç")
    teslim = (dt.date.today() + dt.timedelta(days=7)).isoformat()
    pencere.locator("#tk-teslim").fill(teslim)
    pw.expect(kaydet).to_be_enabled()
    # Düzenle: adet değiştir, parça ekle
    pencere.get_by_label("1. satır parça sayısı").fill("6000")
    pencere.get_by_role("button", name="+ Parça ekle").click()
    pw.expect(kaydet).to_be_disabled()                                   # yeni satır boş
    pencere.get_by_label("2. satır parça", exact=True).select_option(label="P-1002 · Bağlantı sacı")
    pencere.get_by_label("2. satır parça sayısı").fill("250")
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
    assert sorted((t["kalip"], t["pres"]) for t in takili) == [("K-001", "Mk 170")]              # K-002 söküldü: preste tek kalıp
    hucre("Mk 170").locator("button[data-sok='K-001']").click()
    pw.expect(hucre("Mk 170")).to_contain_text("Takılı değil")
    sayfa.get_by_label("Mk 170: kalıp tak").select_option(label="K-002")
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


def test_grafik_esik_ve_kucuk_degerler(sayfa):
    """Debug turu: tam %85 yeşil olmalı (eski uygulama ve açıklama: '%85 ve altı'); küçük saatlerde
    eksen etiketleri tekrarlanmamalı (0, 0, 1, 1 gibi)."""
    _giris(sayfa)
    pw.expect(sayfa.locator("header.ust h1")).to_have_text("Bugün")
    sonuc = sayfa.evaluate("""() => {
      const g = sutunGrafigi([{kod: 'A', tur: 'PRES', saat: 85, kap: 100, yuzde: 85},
                              {kod: 'B', tur: 'PRES', saat: 85.1, kap: 100, yuzde: 85.1},
                              {kod: 'C', tur: 'PRES', saat: 0.4, kap: null, yuzde: null}]);
      const k = sutunGrafigi([{kod: 'D', tur: 'PRES', saat: 0.5, kap: null, yuzde: null}], true);
      return { durum: [...g.querySelectorAll('.g-sutun')].map((x) => x.dataset.durum),
               eksen: [...k.querySelectorAll('.g-eksen')].slice(1).map((x) => x.textContent) };
    }""")
    assert sonuc["durum"] == ["iyi", "uyari", "yok"]
    assert len(sonuc["eksen"]) == len(set(sonuc["eksen"])) >= 2, sonuc["eksen"]



def test_oturum_dusunce_acik_pencere_kapanir(sayfa, kopru):
    """Debug turu: oturum (token) pencere açıkken düşerse giriş ekranı pencerenin ALTINDA kalıyordu."""
    import datetime as dt
    _giris(sayfa)
    sayfa.locator("nav.menu button[data-ekran=siparis]").click()
    sayfa.locator("tr[data-siparis='PO-5501|1']").get_by_role("button", name="Tekrarla").click()
    pencere = sayfa.get_by_role("dialog")
    pencere.locator("#tk-teslim").fill((dt.date.today() + dt.timedelta(days=7)).isoformat())
    kopru.cikis()                                                      # sunucu tarafında oturum yok sayılır
    pencere.get_by_role("button", name="Siparişi oluştur").click()
    pw.expect(sayfa.locator(".hata-kutu")).to_contain_text("Oturumun kapandı")
    pw.expect(sayfa.locator(".perde")).to_have_count(0)
    pw.expect(sayfa.locator("#g_sifre")).to_be_visible()


def test_turkce_arama_ve_kayit_siniri(sayfa):
    """Debug turu 2: "yilmaz" → "Yılmaz", "ismail" → "ISMAIL", "sahin" → "Şahin" bulunmalı;
    çok kayıtta liste sessizce kesilmemeli (uyarı çıkar); Bugün'deki sayı 500'de takılmamalı."""
    _giris(sayfa)
    pw.expect(sayfa.locator("header.ust h1")).to_have_text("Bugün")
    esit = sayfa.evaluate("""() => [['ISMAIL', 'ismail'], ['İsmail', 'ISMAİL'], ['Şahin', 'sahin'], ['IŞIK', 'ışık'],
        ['Doğan', 'dogan'], ['Çağrı Öztürk', 'cagri ozturk']].map(([a, b]) => aramaMetni(a) === aramaMetni(b))""")
    assert all(esit), esit
    sayfa.click('nav.menu button[data-ekran="kayitlar"]')
    sayfa.fill("input[aria-label='Kayıt ara']", "yilmaz")
    pw.expect(sayfa.locator("tbody tr", has_text="Mehmet Yılmaz").first).to_be_visible()
    pw.expect(sayfa.locator("tbody tr", has_text="Burak")).to_have_count(0)

    from app.db import vt
    bugun = dt.date.today().isoformat()
    with vt.islem() as db:
        for i in range(2001):
            db.calistir("INSERT INTO TblIsciVardiyaKayit (sicil_no, vardiya_tarih, giris_zamani, kapanis_zamani, "
                        "makine_kodu, parca_kodu, adet) VALUES ('00150', ?, ?, ?, 'Mk 100', 'P-1001', 1)",
                        [bugun, f"{bugun} 00:00:01", f"{bugun} 00:00:02"])
    try:
        sayfa.click('nav.menu button[data-ekran="bugun"]')
        n = _istek(sayfa, "GET", "/kayitlar/bekleyen-sayisi")["veri"]["sayi"]
        assert n > 2000
        pw.expect(sayfa.locator(".sayi", has_text="Onay bekleyen kayıt").locator(".deger")) \
            .to_have_text(f"{n:,}".replace(",", "."))
        sayfa.click('nav.menu button[data-ekran="kayitlar"]')
        pw.expect(sayfa.locator(".kayit-siniri")).to_contain_text("en yeni 2.000")
    finally:
        with vt.islem() as db:
            db.calistir("DELETE FROM TblIsciVardiyaKayit WHERE sicil_no = '00150'")


def test_uzun_acik_kalinca_ust_saat_ilerler(sayfa):
    """Debug turu: başlıktaki saat sadece Bugün ekranında yenileniyordu; başka ekranda donup kalıyordu."""
    import datetime as dt
    sayfa.clock.install(time=dt.datetime(2026, 12, 17, 8, 0))
    # Saatini bildirmeyen eski sunucu: bilgisayarın saati kullanılır
    sayfa.evaluate("""() => { const asil = window.pywebview.api.istek;
      window.pywebview.api.istek = async (...a) => { const y = await asil(...a); delete y.saat; return y; }; }""")
    _giris(sayfa)
    sayfa.locator("nav.menu button[data-ekran=kayitlar]").click()
    pw.expect(sayfa.locator("#saat")).to_contain_text("saat 08:0")
    sayfa.clock.run_for(3 * 60 * 60 * 1000)
    pw.expect(sayfa.locator("#saat")).to_contain_text("saat 11:0")
    sayfa.clock.run_for(14 * 60 * 60 * 1000)                  # gece yarısını geçince gün de değişir
    pw.expect(sayfa.locator("#saat")).to_contain_text("18 Aralık 2026")


def test_yavas_sunucuda_cift_tiklama_anahtari_tutarli(sayfa):
    """Debug turu: sunucu yavaşken anahtara iki kez basılınca ekran sunucunun tersini gösteriyordu."""
    _giris(sayfa)
    sayfa.click('nav.menu button[data-ekran="tanim"]')
    anahtar = sayfa.get_by_role("switch", name="Mk 170: aynı anda birden fazla işçi")
    pw.expect(anahtar).to_be_visible()
    ilk = next(x for x in _istek(sayfa, "GET", "/tanimlar/makine")["veri"] if x["makine_kodu"] == "Mk 170")["tek_acik_is"]
    sayfa.evaluate("""() => { const asil = window.pywebview.api.istek;
      window.pywebview.api.istek = (y, yol, g, p) => y === 'PUT'
        ? new Promise((ok) => setTimeout(() => ok(asil(y, yol, g, p)), 600)) : asil(y, yol, g, p); }""")
    anahtar.click()
    anahtar.click()
    sayfa.wait_for_timeout(2000)
    m = next(x for x in _istek(sayfa, "GET", "/tanimlar/makine")["veri"] if x["makine_kodu"] == "Mk 170")
    pw.expect(anahtar).to_have_attribute("aria-checked", "false" if m["tek_acik_is"] else "true")
    _istek(sayfa, "PUT", f"/tanimlar/makine/{m['id']}/tek-acik-is", {"tek_acik_is": bool(ilk)})   # sonraki testler için eski hal


def test_gec_gelen_eski_liste_yeni_secimin_ustune_yazilmaz(sayfa):
    """İş kayıtları: 7 gün (yavaş cevap), hemen ardından 90 gün seçilir → ekranda 90 günün listesi kalır."""
    _giris(sayfa)
    sayfa.click('nav.menu button[data-ekran="kayitlar"]')
    tablo = sayfa.locator("table.t").first
    pw.expect(tablo).to_contain_text("Mk 170")
    sayfa.evaluate("""() => { const asil = window.pywebview.api.istek; let ilk = true;
      window.pywebview.api.istek = (y, yol, g, p) => {
        if (ilk && yol === '/kayitlar' && p && p.bas) { ilk = false;      // 7 günün cevabı: geç gelir ve boştur
          return new Promise((ok) => setTimeout(() => { ok({ durum: 200, veri: [] }); setTimeout(() => { window.eskiGeldi = true; }, 100); }, 700)); }
        return asil(y, yol, g, p); }; }""")
    gun = sayfa.get_by_label("Tarih aralığı")
    gun.select_option("7")
    gun.select_option("90")
    sayfa.wait_for_function("() => window.eskiGeldi")
    pw.expect(sayfa.get_by_label("Tarih aralığı")).to_have_value("90")
    assert "Mk 170" in tablo.inner_text()


def test_gecici_hatadan_sonra_silme_yeniden_denenebilir(sayfa):
    _giris(sayfa, "mudur")      # makineyi yalnız müdür siler
    y = _istek(sayfa, "POST", "/tanimlar/makine", {"makine_kodu": "Mk 888", "makine_turu": "PRES", "pres_turu": "E", "tonaj": 90})
    assert y["durum"] == 201, y
    sayfa.click('nav.menu button[data-ekran="tanim"]')
    sayfa.locator("tr", has_text="Mk 888").locator("text=Sil").click()
    sayfa.evaluate("""() => { const asil = window.pywebview.api.istek; let ilk = true;
      window.pywebview.api.istek = (y, yol, g, p) => {
        if (y === 'DELETE' && ilk) { ilk = false; return Promise.resolve({ durum: 503, veri: { hata: 'Biraz sonra yeniden dene.' } }); }
        return asil(y, yol, g, p); }; }""")
    sayfa.click("text=Evet, sil")
    pw.expect(sayfa.locator("aside .hata-kutu")).to_contain_text("yeniden dene")
    sayfa.locator("aside button", has_text="Evet, sil").click(timeout=3000)
    pw.expect(sayfa.locator("tr", has_text="Mk 888")).to_have_count(0)


def test_uygulaya_iki_kez_basilinca_tek_pencere_acilir(sayfa):
    _giris(sayfa)
    sayfa.click('nav.menu button[data-ekran="simulasyon"]')
    pw.expect(sayfa.locator(".sim-makine").first).to_be_visible()
    if sayfa.get_by_label("Ay", exact=True).input_value() != "2026-12":      # örnek iş Aralık 2026'da
        sayfa.get_by_label("Ay", exact=True).select_option("2026-12")
    sayfa.locator(".sim-makine[data-makine='Mk 100']").click()
    sayfa.locator("tr[data-parca='P-1001'] button[data-aktar='Mk 170']").click()
    sayfa.get_by_role("button", name="Kalanın tamamı").click()
    sayfa.get_by_role("button", name="Listeye ekle").click()
    pw.expect(sayfa.locator("button[data-uygula]")).to_be_enabled()
    sayfa.evaluate("""() => { const asil = window.pywebview.api.istek; window.bekleyen = 0;
      window.pywebview.api.istek = async (y, yol, g, p) => { window.bekleyen++;
        try { const r = await asil(y, yol, g, p); await new Promise((ok) => setTimeout(ok, 300)); return r; }
        finally { setTimeout(() => { window.bekleyen--; }, 50); } };
      const b = document.querySelector('button[data-uygula]'); b.click(); b.click(); }""")
    sayfa.wait_for_function("() => window.bekleyen === 0")
    pw.expect(sayfa.locator(".perde")).to_have_count(1)
    sayfa.get_by_role("dialog").get_by_role("button", name="Vazgeç").click()
    pw.expect(sayfa.locator(".perde")).to_have_count(0)


def test_klavyeyle_pencereden_cikilmaz_ve_odak_geri_doner(sayfa):
    """Debug turu: Tab açık pencereden arkadaki menüye geçiyordu (Enter ile pencere açıkken ekran değişiyordu);
    Esc ile kapanınca odak pencereyi açan düğmeye dönmüyordu."""
    _giris(sayfa)
    sayfa.locator("nav.menu button[data-ekran=siparis]").click()
    sayfa.locator("tr[data-siparis='PO-5501|1']").get_by_role("button", name="Tekrarla").focus()
    sayfa.keyboard.press("Enter")
    pw.expect(sayfa.get_by_role("dialog")).to_be_visible()
    for tus in ["Tab"] * 25 + ["Shift+Tab"] * 25:
        sayfa.keyboard.press(tus)
        assert sayfa.evaluate("!!document.activeElement.closest('.perde')"), tus
    sayfa.keyboard.press("Escape")
    pw.expect(sayfa.locator(".perde")).to_have_count(0)
    assert sayfa.evaluate("document.activeElement.textContent") == "Tekrarla"


def test_son_24_saat_gece_vardiyasini_kacirmaz(sayfa):
    """Debug turu: 'Son 24 saatte üretilen' sunucudan sadece vardiya tarihi dün ve sonrası olan işleri alıyordu;
    önceki günün gece vardiyasında başlayıp son 24 saatte kapanan iş toplamda eksik kalıyordu."""
    import datetime as dt
    from app.db import vt
    import vt_hazirla
    con = vt_hazirla.Dogrudan(vt)
    ornek = con.execute("SELECT sicil_no, makine_kodu, parca_kodu FROM TblIsciVardiyaKayit WHERE kapanis_zamani IS NOT NULL").fetchone()
    simdi = dt.datetime.now().replace(microsecond=0)
    giris, kapanis = simdi - dt.timedelta(hours=40), simdi - dt.timedelta(hours=23)
    vardiya = (giris.date() - dt.timedelta(days=1)).isoformat()             # gece vardiyası: bir önceki günün tarihi
    yeni = con.ekle("INSERT INTO TblIsciVardiyaKayit (sicil_no, vardiya_tarih, giris_zamani, kapanis_zamani, makine_kodu, "
                    "parca_kodu, adet) VALUES (?,?,?,?,?,?,?)",
                      (ornek[0], vardiya, giris.isoformat(sep=" "), kapanis.isoformat(sep=" "), ornek[1], ornek[2], 777777))
    try:
        _giris(sayfa)
        pw.expect(sayfa.locator(".ozet, main")).to_contain_text("Son 24 saatte üretilen")
        pw.expect(sayfa.locator("main")).to_contain_text("77")
        metin = sayfa.locator("main").inner_text()
        satir = metin[metin.index("Son 24 saatte üretilen"):][:80]
        sayi = int("".join(ch for ch in satir.split("\n")[1] if ch.isdigit()))
        assert sayi >= 777777, satir
    finally:
        con.execute("DELETE FROM TblIsciVardiyaKayit WHERE id = ?", [yeni])


def test_musteriler_arama_ve_profil_kaydirinca_yukler(sayfa):
    """İstek: müşteri listesi, "Mavera" yazınca Mavera Bursa ve Mavera Fransa çıkar; müşteriye tıklayınca
    siparişleri ve tarihleri görünür, çok siparişte aşağı kaydırdıkça sonraki parti gelir."""
    from app.db import vt
    import vt_hazirla
    con = vt_hazirla.Dogrudan(vt)
    idler = []
    for ad in ("Mavera Bursa", "MAVERA Fransa", "Falkenberg"):
        idler.append(con.ekle("INSERT INTO TblMusteri (ad) VALUES (?)", [ad]))
    parca = con.execute("SELECT MIN(id) FROM TblParca").fetchone()[0]
    con.executemany("INSERT INTO TblSiparis (siparis_no, musteri_id, parca_id, miktar, siparis_tarihi, teslim_tarihi) "
                    "VALUES (?,?,?,?,?,?)",
                    [(f"VB-{i:03d}", idler[0], parca, i + 1, "2026-11-01", "2026-12-30") for i in range(230)])
    try:
        _giris(sayfa)
        sayfa.click("button[data-ekran=musteri]")
        sayfa.fill("#musteri-ara", "mavera")
        pw.expect(sayfa.locator("tr[data-musteri]")).to_have_count(2)
        pw.expect(sayfa.locator("main")).to_contain_text("MAVERA Fransa")
        pw.expect(sayfa.locator("main")).not_to_contain_text("Falkenberg")
        sayfa.fill("#musteri-ara", "")
        pw.expect(sayfa.locator("main")).to_contain_text("Falkenberg")
        sayfa.fill("#musteri-ara", "mavera")
        sayfa.click(f"tr[data-musteri='{idler[0]}'] button")
        pw.expect(sayfa.locator("main h2")).to_contain_text("Mavera Bursa")
        pw.expect(sayfa.locator("main")).to_contain_text("230 sipariş satırı")
        pw.expect(sayfa.locator("tr[data-siparis-satir]")).to_have_count(100)
        assert "VB-229" in sayfa.locator("tr[data-siparis-satir]").first.inner_text()
        for beklenen in (200, 230):
            sayfa.locator(".kaydir-isaret").scroll_into_view_if_needed()
            pw.expect(sayfa.locator("tr[data-siparis-satir]")).to_have_count(beklenen)
        pw.expect(sayfa.locator("main")).to_contain_text("230 satırın hepsi gösteriliyor")
        sayfa.click("button[data-geri=musteriler]")
        pw.expect(sayfa.locator("tr[data-musteri]")).to_have_count(2)   # arama korunur
    finally:
        con.execute(f"DELETE FROM TblSiparis WHERE musteri_id IN ({','.join('?' * len(idler))})", idler)
        con.execute(f"DELETE FROM TblMusteri WHERE id IN ({','.join('?' * len(idler))})", idler)


def test_isci_uretimi_ekrani(sayfa):
    """İstek: işçilerin aylık ne kadar parça ürettiği işçi işçi görülsün (ay sütunları, ortalama, arama, sıralama)."""
    import datetime as dt
    from app.db import vt
    import vt_hazirla
    con = vt_hazirla.Dogrudan(vt)
    ornek = con.execute("SELECT makine_kodu, parca_kodu FROM TblIsciVardiyaKayit WHERE parca_kodu IS NOT NULL").fetchone()
    isci = con.execute("SELECT SicilNo, ad FROM TblIsci WHERE SicilNo = '00123'").fetchone()
    bugun = dt.date.today()
    gecen_ay = (bugun.replace(day=1) - dt.timedelta(days=1)).replace(day=10)
    kapanis = dt.datetime.combine(gecen_ay, dt.time(15))
    yeni = con.ekle("INSERT INTO TblIsciVardiyaKayit (sicil_no, vardiya_tarih, giris_zamani, kapanis_zamani, makine_kodu, "
                    "parca_kodu, adet) VALUES (?,?,?,?,?,?,?)",
                      (isci[0], gecen_ay.isoformat(), str(kapanis - dt.timedelta(hours=8)), str(kapanis), *ornek, 6_000_000))
    try:
        _giris(sayfa)
        sayfa.click("button[data-ekran=isciuretim]")
        satir = sayfa.locator("tr[data-isci='00123']")
        pw.expect(satir).to_contain_text("6.000.000")
        pw.expect(satir.locator("[data-ortalama]")).to_contain_text(re.compile(r"1\.000\.\d{3}"))  # 6 ayın ortalaması (küçük kayıtlar da olabilir)
        pw.expect(sayfa.locator("tr[data-isci]").first).to_have_attribute("data-isci", "00123")
        sayfa.click("[data-sirala=ortalama]")                                          # artan: en düşük üstte
        pw.expect(sayfa.locator("tr[data-isci]").last).to_have_attribute("data-isci", "00123")
        sayfa.fill("#iu-ara", isci[1].upper())
        pw.expect(sayfa.locator("tr[data-isci]")).to_have_count(1)
        # 12 aydan uzun aralık seçilemez: seçilen uç kalır, diğer uç kendiliğinden ayarlanır
        sayfa.fill("#iu-ara", "")
        eski = (bugun.replace(day=1) - dt.timedelta(days=400)).strftime("%Y-%m")
        sayfa.fill("#iu-bas", eski)
        pw.expect(sayfa.locator("main")).to_contain_text("En çok 12 ay")
        pw.expect(sayfa.locator("main th.sayi-h")).to_have_count(14)                    # 12 ay + toplam + ortalama
    finally:
        con.execute("DELETE FROM TblIsciVardiyaKayit WHERE id = ?", [yeni])


def test_siparis_ve_stok_sekmeleri_kaydirinca_yukler(sayfa):
    """İki sekme; arama sunucuda; düğmesiz, aşağı kaydırdıkça sonraki parti gelir."""
    from app.db import vt
    import vt_hazirla
    con = vt_hazirla.Dogrudan(vt)
    parca = con.execute("SELECT MIN(id) FROM TblParca").fetchone()[0]
    con.executemany("INSERT INTO TblSiparis (siparis_no, musteri_id, parca_id, miktar, siparis_tarihi, teslim_tarihi) "
                    "VALUES (?,1,?,?,?,?)", [(f"KAY-{i:03d}", parca, 10, "2026-11-01", "2026-12-30") for i in range(120)])
    try:
        _giris(sayfa)
        sayfa.click("button[data-ekran=siparis]")
        satir = sayfa.locator("tr[data-siparis]")
        pw.expect(satir.first).to_contain_text("KAY-119")
        ilk = satir.count()
        assert 50 <= ilk < 120
        sayfa.locator(".kaydir-isaret").evaluate("(e) => { e.dataset.eski = 1; }")
        sayfa.fill("#sip-ara", "kay-")
        pw.expect(sayfa.locator(".kaydir-isaret[data-eski]")).to_have_count(0)     # arama sonucu çizilene kadar bekle
        pw.expect(satir.first).to_contain_text("KAY-119")
        for _ in range(6):
            sayfa.locator(".kaydir-isaret").scroll_into_view_if_needed()
            sayfa.wait_for_timeout(150)
        pw.expect(satir).to_have_count(120)
        pw.expect(sayfa.locator("main")).to_contain_text("120 satırın hepsi gösteriliyor")
        sayfa.fill("#sip-ara", "KAY-007")
        pw.expect(satir).to_have_count(1)
        sayfa.click("button[data-sekme=stok]")
        pw.expect(sayfa.locator("tr[data-stok='P-1001']")).to_contain_text("eksik")
        sayfa.fill("#sip-ara", "bağlantı")
        pw.expect(sayfa.locator("tr[data-stok]")).to_have_count(1)
        sayfa.click("button[data-sekme=siparis]")
        pw.expect(sayfa.locator("#sip-ara")).to_have_value("KAY-007")      # sekmenin araması korunur
        pw.expect(satir).to_have_count(1)
    finally:
        con.execute("DELETE FROM TblSiparis WHERE siparis_no LIKE 'KAY-%'")
        con.close()


def test_bugun_yetkisiz_atama_ve_otomatik_kapanan_uyarilari(sayfa):
    from app.db import vt
    import vt_hazirla
    con = vt_hazirla.Dogrudan(vt)
    yarin = (dt.date.today() + dt.timedelta(days=1)).isoformat()
    giris = (dt.datetime.now() - dt.timedelta(hours=26)).replace(microsecond=0)
    atama = con.ekle("INSERT INTO TblVardiyaAtama (tarih, vardiya_id, isci_id, pres_id) VALUES (?, 1, 2, 2)", [yarin])
    kayit = con.ekle("INSERT INTO TblIsciVardiyaKayit (sicil_no, vardiya_tarih, giris_zamani, kapanis_zamani, makine_kodu, otomatik_kapandi) "
                     "VALUES ('00123', ?, ?, ?, 'Mk 100', 1)",
                     [giris.date().isoformat(), giris.isoformat(sep=" "), (giris + dt.timedelta(hours=24)).isoformat(sep=" ")])
    try:
        _giris(sayfa)
        uyari = sayfa.locator(".yetkisiz-uyari")
        pw.expect(uyari).to_contain_text("Burak'ın şu atamaları duruyor")
        pw.expect(uyari).to_contain_text("Mk 170")
        oto = sayfa.locator(".otomatik-uyari")
        pw.expect(oto).to_contain_text("1 iş 24 saat sonra otomatik kapandı")
        oto.get_by_role("button", name="Bilgileri gir").click()
        pw.expect(sayfa.locator("aside.panel")).to_be_visible()
        satir = sayfa.locator("tbody tr", has_text="otomatik kapandı")
        pw.expect(satir.get_by_role("button", name="Bilgileri gir")).to_be_visible()
        pw.expect(satir.locator("text=Onayla")).to_have_count(0)
        assert "null" not in sayfa.locator("main").inner_text()
    finally:
        con.execute("DELETE FROM TblVardiyaAtama WHERE id = ?", [atama])
        con.execute("DELETE FROM TblIsciVardiyaKayit WHERE id = ?", [kayit])
        con.close()


@pytest.mark.parametrize("ad, beklenen", [("Burak", "Burak'ın"), ("Mehmet Demir", "Mehmet Demir'in"), ("Ayşe", "Ayşe'nin"),
                                          ("Ömer Koç", "Ömer Koç'un"), ("Gül", "Gül'ün"), ("Ali", "Ali'nin")])
def test_isim_eki(sayfa, ad, beklenen):
    assert sayfa.evaluate("(a) => tamlayan(a)", ad) == beklenen


def test_yeni_is_gelince_aninda_bildirim(sayfa):
    """Köprünün bekleyen_izle'si sayı artınca döner: bildirim çıkar, rozet güncellenir."""
    sayfa.evaluate("""() => { window.cagri = [];
      window.pywebview.api.bekleyen_izle = (b) => { cagri.push(b);
        return b === -1 ? Promise.resolve({durum: 200, veri: {sayi: 3}}) : new Promise((r) => { window.haberVer = (n) => r({durum: 200, veri: {sayi: n}}); }); }; }""")
    _giris(sayfa)
    sayfa.wait_for_function("() => !!window.haberVer")
    assert sayfa.evaluate("cagri") == [-1, 3]
    sayfa.evaluate("() => { const h = haberVer; window.haberVer = null; h(5); }")
    pw.expect(sayfa.locator("body")).to_contain_text("2 yeni kayıt var (toplam 5)")
    sayfa.wait_for_function("() => !!window.haberVer")
    assert sayfa.evaluate("cagri") == [-1, 3, 5]
    sayfa.click("header.ust button[data-cikis=ust]")
    pw.expect(sayfa.locator("#g_sifre")).to_be_visible()
    sayfa.evaluate("haberVer(9)")
    sayfa.wait_for_timeout(300)
    assert sayfa.evaluate("cagri.length") == 3            # çıkıştan sonra izleme durur


def _sahte_sunucu(cevap: bytes):
    """Her bağlantıya aynı ham cevabı verip kapatan sunucu. (soket, adres) döner."""
    import socket
    import threading
    s = socket.create_server(("127.0.0.1", 0))

    def calis():
        while True:
            try:
                c, _ = s.accept()
            except OSError:
                return
            with c:
                c.settimeout(5)
                try:
                    c.recv(65536)
                    c.sendall(cevap)
                    c.shutdown(socket.SHUT_WR)
                    while c.recv(65536):    # isteğin kalanı okunmadan kapatılırsa Windows bağlantıyı sıfırlar
                        pass
                except OSError:
                    pass
    threading.Thread(target=calis, daemon=True).start()
    return s, f"127.0.0.1:{s.getsockname()[1]}"


def test_yarida_kesilen_ya_da_garip_cevap_programi_dusurmez():
    """Ağ cevabın ortasında koparsa ya da adreste başka bir program varsa: istisna değil, anlaşılır mesaj."""
    from istemci import Istemci
    bas = b"HTTP/1.1 200 OK\r\nContent-Length: "
    for cevap, beklenen in ((bas + b'500\r\n\r\n[{"id": 1', "cevap alınamadı"), (b"\x15\x03\x01", "cevap alınamadı"),
                            (b"", "cevap alınamadı"), (bas + b"13\r\n\r\n<html></html>", "beklenmeyen bir cevap"),
                            (bas + b"0\r\n\r\n", "beklenmeyen bir cevap")):
        s, adres = _sahte_sunucu(cevap)
        try:
            i = Istemci(adres, 5)
            oku, yaz, giris = i.istek("GET", "/x"), i.istek("POST", "/x", {"a": 1}), i.giris("a", "b")
        finally:
            s.close()
        for y in (oku, yaz, giris):
            assert y["durum"] == 0 and beklenen in y["veri"]["hata"], (cevap, y)
        assert i.token is None
        # Kayıt gönderildiyse "yapılmış olabilir" denir; okuma isteğinde denmez
        assert ("yapılmış olabilir" in yaz["veri"]["hata"]) == (beklenen == "cevap alınamadı")
        assert "yapılmış olabilir" not in oku["veri"]["hata"]
    for adres in ("bir ad", "http://[::1", "a" * 80):
        y = Istemci(adres, 2).istek("GET", "/saglik")
        assert y["durum"] == 0 and "geçersiz" in y["veri"]["hata"], (adres, y)


def test_cok_uzun_adlar_dugmeleri_ekran_disina_itmez(sayfa, sunucu):
    """Boşluksuz uzun ad: en küçük pencerede düğme ve seçim kutusu görünür, telefonda işçi sayfası yana kaymaz."""
    from app.db import vt
    bas = (dt.datetime.now() - dt.timedelta(hours=13)).replace(microsecond=0)
    makine, ad = "WMĞŞ" * 12, "WMĞŞ" * 25
    with vt.islem() as db:
        m = db.ekle("TblMakine", {"makine_kodu": makine, "makine_turu": "PRES", "pres_turu": "Hidrolik", "tonaj": 100})
        i = db.ekle("TblIsci", {"ad": ad, "operator_turu": "PRES", "SicilNo": "99999"})
        y = db.ekle("TblIsciPres", {"isci_id": i, "pres_id": m})
        mu = db.ekle("TblMusteri", {"ad": ad})
        k = db.ekle("TblIsciVardiyaKayit", {"sicil_no": "99999", "vardiya_tarih": bas.date().isoformat(),
                                            "giris_zamani": bas.isoformat(sep=" "), "makine_kodu": makine})
    kayma = "e => e.scrollWidth - e.clientWidth"
    try:
        sayfa.set_viewport_size({"width": 1000, "height": 640})
        _giris(sayfa, "mudur")
        dugme = sayfa.locator(".uyari-serit", has_text="99999").locator("button")
        pw.expect(dugme).to_be_visible()
        kutu = dugme.bounding_box()
        assert kutu["x"] + kutu["width"] <= 1000
        assert sayfa.locator("main").evaluate(kayma) <= 1
        sayfa.click('nav.menu button[data-ekran="isyuku"]')
        sayfa.locator("main button", has_text="Grafik").first.click()
        pw.expect(sayfa.locator('select[aria-label="Müşteri"]')).to_be_visible()
        assert sayfa.locator("main").evaluate(kayma) <= 1
        tel = sayfa.context.browser.new_page(viewport={"width": 360, "height": 640})
        tel.goto(f"http://{sunucu}/form?sicil=99999")
        pw.expect(tel.locator(".kim-ad")).to_have_text(ad)
        assert tel.locator("html").evaluate(kayma) <= 1
        tel.close()
    finally:
        with vt.islem() as db:
            for tablo, kimlik in (("TblIsciVardiyaKayit", k), ("TblMusteri", mu), ("TblIsciPres", y), ("TblIsci", i), ("TblMakine", m)):
                db.calistir(f"DELETE FROM {tablo} WHERE id = ?", [kimlik])


def test_simulasyon_hesaplanamayinca_eski_sonuc_guncel_sanilmaz(sayfa):
    """Sunucu kapalıyken ekranda eski sayılar kalıyor, hata 3 saniyede kayboluyordu."""
    _giris(sayfa)
    sayfa.locator("nav.menu button[data-ekran=simulasyon]").click()
    pw.expect(sayfa.locator(".sim-sonuc")).to_be_visible()
    uyari = sayfa.locator("main .uyari-serit", has_text="Sonuç güncel değil")
    pw.expect(uyari).to_have_count(0)
    sayfa.evaluate("""() => { const asil = window.pywebview.api.istek; window.KAPALI = true;
      window.pywebview.api.istek = (y, yol, g, p) => (window.KAPALI && yol === '/rapor/simulasyon'
        ? Promise.resolve({ durum: 0, veri: { hata: 'Sunucuya bağlanılamadı.' } }) : asil(y, yol, g, p)); }""")
    sayfa.locator("nav.menu button[data-ekran=bugun]").click()
    sayfa.locator("nav.menu button[data-ekran=simulasyon]").click()
    pw.expect(uyari).to_contain_text("Sunucuya bağlanılamadı")
    # Uyarı varken eklenen aktarım listede görünür; hesaplanmamış sayı yerine – yazar
    sayfa.evaluate("window.KAPALI = false")
    sayfa.select_option(AY_SECIM, "2026-12")
    pw.expect(uyari).to_have_count(0)
    sayfa.evaluate("window.KAPALI = true")
    sayfa.locator(".sim-makine[data-makine='Mk 100']").click()
    sayfa.locator("tr[data-parca='P-1001']").drag_to(sayfa.locator(".sim-makine[data-makine='Mk 170']"))
    sayfa.fill("#sim-miktar", "50")
    sayfa.get_by_role("button", name="Listeye ekle").click()
    pw.expect(uyari).to_be_visible()
    satir = sayfa.locator("tr[data-aktarim='0']")
    pw.expect(satir).to_contain_text("%50")
    pw.expect(satir.locator("td").nth(4)).to_have_text("–")
    assert "NaN" not in sayfa.locator("main").inner_text()
    sayfa.evaluate("window.KAPALI = false")
    uyari.get_by_role("button", name="Yeniden dene").click()
    pw.expect(uyari).to_have_count(0)
    pw.expect(satir.locator("td").nth(4)).not_to_have_text("–")


def test_iki_yonetici_ayni_makineyi_duzenlerse_ikisi_de_kalir(sayfa):
    """Form bütün alanları gönderiyordu: sonra kaydeden, öbürünün az önceki değişikliğini eski değerle siliyordu."""
    _giris(sayfa)
    sayfa.click('nav.menu button[data-ekran="tanim"]')
    satir = sayfa.locator("tr", has=sayfa.locator("td", has_text=re.compile(r"^Mk 170$")))
    satir.locator("text=Düzenle").click()
    pw.expect(sayfa.locator("input[name=tonaj]")).to_be_visible()
    oku = """async () => { const r = await window.pywebview.api.istek('GET', '/tanimlar/makine', null, null);
      const l = Array.isArray(r.veri) ? r.veri : Object.values(r.veri).find(Array.isArray);
      return l.find((m) => m.makine_kodu === 'Mk 170'); }"""
    once = sayfa.evaluate(oku)
    # Form açıkken başka bir yönetici tonajı ve "birden fazla işçi" ayarını değiştirir
    durum = sayfa.evaluate("""async ([id, v]) => (await window.pywebview.api.istek('PUT', `/tanimlar/makine/${id}`, v, null)).durum""",
                           [once["id"], {"tonaj": 175, "tek_acik_is": not once["tek_acik_is"]}])
    assert durum == 200
    sayfa.fill("input[name=bakim_periyodu_gun]", "77")
    sayfa.click("aside >> text=Kaydet")
    pw.expect(satir).to_contain_text("175 ton")
    sonra = sayfa.evaluate(oku)
    assert sonra["bakim_periyodu_gun"] == 77 and float(sonra["tonaj"]) == 175
    assert bool(sonra["tek_acik_is"]) != bool(once["tek_acik_is"])


def test_cok_alcak_ekranda_ust_cubuk_ekrani_kaplamaz(sayfa):
    _giris(sayfa)
    sayfa.locator("nav.menu button[data-ekran=isyuku]").click()
    cubuk = sayfa.locator(".yapiskan-ust")
    pw.expect(cubuk).to_have_css("position", "sticky")
    sayfa.set_viewport_size({"width": 667, "height": 427})
    pw.expect(cubuk).to_have_css("position", "static")


@pytest.mark.parametrize("kayma_dk", [-180, 1440])
def test_bilgisayarin_saati_yanlissa_sunucunun_saati_kullanilir(sayfa, kayma_dk):
    """Geri kalmış bilgisayarda "İşi kapat" yanlış kapanış saati öneriyor, süreler yanlış görünüyordu."""
    sayfa.evaluate("""(dk) => { const A = Date, f = dk * 60000;
      window.Date = class extends A { constructor(...a) { if (a.length) super(...a); else super(A.now() + f); }
        static now() { return A.now() + f; } }; }""", kayma_dk)
    from app.db import vt
    bas = (dt.datetime.now() - dt.timedelta(hours=1)).replace(microsecond=0)
    with vt.islem() as db:      # önceki testler örnek açık işi kapatmış olabilir
        db.calistir("DELETE FROM TblIsciVardiyaKayit WHERE kapanis_zamani IS NULL")
        db.ekle("TblIsciVardiyaKayit", {"sicil_no": "00123", "vardiya_tarih": bas.date().isoformat(),
                                        "giris_zamani": bas.isoformat(sep=" "), "makine_kodu": "Mk 170"})
    _giris(sayfa)
    sayfa.locator("nav.menu button[data-ekran=kayitlar]").click()
    satir = sayfa.locator("main tbody tr", has_text="sürüyor").first
    pw.expect(satir).to_contain_text(re.compile(r"1 sa \d dk"))
    satir.locator("button", has_text="İşi kapat").click()
    onerilen = dt.datetime.fromisoformat(sayfa.input_value("input[name=kapanis_zamani]"))
    assert abs(onerilen - dt.datetime.now()) < dt.timedelta(minutes=3)


def test_sunucu_saati_her_cevapta_gelir(sunucu, kopru):
    kopru.giris(sunucu, "amir", "sifre123")
    for yontem, yol, govde, kod in (("GET", "/tanimlar/makine", None, 200), ("PUT", "/kayitlar/99999999", {"adet": 1}, 404)):
        y = kopru.istek(yontem, yol, govde)
        assert y["durum"] == kod and abs(dt.datetime.fromisoformat(y["saat"]) - dt.datetime.now()) < dt.timedelta(seconds=30)


def test_bakarken_degisen_kayit_onaylanmaz_yeni_hali_gosterilir(sayfa):
    from app.db import vt
    bas = (dt.datetime.now() - dt.timedelta(hours=3)).replace(microsecond=0)
    with vt.islem() as db:
        no = db.ekle("TblIsciVardiyaKayit", {"sicil_no": "00123", "vardiya_tarih": bas.date().isoformat(), "giris_zamani": bas.isoformat(sep=" "),
                     "kapanis_zamani": (bas + dt.timedelta(hours=2)).isoformat(sep=" "), "makine_kodu": "Mk 100", "parca_kodu": "P-1001", "adet": 41})
    oku = lambda: vt_oku(vt, no)
    _giris(sayfa)
    sayfa.locator("nav.menu button[data-ekran=kayitlar]").click()
    satir = sayfa.locator(f"main tr[data-id='{no}']")
    pw.expect(satir).to_contain_text("41")
    with vt.islem() as db:                      # bu sırada başka bir yönetici düzeltir
        db.guncelle("TblIsciVardiyaKayit", no, {"adet": 417})
    satir.get_by_role("button", name="Onayla").click()
    pw.expect(sayfa.locator(".onay-uyari")).to_contain_text("değiştirilmiş")
    pw.expect(satir).to_contain_text("417")
    assert oku() == "BEKLIYOR"
    satir.get_by_role("button", name="Onayla").click()
    pw.expect(sayfa.locator(".onay-uyari")).to_have_count(0)
    pw.expect(satir).to_contain_text("Onaylandı")
    assert oku() == "ONAYLANDI"


def vt_oku(vt, kayit_id):
    with vt.islem() as db:
        return db.tek("SELECT onay_durumu FROM TblIsciVardiyaKayit WHERE id = ?", [kayit_id])["onay_durumu"]


def test_eski_sunucuda_neden_girilemedigi_yazilir(sayfa):
    """Sunucu güncellenmeden masaüstü güncellenirse Bugün ekranında "Eksik ya da hatalı alan: kayit_id" yazıyordu."""
    from app import API_SURUMU
    en_eski = re.search(r'EN_ESKI_SUNUCU = "([0-9.]+)"', (MASAUSTU / "arayuz" / "uygulama.js").read_text(encoding="utf-8")).group(1)
    sayi = lambda s: [int(x) for x in s.split(".")]
    assert sayi(en_eski) <= sayi(API_SURUMU)            # bu depodaki sunucu hep kabul edilir
    assert sayfa.evaluate("[['1.0.9','1.1.0'],['1.1','1.1.0'],['1.10.0','1.9.0'],['2','1.1.0']].map(([a, b]) => surumKucuk(a, b))") \
        == [True, False, False, False]
    sayfa.evaluate("""() => { const asil = window.pywebview.api.istek; window.ESKI = true;
      window.pywebview.api.istek = async (y, yol, g, p) => { const c = await asil(y, yol, g, p);
        if (window.ESKI && yol === '/meta') c.veri.api_surumu = '1.0.0'; return c; }; }""")
    _giris(sayfa)
    pw.expect(sayfa.locator(".giris .hata-kutu")).to_contain_text("Sunucu bu programdan eski (sunucu sürümü 1.0.0")
    pw.expect(sayfa.locator("nav.menu")).to_have_count(0)
    sayfa.evaluate("window.ESKI = false")
    _giris(sayfa)
    pw.expect(sayfa.locator("nav.menu")).to_be_visible()


def test_simulasyon_sil_temizle_ve_uygula(sayfa):
    """Kapsam ölçümünde hiç çalışmadığı görülen yollar: kaydırıcı, silme, temizleme, planı gerçekten uygulama."""
    from app.db import vt
    bag = lambda: vt_satirlar(vt, "SELECT kalip_id, pres_id FROM TblKalipPres")
    takili = lambda: vt_satirlar(vt, "SELECT kalip_id, pres_id FROM TblKalipTakili")
    ilk_bag, ilk_takili = bag(), takili()
    cevap = {"evet": False}
    sayfa.on("dialog", lambda d: d.accept() if cevap["evet"] else d.dismiss())
    _giris(sayfa, "mudur")
    sayfa.locator("nav.menu button[data-ekran=simulasyon]").click()
    sayfa.select_option(AY_SECIM, "2026-12")
    aktarim = sayfa.locator("tr[data-aktarim]")

    def ekle(yuzde):
        sayfa.locator(".sim-makine[data-makine='Mk 100']").click()
        sayfa.locator("tr[data-parca='P-1001'] button[data-aktar='Mk 170']").click()
        sayfa.locator(".sim-kaydirici").evaluate(
            "(e, v) => { e.value = v; e.dispatchEvent(new Event('input', { bubbles: true })); }", str(yuzde))
        assert sayfa.input_value("#sim-miktar") == str(yuzde)
        sayfa.get_by_role("button", name="Listeye ekle").click()
        pw.expect(aktarim).to_have_count(1)

    ekle(40)
    sayfa.get_by_role("button", name="Senaryoyu temizle").click()       # "Hayır": senaryo durur
    pw.expect(aktarim).to_have_count(1)
    aktarim.get_by_role("button").click()                               # Sil
    pw.expect(aktarim).to_have_count(0)
    ekle(30)
    cevap["evet"] = True
    sayfa.get_by_role("button", name="Senaryoyu temizle").click()
    pw.expect(aktarim).to_have_count(0)
    assert bag() == ilk_bag                                             # buraya kadar hiçbir şey yazılmadı
    ekle(100)
    sayfa.locator("button[data-uygula]").click()
    pencere = sayfa.get_by_role("dialog")
    pw.expect(pencere).to_contain_text("K-001 kalıbı Mk 100 presinden kaldırılacak")
    pencere.locator("#sim-onay").check()
    pencere.get_by_role("button", name="Onayla ve uygula").click()
    try:
        pw.expect(pencere).to_have_count(0)
        pw.expect(sayfa.locator(".bildirim", has_text="Uygulandı: 1 kalıp–pres bağlantısı kaldırıldı")).to_be_visible()
        pw.expect(aktarim).to_have_count(0)
        assert ilk_bag - bag() == {(1, 1)} and not bag() - ilk_bag and (1, 1) not in takili()
    finally:                                                            # sonraki testler örnek veriyle çalışsın
        with vt.islem() as db:
            for tablo, once, simdi in (("TblKalipPres", ilk_bag, bag()), ("TblKalipTakili", ilk_takili, takili())):
                for kalip, pres in once - simdi:
                    db.calistir(f"INSERT INTO {tablo} (kalip_id, pres_id) VALUES (?, ?)", [kalip, pres])


def vt_satirlar(vt, sql):
    with vt.islem() as db:
        return {tuple(x.values()) for x in db.sorgu(sql)}


def test_simulasyonda_noktali_sayi_binlik_okunur(sayfa):
    """Ekran 1.200 adet gösterirken kutuya yazılan 1.200, 1,2 adet sayılıyordu."""
    _giris(sayfa)
    sayfa.locator("nav.menu button[data-ekran=simulasyon]").click()
    sayfa.select_option(AY_SECIM, "2026-12")
    sayfa.locator(".sim-makine[data-makine='Mk 100']").click()
    sayfa.locator("tr[data-parca='P-1001'] button[data-aktar='Mk 170']").click()
    ipucu = sayfa.locator(".sim-ipucu")
    for birim, yazilan, beklenen in [("ADET", "1.200", "= 1.200 parça"), ("ADET", "600", "= 600 parça"),
                                     ("SAAT", "4,5", "= 4,5 saat"), ("SAAT", "4.5", "= 4,5 saat"), ("SAAT", "1.000,5", "= 1.000,5 saat"),
                                     ("YUZDE", "12.5", "%12,5")]:
        sayfa.locator(f"button[data-birim={birim}]").click()
        sayfa.fill("#sim-miktar", yazilan)
        pw.expect(ipucu).to_contain_text(beklenen)


def test_durus_sebepleri_ekrani(sayfa, sunucu):
    """Amir sebep ekler (kaynak, makine, kalıp seçer), kayda yazar, düzenler, listeden kaldırır ve geri açar."""
    _giris(sayfa)
    menu = lambda ad: sayfa.locator(f"nav.menu button[data-ekran={ad}]").click()
    menu("durus")
    satirlar = sayfa.locator("tbody tr")
    pw.expect(satirlar).to_have_count(13)
    pw.expect(sayfa.locator("[data-sebep=diger_durus]")).to_contain_text("Her zaman açık")
    sayfa.get_by_role("button", name="+ Sebep ekle").click()
    panel = sayfa.locator("aside.panel")
    pw.expect(panel.locator("input[name=ad]")).to_be_focused()
    panel.locator("button[type=submit]").click()
    pw.expect(panel.locator(".hata-kutu")).to_have_text("Sebebi yaz.")
    panel.locator("input[name=ad]").fill("Sensör arızası")
    panel.locator("button[type=submit]").click()
    pw.expect(panel.locator(".hata-kutu")).to_contain_text("Kaynağı seç")
    panel.get_by_label("Makine kaynaklı").check()
    panel.locator("select[name=makine_id]").select_option(label="Mk 300")
    pw.expect(panel.locator("select[name=kalip_id] option")).to_have_count(1)        # CNC'ye kalıp takılmaz
    panel.locator("select[name=makine_id]").select_option(label="Mk 100")
    panel.locator("select[name=kalip_id]").select_option(label="K-001")
    panel.locator("button[type=submit]").click()
    yeni = satirlar.filter(has_text="Sensör arızası")
    pw.expect(yeni).to_contain_text("Makine kaynaklı")
    pw.expect(yeni).to_contain_text("Mk 100, K-001 takılıyken")
    sayfa.get_by_label("Kaynak", exact=True).select_option("KALIP")
    pw.expect(yeni).to_have_count(0)
    sayfa.get_by_label("Kaynak", exact=True).select_option("")

    menu("kayitlar")                                        # Mk 100 kaydında alan çıkar, yazılan dakika toplama girer
    sayfa.locator("tbody tr").filter(has_text="Mk 100").first.locator("button.baglanti").click()
    panel.get_by_role("button", name="Düzelt", exact=True).click()
    alan = panel.get_by_label("Sensör arızası")
    alan.fill("12")
    panel.locator("button[type=submit]").click()
    pw.expect(panel).to_contain_text("Sensör arızası")
    pw.expect(panel).to_contain_text(re.compile(r"Sensör arızası\s*12\s*Toplam duruş\s*\d+ dk"))

    menu("durus")
    yeni.get_by_role("button", name="Düzenle").click()      # kalıp kaynaklı yapılır; yer değişmez
    panel.get_by_label("Kalıp kaynaklı").check()
    panel.locator("button[type=submit]").click()
    pw.expect(yeni).to_contain_text("Kalıp kaynaklı")
    pw.expect(yeni).to_contain_text("Mk 100, K-001 takılıyken")
    yeni.get_by_role("button", name="Kaldır").click()
    pw.expect(yeni).to_have_count(0)
    sayfa.get_by_label("Kaldırılanları göster (1)").check()
    pw.expect(yeni).to_contain_text("Listeden kaldırıldı")
    menu("kayitlar")                                        # eski kayıtta okunur
    sayfa.locator("tbody tr").filter(has_text="Mk 100").first.locator("button.baglanti").click()
    pw.expect(panel).to_contain_text("Sensör arızası")
    menu("durus")
    sayfa.get_by_label("Kaldırılanları göster (1)").check()
    yeni.get_by_role("button", name="Yeniden aç").click()
    pw.expect(yeni.get_by_role("button", name="Kaldır")).to_be_visible()


def test_is_yukunde_gec_gelen_eski_cevap_yeni_donemi_bozmaz(sayfa):
    """Ekran yüklenirken çıkılıp dönülür ve başka ay seçilir; ilk isteğin geç gelen cevabı yeni dönemin verisini ezmemeli."""
    _giris(sayfa)
    pw.expect(sayfa.locator("nav.menu")).to_be_visible()
    sayfa.evaluate("""() => { const a = window.pywebview.api, o = a.istek; let ilk = true; window.gecikti = false;
      a.istek = async (...x) => { const bekle = ilk && x[1] === '/rapor/makine-is-yuku'; if (bekle) ilk = false;
        const r = await o(...x);
        if (bekle) { await new Promise((t) => { window.birak = t; }); setTimeout(() => { window.gecikti = true; }, 50); }
        return r; }; }""")
    sayfa.click("nav.menu button[data-ekran=isyuku]")
    sayfa.wait_for_function("() => !!window.birak")
    sayfa.click("nav.menu button[data-ekran=bugun]")
    sayfa.click("nav.menu button[data-ekran=isyuku]")
    bitis = sayfa.get_by_label("Bitiş ayı")
    pw.expect(bitis).to_be_visible()
    yeni = bitis.evaluate("(e) => [...e.options].map((o) => o.value).find((v) => v !== e.value)")
    bitis.select_option(yeni)
    sayfa.wait_for_function("(y) => durum.isYuku.ay === y && durum.isYuku.veri.bitis === y", arg=yeni)
    sayfa.evaluate("window.birak()")
    sayfa.wait_for_function("() => window.gecikti")
    assert sayfa.evaluate("durum.isYuku.veri.bitis") == yeni


def test_tarih_saat_dilimi_geride_olan_bilgisayarda_da_ayni(sayfa):
    """Yalnız tarih içeren değer (ör. sıradaki bakım) Amerika saatindeki bilgisayarda bir gün erken görünüyordu."""
    c = sayfa.context.browser.new_context(timezone_id="America/Los_Angeles")
    s = c.new_page()
    s.goto((MASAUSTU / "arayuz" / "index.html").as_uri())
    assert s.evaluate("tarihOku('2026-12-20').toLocaleDateString('tr-TR')") == "20.12.2026"
    assert s.evaluate("tarihOku('2026-12-20 07:30:00').getHours()") == 7
    c.close()


def test_onayli_kayit_duzeltilince_gecmiste_onayin_dustugu_yazar(sayfa, kopru):
    _giris(sayfa)
    pw.expect(sayfa.locator("nav.menu")).to_be_visible()
    adet = kopru.istek("GET", "/kayitlar/1", None, None)["veri"]["adet"]
    iz = kopru.istek("GET", "/kayitlar/1", None, None)["veri"]["iz"]
    assert kopru.istek("POST", "/kayitlar/1/onayla", {"iz": iz}, None)["durum"] == 200
    for yeni in (adet + 1, adet):
        assert kopru.istek("PUT", "/kayitlar/1", {"adet": yeni}, None)["durum"] == 200
    sayfa.click("nav.menu button[data-ekran=kayitlar]")
    sayfa.locator("tbody tr").filter(has_text="Mk 100").last.locator("button.baglanti").click()
    pw.expect(sayfa.locator("aside.panel")).to_contain_text("Durum: Onaylandı → Düzeltildi")


@pytest.mark.parametrize("icerik", [b"", b"{yarim", b"[]", b"null", b"5", b"\0" * 40, b'{"sunucu": 5, "kullanici_adi": null}'])
def test_bozuk_masaustu_ayari_programi_durdurmaz(tmp_path, icerik):
    import uygulama
    d = tmp_path / "ayarlar.json"
    d.write_bytes(icerik)
    b = uygulama.Kopru(d).baslangic()
    assert isinstance(b["sunucu"], str) and b["kullanici_adi"] == ""


def test_ayar_yazimi_yarida_kesilirse_eski_dosya_durur(tmp_path, monkeypatch):
    """Dosyada bilgisayar kodu da var: kesintide kaybolursa bilgisayarın yeniden tanıtılması gerekirdi."""
    import os
    import uygulama
    d = tmp_path / "ayarlar.json"
    uygulama.ayar_yaz({"kullanici_adi": "amir", "sunucu": "a"}, d)

    def kesinti(*_):
        raise OSError("disk dolu")
    monkeypatch.setattr(os, "replace", kesinti)
    with pytest.raises(OSError):
        uygulama.ayar_yaz({"kullanici_adi": "amir", "sunucu": "b"}, d)
    assert uygulama.ayar_oku(d) == {"kullanici_adi": "amir", "sunucu": "a"}


def test_kaydirirken_satiri_silinen_siparis_iki_kez_gorunmez(sayfa):
    """Görünen siparişin son satırını başkası silince sipariş listede geriye düşüyor, kaydırınca ikinci kez geliyordu."""
    from app.db import vt
    import vt_hazirla
    con = vt_hazirla.Dogrudan(vt)
    parca = con.execute("SELECT MIN(id) FROM TblParca").fetchone()[0]
    ekle = "INSERT INTO TblSiparis (siparis_no, musteri_id, parca_id, miktar, siparis_tarihi, teslim_tarihi) VALUES (?,1,?,?,?,?)"
    con.executemany(ekle, [(f"IKI-{i:03d}", parca, 10, "2026-11-01", "2026-12-30") for i in range(120)])
    con.execute(ekle, ("IKI-005", parca, 77, "2026-11-01", "2026-12-30"))        # en yeni satır: sipariş en üste çıkar
    try:
        _giris(sayfa)
        sayfa.click("button[data-ekran=siparis]")
        satir = sayfa.locator("tr[data-siparis]")
        pw.expect(satir.first).to_contain_text("IKI-005")
        pw.expect(satir.first).to_contain_text("87")
        con.execute("DELETE FROM TblSiparis WHERE siparis_no = 'IKI-005' AND miktar = 77")
        for _ in range(6):
            sayfa.locator(".kaydir-isaret").scroll_into_view_if_needed()
            sayfa.wait_for_timeout(150)
        bes = sayfa.locator("tr[data-siparis^='IKI-005|']")
        pw.expect(sayfa.locator("tr[data-siparis^='IKI-000|']")).to_have_count(1)
        pw.expect(bes).to_have_count(1)
        pw.expect(bes).not_to_contain_text("87")        # eski satır güncel hâliyle değişti
    finally:
        con.execute("DELETE FROM TblSiparis WHERE siparis_no LIKE 'IKI-%'")


def test_program_acikken_ay_degisince_ekranlar_yeni_aya_gecer(sayfa, monkeypatch):
    """Program günlerce açık kalıyor: ay değişince üç ekran eski ayda kalıyordu. Kullanıcının elle seçtiği ay değişmez."""
    import types
    from app import main

    def saat(gun):
        fark = dt.datetime.fromisoformat(gun) - dt.datetime.now()

        class Kayik(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return dt.datetime.now(tz) + fark
        monkeypatch.setattr(main, "datetime", types.SimpleNamespace(datetime=Kayik))

    def ac(ekran):
        sayfa.click("nav.menu button[data-ekran=bugun]")        # saat farkı bir cevapla gelir
        sayfa.wait_for_load_state("networkidle")
        sayfa.click(f"nav.menu button[data-ekran={ekran}]")
        sayfa.wait_for_load_state("networkidle")

    ay = sayfa.get_by_label("Ay", exact=True)
    saat("2026-12-31 23:50")
    _giris(sayfa)
    ac("isyuku")
    ac("simulasyon")
    pw.expect(ay).to_have_value("2026-12")
    ac("isciuretim")
    pw.expect(sayfa.locator("#iu-bit")).to_have_value("2026-12")
    saat("2027-01-01 00:10")
    ac("isyuku")
    pw.expect(sayfa.locator("main")).to_contain_text("Ocak 2027: ")
    ac("simulasyon")
    pw.expect(ay).to_have_value("2027-01")
    ac("isciuretim")
    pw.expect(sayfa.locator("#iu-bit")).to_have_value("2027-01")
    pw.expect(sayfa.locator("#iu-bas")).to_have_value("2026-08")
    sayfa.fill("#iu-bit", "2026-11")
    ac("simulasyon")
    ay.select_option("2026-12")
    sayfa.wait_for_load_state("networkidle")
    saat("2027-02-01 08:00")
    ac("isciuretim")
    pw.expect(sayfa.locator("#iu-bit")).to_have_value("2026-11")
    ac("simulasyon")
    pw.expect(ay).to_have_value("2026-12")


def test_cikista_onceki_kullanicinin_aramasi_kalmaz(sayfa):
    """Silinecek ekranlar elle yazılmış bir listedeydi; işçi üretimi ve müşteri araması sonraki kullanıcıya kalıyordu."""
    alanlar = {"isciuretim": "#iu-ara", "musteri": "#musteri-ara", "siparis": "#sip-ara"}
    _giris(sayfa, "mudur")
    for ekran, kutu in alanlar.items():
        sayfa.click(f"nav.menu button[data-ekran={ekran}]")
        sayfa.fill(kutu, "önceki arama")
    sayfa.wait_for_timeout(400)
    sayfa.get_by_role("button", name="Çıkış").first.click()
    pw.expect(sayfa.locator("#g_sifre")).to_be_visible()
    _giris(sayfa)
    for ekran, kutu in alanlar.items():
        sayfa.click(f"nav.menu button[data-ekran={ekran}]")
        pw.expect(sayfa.locator(kutu)).to_have_value("")


def _cift_tikla(s, dugme):
    """Gerçek çift tıklama: ikinci tık aynı noktaya, ekran yenilendikten sonra iner."""
    k = dugme.bounding_box()
    x, y = k["x"] + k["width"] / 2, k["y"] + k["height"] / 2
    s.mouse.click(x, y)
    s.wait_for_timeout(250)
    s.mouse.down(click_count=2)
    s.mouse.up(click_count=2)


def test_cift_tiklama_alttaki_kaydi_onaylamaz(sayfa):
    """"Bekliyor" süzgecinde onaylanan satır listeden kalkıyor, ikinci tık yukarı gelen kaydı da onaylıyordu."""
    from app.db import vt
    with vt.islem() as db:
        for i in range(3):
            db.ekle("TblIsciVardiyaKayit", {"sicil_no": "00123", "vardiya_tarih": "2026-01-05", "giris_zamani": f"2026-01-05 0{i}:00:00",
                                            "kapanis_zamani": f"2026-01-05 0{i}:50:00", "makine_kodu": "Mk 100", "parca_kodu": "P-1001", "adet": 7000 + i})
    try:
        _giris(sayfa)
        sayfa.click('nav.menu button[data-ekran="kayitlar"]')
        sayfa.get_by_label("Tarih aralığı").select_option("")
        sayfa.click("button[data-filtre=BEKLIYOR]")
        satir = sayfa.locator("main tbody tr", has_text="7.002")
        _cift_tikla(sayfa, satir.get_by_role("button", name="Onayla", exact=True))
        pw.expect(satir).to_have_count(0)
        sayfa.wait_for_timeout(500)
        with vt.islem() as db:
            onayli = db.sorgu("SELECT adet FROM TblIsciVardiyaKayit WHERE adet BETWEEN 7000 AND 7002 AND onay_durumu = 'ONAYLANDI'")
        assert [x["adet"] for x in onayli] == [7002]
        # Ayrı bir tıklama her zamanki gibi çalışır
        sayfa.locator("main tbody tr", has_text="7.001").get_by_role("button", name="Onayla", exact=True).click()
        pw.expect(sayfa.locator("main tbody tr", has_text="7.001")).to_have_count(0)
    finally:
        with vt.islem() as db:
            db.calistir("DELETE FROM TblIsciVardiyaKayit WHERE adet BETWEEN 7000 AND 7002")


def test_cift_tiklama_silme_sorusunu_atlamaz(sayfa):
    """"Sil"e çift tıklamak, yerine gelen "Evet, sil" düğmesine basmış sayılmasın."""
    _giris(sayfa, "mudur")      # makineyi yalnız müdür siler
    y = _istek(sayfa, "POST", "/tanimlar/makine", {"makine_kodu": "Mk 889", "makine_turu": "PRES", "pres_turu": "E", "tonaj": 90})
    assert y["durum"] == 201, y
    sayfa.click('nav.menu button[data-ekran="tanim"]')
    satir = sayfa.locator("tr", has_text="Mk 889")
    _cift_tikla(sayfa, satir.get_by_role("button", name="Sil", exact=True))
    sayfa.wait_for_timeout(400)
    pw.expect(satir).to_have_count(1)
    assert _istek(sayfa, "DELETE", f"/tanimlar/makine/{y['veri']['id']}")["durum"] in (200, 204)


def test_bugun_yenilenince_odak_ve_tiklama_kaybolmaz(sayfa):
    """Bugün ekranı dakikada bir yeniden çiziliyor: klavye odağı başa dönüyor, o anda basılan düğme çalışmıyordu."""
    _giris(sayfa)
    dugme = sayfa.locator("main").get_by_role("button", name="Grafikte aç")
    dugme.focus()
    sayfa.evaluate("() => { window.eskiDugme = document.activeElement; durum.ekranYenile(); }")
    sayfa.wait_for_function("() => !window.eskiDugme.isConnected")
    pw.expect(dugme).to_be_focused()
    dugme.scroll_into_view_if_needed()
    k = dugme.bounding_box()
    sayfa.mouse.move(k["x"] + 5, k["y"] + 5)
    sayfa.mouse.down()
    sayfa.evaluate("() => { durum.ekranYenile(); }")
    sayfa.wait_for_timeout(500)
    sayfa.mouse.up()
    pw.expect(sayfa.locator("header.ust h1")).to_have_text("Makine iş yükü")


@pytest.mark.parametrize("boy", [(1366, 728), (1000, 600)])
def test_uzun_listede_panel_gorunur_acilir_ve_yerine_donulur(sayfa, boy):
    """Alttaki satırdan açılan panel ekranın dışında kalıyordu; makine listesinde ekran başa atlayıp geri dönmüyordu."""
    from app.db import vt
    with vt.islem() as db:
        for i in range(60):
            db.ekle("TblIsciVardiyaKayit", {"sicil_no": "00123", "vardiya_tarih": "2026-01-05", "giris_zamani": f"2026-01-05 01:{i:02d}:00",
                                            "kapanis_zamani": f"2026-01-05 01:{i:02d}:30", "makine_kodu": "Mk 100", "parca_kodu": "P-1001", "adet": 7100 + i})
            db.ekle("TblMakine", {"makine_kodu": f"Mk 6{i:02d}", "makine_turu": "PRES", "pres_turu": "Eksantrik", "tonaj": 100})
    yer = "() => document.querySelector('main').scrollTop"
    try:
        sayfa.set_viewport_size({"width": boy[0], "height": boy[1]})
        _giris(sayfa, "mudur")      # "Sil" düğmesi makinede yalnız müdüre görünür
        for ekran, metin, dugme, kapat in (("kayitlar", "7.110", "Burak", "✕"), ("tanim", "Mk 640", "Düzenle", "Vazgeç"), ("tanim", "Mk 640", "Sil", "Vazgeç")):
            sayfa.click('nav.menu button[data-ekran="bugun"]')
            sayfa.click(f'nav.menu button[data-ekran="{ekran}"]')
            if ekran == "kayitlar":
                sayfa.get_by_label("Tarih aralığı").select_option("")
            hedef = sayfa.locator("main tbody tr", has_text=metin).get_by_role("button", name=dugme, exact=True)
            hedef.scroll_into_view_if_needed()
            once = sayfa.evaluate(yer)
            assert once > 300
            hedef.click()
            pw.expect(sayfa.locator("aside.panel h2").first).to_be_in_viewport()
            sayfa.locator("aside.panel").locator("button", has_text=kapat).first.click()
            pw.expect(sayfa.locator("aside.panel")).to_have_count(0)
            assert abs(sayfa.evaluate(yer) - once) < 60, (ekran, dugme)
    finally:
        with vt.islem() as db:
            db.calistir("DELETE FROM TblIsciVardiyaKayit WHERE adet BETWEEN 7100 AND 7159")
            db.calistir("DELETE FROM TblMakine WHERE makine_kodu LIKE 'Mk 6__'")


def test_yuksek_karsitlikta_secili_olan_belli(sayfa, sunucu):
    """Windows yüksek karşıtlık kipi arka plan renklerini siler: seçili makine, sekme ve anahtar ayırt edilemiyordu."""
    sayfa.emulate_media(forced_colors="active")
    cerceve = "e => getComputedStyle(e).outlineStyle"
    _giris(sayfa)
    sayfa.click('nav.menu button[data-ekran="kayitlar"]')
    assert sayfa.locator("button[data-filtre=TUMU]").evaluate(cerceve) == "solid"
    assert sayfa.locator("button[data-filtre=ACIK]").evaluate(cerceve) == "none"
    assert sayfa.locator('nav.menu button[data-ekran="kayitlar"]').evaluate(cerceve) == "solid"
    sayfa.click('nav.menu button[data-ekran="tanim"]')
    assert sayfa.locator(".anahtar .yuva").first.evaluate("e => getComputedStyle(e).borderTopStyle") == "solid"
    sayfa.goto(f"http://{sunucu}/form?sicil=00123")
    secim = sayfa.locator(".makine").first          # açık iş yoksa makine, varsa parça seçimi
    secim.click()
    assert secim.locator("input + span").evaluate(cerceve) == "solid"
    secim.locator("input").evaluate("e => { e.checked = false; e.blur(); }")
    assert secim.locator("input + span").evaluate(cerceve) == "none"


def test_grafik_ve_tablo_sinirda_ayni_rengi_gosterir(sayfa):
    """%85,01 tabloda "%85" yeşil, grafikte "%85" turuncuydu; %100,01 de grafikte darboğaz görünüyordu."""
    _giris(sayfa)
    sayfa.wait_for_selector("nav.menu")
    sonuc = sayfa.evaluate("""() => [84.96, 85.01, 85.06, 100.01, 100.06].map((y) => {
        const [x] = [yukSatiri({ makine_kodu: "Mk 1", makine_turu: "PRES" }, y, 100)];
        return [durumu(x.yuzde).sinif, dolulukHucre(Math.round(y * 10) / 10).className];
    })""")
    assert sonuc == [["iyi", "dol"], ["iyi", "dol"], ["uyari", "dol dol-yakin"], ["uyari", "dol dol-yakin"], ["asim", "dol dol-asim"]]


def test_bugun_onay_bekleyenler_kartinda_sicil_yazar(sayfa):
    """Adı aynı olan iki işçinin bekleyen işleri bu kartta birbirinden ayırt edilemiyordu."""
    from app.db import vt
    with vt.islem() as db:
        idler = [db.ekle("TblIsciVardiyaKayit", {"sicil_no": "00101", "vardiya_tarih": "2026-12-01", "giris_zamani": "2026-12-01 07:00:00",
                 "kapanis_zamani": "2026-12-01 08:00:00", "makine_kodu": "Mk 100", "parca_kodu": "P-1001", "adet": 7})]
    try:
        _giris(sayfa)
        kart = sayfa.locator("section.kart", has=sayfa.get_by_role("heading", name="Onay bekleyen kayıtlar"))
        pw.expect(kart.locator("tbody tr", has_text="Mehmet Yılmaz").first).to_contain_text("00101")
    finally:
        with vt.islem() as db:
            for i in idler:
                db.calistir("DELETE FROM TblIsciVardiyaKayit WHERE id = ?", [i])


def test_bildirim_okunacak_kadar_kalir_ve_digerini_kapatmaz(sayfa):
    """Her bildirim 3 saniyede kayboluyor, ikincisi birincinin tam üstüne çiziliyordu."""
    _giris(sayfa)
    sayfa.wait_for_selector("nav.menu")
    sayfa.set_viewport_size({"width": 480, "height": 700})
    uzun = "Mk 170 presinde K-002 kalıbı takılı ve Mehmet Yılmaz adına açık bir işte. İş kapanmadan K-001 takılamaz."
    sayfa.evaluate("(m) => { bildir(m); bildir('Kayıt düzeltildi.'); }", uzun)
    ilk, ikinci = (sayfa.locator(".bildirim", has_text=m) for m in (uzun, "Kayıt düzeltildi."))
    a, b = ilk.bounding_box(), ikinci.bounding_box()
    assert a["y"] + a["height"] <= b["y"] or b["y"] + b["height"] <= a["y"], (a, b)
    assert a["x"] >= 0 and a["x"] + a["width"] <= 480, a
    pw.expect(ikinci).to_have_count(0, timeout=6000)      # kısa olan gider
    pw.expect(ilk).to_be_visible()                        # uzun olan hâlâ okunuyor
    pw.expect(ilk).to_have_count(0, timeout=10000)


@pytest.mark.parametrize("boy", [(768, 1024), (600, 960), (800, 420)])      # sonuncusu: ekran klavyesi açıkken kalan alan
def test_isci_yazdigi_kutu_alt_cubugun_altinda_kalmaz(sayfa, sunucu, boy):
    """Klavyenin "sonraki" tuşuyla ilerlerken duruş kutuları sabit "İşi kapat" çubuğunun altında kalıyordu."""
    from app.db import vt
    with vt.islem() as db:
        acik = db.tek("SELECT sicil_no FROM TblIsciVardiyaKayit WHERE kapanis_zamani IS NULL")
        yeni = None if acik else db.ekle("TblIsciVardiyaKayit", {"sicil_no": "00101", "vardiya_tarih": dt.date.today().isoformat(),
            "giris_zamani": (dt.datetime.now() - dt.timedelta(hours=1)).isoformat(sep=" ", timespec="seconds"), "makine_kodu": "Mk 170"})
    try:
        sayfa.set_viewport_size({"width": boy[0], "height": boy[1]})
        sayfa.goto(f"http://{sunucu}/form?sicil={acik['sicil_no'] if acik else '00101'}")
        sayfa.evaluate("document.querySelectorAll('details').forEach((d) => { d.open = true; })")
        kapali, gorulen = [], set()
        for _ in range(30):
            sayfa.keyboard.press("Tab")
            r = sayfa.evaluate("""() => { const e = document.activeElement; if (!e.matches('input[type=number], input[inputmode=numeric]')) return null;
                return [e.name, e.getBoundingClientRect().bottom, document.querySelector('.alt-cubuk').getBoundingClientRect().top]; }""")
            if r:
                gorulen.add(r[0])
                if r[1] > r[2] + 1:
                    kapali.append(r)
        assert len(gorulen) >= 10 and not kapali, (len(gorulen), kapali)
    finally:
        if yeni:
            with vt.islem() as db:
                db.calistir("DELETE FROM TblIsciVardiyaKayit WHERE id = ?", [yeni])


def test_benzer_kodlu_makineler_karismaz(sayfa):
    """"MŞ 1" ile "MÇ 1" aynı kimliği alıyordu: birinin düğmesi öbürünün tablosunu değiştiriyordu."""
    from app.db import vt
    with vt.islem() as db:
        idler = [db.ekle("TblMakine", {"makine_kodu": k, "makine_turu": "PRES", "pres_turu": "Hidrolik", "tonaj": 100}) for k in ("MÇ 1", "MŞ 1")]
        bag = db.ekle("TblKalipPres", {"kalip_id": 1, "pres_id": idler[1]})
    try:
        _giris(sayfa)
        sayfa.locator("nav.menu button[data-ekran=isyuku]").click()
        kartlar = sayfa.locator("section.makine-kart")
        pw.expect(sayfa.locator("section.makine-kart[data-makine='MŞ 1']")).to_have_count(1)
        kimlikler = kartlar.evaluate_all("(e) => e.map((x) => x.id)")
        assert len(kimlikler) == len(set(kimlikler)), kimlikler
        sayfa.locator("section.makine-kart[data-makine='MŞ 1'] button[data-parcalar]").click()
        pw.expect(sayfa.locator("section.makine-kart[data-makine='MŞ 1'] tbody")).to_contain_text("P-1001")
        pw.expect(sayfa.locator("section.makine-kart[data-makine='MÇ 1']")).to_have_count(1)
    finally:
        with vt.islem() as db:
            db.calistir("DELETE FROM TblKalipPres WHERE id = ?", [bag])
            for i in idler:
                db.calistir("DELETE FROM TblMakine WHERE id = ?", [i])


def test_son_24_saat_uzun_sureli_gece_isini_de_sayar(sayfa):
    """72 saate yakın süren ve vardiya tarihi girişten bir gün önce olan iş "Son 24 saatte üretilen"e girmiyordu."""
    from app.db import vt
    _giris(sayfa)
    deger = sayfa.locator(".sayi", has_text="Son 24 saatte üretilen").locator(".deger")
    once = int(deger.inner_text().replace(".", ""))
    kapanis = dt.datetime.now() - dt.timedelta(hours=23, minutes=54)
    giris = kapanis - dt.timedelta(hours=71, minutes=54)
    with vt.islem() as db:
        i = db.ekle("TblIsciVardiyaKayit", {"sicil_no": "00101", "vardiya_tarih": (giris.date() - dt.timedelta(days=1)).isoformat(),
                    "giris_zamani": giris.isoformat(sep=" ", timespec="seconds"), "kapanis_zamani": kapanis.isoformat(sep=" ", timespec="seconds"),
                    "makine_kodu": "Mk 100", "parca_kodu": "P-1001", "adet": 321})
    try:
        sayfa.evaluate("durum.ekranYenile()")
        pw.expect(deger).to_have_text(f"{once + 321:,}".replace(",", "."))
    finally:
        with vt.islem() as db:
            db.calistir("DELETE FROM TblIsciVardiyaKayit WHERE id = ?", [i])


def test_bugun_duzeltilen_kayit_da_onay_bekler(sayfa):
    """Düzeltilen onaylı kayıt "tekrar onaya düşer" deniyordu ama Bugün'deki sayıda ve kartta görünmüyordu."""
    from app.db import vt
    with vt.islem() as db:
        i = db.ekle("TblIsciVardiyaKayit", {"sicil_no": "00101", "vardiya_tarih": "2026-01-05", "giris_zamani": "2026-01-05 07:00:00",
                    "kapanis_zamani": "2026-01-05 08:00:00", "makine_kodu": "Mk 100", "parca_kodu": "P-1001", "adet": 7,
                    "girilme_zamani": "2026-01-05 08:00:00", "onay_durumu": "DUZELTILDI"})
        n = db.tek("SELECT COUNT(*) AS n FROM TblIsciVardiyaKayit WHERE kapanis_zamani IS NOT NULL AND onay_durumu <> 'ONAYLANDI'")["n"]
    try:
        _giris(sayfa)
        pw.expect(sayfa.locator(".sayi", has_text="Onay bekleyen kayıt").locator(".deger")).to_have_text(f"{n:,}".replace(",", "."))
        kart = sayfa.locator("section.kart", has=sayfa.get_by_role("heading", name="Onay bekleyen kayıtlar"))
        pw.expect(kart.locator("tbody tr").first).to_contain_text("00101")
    finally:
        with vt.islem() as db:
            db.calistir("DELETE FROM TblIsciVardiyaKayit WHERE id = ?", [i])


@pytest.fixture()
def _kapasiteler():
    """Makinelerin haftalık kapasitesini geçici değiştirir; test bitince eski haline döner."""
    from app.db import vt
    with vt.islem() as db:
        eski = db.sorgu("SELECT id, kapasite FROM TblMakine")

    def ayarla(diger, **ozel):
        with vt.islem() as db:
            db.calistir("UPDATE TblMakine SET kapasite = ?", [diger])
            for kod, deger in ozel.items():
                db.calistir("UPDATE TblMakine SET kapasite = ? WHERE makine_kodu = ?", [deger, kod.replace("_", " ")])
    yield ayarla
    with vt.islem() as db:
        for x in eski:
            db.calistir("UPDATE TblMakine SET kapasite = ? WHERE id = ?", [x["kapasite"], x["id"]])


def test_grafikte_sadece_dolu_makineler_suzulur(sayfa, _kapasiteler):
    _kapasiteler(500, Mk_100=9)                                # Mk 100 H51'de 8,03 saat: %89
    _giris(sayfa)
    sayfa.locator("nav.menu button[data-ekran=isyuku]").click()
    sayfa.select_option(AY_SECIM, "2026-12")
    sayfa.locator("button[data-gorunum=GRAFIK]").click()
    sayfa.select_option("select[aria-label='Grafik dönemi']", "H:H51")
    pw.expect(sayfa.locator(".g-sutun")).to_have_count(3)
    sayfa.get_by_label("Sadece %85 üstü").check()
    pw.expect(sayfa.locator(".g-sutun")).to_have_count(1)
    pw.expect(sayfa.locator(".g-sutun")).to_have_attribute("data-makine", "Mk 100")


@pytest.mark.parametrize("asar", [True, False])
def test_simulasyon_kapasite_asilacaksa_onceden_uyarir(sayfa, _kapasiteler, asar):
    _giris(sayfa)
    sayfa.wait_for_selector("nav.menu")
    r = _istek(sayfa, "POST", "/rapor/simulasyon", {"ay": "2026-12", "setup_dk": 0, "aktarimlar": []})["veri"]
    yuk = next(m for m in r["makineler"] if m["makine_kodu"] == "Mk 170")["sonra"]["haftalar"]["H51"]["saat"]
    _kapasiteler(500, Mk_170=int(yuk) + 1 if asar else 500)            # H51'e 4 saat eklenince aşar
    sayfa.locator("nav.menu button[data-ekran=simulasyon]").click()
    sayfa.select_option(AY_SECIM, "2026-12")
    sayfa.locator(".sim-makine[data-makine='Mk 100']").click()
    sayfa.locator("tr[data-parca='P-1001']").drag_to(sayfa.locator(".sim-makine[data-makine='Mk 170']"))
    sayfa.fill("#sim-miktar", "50")
    etki = sayfa.locator(".sim-etki")
    pw.expect(etki).to_contain_text(re.compile(r"Mk 100 -[1-9]\d*,\d sa"))     # kaynaktan düşecek saat
    if asar:
        pw.expect(etki).to_contain_text(re.compile(r"Mk 170 şu haftalarda kapasiteyi aşmaya başlar: .*51"))
    else:
        pw.expect(etki).not_to_contain_text("aşmaya başlar")


def test_isci_uretiminde_pasif_isci_belli(sayfa):
    from app.db import vt
    gun = dt.date.today().replace(day=1).isoformat()
    with vt.islem() as db:
        i = db.ekle("TblIsciVardiyaKayit", {"sicil_no": "00123", "vardiya_tarih": gun, "giris_zamani": f"{gun} 00:00:00",
                    "kapanis_zamani": f"{gun} 00:00:01", "makine_kodu": "Mk 100", "parca_kodu": "P-1001", "adet": 1})
        db.calistir("UPDATE TblIsci SET aktif = 0 WHERE SicilNo = '00123'")
    try:
        _giris(sayfa)
        sayfa.click("button[data-ekran=isciuretim]")
        pw.expect(sayfa.locator("tr[data-isci='00123']")).to_contain_text("pasif")
        pw.expect(sayfa.locator("tr[data-isci='00101']")).not_to_contain_text("pasif")
    finally:
        with vt.islem() as db:
            db.calistir("UPDATE TblIsci SET aktif = 1 WHERE SicilNo = '00123'")
            db.calistir("DELETE FROM TblIsciVardiyaKayit WHERE id = ?", [i])


def test_bugun_gecici_hata_bir_dakika_ekranda_kalmaz(sayfa):
    """Tek istek bir kez "meşgul" cevabı alınca bütün ekran yaklaşık 60 saniye hata kutusunda kalıyordu."""
    _giris(sayfa)
    sayfa.wait_for_selector(".sayilar")
    sayfa.evaluate("""() => { const a = window.pywebview.api, asil = a.istek.bind(a); let kalan = 1;
      a.istek = (...x) => x[1] === "/rapor/bakim" && kalan-- > 0
        ? Promise.resolve({ durum: 503, veri: { hata: "Veritabanı meşgul." } }) : asil(...x);
      durum.ekranYenile(); }""")
    pw.expect(sayfa.locator("#icerik .hata-kutu")).to_contain_text("Veritabanı meşgul.")
    pw.expect(sayfa.locator(".sayilar")).to_be_visible(timeout=12000)
    pw.expect(sayfa.locator("#icerik .hata-kutu")).to_have_count(0)


def test_ayar_dosyasi_yazilamasa_da_giris_yapilir(tmp_path, monkeypatch):
    """Şifre doğruyken ayar dosyası kilitliyse (virüs tarayıcı, yedekleme) giriş hatayla bitiyordu."""
    import uygulama

    def yazilamaz(*_):
        raise PermissionError(13, "Erişim engellendi")
    monkeypatch.setattr(uygulama, "ayar_yaz", yazilamaz)
    monkeypatch.setattr(uygulama.Istemci, "giris", lambda self, ad, sifre: {"durum": 200, "veri": {"rol": "AMIR"}})
    monkeypatch.setattr(uygulama.Istemci, "istek", lambda self, *a: {"durum": 200, "veri": "oturum açık"})
    k = uygulama.Kopru(tmp_path / "masaustu.json")
    assert k.giris("http://127.0.0.1:1", "amir", "x")["durum"] == 200
    assert k.istek("GET", "/ben")["veri"] == "oturum açık"


# ---------- "yakında" ekranları ----------

def test_makineler_ekrani_isci_atar_usta_uyarir_kaldirir(sayfa):
    """Makineler: günün vardiya planı. Prese yalnız yetkili işçi atanır; vardiyada 2'den az usta uyarısı; atama kaldırılır."""
    _giris(sayfa)
    sayfa.click('nav.menu button[data-ekran="atama"]')
    pw.expect(sayfa.locator('nav.menu button[data-ekran="atama"]')).not_to_have_class(re.compile("yakinda"))
    pw.expect(sayfa.locator("header.ust h1")).to_have_text("Makineler")
    pw.expect(sayfa.locator("main tbody tr")).to_have_count(3)
    pw.expect(sayfa.locator('tr[data-makine="Mk 100"]')).to_contain_text("Takılı kalıp: K-001")
    pw.expect(sayfa.locator('.usta-kutu[data-vardiya="1"]')).to_contain_text("Atama yok")
    # Mk 170'e yalnız yetkilisi (Mehmet) atanabilir
    secim = sayfa.locator('td[data-hucre="Mk 170|1"] select')
    assert secim.locator("option").all_inner_texts() == ["+ İşçi ata", "Mehmet Yılmaz (usta)"]
    secim.select_option(label="Mehmet Yılmaz (usta)")
    pw.expect(sayfa.locator('td[data-hucre="Mk 170|1"] .atama-kisi')).to_contain_text("Mehmet Yılmaz")
    kutu = sayfa.locator('.usta-kutu[data-vardiya="1"]')
    pw.expect(kutu).to_contain_text("1 kişi · usta 1")
    pw.expect(kutu).to_have_class(re.compile(r"\baz\b"))                       # 1 usta < 2: uyarı
    pw.expect(kutu).to_contain_text("En az 2 usta olmalı")
    # Aynı vardiyada başka makineye ikinci kez önerilmez
    assert "Mehmet Yılmaz (usta)" not in sayfa.locator('td[data-hucre="Mk 100|1"] select option').all_inner_texts()
    sayfa.get_by_role("button", name="Mehmet Yılmaz atamasını kaldır").click()
    pw.expect(sayfa.locator('td[data-hucre="Mk 170|1"] .atama-kisi')).to_have_count(0)
    pw.expect(kutu).to_contain_text("Atama yok")
    # Başka gün: örnek verideki atama görünür
    sayfa.fill("#atama-tarih", "2026-12-14")
    sayfa.dispatch_event("#atama-tarih", "change")
    pw.expect(sayfa.locator('td[data-hucre="Mk 100|1"] .atama-kisi')).to_contain_text("Burak")
    pw.expect(sayfa.locator("#icerik").get_by_role("button", name="Bugün")).to_be_visible()


def test_kalip_tanimlari_ekrani(sayfa):
    """Kalıp ekle (tonaj boş olabilir), prese bağla (düşük tonajlı prese sunucu izin vermez), düzenle, tak / sök, sil."""
    _giris(sayfa)
    for mid, ton in ((1, 160), (2, 250)):       # modüldeki önceki testler tonajı değiştirmiş olabilir
        assert _istek(sayfa, "PUT", f"/tanimlar/makine/{mid}", {"tonaj": ton})["durum"] == 200
    sayfa.click('nav.menu button[data-ekran="kalip"]')
    pw.expect(sayfa.locator('nav.menu button[data-ekran="kalip"]')).not_to_have_class(re.compile("yakinda"))
    pw.expect(sayfa.locator('tr[data-kalip="K-001"]')).to_contain_text("P-1001")
    pw.expect(sayfa.locator('tr[data-kalip="K-001"] td[data-takili] .alt-yazi')).to_have_text("Mk 100 presinde")
    sayfa.click("text=+ Kalıp ekle")
    sayfa.fill("input[name=referans_id]", "K-077")
    sayfa.fill("input[name=pres_tonaji]", "200")
    sayfa.click("text=Kalıbı ekle")
    satir = sayfa.locator('tr[data-kalip="K-077"]')
    pw.expect(satir).to_contain_text("200 ton")
    pw.expect(satir).to_contain_text("Hiçbir prese bağlı değil")
    bagla = satir.get_by_label("K-077: pres bağla")
    bagla.select_option(value="1")
    pw.expect(sayfa.locator(".bildirim").last).to_contain_text("en az 200 tonluk")
    pw.expect(bagla).to_be_enabled()
    bagla.select_option(value="2")
    pw.expect(satir.locator('.atama-kisi[data-pres="Mk 170"]')).to_be_visible()
    # Tonajı boşalt (bilinmiyor): artık 160 tonluk prese de bağlanır
    satir.get_by_role("button", name="Düzenle", exact=True).click()
    sayfa.fill("input[name=pres_tonaji]", "")
    sayfa.click("aside >> text=Kaydet")
    pw.expect(satir).to_contain_text("Girilmemiş")
    bagla.select_option(value="1")
    pw.expect(satir.locator('.atama-kisi[data-pres="Mk 100"]')).to_be_visible()
    # Tak: Mk 100'deki K-001 sökülür (preste tek kalıp); sonra K-001 geri takılır
    secim = satir.get_by_label("K-077: takılı olduğu pres")
    assert "Mk 100 (K-001 sökülür)" in secim.locator("option").all_inner_texts()
    secim.select_option(label="Mk 100 (K-001 sökülür)")
    pw.expect(satir.locator("td[data-takili] .alt-yazi")).to_have_text("Mk 100 presinde")
    pw.expect(sayfa.locator('tr[data-kalip="K-001"] td[data-takili] .alt-yazi')).to_have_count(0)
    sayfa.locator('tr[data-kalip="K-001"]').get_by_label("K-001: takılı olduğu pres").select_option(label="Mk 100 (K-077 sökülür)")
    pw.expect(sayfa.locator('tr[data-kalip="K-001"] td[data-takili] .alt-yazi')).to_have_text("Mk 100 presinde")
    # Bağlıyken silinemez; bağlantılar kalkınca silinir
    satir.get_by_role("button", name="Sil", exact=True).click()
    sayfa.click("text=Evet, sil")
    pw.expect(sayfa.locator("aside .hata-kutu")).to_contain_text("pres bağlantılarını kaldır")
    sayfa.click("aside >> text=Vazgeç")
    for pres in ("Mk 170", "Mk 100"):
        sayfa.get_by_role("button", name=f"K-077 – {pres} bağlantısını kaldır").click()
        pw.expect(satir.locator(f'.atama-kisi[data-pres="{pres}"]')).to_have_count(0)
    satir.get_by_role("button", name="Sil", exact=True).click()
    sayfa.click("text=Evet, sil")
    pw.expect(satir).to_have_count(0)


def test_parca_tanimlari_ekrani(sayfa):
    """Parça ekle (kalıba ya da CNC'ye), prese bağlı olmayan kalıp seçilemez, düzenle (CNC'ye taşı), sil."""
    _giris(sayfa)
    y = _istek(sayfa, "POST", "/tanimlar/kalip", {"referans_id": "K-088"})       # prese bağlı değil
    assert y["durum"] == 201, y
    sayfa.click('nav.menu button[data-ekran="parca"]')
    pw.expect(sayfa.locator('nav.menu button[data-ekran="parca"]')).not_to_have_class(re.compile("yakinda"))
    satir = sayfa.locator('tr[data-parca="P-1001"]')
    pw.expect(satir).to_contain_text("Kalıp K-001")
    pw.expect(sayfa.locator('tr[data-parca="C-2001"]')).to_contain_text("Mk 300 makinesinde")
    sayfa.click("text=+ Parça ekle")
    sayfa.fill("input[name=kod]", "P-7700")
    sayfa.fill("input[name=ad]", "Destek")
    secenek = sayfa.locator("select[name=kalip_id] option", has_text="K-088")
    pw.expect(secenek).to_have_text("K-088 (prese bağlı değil)")
    pw.expect(secenek).to_be_disabled()
    sayfa.click("text=Parçayı ekle")
    pw.expect(sayfa.locator("aside .hata-kutu")).to_have_text("Kalıbı seç.")
    sayfa.select_option("select[name=kalip_id]", value="1")
    sayfa.click("text=Parçayı ekle")
    yeni = sayfa.locator('tr[data-parca="P-7700"]')
    pw.expect(yeni).to_contain_text("Kalıp K-001")
    # Düzenle: CNC'ye taşı
    yeni.get_by_role("button", name="Düzenle", exact=True).click()
    sayfa.check("input[name=yer][value=CNC]")
    pw.expect(sayfa.locator("select[name=kalip_id]")).to_be_hidden()
    sayfa.select_option("select[name=cnc_id]", label="Mk 300")
    sayfa.click("aside >> text=Kaydet")
    pw.expect(yeni).to_contain_text("Mk 300 makinesinde")
    # Siparişi olan parça silinemez; kullanılmayan silinir
    satir.get_by_role("button", name="Sil", exact=True).click()
    sayfa.click("text=Evet, sil")
    pw.expect(sayfa.locator("aside .hata-kutu")).to_contain_text("silinemez")
    sayfa.click("aside >> text=Vazgeç")
    yeni.get_by_role("button", name="Sil", exact=True).click()
    sayfa.click("text=Evet, sil")
    pw.expect(yeni).to_have_count(0)
    assert _istek(sayfa, "DELETE", f"/tanimlar/kalip/{y['veri']['id']}")["durum"] == 204


def test_calisanlar_ekrani(sayfa):
    """Amir: işçi ekler, pres yetkisi verir / kaldırır, usta sayısı uyarısı; kullanıcı bölümünü görmez. Müdür: kullanıcı ekler, pasife alır."""
    _giris(sayfa)
    sayfa.click('nav.menu button[data-ekran="calisan"]')
    pw.expect(sayfa.locator('nav.menu button[data-ekran="calisan"]')).not_to_have_class(re.compile("yakinda"))
    pw.expect(sayfa.locator('tr[data-isci="00101"]')).to_contain_text("usta")
    pw.expect(sayfa.locator('[role=tab][data-bolum="kullanici"]')).to_have_count(0)          # amir: kullanıcı yönetimi yok
    ozet = sayfa.locator("[data-usta-ozet]")
    n = sum(1 for i in _istek(sayfa, "GET", "/tanimlar/isci")["veri"] if i["aktif"] and i["usta_mi"])   # modülde önceki testler ekleyebilir
    pw.expect(ozet).to_contain_text(f"Aktif usta: {n}")
    if n < 2:
        pw.expect(ozet).to_have_class(re.compile(r"\baz\b"))
    sayfa.click("text=+ İşçi ekle")
    sayfa.fill("input[name=SicilNo]", "00888")
    sayfa.fill("input[name=ad]", "Deneme Usta")
    sayfa.check("input[name=usta_mi]")
    sayfa.click("text=İşçiyi ekle")
    satir = sayfa.locator('tr[data-isci="00888"]')
    pw.expect(satir).to_contain_text("Pres operatörü")
    pw.expect(ozet).to_contain_text(f"Aktif usta: {n + 1}")
    if n + 1 >= 2:
        pw.expect(ozet).not_to_have_class(re.compile(r"\baz\b"))
    satir.get_by_label("Deneme Usta: pres yetkisi ver").select_option(label="Mk 170")
    pw.expect(satir.locator('.atama-kisi[data-pres="Mk 170"]')).to_be_visible()
    satir.get_by_role("button", name="Sil", exact=True).click()
    sayfa.click("text=Evet, sil")
    pw.expect(sayfa.locator("aside .hata-kutu")).to_contain_text("pasife al")
    sayfa.click("aside >> text=Vazgeç")
    sayfa.get_by_role("button", name="Deneme Usta: Mk 170 yetkisini kaldır").click()
    pw.expect(satir).to_contain_text("Pres yetkisi yok")
    satir.get_by_role("button", name="Sil", exact=True).click()
    sayfa.click("text=Evet, sil")
    pw.expect(satir).to_have_count(0)
    # Müdür: kullanıcılar bölümü
    sayfa.click("header.ust button[data-cikis=ust]")
    _giris(sayfa, "mudur")
    sayfa.click('nav.menu button[data-ekran="calisan"]')
    sayfa.click('[role=tab][data-bolum="kullanici"]')
    sayfa.click("text=+ Kullanıcı ekle")
    sayfa.fill("input[name=kullanici_adi]", "amir_iki")
    sayfa.fill("input[name=ad_soyad]", "İkinci Amir")
    sayfa.fill("input[name=sifre]", "kisa")
    sayfa.click("text=Kullanıcıyı ekle")
    pw.expect(sayfa.locator("aside .hata-kutu")).to_have_text("Şifre en az 6 karakter olmalı.")
    sayfa.fill("input[name=sifre]", "sifre456")
    sayfa.click("text=Kullanıcıyı ekle")
    k = sayfa.locator('tr[data-kullanici="amir_iki"]')
    pw.expect(k).to_contain_text("Vardiya amiri")
    k.get_by_role("button", name="Düzenle").click()
    sayfa.uncheck("input[name=aktif]")
    sayfa.click("aside >> text=Kaydet")
    pw.expect(k).to_contain_text("Pasif")


def test_raporlar_ekrani(sayfa):
    """İşçi aylık üretim (parça sayısı, ortalama) ve duruşların kaynağa göre toplamı; yüzde yok; menüde yakında kalmadı."""
    _giris(sayfa)
    pw.expect(sayfa.locator("nav.menu button.yakinda")).to_have_count(0)
    sayfa.click('nav.menu button[data-ekran="raporlar"]')
    pw.expect(sayfa.locator("header.ust h1")).to_have_text("Raporlar")
    pw.expect(sayfa.locator('[role=tab][data-bolum="isci"]')).to_have_attribute("aria-selected", "true")
    pw.expect(sayfa.locator("#icerik")).to_contain_text("toplam parça sayısı")
    pw.expect(sayfa.locator('tr[data-isci="00123"]')).to_be_visible()
    sayfa.click('[role=tab][data-bolum="durus"]')
    sayfa.select_option("#rapor-aralik", "ozel")
    sayfa.fill("#rapor-bas", "2026-12-14")
    sayfa.dispatch_event("#rapor-bas", "change")
    sayfa.fill("#rapor-bit", "2026-12-14")
    sayfa.dispatch_event("#rapor-bit", "change")
    pw.expect(sayfa.locator("[data-toplam]")).to_have_text(re.compile(r"\d+ dk"))
    pw.expect(sayfa.locator('.kaynak-kart[data-kaynak="ISCI"]')).to_contain_text("Ara ölçüm")
    for kod in ("ISCI", "KALIP", "MAKINE", "YOK"):
        pw.expect(sayfa.locator(f'.kaynak-kart[data-kaynak="{kod}"]')).to_be_visible()
    pw.expect(sayfa.locator('tr[data-makine="Mk 100"]')).to_be_visible()
    assert "%" not in sayfa.locator("#icerik").inner_text()
    # Ekran değişip dönünce seçilen bölüm hatırlanır
    sayfa.click('nav.menu button[data-ekran="bugun"]')
    sayfa.click('nav.menu button[data-ekran="raporlar"]')
    pw.expect(sayfa.locator('[role=tab][data-bolum="durus"]')).to_have_attribute("aria-selected", "true")


def test_kalip_pres_hizi_girilir_is_yuku_ve_simulasyon_kullanir(sayfa):
    """Aynı kalıp her preste farklı hızda basar: süre Kalıp tanımlarından girilir, yük ve simülasyon hedef presin hızını kullanır."""
    from app.db import vt
    _giris(sayfa)
    baglar = _istek(sayfa, "GET", "/tanimlar/kalip_pres")["veri"]
    eski = {b["pres_id_ad"]: b for b in baglar if b["kalip_id"] == 1}
    if "Mk 100" not in eski or "Mk 170" not in eski:       # önceki testler bağlantıyı değiştirmiş olabilir
        for ad, mid in (("Mk 100", 1), ("Mk 170", 2)):
            if ad not in eski:
                assert _istek(sayfa, "POST", "/tanimlar/kalip_pres", {"kalip_id": 1, "pres_id": mid})["durum"] == 201
    try:
        sayfa.click('nav.menu button[data-ekran="isyuku"]')
        sayfa.select_option(AY_SECIM, "2026-12")
        mk100 = sayfa.locator("section.makine-kart[data-makine='Mk 100']")
        pw.expect(mk100.locator(".sure-uyari")).to_contain_text("hızı girilmemiş")
        sayfa.click('nav.menu button[data-ekran="kalip"]')
        satir = sayfa.locator('tr[data-kalip="K-001"]')
        satir.get_by_role("button", name="K-001 – Mk 100 parça süresi: girilmemiş").click()
        g100, g170 = sayfa.get_by_label("Mk 100: bir parça kaç saniye"), sayfa.get_by_label("Mk 170: bir parça kaç saniye")
        pw.expect(g100).to_be_focused()
        g100.fill("on iki")
        sayfa.click("aside >> text=Kaydet")
        pw.expect(sayfa.locator("aside .hata-kutu")).to_contain_text("Mk 100: saniyeyi sayıyla yaz")
        g100.fill("12,5")
        pw.expect(sayfa.locator("aside")).to_contain_text("Dakikada 4,8 parça")
        g170.fill("6")
        sayfa.click("aside >> text=Kaydet")
        pw.expect(satir.locator('[data-pres="Mk 100"]')).to_contain_text("12,5 sn")
        pw.expect(satir.locator('[data-pres="Mk 170"]')).to_contain_text("6 sn")
        sayfa.click('nav.menu button[data-ekran="isyuku"]')
        sayfa.select_option(AY_SECIM, "2026-12")
        pw.expect(mk100.locator("tbody tr").filter(has_text="P-1001")).to_contain_text("12,5 sn/parça")
        sayfa.click('nav.menu button[data-ekran="simulasyon"]')
        sayfa.select_option(AY_SECIM, "2026-12")
        sayfa.locator(".sim-makine[data-makine='Mk 100']").click()
        sayfa.locator("tr[data-parca='P-1001'] button[data-aktar='Mk 170']").click()
        sayfa.get_by_role("button", name="Kalanın tamamı").click()
        pw.expect(sayfa.locator(".sim-etki")).to_contain_text("6 sn/parça")
        pw.expect(sayfa.locator(".sim-etki")).not_to_contain_text("girilmemiş")
        tahmin = sayfa.locator(".sim-etki-satir").nth(1).locator("b").inner_text()
        sayfa.get_by_role("button", name="Listeye ekle").click()
        hucre = sayfa.locator("tr[data-aktarim='0'] td").nth(6)
        pw.expect(hucre).to_have_text(tahmin.replace(" sa", ""))          # canlı tahmin = sunucunun hesabı
    finally:
        with vt.islem() as db:
            db.calistir("UPDATE TblKalipPres SET parca_saniye = NULL")
