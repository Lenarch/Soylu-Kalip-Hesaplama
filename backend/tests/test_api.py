import datetime as dt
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
    """Fabrikanın kararı: amir müdürün yaptığı her şeyi yapar; kullanıcı ve rolleri sadece müdür yönetir."""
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
        k = db.tek("SELECT * FROM TblIslemKaydi WHERE tablo = 'TblSiparis' " + db.sinir("ORDER BY id DESC", 1))
    assert k["islem"] == "EKLE" and "PO-5501" in k["yeni_deger"] and "tekrar_kaynagi" in k["yeni_deger"]


def test_islem_kaydi_yaziliyor(istemci, mudur):
    istemci.post("/tanimlar/musteri", headers=mudur, json={"ad": "Yeni Müşteri"})
    from app.db import vt
    with vt.islem() as db:
        son = db.tek("SELECT * FROM TblIslemKaydi " + db.sinir("ORDER BY id DESC", 1))
    assert son["tablo"] == "TblMusteri" and son["islem"] == "EKLE" and son["kullanici_id"] == 1


# ---------- Atama ----------

def test_atama_pres_ve_cnc(istemci, amir):
    r = istemci.post("/atama", headers=amir, json={"tarih": "2026-12-20", "vardiya_id": 1, "isci_id": 1,
                                                    "makine_id": 2})
    assert r.status_code == 201, r.text
    assert r.json()["makine_kodu"] == "Mk 170"
    assert len(istemci.get("/atama?tarih=2026-12-20", headers=amir).json()) == 1


def test_atama_yetkisiz_pres(istemci, amir):
    # Burak'ın (id 2) Mk 170 yetkisi yok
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
    assert "Burak" in r.text and "İşe başla" in r.text and 'action="/basla"' in r.text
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
    assert r.status_code == 200 and "İşin kapatıldı" in r.text and "800 parça" in r.text
    k = istemci.get("/kayitlar/2", headers=amir).json()
    assert k["adet"] == 800 and k["toplam_durus"] == 45 and k["onay_durumu"] == "BEKLIYOR"
    assert k["kapanis_zamani"] >= k["giris_zamani"] and k["isci_ad"] == "Burak"
    assert 'action="/basla"' in istemci.get("/form?sicil=00123").text  # iş kapandı, yeniden başlayabilir


def test_acik_is_varken_yeniden_baslanamaz(istemci):
    assert _basla(istemci).status_code == 200
    r = _basla(istemci, makine="Mk 170")
    assert r.status_code == 400 and "Açık bir işin var" in r.text


def test_makinede_acik_is_varken_baskasi_baslayamaz(istemci, burak_mk170):
    assert _basla(istemci, sicil="00123", makine="Mk 170").status_code == 200
    r = _basla(istemci, sicil="00101", makine="Mk 170")
    assert r.status_code == 400 and "Mk 170 makinesinde Burak adına açık bir iş var" in r.text
    assert _kapat(istemci, sicil="00123", parca_kodu="P-1002").status_code == 200
    assert _basla(istemci, sicil="00101", makine="Mk 170").status_code == 200  # iş kapanınca açılır


def test_makinede_kural_kapatilinca_iki_isci_calisir(istemci, mudur, amir, burak_mk170):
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


