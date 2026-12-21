import datetime as dt
import hashlib
import json
from conftest import BACKEND, _token

BUGUN = dt.date.today().isoformat()


# ---------- Oturum ve roller ----------

def test_yanlis_sifre(istemci):
    r = istemci.post("/oturum/giris", json={"kullanici_adi": "mudur", "sifre": "yanlis"})
    assert r.status_code == 401
    assert r.json()["hata"] == "Kullanıcı adı ya da şifre hatalı."


def test_girissiz_erisim_yok(istemci):
    assert istemci.get("/tanimlar/makine").status_code == 401
    assert istemci.get("/kayitlar").status_code == 401


def test_amir_mudurun_yaptigi_her_seyi_yapar_rol_vermek_haric(istemci, amir, mudur):
    """Berkay'ın kararı: amir müdürün yaptığı her şeyi yapar; kullanıcı ve rolleri sadece müdür yönetir."""
    assert istemci.get("/tanimlar/makine", headers=amir).status_code == 200
    assert istemci.post("/tanimlar/musteri", json={"ad": "X"}, headers=amir).status_code == 201
    yeni = {"kullanici_adi": "amir2", "ad_soyad": "Yeni Amir", "rol": "MUDUR", "sifre": "sifre123"}
    assert istemci.get("/kullanicilar", headers=amir).status_code == 403
    assert istemci.post("/kullanicilar", headers=amir, json=yeni).status_code == 403
    assert istemci.put("/kullanicilar/2", headers=amir, json={"rol": "MUDUR"}).status_code == 403
    assert istemci.get("/kullanicilar", headers=mudur).status_code == 200
    assert istemci.post("/kullanicilar", headers=mudur, json=yeni).status_code == 201


def test_bozuk_token(istemci):
    r = istemci.get("/kayitlar", headers={"Authorization": "Bearer abc.def"})
    assert r.status_code == 401


# ---------- Tanımlar ----------

def test_makine_ekle_listele_duzelt_sil(istemci, mudur):
    r = istemci.post("/tanimlar/makine", headers=mudur, json={
        "makine_kodu": "Mk 400", "makine_turu": "PRES", "pres_turu": "Eksantrik", "tonaj": 315})
    assert r.status_code == 201, r.text
    mid = r.json()["id"]
    assert any(m["makine_kodu"] == "Mk 400" for m in istemci.get("/tanimlar/makine", headers=mudur).json())
    r = istemci.put(f"/tanimlar/makine/{mid}", headers=mudur, json={"tonaj": 400})
    assert r.json()["tonaj"] == 400
    assert istemci.delete(f"/tanimlar/makine/{mid}", headers=mudur).status_code == 204
    assert istemci.get(f"/tanimlar/makine/{mid}", headers=mudur).status_code == 404


def test_pres_tonajsiz_reddedilir(istemci, mudur):
    r = istemci.post("/tanimlar/makine", headers=mudur, json={
        "makine_kodu": "Mk 401", "makine_turu": "PRES", "pres_turu": "Eksantrik"})
    assert r.status_code == 400
    assert "tonaj" in r.json()["hata"].lower()


def test_ayni_makine_kodu(istemci, mudur):
    r = istemci.post("/tanimlar/makine", headers=mudur, json={
        "makine_kodu": "Mk 100", "makine_turu": "CNC", "cnc_turu": "TORNA"})
    assert r.status_code == 400
    assert r.json()["hata"] == "Makine kodu zaten kayıtlı."


def test_kullanimdaki_makine_silinemez(istemci, mudur):
    r = istemci.delete("/tanimlar/makine/1", headers=mudur)
    assert r.status_code == 400
    assert r.json()["hata"] == "Bu kayıt başka kayıtlarda kullanıldığı için silinemez."


def test_kalip_cnc_ye_baglanamaz(istemci, mudur):
    r = istemci.post("/tanimlar/kalip_pres", headers=mudur, json={"kalip_id": 2, "pres_id": 3})
    assert r.status_code == 400
    assert r.json()["hata"] == "Seçilen makine bir pres değil."


def test_cnc_operatorune_pres_yetkisi_verilemez(istemci, mudur):
    r = istemci.post("/tanimlar/isci_pres", headers=mudur, json={"isci_id": 3, "pres_id": 2})
    assert r.status_code == 400
    assert r.json()["hata"] == "Pres yetkisi sadece PRES operatörüne verilebilir."


def test_referans_adlari_listede(istemci, mudur):
    satir = istemci.get("/tanimlar/kalip_pres", headers=mudur).json()[0]
    assert satir["kalip_id_ad"] == "K-001" and satir["pres_id_ad"] == "Mk 100"


def test_bilinmeyen_alan(istemci, mudur):
    r = istemci.post("/tanimlar/musteri", headers=mudur, json={"ad": "A", "telefon": "1"})
    assert r.status_code == 400 and "telefon" in r.json()["hata"]


def test_siparis(istemci, mudur, amir):
    r = istemci.post("/siparis", headers=mudur, json={"musteri_id": 1, "parca_id": 2, "miktar": 300,
                                                       "siparis_no": "PO-9"})
    assert r.status_code == 201
    assert r.json()["parca_id_ad"] == "P-1002"
    assert istemci.post("/siparis", headers=mudur, json={"musteri_id": 1, "parca_id": 2, "miktar": 0}
                        ).status_code == 400
    assert len(istemci.get("/siparis", headers=amir).json()) == 2


