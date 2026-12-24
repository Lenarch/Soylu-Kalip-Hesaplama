"""API'nin iş kuralları: sınırlar, kullanıcı yönetimi, filtreler, güvenlik."""
import datetime as dt

import pytest

from app.db import vt

BUGUN = dt.date.today()


def _basla(c, sicil="00123", makine="Mk 100", **ek):
    return c.post("/basla", data={"sicil": sicil, "makine_kodu": makine, **ek})


def _kapat(c, sicil="00123", **ek):
    v = {"sicil": sicil, "parca_kodu": "P-1001", "adet": "800"}
    v.update(ek)
    return c.post("/kapat", data=v)


def _sql(sorgu, p=()):
    with vt.islem() as db:
        return db.sorgu(sorgu, p)


# ---------- İşçi kaydı sınırları ----------

def test_pasif_isci_giremez(istemci, mudur):
    istemci.put("/tanimlar/isci/2", headers=mudur, json={"aktif": False})
    assert istemci.post("/giris", data={"sicil": "00123"}).status_code == 400
    r = istemci.post("/basla", data={"sicil": "00123", "makine_kodu": "Mk 100"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert _sql("SELECT COUNT(*) AS n FROM TblIsciVardiyaKayit")[0]["n"] == 1


def test_form_pasif_iscide_sicil_ekranina_doner(istemci, mudur):
    istemci.put("/tanimlar/isci/2", headers=mudur, json={"aktif": False})
    r = istemci.get("/form?sicil=00123", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"


def test_sicil_bos(istemci):
    r = istemci.post("/giris", data={"sicil": "  "})
    assert r.status_code == 400 and "Sicil no girin" in r.text


def test_durus_660_dakikayi_gecemez(istemci):
    _basla(istemci)
    r = _kapat(istemci, pres_arizasi="661")
    assert r.status_code == 400 and "en fazla 660 dakika (11 saat)" in r.text
    assert _kapat(istemci, pres_arizasi="660").status_code == 200


def test_diger_durus_sebep_ve_dakikayla_girilir(istemci, amir):
    _basla(istemci)
    r = _kapat(istemci, diger_durus="20")
    assert r.status_code == 400 and "Diğer duruş için sebep yazın" in r.text
    r = _kapat(istemci, diger_aciklama="Elektrik kesintisi")
    assert r.status_code == 400 and "Diğer duruş için dakika girin" in r.text
    assert 'value="Elektrik kesintisi"' in r.text  # yazılan kaybolmaz
    r = _kapat(istemci, diger_aciklama="Elektrik kesintisi", diger_durus="20", pres_arizasi="15")
    assert r.status_code == 200
    k = istemci.get("/kayitlar?sonra_id=1", headers=amir).json()[0]
    assert k["diger_durus"] == 20 and k["diger_aciklama"] == "Elektrik kesintisi" and k["toplam_durus"] == 35
    durus = istemci.get("/rapor/durus?bas=2026-01-01&bit=2099-12-31", headers=amir).json()
    assert {"ad": "diger_durus", "etiket": "Diğer", "kaynak": None, "dakika": 20} in durus["sebepler"]


def test_diger_durus_formda_var(istemci):
    _basla(istemci)
    r = istemci.get("/form?sicil=00123").text
    assert 'name="diger_aciklama"' in r and 'name="diger_durus"' in r and 'max="660"' in r and 'max="1440"' not in r


def test_makine_secilmeden_kayit_olmaz(istemci):
    r = _basla(istemci, makine="")
    assert r.status_code == 400 and "Makine" in r.text


def test_olmayan_makine_ve_parca(istemci):
    assert "Makine seçin" in _basla(istemci, makine="Mk 999").text
    _basla(istemci)
    assert "parça kayıtlı değil" in _kapat(istemci, parca_kodu="YOK").text


def test_adet_ve_duruslar_bos_kalirsa_sifir(istemci, amir):
    _basla(istemci)
    _kapat(istemci, adet="")
    k = istemci.get("/kayitlar?sonra_id=1", headers=amir).json()[0]
    assert k["adet"] == 0 and k["toplam_durus"] == 0


def test_sicil_formdan_degistirilemez_hep_dogru_isciye_yazar(istemci, amir):
    # Form alanına başka işçinin sicilini değil, sadece gizli "sicil" alanı kullanılır
    _basla(istemci, sicil_no="00101")
    _kapat(istemci, sicil_no="00101")
    k = istemci.get("/kayitlar?sonra_id=1", headers=amir).json()
    assert k == [] or k[0]["sicil_no"] == "00123"


def test_is_kapaninca_baska_makinede_baslar(istemci, burak_mk170):
    assert _basla(istemci).status_code == 200
    assert _kapat(istemci).status_code == 200
    assert _basla(istemci, makine="Mk 170").status_code == 200
    assert _kapat(istemci, parca_kodu="P-1002").status_code == 200
    satirlar = _sql("SELECT makine_kodu, kapanis_zamani FROM TblIsciVardiyaKayit WHERE id > 1 ORDER BY id")
    assert [s["makine_kodu"] for s in satirlar] == ["Mk 100", "Mk 170"]
    assert all(s["kapanis_zamani"] for s in satirlar)


# ---------- İşçi formunun içeriği ----------

def test_form_atamayi_onceden_secer(istemci, amir):
    istemci.post("/atama", headers=amir, json={"tarih": BUGUN.isoformat(), "vardiya_id": 2,
                                                "isci_id": 1, "makine_id": 2})
    r = istemci.get("/form?sicil=00101")
    assert 'name="makine_kodu" value="Mk 170" checked>' in r.text
    assert 'name="makine_kodu" value="Mk 100">' in r.text
    assert "vardiya_id" not in r.text


def test_uygun_olmayan_parcayla_is_kapatilamaz(istemci):
    _basla(istemci, makine="Mk 100")
    r = _kapat(istemci, parca_kodu="P-1002")  # P-1002'nin kalıbı sadece Mk 170'e bağlı
    assert r.status_code == 400 and "P-1002 parçası Mk 100 makinesinde üretilemez" in r.text
    r = _kapat(istemci, parca_kodu="C-2001")  # CNC parçası preste çıkmaz
    assert r.status_code == 400 and "üretilemez" in r.text
    assert _kapat(istemci, parca_kodu="P-1001").status_code == 200


def test_amir_icin_makineye_uygun_parcalar(istemci, amir):
    g = lambda m: [p["kod"] for p in istemci.get(f"/kayitlar/uygun-parcalar?makine_kodu={m}", headers=amir).json()]  # noqa: E731
    assert g("Mk 100") == ["P-1001"]
    assert g("Mk 170") == ["P-1001", "P-1002"]
    assert g("Mk 300") == ["C-2001"]
    assert istemci.get("/kayitlar/uygun-parcalar?makine_kodu=Mk 100").status_code == 401


def test_amir_duzeltmede_parca_makine_uyumu(istemci, amir):
    # Seed kaydı: Mk 100, P-1001
    r = istemci.put("/kayitlar/1", headers=amir, json={"parca_kodu": "P-1002"})
    assert r.status_code == 400 and "P-1002 parçası Mk 100 makinesinde üretilemez" in r.json()["hata"]
    r = istemci.put("/kayitlar/1", headers=amir, json={"makine_kodu": "Mk 300"})  # P-1001 CNC'de çıkmaz
    assert r.status_code == 400 and "Mk 300 makinesinde üretilemez" in r.json()["hata"]
    r = istemci.put("/kayitlar/1", headers=amir, json={"makine_kodu": "Mk 170", "parca_kodu": "P-1002"})
    assert r.status_code == 200 and r.json()["parca_kodu"] == "P-1002"
    assert istemci.put("/kayitlar/1", headers=amir, json={"adet": 5}).status_code == 200  # diğer alanlar etkilenmez


def test_parca_secmeden_is_kapatilamaz(istemci):
    _basla(istemci)
    r = _kapat(istemci, parca_kodu="", adet="0", pres_arizasi="400")
    assert r.status_code == 400 and "Parça seç." in r.text
    assert 'action="/kapat"' in r.text  # iş hâlâ açık
    r = _kapat(istemci, adet="0", pres_arizasi="400")  # hiç üretim yok: parça + 0 adet olur
    assert r.status_code == 200 and "İşin kapatıldı" in r.text


def test_amir_kapanmis_iste_parcayi_silemez(istemci, amir):
    r = istemci.put("/kayitlar/1", headers=amir, json={"parca_kodu": None})
    assert r.status_code == 400 and "parça boş" in r.json()["hata"]


def test_veritabani_kapanan_iste_parca_ister():
    import sqlite3
    from pathlib import Path
    con = sqlite3.connect(":memory:")
    con.executescript((Path(__file__).parent / "schema_sqlite.sql").read_text(encoding="utf-8"))
    con.execute("INSERT INTO TblIsci (ad, operator_turu, SicilNo) VALUES ('A', 'PRES', '00001')")
    con.execute("INSERT INTO TblMakine (makine_kodu, makine_turu, pres_turu, tonaj) VALUES ('M1', 'PRES', 'E', 1)")
    import pytest
    with pytest.raises(sqlite3.IntegrityError, match="ck_kayit_parca"):
        con.execute("INSERT INTO TblIsciVardiyaKayit (sicil_no, vardiya_tarih, giris_zamani, kapanis_zamani, "
                    "makine_kodu) VALUES ('00001', '2026-12-16', '2026-12-16 07:00', '2026-12-16 15:00', 'M1')")


def test_kapatirken_sadece_o_makinenin_parcalari_gelir(istemci, burak_mk170):
    _basla(istemci, makine="Mk 170")
    r = istemci.get("/form?sicil=00123").text
    assert 'value="P-1002"' in r and 'value="P-1001"' not in r   # K-001 de Mk 170'e bağlı ama takılı değil
    assert 'value="C-2001"' not in r
    assert "takılı değil" in _kapat(istemci).text                # P-1001: elle gönderilse de kabul edilmez
    assert _kapat(istemci, parca_kodu="P-1002").status_code == 200
    _basla(istemci, makine="Mk 300")
    r = istemci.get("/form?sicil=00123").text
    assert 'value="C-2001"' in r and 'value="P-1001"' not in r


def test_form_html_kacisli(istemci, mudur):
    istemci.post("/tanimlar/parca", headers=mudur, json={"kod": "X-1", "ad": "<script>alert(1)</script>",
                                                         "kalip_id": 1})
    _basla(istemci)
    r = istemci.get("/form?sicil=00123").text
    assert "<script>alert(1)</script>" not in r and "&lt;script&gt;" in r


def test_tamam_sayfasi_kendiliginden_doner(istemci):
    r = _basla(istemci)  # başlayınca kendi ekranında kalır, sicil ekranına dönmez
    assert 'http-equiv="refresh"' not in r.text and 'action="/kapat"' in r.text
    r = _kapat(istemci)
    assert 'http-equiv="refresh" content="5;url=/"' in r.text


# ---------- Kayıt düzeltme ve onay ----------

def test_amir_bilinmeyen_alan_ve_eksi_deger(istemci, amir):
    r = istemci.put("/kayitlar/1", headers=amir, json={"toplam_durus": 5})
    assert r.status_code == 400 and "toplam_durus" in r.json()["hata"]
    r = istemci.put("/kayitlar/1", headers=amir, json={"ara_olcum": -1})
    assert r.status_code == 400 and "eksi" in r.json()["hata"]


def test_degismeyen_duzeltme_gecmise_yazilmaz(istemci, amir):
    istemci.put("/kayitlar/1", headers=amir, json={"adet": 1200})
    assert istemci.get("/kayitlar/1/gecmis", headers=amir).json() == []


def test_amir_saat_ve_tarih_duzeltir(istemci, amir):
    r = istemci.put("/kayitlar/1", headers=amir, json={"giris_zamani": "2026-12-13 07:05", "vardiya_tarih": "2026-12-13"})
    assert r.status_code == 200 and r.json()["giris_zamani"] == "2026-12-13 07:05:00"
    r = istemci.put("/kayitlar/1", headers=amir, json={"kapanis_zamani": "2026-12-13 06:00"})
    assert r.status_code == 400 and r.json()["hata"] == "Kapanış zamanı giriş zamanından önce olamaz."
    r = istemci.put("/kayitlar/1", headers=amir, json={"giris_zamani": "dün sabah"})
    assert r.status_code == 400 and "Giriş zamanı" in r.json()["hata"]


def test_olmayan_kayit(istemci, amir):
    assert istemci.get("/kayitlar/999", headers=amir).status_code == 404
    assert istemci.put("/kayitlar/999", headers=amir, json={"adet": 1}).status_code == 404
    assert istemci.post("/kayitlar/999/onayla", headers=amir).status_code == 404


def test_toplu_onay(istemci, amir):
    _basla(istemci)
    _kapat(istemci)
    r = istemci.post("/kayitlar/onayla", headers=amir, json={"idler": [1, 2]})
    assert [k["onay_durumu"] for k in r.json()] == ["ONAYLANDI", "ONAYLANDI"]


def test_toplu_onayda_biri_yoksa_hicbiri_onaylanmaz(istemci, amir):
    r = istemci.post("/kayitlar/onayla", headers=amir, json={"idler": [1, 999]})
    assert r.status_code == 404
    assert istemci.get("/kayitlar/1", headers=amir).json()["onay_durumu"] == "BEKLIYOR"


def test_kayit_filtreleri(istemci, amir, burak_mk170):
    _basla(istemci, makine="Mk 170")
    _kapat(istemci, parca_kodu="P-1002")
    istemci.post("/kayitlar/1/onayla", headers=amir)
    g = lambda q: [k["id"] for k in istemci.get(f"/kayitlar?{q}", headers=amir).json()]  # noqa: E731
    assert g("makine_kodu=Mk 170") == [2]
    assert g("onay_durumu=ONAYLANDI") == [1]
    assert g("sicil_no=00101") == []
    assert g(f"bas={BUGUN.isoformat()}&bit={BUGUN.isoformat()}") == sorted(
        g(f"bas={BUGUN.isoformat()}&bit={BUGUN.isoformat()}"), reverse=True)


# ---------- Kullanıcı yönetimi ----------

def test_mudur_amir_acar_amir_girer(istemci, mudur):
    r = istemci.post("/kullanicilar", headers=mudur, json={"kullanici_adi": "ali", "ad_soyad": "Ali Kaya",
                                                            "rol": "AMIR", "sifre": "baslangic1"})
    assert r.status_code == 201 and "sifre_ozeti" not in r.json()
    assert istemci.post("/oturum/giris", json={"kullanici_adi": "ali", "sifre": "baslangic1"}).status_code == 200


def test_kapatilan_hesap_giremez_ve_tokeni_calismaz(istemci, mudur, amir):
    assert istemci.get("/oturum/ben", headers=amir).status_code == 200
    istemci.put("/kullanicilar/2", headers=mudur, json={"aktif": False})
    assert istemci.post("/oturum/giris", json={"kullanici_adi": "amir", "sifre": "sifre123"}).status_code == 401
    assert istemci.get("/oturum/ben", headers=amir).status_code == 401


def test_sifre_degistir(istemci, amir):
    assert istemci.post("/oturum/sifre", headers=amir, json={"eski": "yanlis", "yeni": "yeni12345"}
                        ).status_code == 400
    assert istemci.post("/oturum/sifre", headers=amir, json={"eski": "sifre123", "yeni": "123"}
                        ).status_code == 400
    assert istemci.post("/oturum/sifre", headers=amir, json={"eski": "sifre123", "yeni": "yeni12345"}
                        ).status_code == 200
    assert istemci.post("/oturum/giris", json={"kullanici_adi": "amir", "sifre": "yeni12345"}).status_code == 200


def test_gecersiz_rol_ve_ayni_kullanici_adi(istemci, mudur):
    r = istemci.post("/kullanicilar", headers=mudur, json={"kullanici_adi": "x", "ad_soyad": "X",
                                                            "rol": "PATRON", "sifre": "123456"})
    assert r.status_code == 400
    r = istemci.post("/kullanicilar", headers=mudur, json={"kullanici_adi": "amir", "ad_soyad": "X",
                                                            "rol": "AMIR", "sifre": "123456"})
    assert r.status_code == 400 and r.json()["hata"] == "Kullanıcı adı zaten kayıtlı."


def test_sifre_islem_kaydina_yazilmaz(istemci, mudur):
    istemci.post("/kullanicilar", headers=mudur, json={"kullanici_adi": "veli", "ad_soyad": "Veli",
                                                        "rol": "AMIR", "sifre": "cokgizli99"})
    kayitlar = _sql("SELECT yeni_deger FROM TblIslemKaydi WHERE tablo = 'TblKullanici'")
    assert all("cokgizli99" not in (k["yeni_deger"] or "") and "pbkdf2" not in (k["yeni_deger"] or "")
               for k in kayitlar)


# ---------- Tanımlar ----------

def test_vardiya_saati_duzgun_kaydedilir(istemci, mudur):
    r = istemci.post("/tanimlar/vardiya", headers=mudur, json={"sistem": "2_VARDIYA", "sira": 3,
                                                                "baslangic": "3:00", "bitis": "7:00"})
    assert r.status_code == 201 and r.json()["baslangic"] == "03:00"


def test_ayni_vardiya_sirasi(istemci, mudur):
    r = istemci.post("/tanimlar/vardiya", headers=mudur, json={"sistem": "3_VARDIYA", "sira": 1,
                                                                "baslangic": "07:00", "bitis": "15:00"})
    assert r.json()["hata"] == "Bu vardiya sisteminde bu sıra zaten var."


def test_sicil_harfli(istemci, mudur):
    r = istemci.post("/tanimlar/isci", headers=mudur, json={"SicilNo": "12A45", "ad": "X",
                                                             "operator_turu": "PRES"})
    assert r.json()["hata"] == "Sicil no sadece rakamlardan oluşmalı."


def test_parca_hem_kalip_hem_cnc_olamaz(istemci, mudur):
    r = istemci.post("/tanimlar/parca", headers=mudur, json={"kod": "Y-1", "kalip_id": 1, "cnc_id": 3})
    assert r.json()["hata"] == "Parça ya bir kalıba ya bir CNC makinesine bağlı olmalı."


def test_bos_govde_ve_bozuk_json(istemci, mudur):
    assert istemci.post("/tanimlar/musteri", headers=mudur, json={}).json()["hata"] == "Müşteri adı boş bırakılamaz."
    r = istemci.post("/tanimlar/musteri", headers={**mudur, "Content-Type": "application/json"}, content="{bozuk")
    assert r.status_code == 422 and "hata" in r.json()


def test_atama_sil(istemci, amir):
    assert istemci.delete("/atama/1", headers=amir).status_code == 204
    assert istemci.delete("/atama/1", headers=amir).status_code == 404
    assert istemci.get("/atama/uygun-isciler?makine_id=999", headers=amir).status_code == 404


def test_atama_gecersiz_tarih(istemci, amir):
    r = istemci.post("/atama", headers=amir, json={"tarih": "14.12.2026", "vardiya_id": 1, "isci_id": 1,
                                                    "makine_id": 1})
    assert r.status_code == 400 and "Tarih" in r.json()["hata"]


# ---------- Raporlar ----------

def test_bos_aralikta_rapor(istemci, amir):
    r = istemci.get("/rapor/durus?bas=2020-01-01&bit=2020-01-31", headers=amir).json()
    assert r["makineler"] == [] and all(s["dakika"] == 0 for s in r["sebepler"])
    assert istemci.get("/kayitlar/ozet?tarih=2020-01-01", headers=amir).json()["kayit"] == 0


def test_bakim_sadece_yaklasanlar(istemci, mudur, amir):
    for mid, gun in [(1, -40), (2, 0), (3, -1000)]:
        # son bakım + periyot: Mk 100 bugün geçmiş, Mk 170 uzak, Mk 300 çok geçmiş
        istemci.put(f"/tanimlar/makine/{mid}", headers=mudur,
                    json={"son_bakim_tarihi": (BUGUN + dt.timedelta(days=gun)).isoformat()})
    r = istemci.get("/rapor/bakim?gun=7", headers=amir).json()
    assert [m["makine_kodu"] for m in r] == ["Mk 300", "Mk 100"]
    assert r[0]["kalan_gun"] < 0


def test_rapor_rolsuz_erisilemez(istemci):
    assert istemci.get("/rapor/bakim").status_code == 401


# ---------- görünmeyen karakterler ----------

@pytest.mark.parametrize("ad", ["I\u015f\u200b\u0131k \u00c7elik", "\ufeffI\u015f\u0131k \u00c7elik", "I\u015f\u0131k\u00a0\u00c7elik",
                                "Is\u0327\u0131k C\u0327elik", "I\u015f\u0131k\t\u00c7elik\n", "\u202eI\u015f\u00ad\u0131k \u00c7elik"])
def test_gorunmeyen_farkla_ikinci_kayit_acilmaz(istemci, mudur, ad):
    """Excel'den kopyalanan görünmeyen karakterle, ekranda aynı görünen ikinci parça / müşteri / sebep açılıyordu."""
    for url, alan, ek in (("/tanimlar/parca", "kod", {"kalip_id": 1}), ("/tanimlar/kalip", "referans_id", {}),
                          ("/tanimlar/musteri", "ad", {}), ("/durus-sebepleri", "ad", {"kaynak": "KALIP"})):
        assert istemci.post(url, headers=mudur, json={alan: "I\u015f\u0131k \u00c7elik", **ek}).status_code == 201, url
        assert istemci.post(url, headers=mudur, json={alan: ad, **ek}).status_code in (400, 409), url
    r = istemci.post("/tanimlar/musteri", headers=mudur, json={"ad": "Yeni" + ad})
    assert r.status_code == 201 and r.json()["ad"].isprintable() and "\u0327" not in r.json()["ad"]
    assert istemci.post("/tanimlar/musteri", headers=mudur, json={"ad": "\u200b\u00a0"}).status_code == 400     # boş sayılır


def test_eskiden_kalma_gizli_karakterli_kod_calismaya_devam_eder(istemci, mudur):
    """Veritabanında zaten böyle bir kod varsa: diğer alanları düzeltmek kodu değiştirmez, iş kaydı onunla düzeltilir."""
    from app.db import vt
    kod = "P\u00a0\u200b77"
    with vt.islem() as db:
        pid = db.ekle("TblParca", {"kod": kod, "ad": "Eski", "kalip_id": 1})
    x = istemci.get(f"/tanimlar/parca/{pid}", headers=mudur).json()
    r = istemci.put(f"/tanimlar/parca/{pid}", headers=mudur, json={"kod": x["kod"], "ad": "Yeni"})
    assert r.status_code == 200 and (r.json()["kod"], r.json()["ad"]) == (kod, "Yeni")
    with vt.islem() as db:
        kid = db.tek("SELECT id FROM TblIsciVardiyaKayit WHERE kapanis_zamani IS NOT NULL")["id"]
    r = istemci.put(f"/kayitlar/{kid}", headers=mudur, json={"parca_kodu": kod})
    assert "kayıtlı değil" not in r.text and "bulunamadı" not in r.text, r.text
    if r.status_code < 400:
        assert r.json()["parca_kodu"] == kod


def test_gece_yarisindan_sonra_gelen_iscide_gece_vardiyasinin_makinesi_secili(istemci, amir):
    """23:00–07:00 vardiyasına dün atanan işçi 00:10'da gelince makinesi önceden seçilmiyordu."""
    from app import kayit_servisi as ks
    dun, bugun = dt.date(2026, 12, 14), dt.date(2026, 12, 15)
    for tarih, vardiya, makine in ((dun, 3, 2), (bugun, 1, 1)):
        r = istemci.post("/atama", headers=amir, json={"tarih": tarih.isoformat(), "vardiya_id": vardiya, "isci_id": 1, "makine_id": makine})
        assert r.status_code == 201, r.text
    with vt.islem() as db:
        secili = lambda gun, saat: (ks.form_listeleri(db, "00101", dt.datetime.combine(gun, dt.time(*saat)))["atama"] or {}).get("makine_kodu")  # noqa: E731
        assert secili(dun, (22, 50)) == "Mk 170"
        assert secili(bugun, (0, 10)) == "Mk 170"       # dünkü gece vardiyası sürüyor
        assert secili(bugun, (7, 0)) == "Mk 100"        # bitti: bugünün ataması
        assert secili(bugun + dt.timedelta(days=1), (0, 10)) is None      # dünkü gündüz vardiyası taşınmaz


def test_toplu_onay_tek_tek_onayla_ayni_ve_sorgu_sayisi_sabit(istemci, mudur, monkeypatch):
    """Kayıt başına dört sorgu atılıyordu: 5.000 kayıt 34 saniye sürüyor, masaüstü 30 saniyede vazgeçiyordu."""
    from app import kayit_servisi as ks
    from app.db import Islem
    monkeypatch.setattr(ks, "ONAY_PARTISI", 50)
    with vt.islem() as db:
        idler = [db.ekle("TblIsciVardiyaKayit", {
            "sicil_no": "00123", "vardiya_tarih": "2026-12-14", "giris_zamani": "2026-12-14 07:00:00", "kapanis_zamani": "2026-12-14 15:00:00",
            "makine_kodu": "Mk 100", "parca_kodu": "P-1001", "adet": i, "onay_durumu": "DUZELTILDI" if i % 3 == 0 else "BEKLIYOR"}) for i in range(121)]
    tek = istemci.post(f"/kayitlar/{idler[0]}/onayla", headers=mudur).json()
    tek_gecmis = istemci.get(f"/kayitlar/{idler[0]}/gecmis", headers=mudur).json()
    sayi, asil = [0], Islem._calistir
    monkeypatch.setattr(Islem, "_calistir", lambda self, *a, **k: (sayi.__setitem__(0, sayi[0] + 1), asil(self, *a, **k))[1])
    ters = idler[::-1]
    r = istemci.post("/kayitlar/onayla", headers=mudur, json={"idler": ters})
    assert r.status_code == 200 and [x["id"] for x in r.json()] == ters and sayi[0] < 50, sayi
    assert all(x["onay_durumu"] == "ONAYLANDI" and x["onaylayan"] == tek["onaylayan"] for x in r.json())
    monkeypatch.setattr(Islem, "_calistir", asil)
    atla = ("id", "zaman", "kayit_id")
    g = lambda i: [{a: v for a, v in x.items() if a not in atla} for x in istemci.get(f"/kayitlar/{i}/gecmis", headers=mudur).json()]  # noqa: E731
    assert g(idler[3]) == [{a: v for a, v in x.items() if a not in atla} for x in tek_gecmis]
    assert len(g(idler[0])) == 1 and len(g(idler[1])) == 1 and g(idler[1]) != g(idler[3])      # zaten onaylıya ikinci satır yok


def test_toplu_onayda_sonraki_partide_hata_varsa_hicbiri_onaylanmaz(istemci, mudur, monkeypatch):
    from app import kayit_servisi as ks
    monkeypatch.setattr(ks, "ONAY_PARTISI", 1)
    for kotu in (999999, 0, -5, 10 ** 20):
        assert istemci.post("/kayitlar/onayla", headers=mudur, json={"idler": [1, kotu]}).status_code == 404
    assert istemci.get("/kayitlar/1", headers=mudur).json()["onay_durumu"] != "ONAYLANDI"
    assert istemci.post("/kayitlar/onayla", headers=mudur, json={"idler": []}).json() == []


@pytest.mark.parametrize("no, aranan", [("KÂR-1", "Â"), ("KÂR-1", "kâr"), ("RÛZ-2", "û"), ("MÎL-3", "Î"), ("AB-4", "A\u200bB")])
def test_siparis_no_aramasi_sapkali_harf_ve_gizli_karakter(istemci, mudur, no, aranan):
    """Şapkalı harf (â, î, û) sipariş numarasında aranınca, aynısı yazılsa bile bulunmuyordu."""
    from app.db import vt
    if vt.lehce == "sqlite" and aranan in ("kâr", "û"):
        pytest.skip("SQLite (yalnız test) Türkçe büyük/küçük harfi eşlemez")
    with vt.islem() as db:
        parca = db.sorgu("SELECT MIN(id) AS id FROM TblParca")[0]["id"]
        db.ekle("TblSiparis", {"siparis_no": no, "musteri_id": 1, "parca_id": parca, "miktar": 1})
    y = istemci.get("/siparis/liste", headers=mudur, params={"ara": aranan}).json()
    assert no in [g["no"] for g in y["siparisler"]]


def test_musteri_listesi_turk_alfabesine_gore_siralanir(istemci, amir):
    """Arama anahtarı ç/c, ş/s, ı/i ayırmıyor; onunla sıralanınca "Çelik", "Ceylan"dan önce geliyordu."""
    adlar = ["Ceylan Sıra", "Çelik Sıra", "Demir Sıra", "Işık Sıra", "İnci Sıra", "Oflu Sıra", "Ödemiş Sıra", "Sarı Sıra", "Şahin Sıra"]
    for ad in reversed(adlar):
        assert istemci.post("/tanimlar/musteri", headers=amir, json={"ad": ad}).status_code == 201
    liste = [m["ad"] for m in istemci.get("/musteriler", headers=amir).json() if m["ad"].endswith(" Sıra")]
    assert liste == adlar


def test_hesap_kapatma_yazi_gelirse_sessizce_gecilmez(istemci, mudur):
    """"false" yazısı doğru sayılıyordu: cevap başarılı görünüyor, hesap açık kalıyordu."""
    kid = next(k["id"] for k in istemci.get("/kullanicilar", headers=mudur).json() if k["kullanici_adi"] == "amir")
    for deger in ("false", "0", None, [], 2):
        assert istemci.put(f"/kullanicilar/{kid}", headers=mudur, json={"aktif": deger}).status_code == 400, deger
    assert istemci.put(f"/kullanicilar/{kid}", headers=mudur, json={"aktif": False}).json()["aktif"] in (0, False)