def test_amir_makinede_tek_is_ayarini_degistirir(istemci, amir, burak_mk170):
    import json as _json
    assert istemci.put("/tanimlar/makine/2/tek-acik-is", json={"tek_acik_is": False}).status_code == 401
    r = istemci.put("/tanimlar/makine/2/tek-acik-is", headers=amir, json={"tek_acik_is": False})
    assert r.status_code == 200 and r.json() == {"id": 2, "makine_kodu": "Mk 170", "tek_acik_is": 0}
    assert istemci.put("/tanimlar/makine/999/tek-acik-is", headers=amir, json={"tek_acik_is": True}).status_code == 404
    assert _basla(istemci, sicil="00123", makine="Mk 170").status_code == 200
    assert _basla(istemci, sicil="00101", makine="Mk 170").status_code == 200
    from app.db import vt
    with vt.islem() as db:
        g = db.tek("SELECT * FROM TblIslemKaydi WHERE tablo = 'TblMakine' " + db.sinir("ORDER BY id DESC", 1))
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
        son = db.sorgu("SELECT * FROM TblIslemKaydi " + db.sinir("ORDER BY id DESC", 2))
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
    assert json.loads(gecmis[2]["eski_deger"])["onay_durumu"] == "ONAYLANDI"        # düzeltme onayı kaldırdı: geçmişte görünür
    assert json.loads(gecmis[2]["yeni_deger"])["onay_durumu"] == "DUZELTILDI"


def test_ozet(istemci, amir):
    o = istemci.get("/kayitlar/ozet?tarih=2026-12-14", headers=amir).json()
    assert o == {"kayit": 1, "onay_bekleyen": 1, "toplam_adet": 1200, "toplam_durus": 35}


def test_ozet_acik_isi_onay_bekleyen_saymaz(istemci, amir):
    _basla(istemci)                                     # açık iş onaylanamaz; kapanınca onay bekler
    acik = istemci.get("/kayitlar?acik=true", headers=amir).json()[0]
    o = istemci.get(f"/kayitlar/ozet?tarih={acik['vardiya_tarih']}", headers=amir).json()
    assert o["kayit"] == 1 and o["onay_bekleyen"] == 0


def test_sonra_id_ile_yeni_kayitlar(istemci, amir):
    _basla(istemci)
    yeni = istemci.get("/kayitlar?sonra_id=1", headers=amir).json()
    assert len(yeni) == 1 and yeni[0]["id"] == 2


# ---------- Raporlar ----------

def test_rapor_durus(istemci, amir):
    r = istemci.get("/rapor/durus?bas=2026-12-01&bit=2026-12-31", headers=amir).json()
    assert r["makineler"][0]["makine_kodu"] == "Mk 100"
    assert r["sebepler"][0] == {"ad": "pres_arizasi", "etiket": "Pres arızası", "kaynak": "MAKINE", "dakika": 25}


def test_rapor_uretim_ve_isci(istemci, amir):
    u = istemci.get("/rapor/uretim?bas=2026-12-01&bit=2026-12-31", headers=amir).json()
    assert u[0]["parca_ad"] == "Braket" and u[0]["adet"] == 1200
    i = istemci.get("/rapor/isci?bas=2026-12-01&bit=2026-12-31", headers=amir).json()
    assert i[0]["ad"] == "Burak"


def test_rapor_bakim(istemci, amir):
    r = istemci.get("/rapor/bakim?gun=3650", headers=amir).json()
    assert {m["makine_kodu"] for m in r} == {"Mk 100", "Mk 170", "Mk 300"}
    assert r == sorted(r, key=lambda m: m["kalan_gun"])


# ---------- Meta ve güncelleme ----------

def test_meta(istemci, amir):
    istemci.headers.update(amir)
    m = istemci.get("/meta").json()
    assert len(m["durus_sebepleri"]) == 13  # 12 sebep + Diğer
    makine = next(t for t in m["tanimlar"] if t["ad"] == "makine")
    assert makine["alanlar"][0]["ad"] == "makine_kodu"