def test_siparis_tekrarla(istemci, mudur, amir):
    """Aynı müşteri; parça/adet onaylanan hâliyle; yeni teslim tarihi zorunlu; tek işlemde yazılır."""
    import datetime as dt
    from app.db import vt
    yarin = (dt.date.today() + dt.timedelta(days=1)).isoformat()
    istemci.post("/siparis", headers=mudur, json={"musteri_id": 1, "parca_id": 2, "miktar": 300, "siparis_no": "PO-5501"})
    kaynak = [s for s in istemci.get("/siparis", headers=amir).json() if s["siparis_no"] == "PO-5501"]
    assert len(kaynak) == 2                                                   # iki satırlı sipariş
    govde = {"kaynak_idler": [s["id"] for s in kaynak], "siparis_no": "PO-5501-T1", "teslim_tarihi": yarin,
             "satirlar": [{"parca_id": s["parca_id"], "miktar": s["miktar"]} for s in kaynak]}
    u = "/siparis/tekrarla"
    assert istemci.post(u, json=govde).status_code == 401
    for bozuk, kod in [({"teslim_tarihi": ""}, 400), ({"teslim_tarihi": "2020-01-01"}, 400),
                       ({"teslim_tarihi": "31.12.2026"}, 400), ({"siparis_no": " "}, 400),
                       ({"siparis_no": "PO-5501"}, 409),                     # var olan numara
                       ({"satirlar": []}, 400), ({"satirlar": [{"parca_id": 2, "miktar": 0}]}, 400),
                       ({"satirlar": [{"parca_id": 2, "miktar": 5}, {"parca_id": 2, "miktar": 6}]}, 400),
                       ({"satirlar": [{"parca_id": 999, "miktar": 5}]}, 400),
                       ({"kaynak_idler": [999]}, 404)]:
        assert istemci.post(u, headers=amir, json={**govde, **bozuk}).status_code == kod, bozuk
    assert len(istemci.get("/siparis", headers=amir).json()) == 2             # hatalılar hiçbir şey yazmadı

    r = istemci.post(u, headers=amir, json=govde)
    assert r.status_code == 201, r.text
    yeni = r.json()
    assert [(s["parca_id"], s["miktar"], s["musteri_id"]) for s in yeni] == \
        [(s["parca_id"], s["miktar"], s["musteri_id"]) for s in kaynak]
    assert {s["teslim_tarihi"] for s in yeni} == {yarin}
    assert {s["siparis_tarihi"] for s in yeni} == {dt.date.today().isoformat()}
    assert {s["siparis_no"] for s in yeni} == {"PO-5501-T1"}
    # Onay ekranında değiştirilmiş hâl: adet değişti, bir parça çıktı, başka parça eklendi
    duz = {**govde, "siparis_no": "PO-5501-T2",
           "satirlar": [{"parca_id": 1, "miktar": 7000}, {"parca_id": 3, "miktar": 40}]}
    yeni2 = istemci.post(u, headers=mudur, json=duz).json()
    assert [(s["parca_id_ad"], s["miktar"]) for s in yeni2] == [("P-1001", 7000), ("C-2001", 40)]
    assert len(istemci.get("/siparis", headers=amir).json()) == 6
    with vt.islem() as db:
        k = db.tek("SELECT * FROM TblIslemKaydi WHERE tablo = 'TblSiparis' ORDER BY id DESC LIMIT 1")
    assert k["islem"] == "EKLE" and "PO-5501" in k["yeni_deger"] and "tekrar_kaynagi" in k["yeni_deger"]


def test_islem_kaydi_yaziliyor(istemci, mudur):
    istemci.post("/tanimlar/musteri", headers=mudur, json={"ad": "Yeni Müşteri"})
    from app.db import vt
    with vt.islem() as db:
        son = db.tek("SELECT * FROM TblIslemKaydi ORDER BY id DESC LIMIT 1")
    assert son["tablo"] == "TblMusteri" and son["islem"] == "EKLE" and son["kullanici_id"] == 1


# ---------- Atama ----------

def test_atama_pres_ve_cnc(istemci, amir):
    r = istemci.post("/atama", headers=amir, json={"tarih": "2026-12-20", "vardiya_id": 1, "isci_id": 1,
                                                    "makine_id": 2})
    assert r.status_code == 201, r.text
    assert r.json()["makine_kodu"] == "Mk 170"
    assert len(istemci.get("/atama?tarih=2026-12-20", headers=amir).json()) == 1


def test_atama_yetkisiz_pres(istemci, amir):
    # Berkay'ın (id 2) Mk 170 yetkisi yok
    r = istemci.post("/atama", headers=amir, json={"tarih": "2026-12-20", "vardiya_id": 1, "isci_id": 2,
                                                    "makine_id": 2})
    assert r.status_code == 400
    assert "yetkisi yok" in r.json()["hata"]


def test_atama_cnc_operatoru_prese(istemci, amir):
    r = istemci.post("/atama", headers=amir, json={"tarih": "2026-12-20", "vardiya_id": 1, "isci_id": 3,
                                                    "makine_id": 1})
    assert r.status_code == 400


def test_atama_pres_operatoru_cnc_ye(istemci, amir):
    r = istemci.post("/atama", headers=amir, json={"tarih": "2026-12-20", "vardiya_id": 1, "isci_id": 2,
                                                    "makine_id": 3})
    assert r.status_code == 400
    assert r.json()["hata"] == "İşçinin operatör türü atanan makineyle uyuşmuyor."


def test_atama_ayni_vardiya_iki_kez(istemci, amir):
    r = istemci.post("/atama", headers=amir, json={"tarih": "2026-12-14", "vardiya_id": 1, "isci_id": 2,
                                                    "makine_id": 1})
    assert r.status_code == 400
    assert r.json()["hata"] == "Bu işçi bu tarih ve vardiyada zaten bir makineye atanmış."


def test_uygun_isciler(istemci, amir):
    adlar = [i["ad"] for i in istemci.get("/atama/uygun-isciler?makine_id=2", headers=amir).json()]
    assert adlar == ["Mehmet Yılmaz"]
    adlar = [i["ad"] for i in istemci.get("/atama/uygun-isciler?makine_id=3", headers=amir).json()]
    assert adlar == ["Ahmet Demir"]


# ---------- İşçi web akışı ----------

def _basla(c, sicil="00123", makine="Mk 100", **ek):
    return c.post("/basla", data={"sicil": sicil, "makine_kodu": makine, **ek})


def _kapat(c, sicil="00123", **ek):
    v = {"sicil": sicil, "parca_kodu": "P-1001", "adet": "800", "pres_arizasi": "15", "kalip_degisimi": "30"}
    v.update(ek)
    return c.post("/kapat", data=v)


def test_sicil_ekrani(istemci):
    r = istemci.get("/")
    assert r.status_code == 200 and "Sicil numaranı yaz" in r.text
    # Stil adresi sürümlü: renk değişince tarayıcı eski stili önbellekten kullanmaz
    import re
    adres = re.search(r'href="(/static/site\.css\?v=\d+)"', r.text).group(1)
    assert istemci.get(adres).status_code == 200


def test_yanlis_sicil(istemci):
    r = istemci.post("/giris", data={"sicil": "99999"})
    assert r.status_code == 400 and "bulunamadı" in r.text