def test_amir_makine_ekler_duzeltir_silme_mudurde(istemci, amir, mudur):
    """Fabrikanın kararı: amir makine ekler ve düzeltir; silme yalnız müdürde."""
    import json as _json
    from app.db import vt
    yeni = {"makine_kodu": "Mk 200", "makine_turu": "PRES", "pres_turu": "Eksantrik", "tonaj": 200}
    assert istemci.post("/tanimlar/makine", json=yeni).status_code == 401
    r = istemci.post("/tanimlar/makine", headers=amir, json=yeni)
    assert r.status_code == 201, r.text
    mid = r.json()["id"]
    r = istemci.put(f"/tanimlar/makine/{mid}", headers=amir, json={"tonaj": 250})
    assert r.status_code == 200 and r.json()["tonaj"] == 250
    r = istemci.delete(f"/tanimlar/makine/{mid}", headers=amir)
    assert r.status_code == 403 and "yetkiniz yok" in r.json()["hata"]
    assert istemci.delete(f"/tanimlar/makine/{mid}", headers=mudur).status_code == 204
    # Kullanılan makine silinemez (Mk 100'de kayıt var)
    r = istemci.delete("/tanimlar/makine/1", headers=mudur)
    assert r.status_code in (400, 409) and "silinemez" in r.json()["hata"]
    with vt.islem() as db:
        g = db.sorgu("SELECT islem, kullanici_id, yeni_deger FROM TblIslemKaydi WHERE tablo = 'TblMakine' AND kayit_id = ? ORDER BY id", [mid])
        amir_id = db.tek("SELECT id FROM TblKullanici WHERE kullanici_adi = 'amir'")["id"]
        mudur_id = db.tek("SELECT id FROM TblKullanici WHERE kullanici_adi = 'mudur'")["id"]
    assert [x["islem"] for x in g] == ["EKLE", "DUZELT", "SIL"]
    assert [x["kullanici_id"] for x in g] == [amir_id, amir_id, mudur_id]
    assert _json.loads(g[1]["yeni_deger"]) == {"tonaj": 250}


def test_amir_butun_tanimlari_degistirir(istemci, amir):
    assert istemci.put("/tanimlar/parca/1", headers=amir, json={"ad": "x"}).status_code == 200
    m = {t["ad"]: t["yazabilen"] for t in istemci.get("/meta", headers=amir).json()["tanimlar"]}
    assert all(v == ["AMIR", "MUDUR"] for v in m.values()), m
    sil = {t["ad"]: t["silebilen"] for t in istemci.get("/meta", headers=amir).json()["tanimlar"]}
    assert sil.pop("makine") == ["MUDUR"] and all(v == ["AMIR", "MUDUR"] for v in sil.values()), sil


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


def test_mssql_ayni_makineye_eszamanli_baslatma_kilitlenir():
    """SQL Server'da makine satırı, açık iş denetiminden ÖNCE UPDLOCK ile kilitlenir (yarışta iki açık iş olmasın)."""
    from app import kayit_servisi as ks
    from app.db import Islem

    class Sahte:
        lehce = "mssql"
        def __init__(self): self.sorgular = []
        satir_kilidi = Islem.satir_kilidi      # gerçek kilit sorgusu denetlenir
        def yazma_kilidi(self): pass   # SQL Server'da kilit sorgunun kendi ipucunda
        def sorgu(self, sql, p=()): return []
        def tek(self, sql, p=()):
            self.sorgular.append(sql)
            if "FROM TblIsci " in sql:
                return {"id": 1, "SicilNo": "00101", "ad": "x", "operator_turu": "PRES", "aktif": 1}
            if "FROM TblMakine " in sql:
                return {"id": 7, "makine_kodu": "Mk 100", "makine_turu": "CNC", "tek_acik_is": 1}
            return None
    db = Sahte()
    try:
        ks.is_baslat(db, "00101", {"makine_kodu": "Mk 100"})
    except Exception:
        pass   # sahte bağlantı kayıt ekleyemez: sadece sorguların sırasına bakıyoruz
    kilit = next(i for i, q in enumerate(db.sorgular) if "FROM TblMakine WITH (UPDLOCK" in q)
    denetim = next(i for i, q in enumerate(db.sorgular) if "k.makine_kodu = ? AND k.kapanis_zamani IS NULL" in q)
    assert kilit < denetim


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