def test_dogru_sicil_forma_gider(istemci):
    r = istemci.post("/giris", data={"sicil": "00123"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/form?sicil=00123"
    r = istemci.get("/form?sicil=00123")
    assert "Berkay" in r.text and "İşe başla" in r.text and 'action="/basla"' in r.text
    assert "vardiya_id" not in r.text and "Pres arızası" not in r.text  # vardiya seçimi yok


def test_ise_baslar_kapatir_amir_gorur(istemci, amir):
    r = istemci.post("/basla", data={"sicil": "00123", "makine_kodu": "Mk 100"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/form?sicil=00123&basladi=1"  # sicil ekranına dönmez
    r = istemci.get(r.headers["location"])
    assert "İşe başladın: Mk 100" in r.text and 'action="/kapat"' in r.text and "Sicil numaranı yaz" not in r.text
    k = istemci.get("/kayitlar?sonra_id=1", headers=amir).json()[0]
    assert k["kapanis_zamani"] is None and k["giris_zamani"].startswith(BUGUN) and k["vardiya_tarih"] == BUGUN

    r = istemci.get("/form?sicil=00123")  # ikinci girişte "işi kapat" ekranı
    assert 'action="/kapat"' in r.text and "Pres arızası" in r.text and '<dd id="acik-makine">Mk 100</dd>' in r.text

    r = _kapat(istemci)
    assert r.status_code == 200 and "İşin kapatıldı" in r.text and "800 adet" in r.text
    k = istemci.get("/kayitlar/2", headers=amir).json()
    assert k["adet"] == 800 and k["toplam_durus"] == 45 and k["onay_durumu"] == "BEKLIYOR"
    assert k["kapanis_zamani"] >= k["giris_zamani"] and k["isci_ad"] == "Berkay"
    assert 'action="/basla"' in istemci.get("/form?sicil=00123").text  # iş kapandı, yeniden başlayabilir


def test_acik_is_varken_yeniden_baslanamaz(istemci):
    assert _basla(istemci).status_code == 200
    r = _basla(istemci, makine="Mk 170")
    assert r.status_code == 400 and "Açık bir işin var" in r.text


def test_makinede_acik_is_varken_baskasi_baslayamaz(istemci):
    assert _basla(istemci, sicil="00123", makine="Mk 170").status_code == 200
    r = _basla(istemci, sicil="00101", makine="Mk 170")
    assert r.status_code == 400 and "Mk 170 makinesinde Berkay adına açık bir iş var" in r.text
    assert _kapat(istemci, sicil="00123", parca_kodu="P-1002").status_code == 200
    assert _basla(istemci, sicil="00101", makine="Mk 170").status_code == 200  # iş kapanınca açılır


def test_makinede_kural_kapatilinca_iki_isci_calisir(istemci, mudur, amir):
    makine = [m for m in istemci.get("/tanimlar/makine", headers=mudur).json() if m["makine_kodu"] == "Mk 170"][0]
    assert makine["tek_acik_is"] == 1  # varsayılan: kural açık
    r = istemci.put(f"/tanimlar/makine/{makine['id']}", headers=mudur, json={"tek_acik_is": False})
    assert r.status_code == 200 and r.json()["tek_acik_is"] == 0
    assert _basla(istemci, sicil="00123", makine="Mk 170").status_code == 200
    assert _basla(istemci, sicil="00101", makine="Mk 170").status_code == 200
    acik = [k for k in istemci.get("/kayitlar?sonra_id=1", headers=amir).json() if k["kapanis_zamani"] is None]
    assert sorted(k["sicil_no"] for k in acik) == ["00101", "00123"]
    # İşçi başına tek açık iş kuralı yine geçerli
    r = _basla(istemci, sicil="00101", makine="Mk 100")
    assert r.status_code == 400 and "Açık bir işin var" in r.text


def test_amir_makinede_tek_is_ayarini_degistirir(istemci, amir):
    import json as _json
    assert istemci.put("/tanimlar/makine/2/tek-acik-is", json={"tek_acik_is": False}).status_code == 401
    r = istemci.put("/tanimlar/makine/2/tek-acik-is", headers=amir, json={"tek_acik_is": False})
    assert r.status_code == 200 and r.json() == {"id": 2, "makine_kodu": "Mk 170", "tek_acik_is": 0}
    assert istemci.put("/tanimlar/makine/999/tek-acik-is", headers=amir, json={"tek_acik_is": True}).status_code == 404
    assert _basla(istemci, sicil="00123", makine="Mk 170").status_code == 200
    assert _basla(istemci, sicil="00101", makine="Mk 170").status_code == 200
    from app.db import vt
    with vt.islem() as db:
        g = db.tek("SELECT * FROM TblIslemKaydi WHERE tablo = 'TblMakine' ORDER BY id DESC LIMIT 1")
    assert g["islem"] == "DUZELT" and _json.loads(g["yeni_deger"]) == {"tek_acik_is": 0}
    assert g["kullanici_id"] is not None


def test_veritabani_isciye_ikinci_acik_isi_reddeder(istemci):
    # Sunucu kontrolü atlansa bile (örn. aynı anda iki istek) indeks işçinin ikinci açık işini kabul etmez
    import pytest
    from app.db import vt
    from app.hatalar import VeriHatasi
    with pytest.raises(VeriHatasi, match="Açık bir işin var"):
        with vt.islem() as db:
            for i, makine in enumerate(["Mk 170", "Mk 100"]):
                db.ekle("TblIsciVardiyaKayit", {"sicil_no": "00101", "vardiya_tarih": BUGUN,
                                                 "giris_zamani": f"{BUGUN} 07:0{i}:00", "makine_kodu": makine})


def test_acik_is_yokken_kapatilamaz(istemci):
    r = _kapat(istemci)
    assert r.status_code == 400 and "Açık bir işin yok" in r.text


def test_saatleri_isci_degistiremez(istemci, amir):
    # Forma saat/tarih alanı eklense de sunucu kendi saatini yazar
    _basla(istemci, giris_zamani="2020-01-01 06:00:00", vardiya_tarih="2020-01-01", vardiya_id="1")
    _kapat(istemci, kapanis_zamani="2020-01-01 07:00:00")
    k = istemci.get("/kayitlar/2", headers=amir).json()
    assert k["vardiya_tarih"] == BUGUN and k["giris_zamani"].startswith(BUGUN)
    assert k["kapanis_zamani"].startswith(BUGUN)


def test_isci_eksi_durus(istemci):
    _basla(istemci)
    r = _kapat(istemci, ara_olcum="-5")
    assert r.status_code == 400 and "eksi olamaz" in r.text
    assert 'value="800"' in r.text  # girilen değerler kaybolmaz
    assert 'action="/kapat"' in r.text  # iş hâlâ açık


def test_islem_kaydinda_sicil_var(istemci):
    _basla(istemci)
    _kapat(istemci)
    from app.db import vt
    with vt.islem() as db:
        son = db.sorgu("SELECT * FROM TblIslemKaydi ORDER BY id DESC LIMIT 2")
    assert [s["islem"] for s in son] == ["DUZELT", "EKLE"]
    assert all(s["sicil_no"] == "00123" and s["kullanici_id"] is None for s in son)


# ---------- Düzeltme ve onay ----------

def test_duzelt_onayla_tekrar_duzelt(istemci, amir):
    kid = 1  # seed'deki kayıt
    r = istemci.put(f"/kayitlar/{kid}", headers=amir, json={"adet": 1150})
    assert r.json()["adet"] == 1150 and r.json()["onay_durumu"] == "BEKLIYOR"
    r = istemci.post(f"/kayitlar/{kid}/onayla", headers=amir)
    assert r.json()["onay_durumu"] == "ONAYLANDI" and r.json()["onaylayan"] == "Amir"
    r = istemci.put(f"/kayitlar/{kid}", headers=amir, json={"pres_arizasi": 40})
    assert r.json()["onay_durumu"] == "DUZELTILDI" and r.json()["onaylayan"] is None
    assert r.json()["toplam_durus"] == 50
    gecmis = istemci.get(f"/kayitlar/{kid}/gecmis", headers=amir).json()
    assert [g["islem"] for g in gecmis] == ["DUZELT", "ONAYLA", "DUZELT"]
    assert json.loads(gecmis[0]["eski_deger"]) == {"adet": 1200}


def test_ozet(istemci, amir):
    o = istemci.get("/kayitlar/ozet?tarih=2026-12-14", headers=amir).json()
    assert o == {"kayit": 1, "onay_bekleyen": 1, "toplam_adet": 1200, "toplam_durus": 35}


def test_sonra_id_ile_yeni_kayitlar(istemci, amir):
    _basla(istemci)
    yeni = istemci.get("/kayitlar?sonra_id=1", headers=amir).json()
    assert len(yeni) == 1 and yeni[0]["id"] == 2


# ---------- Raporlar ----------

def test_rapor_durus(istemci, amir):
    r = istemci.get("/rapor/durus?bas=2026-12-01&bit=2026-12-31", headers=amir).json()
    assert r["makineler"][0]["makine_kodu"] == "Mk 100"
    assert r["sebepler"][0] == {"ad": "pres_arizasi", "etiket": "Pres arızası", "dakika": 25}


def test_rapor_uretim_ve_isci(istemci, amir):
    u = istemci.get("/rapor/uretim?bas=2026-12-01&bit=2026-12-31", headers=amir).json()
    assert u[0]["parca_ad"] == "Braket" and u[0]["adet"] == 1200
    i = istemci.get("/rapor/isci?bas=2026-12-01&bit=2026-12-31", headers=amir).json()
    assert i[0]["ad"] == "Berkay"


def test_rapor_bakim(istemci, amir):
    r = istemci.get("/rapor/bakim?gun=3650", headers=amir).json()
    assert {m["makine_kodu"] for m in r} == {"Mk 100", "Mk 170", "Mk 300"}
    assert r == sorted(r, key=lambda m: m["kalan_gun"])


# ---------- Meta ve güncelleme ----------

def test_meta(istemci):
    m = istemci.get("/meta").json()
    assert len(m["durus_sebepleri"]) == 13  # 12 sebep + Diğer
    makine = next(t for t in m["tanimlar"] if t["ad"] == "makine")
    assert makine["alanlar"][0]["ad"] == "makine_kodu"


def test_guncelleme_yok(istemci):
    assert istemci.get("/guncelleme/son").status_code == 404


def _imzali_paket(tmp_path, icerik=b"kurulum-dosyasi", surum="1.1.0"):
    """Gerçek araçla anahtar üretir, paketi imzalar; (açık anahtar, özel anahtar yolu) döner."""
    import guncelleme_imzala
    from app import config
    klasor = config.GUNCELLEME_KLASORU
    klasor.mkdir(exist_ok=True)
    kurulum = klasor / f"SoyluUretim-{surum}-kurulum.exe"
    kurulum.write_bytes(icerik)
    ozel = tmp_path / "anahtar" / "ozel.key"
    acik = guncelleme_imzala.anahtar_uret(ozel)
    guncelleme_imzala.imzala(ozel, kurulum, surum, "Deneme", zorunlu=True)
    return acik, ozel


def test_guncelleme_imzali_paket_dagitilir(istemci, tmp_path, monkeypatch):
    from app import config
    from app.guncelleme_imza import dogrula
    acik, _ = _imzali_paket(tmp_path)
    monkeypatch.setattr(config, "GUNCELLEME_ACIK_ANAHTAR", acik)
    s = istemci.get("/guncelleme/son").json()
    assert s["surum"] == "1.1.0" and s["zorunlu"] is True and s["imza"]
    d = istemci.get("/guncelleme/indir")
    assert d.status_code == 200 and hashlib.sha256(d.content).hexdigest() == s["sha256"]
    # Masaüstü güncelleyicisinin yapacağı doğrulama: gömülü açık anahtar + indirilen dosyanın özeti
    assert dogrula(acik, s["surum"], s["dosya"], hashlib.sha256(d.content).hexdigest(), s["imza"])


def test_guncelleme_anahtar_ayarsizsa_dagitilmaz(istemci, tmp_path, monkeypatch):
    from app import config
    _imzali_paket(tmp_path)
    monkeypatch.setattr(config, "GUNCELLEME_ACIK_ANAHTAR", "")
    for yol in ("/guncelleme/son", "/guncelleme/indir"):
        r = istemci.get(yol)
        assert r.status_code == 503 and "anahtar" in r.json()["hata"]


def test_guncelleme_imzasiz_paket_dagitilmaz(istemci, tmp_path, monkeypatch):
    from app import config
    acik, _ = _imzali_paket(tmp_path)
    monkeypatch.setattr(config, "GUNCELLEME_ACIK_ANAHTAR", acik)
    yol = config.GUNCELLEME_KLASORU / "surum.json"
    b = json.loads(yol.read_text(encoding="utf-8"))
    del b["imza"]
    yol.write_text(json.dumps(b), encoding="utf-8")
    for u in ("/guncelleme/son", "/guncelleme/indir"):
        r = istemci.get(u)
        assert r.status_code == 503 and "imzasız" in r.json()["hata"]


def test_guncelleme_degistirilmis_dosya_ya_da_sahte_imza_dagitilmaz(istemci, tmp_path, monkeypatch):
    import guncelleme_imzala
    from app import config
    acik, _ = _imzali_paket(tmp_path)
    monkeypatch.setattr(config, "GUNCELLEME_ACIK_ANAHTAR", acik)
    kurulum = config.GUNCELLEME_KLASORU / "SoyluUretim-1.1.0-kurulum.exe"
    kurulum.write_bytes(b"zararli-program")                       # dosya sonradan değiştirildi
    assert istemci.get("/guncelleme/indir").status_code == 503
    # Saldırgan kendi anahtarıyla yeniden imzalar: sunucudaki açık anahtar tutmaz.
    sahte = guncelleme_imzala.anahtar_uret(tmp_path / "sahte" / "ozel.key")
    guncelleme_imzala.imzala(tmp_path / "sahte" / "ozel.key", kurulum, "1.1.0")
    assert sahte != acik
    r = istemci.get("/guncelleme/indir")
    assert r.status_code == 503 and "imza geçersiz" in r.json()["hata"]


def test_guncelleme_surum_numarasi_degistirilemez(istemci, tmp_path, monkeypatch):
    """İmza sürümü de bağlar: surum.json'da sürüm elle değiştirilirse paket dağıtılmaz."""
    from app import config
    acik, _ = _imzali_paket(tmp_path)
    monkeypatch.setattr(config, "GUNCELLEME_ACIK_ANAHTAR", acik)
    yol = config.GUNCELLEME_KLASORU / "surum.json"
    b = json.loads(yol.read_text(encoding="utf-8"))
    b["surum"] = "9.9.9"
    yol.write_text(json.dumps(b), encoding="utf-8")
    r = istemci.get("/guncelleme/son")
    assert r.status_code == 503 and "imza geçersiz" in r.json()["hata"]


def test_guncelleme_gecersiz_acik_anahtar():
    from app.guncelleme_imza import dogrula
    assert not dogrula("bozuk!!", "1", "a.exe", "00", "AAAA")
    assert not dogrula("QUJD", "1", "a.exe", "00", "AAAA")       # 3 bayt: Ed25519 değil


def test_guncelleme_klasor_disina_cikamaz(istemci):
    from app import config
    klasor = config.GUNCELLEME_KLASORU
    klasor.mkdir()
    (klasor / "surum.json").write_text(json.dumps({"surum": "9", "dosya": "../gizli.txt"}), encoding="utf-8")
    assert istemci.get("/guncelleme/indir").status_code == 404


def test_amir_makine_ekler_duzeltir_siler(istemci, amir):
    import json as _json
    from app.db import vt
    yeni = {"makine_kodu": "Mk 200", "makine_turu": "PRES", "pres_turu": "Eksantrik", "tonaj": 200}
    assert istemci.post("/tanimlar/makine", json=yeni).status_code == 401
    r = istemci.post("/tanimlar/makine", headers=amir, json=yeni)
    assert r.status_code == 201, r.text
    mid = r.json()["id"]
    r = istemci.put(f"/tanimlar/makine/{mid}", headers=amir, json={"tonaj": 250})
    assert r.status_code == 200 and r.json()["tonaj"] == 250
    assert istemci.delete(f"/tanimlar/makine/{mid}", headers=amir).status_code == 204
    # Kullanılan makine silinemez (Mk 100'de kayıt var)
    r = istemci.delete("/tanimlar/makine/1", headers=amir)
    assert r.status_code in (400, 409) and "silinemez" in r.json()["hata"]
    with vt.islem() as db:
        g = db.sorgu("SELECT islem, kullanici_id, yeni_deger FROM TblIslemKaydi WHERE tablo = 'TblMakine' AND kayit_id = ? ORDER BY id", [mid])
        amir_id = db.tek("SELECT id FROM TblKullanici WHERE kullanici_adi = 'amir'")["id"]
    assert [x["islem"] for x in g] == ["EKLE", "DUZELT", "SIL"]
    assert all(x["kullanici_id"] == amir_id for x in g)
    assert _json.loads(g[1]["yeni_deger"]) == {"tonaj": 250}


def test_amir_butun_tanimlari_degistirir(istemci, amir):
    assert istemci.put("/tanimlar/parca/1", headers=amir, json={"ad": "x"}).status_code == 200
    m = {t["ad"]: t["yazabilen"] for t in istemci.get("/meta", headers=amir).json()["tanimlar"]}
    assert all(v == ["AMIR", "MUDUR"] for v in m.values()), m


def test_kayit_listesi_sadece_acik_isler(istemci, amir):
    assert _basla(istemci, sicil="00101", makine="Mk 170").status_code == 200
    acik = istemci.get("/kayitlar?acik=true", headers=amir).json()
    assert [k["sicil_no"] for k in acik] == ["00101"] and acik[0]["kapanis_zamani"] is None
    assert len(istemci.get("/kayitlar", headers=amir).json()) == 2


# ---------- Güvenlik taraması (16.12.2026) ----------

def test_pasif_kullanicinin_tokeni_hemen_gecersiz(istemci, mudur, amir):
    kid = istemci.get("/oturum/ben", headers=amir).json()["id"]
    assert istemci.put(f"/kullanicilar/{kid}", headers=mudur, json={"aktif": False}).status_code == 200
    assert istemci.get("/kayitlar", headers=amir).status_code == 401
    r = istemci.post("/kullanicilar", headers=amir,
                     json={"kullanici_adi": "x9", "ad_soyad": "X", "rol": "MUDUR", "sifre": "123456"})
    assert r.status_code == 401


def test_rolu_degisenin_eski_tokeni_gecmez(istemci, mudur, amir):
    kid = istemci.get("/oturum/ben", headers=amir).json()["id"]
    istemci.put(f"/kullanicilar/{kid}", headers=mudur, json={"rol": "MUDUR"})
    assert istemci.get("/kayitlar", headers=amir).status_code == 401


def test_cok_hatali_giris_kilitler(istemci):
    from app import guvenlik
    guvenlik._hatali.clear()
    try:
        for i in range(guvenlik.HATALI_SINIR):
            assert istemci.post("/oturum/giris", json={"kullanici_adi": "mudur", "sifre": f"y{i}"}).status_code == 401
        r = istemci.post("/oturum/giris", json={"kullanici_adi": "mudur", "sifre": "sifre123"})
        assert r.status_code == 429 and "5 dakika" in r.json()["hata"]
        # başka kullanıcı adı etkilenmez
        assert istemci.post("/oturum/giris", json={"kullanici_adi": "amir", "sifre": "sifre123"}).status_code == 200
    finally:
        guvenlik._hatali.clear()


def test_buyuk_sayi_ve_bozuk_deger_sunucuyu_dusurmez(istemci, amir):
    for v in [10**30, -10**30, 1.5, [1], {"a": 1}]:
        r = istemci.put("/kayitlar/1", headers=amir, json={"adet": v})
        assert r.status_code == 400, (v, r.text)
    assert istemci.put("/tanimlar/musteri/1", headers=amir, json={"ad": {"a": 1}}).status_code == 400


def test_acik_is_onaylanmaz_ve_kapanmis_is_yeniden_acilmaz(istemci, amir):
    assert _basla(istemci, sicil="00101", makine="Mk 170").status_code == 200
    acik = istemci.get("/kayitlar?acik=true", headers=amir).json()[0]
    r = istemci.post(f"/kayitlar/{acik['id']}/onayla", headers=amir)
    assert r.status_code == 400 and "açık iş onaylanamaz" in r.json()["hata"]
    r = istemci.post("/kayitlar/onayla", headers=amir, json={"idler": [1, acik["id"]]})
    assert r.status_code == 400
    assert istemci.get("/kayitlar/1", headers=amir).json()["onay_durumu"] == "BEKLIYOR"  # hepsi geri alındı
    r = istemci.put("/kayitlar/1", headers=amir, json={"kapanis_zamani": None})
    assert r.status_code == 400 and "silinemez" in r.json()["hata"]


def test_bos_kullanici_adi_eklenmez(istemci, mudur):
    r = istemci.post("/kullanicilar", headers=mudur,
                     json={"kullanici_adi": "  ", "ad_soyad": "", "rol": "AMIR", "sifre": "123456"})
    assert r.status_code == 400


def test_guvenlik_basliklari(istemci, amir):
    h = istemci.get("/").headers
    assert h["X-Content-Type-Options"] == "nosniff" and h["X-Frame-Options"] == "DENY"
    assert "script-src 'self'" in h["Content-Security-Policy"]
    assert istemci.get("/kayitlar", headers=amir).headers["Cache-Control"] == "no-store"
    assert "Content-Security-Policy" not in istemci.get("/docs").headers   # Swagger sayfası bozulmasın


def test_mssql_ayni_makineye_eszamanli_baslatma_kilitlenir():
    """SQL Server'da makine satırı UPDLOCK ile okunur (yarış durumunda iki açık iş olmasın)."""
    from app import kayit_servisi as ks

    class Sahte:
        lehce = "mssql"
        def __init__(self): self.sorgular = []
        def tek(self, sql, p=()):
            self.sorgular.append(sql)
            if "FROM TblIsci " in sql:
                return {"id": 1, "SicilNo": "00101", "ad": "x", "operator_turu": "PRES", "aktif": 1}
            return None
    db = Sahte()
    try:
        ks.is_baslat(db, "00101", {"makine_kodu": "Mk 100"})
    except Exception:
        pass   # makine bulunamadı: sadece sorguya bakıyoruz
    assert any("FROM TblMakine WITH (UPDLOCK, HOLDLOCK)" in q for q in db.sorgular)


def test_cok_buyuk_istek_reddedilir(istemci, amir):
    r = istemci.post("/oturum/giris", content=b'{"kullanici_adi":"' + b"a" * 2_000_000 + b'","sifre":"x"}',
                     headers={"Content-Type": "application/json"})
    assert r.status_code == 413
    assert istemci.post("/kayitlar/onayla", headers=amir, json={"idler": list(range(1, 6000))}).status_code == 422


def test_ileri_tarihli_saat_girilemez(istemci, amir):
    r = istemci.put("/kayitlar/1", headers=amir, json={"kapanis_zamani": "2099-01-01T00:00"})
    assert r.status_code == 400 and "ileri bir zaman" in r.json()["hata"]


def test_olmayan_kullanici_da_sifre_ozeti_hesaplar(monkeypatch):
    from app import guvenlik
    cagri = []
    asil = guvenlik.hashlib.pbkdf2_hmac
    monkeypatch.setattr(guvenlik.hashlib, "pbkdf2_hmac", lambda *a: cagri.append(1) or asil(*a))
    assert guvenlik.sifre_dogru("x", None) is False and cagri   # süre farkından kullanıcı adı anlaşılmasın


def test_kayit_listesi_sinirlari(istemci, amir):
    assert istemci.get("/kayitlar", headers=amir, params={"sonra_id": -10**20}).status_code == 422
    assert istemci.get("/kayitlar", headers=amir, params={"adet": -1}).status_code == 422   # sınırsız liste olmasın
    assert istemci.get(f"/kayitlar/{10**20}", headers=amir).status_code in (400, 404, 422)
    assert istemci.get(f"/tanimlar/makine/{10**20}", headers=amir).status_code in (400, 404, 422)


def test_kayit_listesinde_usta_bilgisi(istemci, amir):
    """Bugün ekranındaki 'en az 2 usta' uyarısı için açık işlerde işçinin usta olup olmadığı gelir.
    Usta sadece işaretli bir işçidir: başlatma/kapatma engellenmez."""
    assert _basla(istemci, sicil="00101", makine="Mk 170").status_code == 200   # usta
    assert _basla(istemci, sicil="00123", makine="Mk 100").status_code == 200   # usta değil
    acik = {k["sicil_no"]: k["isci_usta"] for k in istemci.get("/kayitlar?acik=true", headers=amir).json()}
    assert acik == {"00101": 1, "00123": 0}



# ---------- Güvenlik düzeltmeleri, 2. tur (17.12.2026) ----------

def test_kilit_takip_listesi_dolunca_kilit_silinmez(monkeypatch):
    from app import guvenlik
    guvenlik._hatali.clear()
    monkeypatch.setattr(guvenlik, "TAKIP_SINIRI", 50)
    try:
        for i in range(guvenlik.HATALI_SINIR):
            guvenlik.hatali_giris("10.0.0.5", "mudur")
        assert guvenlik.giris_kilitli_mi("10.0.0.5", "mudur")
        for i in range(500):   # saldırgan listeyi farklı kullanıcı adlarıyla doldurmaya çalışır
            guvenlik.hatali_giris("10.0.0.9", f"sahte{i}")
        assert guvenlik.giris_kilitli_mi("10.0.0.5", "mudur"), "kilit silinmemeli"
        assert len(guvenlik._hatali) <= 51   # bellek yine sınırlı
    finally:
        guvenlik._hatali.clear()


def test_kilit_suresi_dolan_kayit_temizlenir(monkeypatch):
    from app import guvenlik
    guvenlik._hatali.clear()
    monkeypatch.setattr(guvenlik, "TAKIP_SINIRI", 5)
    eski = guvenlik.time.time() - guvenlik.KILIT_SANIYE - 1
    guvenlik._hatali[("1.1.1.1", "x")] = [eski] * guvenlik.HATALI_SINIR   # süresi dolmuş kilit
    for i in range(10):
        guvenlik.hatali_giris("2.2.2.2", f"k{i}")
    assert ("1.1.1.1", "x") not in guvenlik._hatali
    guvenlik._hatali.clear()


def test_sifre_degisince_eski_oturumlar_kapanir(istemci):
    eski1 = _token(istemci, "amir")
    eski2 = _token(istemci, "amir")          # başka bilgisayardaki oturum
    r = istemci.post("/oturum/sifre", headers=eski1, json={"eski": "sifre123", "yeni": "yeniSifre9"})
    assert r.status_code == 200
    yeni = {"Authorization": f"Bearer {r.json()['token']}"}
    assert istemci.get("/kayitlar", headers=eski1).status_code == 401
    assert istemci.get("/kayitlar", headers=eski2).status_code == 401
    assert istemci.get("/kayitlar", headers=yeni).status_code == 200     # değiştiren devam eder
    r = istemci.post("/oturum/giris", json={"kullanici_adi": "amir", "sifre": "yeniSifre9"})
    assert r.status_code == 200


def test_mudur_sifre_sifirlayinca_kullanicinin_oturumu_kapanir(istemci, mudur, amir):
    kid = istemci.get("/oturum/ben", headers=amir).json()["id"]
    assert istemci.put(f"/kullanicilar/{kid}", headers=mudur, json={"sifre": "baskaSifre1"}).status_code == 200
    assert istemci.get("/kayitlar", headers=amir).status_code == 401


def test_parca_parca_buyuk_istek_reddedilir(istemci):
    def parcalar():   # Content-Length yok: chunked
        for _ in range(30):
            yield b"a" * 100_000
    r = istemci.post("/oturum/giris", content=parcalar(), headers={"Content-Type": "application/json"})
    assert r.status_code == 413 and r.json()["hata"] == "İstek çok büyük."
    r = istemci.post("/basla", content=parcalar(), headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert r.status_code == 413
    def kucuk():
        yield b'{"kullanici_adi": "mudur",'
        yield b' "sifre": "sifre123"}'
    assert istemci.post("/oturum/giris", content=kucuk(), headers={"Content-Type": "application/json"}).status_code == 200


def test_api_belgesi_uretimde_kapali():
    """Ayar verilmezse /docs, /redoc ve /openapi.json kapalıdır."""
    import os, subprocess, sys
    ortam = {k: v for k, v in os.environ.items() if k != "SOYLU_BELGELER"}
    ortam["SOYLU_AYARLAR"] = "olmayan.ini"
    kod = ("from fastapi.testclient import TestClient; from app.main import app; c = TestClient(app); "
           "print([c.get(y).status_code for y in ('/docs', '/redoc', '/openapi.json')])")
    cikti = subprocess.run([sys.executable, "-c", kod], cwd=BACKEND, env=ortam, capture_output=True, text=True, timeout=60)
    assert cikti.stdout.strip() == "[404, 404, 404]", cikti.stderr[-500:]


# ---------- Makine iş yükü ----------

def test_ay_haftalari_persembe_kurali():
    from app.makine_is_yuku import ay_haftalari
    ar = ay_haftalari("2026-12")
    assert [h["hafta"] for h in ar] == ["H49", "H50", "H51", "H52", "H53"]
    assert ar[0]["bas"] == "2026-11-30" and ar[-1]["bit"] == "2027-01-03"
    assert [h["hafta"] for h in ay_haftalari("2027-01")] == ["H1", "H2", "H3", "H4"]   # 28 Ara–3 Oca haftası Aralık'ta
    assert ay_haftalari("2026-01")[0]["bas"] == "2025-12-29"                          # yıl başı: H1 Ocak'a sayılır


def test_makine_is_yuku_makine_bazinda(istemci, amir):
    mk = next(m for m in istemci.get("/tanimlar/makine", headers=amir).json() if m["makine_kodu"] == "Mk 100")
    assert istemci.put(f"/tanimlar/makine/{mk['id']}", headers=amir, json={"kapasite": 40}).status_code == 200
    v = istemci.get("/rapor/makine-is-yuku", params={"ay": "2026-12"}, headers=amir).json()
    assert [h["hafta"] for h in v["haftalar"]] == ["H49", "H50", "H51", "H52", "H53"]
    m = {x["makine_kodu"]: x for x in v["makineler"]}
    assert set(m) == {"Mk 100", "Mk 170", "Mk 300"}                       # her makine ayrı tablo
    assert [p["kod"] for p in m["Mk 170"]["parcalar"]] == ["P-1001", "P-1002"]   # bastığı referanslar (kayıt yok)
    assert [p["kod"] for p in m["Mk 300"]["parcalar"]] == ["C-2001"]
    p = m["Mk 100"]["parcalar"][0]
    assert p["kod"] == "P-1001" and p["ad"] == "Braket" and p["siparis"] == 5000
    assert p["haftalar"]["H51"] == {"adet": 1200, "saat": 8.03}           # 07:02–15:04
    assert p["haftalar"]["H50"] == {"adet": 0, "saat": 0.0} and p["adet"] == 1200
    t = m["Mk 100"]["toplam"]
    assert m["Mk 100"]["haftalik_kapasite"] == 40 and m["Mk 100"]["aylik_kapasite"] == 200
    assert t["haftalar"]["H51"]["doluluk"] == 20.1 and t["doluluk"] == 4.0
    assert m["Mk 170"]["toplam"]["doluluk"] is None                        # kapasite girilmemiş
    # müşteri filtresi için: parçayı sipariş eden müşteriler (iş kaydında müşteri yok)
    assert [x["ad"] for x in v["musteriler"]] == ["Örnek Otomotiv"]
    assert p["musteriler"] == [v["musteriler"][0]["id"]]
    assert m["Mk 300"]["parcalar"][0]["musteriler"] == []                 # siparişi olmayan parça


def test_makine_is_yuku_acik_is_ve_baska_ay_sayilmaz(istemci, amir):
    istemci.post("/basla", data={"sicil": "00101", "makine_kodu": "Mk 170"})   # açık iş: saat/adet yok
    v = istemci.get("/rapor/makine-is-yuku", params={"ay": "2026-11"}, headers=amir).json()
    assert all(p["adet"] == 0 for m in v["makineler"] for p in m["parcalar"])


def test_makine_is_yuku_ay_listesi(istemci):
    import datetime as dt
    from app import makine_is_yuku as mi
    from app.db import vt
    with vt.islem() as db:
        a = mi.aylar(db, bugun=dt.date(2026, 12, 17))
    assert a[0] == "2027-02" and a[-1] == "2026-01" and len(a) == 14    # 12 ay geri, 2 ay ileri
    assert a == sorted(a, reverse=True) and "2026-12" in a
    assert mi._ay_kaydir("2026-12", 1) == "2027-01" and mi._ay_kaydir("2026-01", -1) == "2025-12"


def test_makine_is_yuku_yetki_ve_girdi(istemci, amir, mudur):
    assert istemci.get("/rapor/makine-is-yuku", params={"ay": "2026-12"}).status_code == 401
    assert istemci.get("/rapor/makine-is-yuku", params={"ay": "2026-12"}, headers=mudur).status_code == 200
    for kotu in ["2026-13", "2026-1", "26-12", "2026-12; DROP TABLE x", "1500-01"]:
        r = istemci.get("/rapor/makine-is-yuku", params={"ay": kotu}, headers=amir)
        assert r.status_code == 400, kotu


def test_makine_is_yuku_ay_araligi(istemci, amir):
    v = istemci.get("/rapor/makine-is-yuku", params={"ay": "2026-10", "bitis": "2026-12"}, headers=amir).json()
    assert v["aylar"] == ["2026-10", "2026-11", "2026-12"] and v["ay"] == "2026-10" and v["bitis"] == "2026-12"
    assert [h["hafta"] for h in v["haftalar"]][0] == "H40" and [h["hafta"] for h in v["haftalar"]][-1] == "H53"
    assert len(v["haftalar"]) == 14 and {h["ay"] for h in v["haftalar"]} == set(v["aylar"])   # art arda, tekrarsız
    assert v["bas"] == "2026-09-28" and v["bit"] == "2027-01-03"
    mk = next(m for m in istemci.get("/tanimlar/makine", headers=amir).json() if m["makine_kodu"] == "Mk 100")
    istemci.put(f"/tanimlar/makine/{mk['id']}", headers=amir, json={"kapasite": 40})
    v = istemci.get("/rapor/makine-is-yuku", params={"ay": "2026-10", "bitis": "2026-12"}, headers=amir).json()
    m = next(m for m in v["makineler"] if m["makine_kodu"] == "Mk 100")
    assert m["aylik_kapasite"] == 40 * 14 and m["toplam"]["saat"] == 8.03
    assert istemci.get("/rapor/makine-is-yuku", params={"ay": "2026-01", "bitis": "2026-12"}, headers=amir).status_code == 400
    assert istemci.get("/rapor/makine-is-yuku", params={"ay": "2026-10", "bitis": "x"}, headers=amir).status_code == 400


def test_kalip_ayni_anda_tek_makineye_takili(istemci, mudur, amir):
    """Kalıp birden çok prese tanımlı olabilir ama tek makineye takılıdır; başka prese takılınca öncekinden düşer."""
    from app.db import vt
    takili = lambda: {t["kalip"]: t["pres"] for t in istemci.get("/tanimlar/kalip-takili", headers=amir).json()}
    assert takili() == {"K-001": "Mk 100", "K-002": "Mk 170"}
    u = "/tanimlar/kalip/1/takili"
    assert istemci.put(u, json={"pres_id": 2}).status_code == 401
    r = istemci.put(u, headers=amir, json={"pres_id": 3})                     # Mk 300 CNC
    assert r.status_code == 400 and "CNC" in r.json()["hata"]
    istemci.post("/tanimlar/makine", headers=mudur, json={"makine_kodu": "Mk 400", "makine_turu": "PRES",
                                                          "pres_turu": "Hidrolik", "tonaj": 200})
    mk400 = next(m["id"] for m in istemci.get("/tanimlar/makine", headers=amir).json() if m["makine_kodu"] == "Mk 400")
    r = istemci.put(u, headers=amir, json={"pres_id": mk400})                 # K-001 Mk 400'e tanımlı değil
    assert r.status_code == 400 and "tanımlı değil" in r.json()["hata"]
    assert istemci.put("/tanimlar/kalip/999/takili", headers=amir, json={"pres_id": 1}).status_code == 404
    assert takili()["K-001"] == "Mk 100"

    # Önceki makinede bu kalıbın açık işi varsa taşınamaz
    with vt.islem() as db:
        db.calistir("INSERT INTO TblIsciVardiyaKayit (sicil_no, vardiya_tarih, giris_zamani, makine_kodu, parca_kodu) "
                    "VALUES ('00101', '2026-12-17', '2026-12-17 07:00:00', 'Mk 100', 'P-1001')")
        acik_id = db.tek("SELECT MAX(id) AS id FROM TblIsciVardiyaKayit")["id"]
    r = istemci.put(u, headers=amir, json={"pres_id": 2})
    assert r.status_code == 409 and "açık bir işte" in r.json()["hata"]
    assert istemci.put(u, headers=amir, json={"pres_id": None}).status_code == 409   # sökülemez de
    with vt.islem() as db:
        db.calistir("UPDATE TblIsciVardiyaKayit SET kapanis_zamani = '2026-12-17 09:00:00', adet = 10 WHERE id = ?", [acik_id])

    r = istemci.put(u, headers=amir, json={"pres_id": 2})                     # Mk 170'e tak → Mk 100'den düşer
    assert r.status_code == 200 and r.json()["pres"] == "Mk 170"
    assert takili() == {"K-001": "Mk 170", "K-002": "Mk 170"}
    with vt.islem() as db:
        assert db.tek("SELECT COUNT(*) AS n FROM TblKalipTakili WHERE kalip_id = 1")["n"] == 1
        g = db.tek("SELECT * FROM TblIslemKaydi WHERE tablo = 'TblKalipTakili' ORDER BY id DESC LIMIT 1")
    assert g["islem"] == "DUZELT" and "Mk 100" in g["eski_deger"] and "Mk 170" in g["yeni_deger"]
    # Veritabanı da izin vermez: ikinci satır ya da tanımsız pres
    import pytest
    with pytest.raises(Exception):
        with vt.islem() as db:
            db.calistir("INSERT INTO TblKalipTakili (kalip_id, pres_id) VALUES (1, 1)")
    with pytest.raises(Exception):
        with vt.islem() as db:
            db.calistir("INSERT INTO TblKalipTakili (kalip_id, pres_id) VALUES (3, 1)")
    assert istemci.put(u, headers=amir, json={"pres_id": None}).json()["pres"] is None    # sök
    assert "K-001" not in takili()
    # Kalıp takılıyken o presin tanımı silinemez; söküldükten sonra silinebilir
    istemci.put(u, headers=amir, json={"pres_id": 1})
    bag = next(b["id"] for b in istemci.get("/tanimlar/kalip_pres", headers=amir).json() if b["kalip_id"] == 1 and b["pres_id"] == 1)
    assert istemci.delete(f"/tanimlar/kalip_pres/{bag}", headers=mudur).status_code == 400
    assert takili()["K-001"] == "Mk 100"
    istemci.put(u, headers=amir, json={"pres_id": None})
    assert istemci.delete(f"/tanimlar/kalip_pres/{bag}", headers=mudur).status_code == 204