def test_api_belgesi_uretimde_kapali():
    """Ayar verilmezse /docs, /redoc ve /openapi.json kapalıdır."""
    import os, subprocess, sys
    ortam = {k: v for k, v in os.environ.items() if k != "SOYLU_BELGELER"}
    ortam["SOYLU_AYARLAR"] = "olmayan.ini"
    kod = ("from fastapi.testclient import TestClient; from app.main import app; c = TestClient(app, client=('127.0.0.1', 1)); "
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


def test_makine_is_yuku_toplami_kayitlarin_tek_tek_toplamidir(istemci, amir):
    """Toplamayı veritabanı yapar. Beklenen değer burada kayıtlardan ayrıca hesaplanır: hafta sınırı, yıl sonu, farklı
    harfle yazılmış kod, parçasız ve otomatik kapanan kayıt, gece yarısını geçen iş."""
    import datetime as dt
    import random
    from app.db import vt
    r, beklenen = random.Random(7), {}
    # SQLite'ta yabancı anahtar büyük/küçük harfe bakar; farklı yazım yalnız SQL Server'da olabilir
    yazim = lambda kod: kod if vt.lehce == "sqlite" else r.choice([kod, kod.lower()])
    with vt.islem() as db:
        db.calistir("DELETE FROM TblIsciVardiyaKayit")
        for i in range(400):
            gun = dt.date(2026, 11, 25) + dt.timedelta(days=r.randrange(45))
            giris = dt.datetime.combine(gun, dt.time(r.randrange(24), r.randrange(60), r.randrange(60)))
            sn, adet = r.choice([0, 18, 54, 450, r.randrange(1, 90000)]), r.choice([0, 1, r.randrange(9999)])
            makine, parca = r.choice([("Mk 100", "P-1001"), ("Mk 170", "P-1001"), ("Mk 170", "P-1002"), ("Mk 300", "C-2001")])
            oto = r.random() < .1
            db.ekle("TblIsciVardiyaKayit", {"sicil_no": "00101", "vardiya_tarih": gun.isoformat(), "giris_zamani": giris.isoformat(sep=" "),
                    "kapanis_zamani": (giris + dt.timedelta(seconds=sn)).isoformat(sep=" "), "adet": adet, "otomatik_kapandi": int(oto),
                    "makine_kodu": yazim(makine), "parca_kodu": None if oto else yazim(parca)})
            if not oto and "2026-11-30" <= gun.isoformat() <= "2027-01-03":
                a = beklenen.setdefault((makine, parca), {}).setdefault(f"H{gun.isocalendar()[1]}", [0, 0])
                a[0] += adet
                a[1] += sn
    al = lambda **p: istemci.get("/rapor/makine-is-yuku", params={"ay": "2026-12", **p}, headers=amir).json()
    v, isli = al(), al(yalniz_isli=True)
    gelen = {(m["makine_kodu"], p["kod"]): p for m in v["makineler"] for p in m["parcalar"]}
    for anahtar, p in gelen.items():
        b = beklenen.get(anahtar, {})
        assert p["adet"] == sum(x[0] for x in b.values()) and p["saat"] == round(sum(x[1] for x in b.values()) / 3600, 2)
        for hf, x in p["haftalar"].items():
            assert [x["adet"], x["saat"]] == [b.get(hf, [0, 0])[0], round(b.get(hf, [0, 0])[1] / 3600, 2)], (anahtar, hf)
    assert set(beklenen) <= set(gelen)
    for tam, az in zip(v["makineler"], isli["makineler"]):        # kısa liste: aynı satırlar, aynı toplamlar
        assert az["parcalar"] == [p for p in tam["parcalar"] if (tam["makine_kodu"], p["kod"]) in beklenen]
        assert {**az, "parcalar": 0} == {**tam, "parcalar": 0} and az["parca_sayisi"] == len(tam["parcalar"])
        assert al(makine=tam["makine_kodu"])["makineler"] == [tam]
    assert istemci.get("/rapor/makine-is-yuku", params={"ay": "2026-12", "makine": "yok"}, headers=amir).status_code == 400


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
    assert r.json()["sokulen"] == "K-002"                                     # Mk 170'teki eski kalıp söküldü: preste tek kalıp
    assert takili() == {"K-001": "Mk 170"}
    with vt.islem() as db:
        assert db.tek("SELECT COUNT(*) AS n FROM TblKalipTakili WHERE kalip_id = 1")["n"] == 1
        g = db.tek("SELECT * FROM TblIslemKaydi WHERE tablo = 'TblKalipTakili' AND islem = 'DUZELT' " + db.sinir("ORDER BY id DESC", 1))
        s = db.tek("SELECT * FROM TblIslemKaydi WHERE tablo = 'TblKalipTakili' AND islem = 'SIL'")
    assert s["kayit_id"] == 2 and "K-002" in s["eski_deger"]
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
    sil = istemci.delete(f"/tanimlar/kalip_pres/{bag}", headers=mudur)
    assert sil.status_code == 400 and "takılı" in sil.json()["hata"] and "sök" in sil.json()["hata"]   # genel mesaj değil
    degis = istemci.put(f"/tanimlar/kalip_pres/{bag}", headers=mudur, json={"pres_id": 2})
    assert degis.status_code == 400 and "takılı" in degis.json()["hata"]
    assert takili()["K-001"] == "Mk 100"
    istemci.put(u, headers=amir, json={"pres_id": None})
    assert istemci.delete(f"/tanimlar/kalip_pres/{bag}", headers=mudur).status_code == 204


def test_siparis_teslim_tarihi_siparisten_once_olamaz(istemci, amir):
    """Debug turu: elle eklenen/düzeltilen siparişte teslim tarihi sipariş tarihinden önce girilebiliyordu."""
    g = {"siparis_no": "T-1", "musteri_id": 1, "parca_id": 1, "miktar": 5, "siparis_tarihi": "2026-12-10"}
    r = istemci.post("/siparis", json={**g, "teslim_tarihi": "2026-12-01"}, headers=amir)
    assert r.status_code == 400 and "Teslim tarihi" in r.json()["hata"]
    r = istemci.post("/siparis", json={**g, "teslim_tarihi": "2026-12-10"}, headers=amir)
    assert r.status_code == 201
    sid = r.json()["id"]
    assert istemci.put(f"/siparis/{sid}", json={"siparis_tarihi": "2026-12-20"}, headers=amir).status_code == 400
    assert istemci.put(f"/siparis/{sid}", json={"teslim_tarihi": None}, headers=amir).status_code == 200


def test_anlamsiz_tanim_degerleri_reddedilir(istemci, mudur):
    """Debug turu: haftalık kapasite 168 saati (bir hafta) aşabiliyordu; son bakım ileri tarih,
    vardiya sırası eksi girilebiliyordu."""
    for yol, g, parca in [("/tanimlar/makine/1", {"kapasite": 169}, "1 ile 168"),
                          ("/tanimlar/makine/1", {"son_bakim_tarihi": "2099-01-01"}, "bugünden sonra"),
                          ("/tanimlar/vardiya/1", {"sira": -1}, "1 ile 255")]:
        r = istemci.put(yol, json=g, headers=mudur)
        assert r.status_code == 400 and parca in r.json()["hata"], (g, r.text)
    assert istemci.put("/tanimlar/makine/1", json={"kapasite": 168}, headers=mudur).status_code == 200


def test_son_mudur_kilitlenmez_ve_sifre_yazi_olmali(istemci, mudur):
    """Debug turu: son müdür kendini pasif/amir yapıp herkesi kullanıcı yönetiminden kilitleyebiliyordu;
    şifre sayı gelince sunucu 500 veriyordu."""
    ben = next(u for u in istemci.get("/kullanicilar", headers=mudur).json() if u["kullanici_adi"] == "mudur")
    for g in [{"aktif": False}, {"rol": "AMIR"}]:
        r = istemci.put(f"/kullanicilar/{ben['id']}", json=g, headers=mudur)
        assert r.status_code == 400 and "Son aktif müdür" in r.json()["hata"]
    r = istemci.put(f"/kullanicilar/{ben['id']}", json={"sifre": 1234567}, headers=mudur)
    assert r.status_code == 400 and "yazı" in r.json()["hata"]
    # ikinci müdür varken birinci amir yapılabilir
    istemci.post("/kullanicilar", json={"kullanici_adi": "mudur2", "ad_soyad": "İkinci", "rol": "MUDUR", "sifre": "sifre123"}, headers=mudur)
    assert istemci.put(f"/kullanicilar/{ben['id']}", json={"rol": "AMIR"}, headers=mudur).status_code == 200


def test_pasif_isci_vardiyaya_atanamaz(istemci, amir, mudur):
    """Debug turu: uygun işçi listesi pasifleri göstermiyordu ama API pasif işçiyi atamaya izin veriyordu."""
    yetki = istemci.get("/tanimlar/isci_pres", headers=amir).json()[0]
    assert istemci.put(f"/tanimlar/isci/{yetki['isci_id']}", json={"aktif": False}, headers=mudur).status_code == 200
    r = istemci.post("/atama", json={"tarih": "2026-12-20", "vardiya_id": 1, "isci_id": yetki["isci_id"],
                                      "makine_id": yetki["pres_id"]}, headers=amir)
    assert r.status_code == 400 and "pasif" in r.json()["hata"]


def test_musteri_adi_buyuk_kucuk_harf_farkiyla_tekrar_girilemez(istemci, amir):
    # İstek: "Güçelik" ile "GÜÇELİK" iki ayrı müşteri görünmemeli (Türkçe İ/ı dahil).
    ilk = istemci.post("/tanimlar/musteri", headers=amir, json={"ad": "Güçelik"})
    assert ilk.status_code == 201
    for ad in ("GÜÇELİK", "güçelik", "GÜÇELIK", "  Güçelik  ", "güçelık"):
        r = istemci.post("/tanimlar/musteri", headers=amir, json={"ad": ad})
        assert r.status_code == 400 and "zaten var" in r.json()["hata"], ad
    assert istemci.post("/tanimlar/musteri", headers=amir, json={"ad": "Güçelik Deko"}).status_code == 201
    # Düzeltmede başka bir müşterinin adına (harf farkıyla) çevrilemez; kendi adının yazımı değiştirilebilir.
    diger = istemci.post("/tanimlar/musteri", headers=amir, json={"ad": "Nestal"}).json()
    r = istemci.put(f"/tanimlar/musteri/{diger['id']}", headers=amir, json={"ad": "GÜÇELİK"})
    assert r.status_code == 400 and "zaten var" in r.json()["hata"]
    r = istemci.put(f"/tanimlar/musteri/{ilk.json()['id']}", headers=amir, json={"ad": "GÜÇELİK"})
    assert r.status_code == 200 and r.json()["ad"] == "GÜÇELİK"


def test_musteriler_arama_profil_ve_parti_parti_siparis(istemci, amir):
    ids = [istemci.post("/tanimlar/musteri", headers=amir, json={"ad": a}).json()["id"]
           for a in ("Mavera Bursa", "MAVERA Fransa", "Falkenberg", "Şahin Döküm")]
    adlar = lambda ara: [m["ad"] for m in istemci.get("/musteriler", params={"ara": ara}, headers=amir).json()]
    assert adlar("mavera") == ["Mavera Bursa", "MAVERA Fransa"]
    assert adlar("FALKEN") == ["Falkenberg"] and adlar("sahin dok") == ["Şahin Döküm"]
    assert len(adlar("")) >= 5 and adlar("yokboyle") == []
    parca = istemci.get("/tanimlar/parca", headers=amir).json()[0]["id"]
    for i in range(7):
        assert istemci.post("/siparis", headers=amir, json={"siparis_no": f"V-{i}", "musteri_id": ids[0], "parca_id": parca,
                                                           "miktar": 10, "siparis_tarihi": f"2026-11-0{i + 1}"}).status_code == 201
    p = istemci.get(f"/musteriler/{ids[0]}", headers=amir).json()
    assert p["siparis_satiri"] == 7 and p["toplam_adet"] == 70 and p["ilk_siparis"][:10] == "2026-11-01"
    y1 = istemci.get(f"/musteriler/{ids[0]}/siparisler", params={"adet": 3}, headers=amir).json()
    assert [s["siparis_no"] for s in y1["satirlar"]] == ["V-6", "V-5", "V-4"] and y1["devami"]
    y3 = istemci.get(f"/musteriler/{ids[0]}/siparisler", params={"adet": 3, "once": y1["satirlar"][-1]["id"] - 3},
                     headers=amir).json()
    assert [s["siparis_no"] for s in y3["satirlar"]] == ["V-0"] and not y3["devami"]
    assert istemci.get("/musteriler/999999", headers=amir).status_code == 404
    assert istemci.get("/musteriler").status_code == 401


def test_isci_bazinda_aylik_uretim(istemci, amir):
    import datetime as dt
    from app.db import vt
    with vt.islem() as db:
        ornek = db.tek("SELECT makine_kodu, parca_kodu FROM TblIsciVardiyaKayit WHERE parca_kodu IS NOT NULL")
        for sicil, kapanis, parca in [("00101", "2026-07-15 15:00:00", 1000), ("00101", "2026-07-31 23:30:00", 500),
                                      ("00101", "2026-09-02 07:00:00", 300), ("00123", "2026-08-10 15:00:00", 600),
                                      ("00101", "2026-06-30 23:59:00", 99999), ("00101", "2026-10-01 00:00:00", 88888)]:
            db.calistir("INSERT INTO TblIsciVardiyaKayit (sicil_no, vardiya_tarih, giris_zamani, kapanis_zamani, makine_kodu, "
                        "parca_kodu, adet) VALUES (?,?,?,?,?,?,?)",
                        [sicil, kapanis[:10], str(dt.datetime.fromisoformat(kapanis) - dt.timedelta(hours=8)), kapanis,
                         ornek["makine_kodu"], ornek["parca_kodu"], parca])
    y = istemci.get("/rapor/isci-aylik", params={"bas_ay": "2026-07", "bit_ay": "2026-09"}, headers=amir).json()
    assert y["aylar"] == ["2026-07", "2026-08", "2026-09"]
    s = {x["sicil_no"]: x for x in y["satirlar"]}
    # Aralık dışındaki (Haziran, Ekim) işler sayılmaz; ortalama = toplam / 3 ay
    assert s["00101"]["aylar"] == {"2026-07": 1500, "2026-08": 0, "2026-09": 300}
    assert s["00101"]["toplam"] == 1800 and s["00101"]["ortalama"] == 600.0
    assert s["00123"]["ortalama"] == 200.0 and s["00150"]["toplam"] == 0   # üretimsiz aktif işçi de listede
    assert [x["sicil_no"] for x in y["satirlar"]][:2] == ["00101", "00123"]   # ortalamaya göre büyükten küçüğe
    ad = s["00123"]["ad"]
    ara = istemci.get("/rapor/isci-aylik", params={"bas_ay": "2026-07", "bit_ay": "2026-09", "ara": ad.upper()[:4]},
                      headers=amir).json()["satirlar"]
    assert ad in [x["ad"] for x in ara] and len(ara) < len(y["satirlar"])
    assert istemci.get("/rapor/isci-aylik", params={"bas_ay": "2026-01", "bit_ay": "2026-12"}, headers=amir).status_code == 200
    for p in ({"bas_ay": "2025-01", "bit_ay": "2026-12"}, {"bas_ay": "2026-09", "bit_ay": "2026-07"},
              {"bas_ay": "2026-7", "bit_ay": "2026-09"}):
        r = istemci.get("/rapor/isci-aylik", params=p, headers=amir)
        assert r.status_code == 400, p
