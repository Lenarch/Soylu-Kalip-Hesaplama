"""İş aktarma simülasyonu ve onaylı uygula adımı.

Örnek veri: P-1001 (kalıp K-001) Mk 100 ve Mk 170'e bağlı; Aralık H51'de Mk 100'de 1200 adet / 8,03 saat.
P-1002 (K-002) sadece Mk 170'te; C-2001 CNC (Mk 300), alternatifi yok.
"""
import datetime as dt
import json

from app import simulasyon
from app.db import vt

AY = "2026-12"
IS_SAATI = 482 / 60      # Mk 100 / P-1001: 8 saat 2 dakika (ekranda 8,03)


def _kapasite(istemci, amir, kod, saat):
    mk = next(m for m in istemci.get("/tanimlar/makine", headers=amir).json() if m["makine_kodu"] == kod)
    assert istemci.put(f"/tanimlar/makine/{mk['id']}", headers=amir, json={"kapasite": saat}).status_code == 200


def _sim(istemci, amir, aktarimlar, setup_dk=0, yol="/rapor/simulasyon"):
    return istemci.post(yol, headers=amir, json={"ay": AY, "setup_dk": setup_dk, "aktarimlar": aktarimlar})


def _m(v):
    return {m["makine_kodu"]: m for m in v["makineler"]}


def _baglantilar(istemci, amir):
    return {(b["kalip_id"], b["pres_id"]) for b in istemci.get("/tanimlar/kalip_pres", headers=amir).json()}


TAM = [{"kaynak": "Mk 100", "parca": "P-1001", "hedef": "Mk 170", "oran": 1}]


def test_senaryosuz_once_ve_sonra_ayni_ve_alternatifler(istemci, amir):
    v = _sim(istemci, amir, []).json()
    m = _m(v)
    p = next(p for p in m["Mk 100"]["parcalar"] if p["kod"] == "P-1001")
    assert p["alternatifler"] == ["Mk 170"] and p["saat"] == 8.03 and p["haftalar"]["H51"] == 8.03
    assert next(p for p in m["Mk 170"]["parcalar"] if p["kod"] == "P-1002")["alternatifler"] == []
    assert m["Mk 300"]["parcalar"][0]["alternatifler"] == []                 # CNC: alternatif yok
    assert all(x["once"] == x["sonra"] and x["fark"] == 0 for x in v["makineler"])
    with vt.islem() as db:      # beklenen değerlerin dayandığı süre
        k = db.tek("SELECT giris_zamani, kapanis_zamani FROM TblIsciVardiyaKayit WHERE parca_kodu = 'P-1001' AND makine_kodu = 'Mk 100'")
    g, c = (dt.datetime.fromisoformat(str(k[a])) for a in ("giris_zamani", "kapanis_zamani"))
    assert (c - g).total_seconds() / 3600 == IS_SAATI


def test_tam_aktarim_saati_tasir_setup_eklemez(istemci, amir):
    _kapasite(istemci, amir, "Mk 100", 40)
    _kapasite(istemci, amir, "Mk 170", 10)
    v = _sim(istemci, amir, TAM, setup_dk=60).json()
    m = _m(v)
    assert m["Mk 100"]["once"]["haftalar"]["H51"] == {"saat": 8.03, "doluluk": 20.1}
    assert m["Mk 100"]["sonra"]["haftalar"]["H51"] == {"saat": 0.0, "doluluk": 0.0}
    assert m["Mk 170"]["sonra"]["haftalar"]["H51"]["saat"] == 8.03 and m["Mk 170"]["ek_setup"] == 0
    assert m["Mk 170"]["sonra"]["doluluk"] == 16.1                           # 8,03 / (5 hafta × 10)
    assert v["ozet"] == {"aktarim": 1, "tasinan_saat": 8.03, "ek_setup_saat": 0.0, "yeni_tasan": {}}
    assert v["aktarimlar"][0]["adet"] == 1200


def test_setup_kapaliyken_yalniz_uretim_suresi_sayilir(istemci, amir):
    """Setup şimdilik kapalı: gönderilen setup_dk yok sayılır, bölünen işte de ek setup / uyarı yok."""
    assert simulasyon.SETUP_ETKIN is False
    v = _sim(istemci, amir, [{"kaynak": "Mk 100", "parca": "P-1001", "hedef": "Mk 170", "oran": 0.5}],
             setup_dk=30).json()
    m = _m(v)
    assert v["setup_etkin"] is False and v["setup_dk"] == 0
    assert m["Mk 170"]["sonra"]["haftalar"]["H51"]["saat"] == round(
        m["Mk 170"]["once"]["haftalar"]["H51"]["saat"] + IS_SAATI / 2, 2)      # sadece aktarılan pay
    assert m["Mk 170"]["ek_setup"] == 0 and v["ozet"]["ek_setup_saat"] == 0
    assert v["aktarimlar"][0]["setup_saat"] == 0
    assert round(sum(x["fark"] for x in v["makineler"]), 2) == 0.0          # fabrika toplamı değişmez


def test_kismi_aktarimda_iki_makinede_setup_ve_yeni_tasan_hafta(istemci, amir, monkeypatch):
    """Setup geri açılınca (SETUP_ETKIN = True) eski kural aynen çalışır."""
    monkeypatch.setattr(simulasyon, "SETUP_ETKIN", True)
    _kapasite(istemci, amir, "Mk 170", 4)
    v = _sim(istemci, amir, [{"kaynak": "Mk 100", "parca": "P-1001", "hedef": "Mk 170", "oran": 0.5}],
             setup_dk=30).json()
    m = _m(v)
    assert m["Mk 100"]["sonra"]["haftalar"]["H51"]["saat"] in (4.01, 4.02)
    assert m["Mk 170"]["sonra"]["haftalar"]["H51"]["saat"] == round(IS_SAATI / 2 + 0.5, 2)   # pay + 1 setup (yarım saat)
    assert m["Mk 170"]["ek_setup"] == 0.5 and v["ozet"]["ek_setup_saat"] == 0.5
    assert m["Mk 170"]["yeni_tasan"] == ["H51"] and v["ozet"]["yeni_tasan"] == {"Mk 170": ["H51"]}
    assert v["aktarimlar"][0]["adet"] == 600 and v["aktarimlar"][0]["setup_saat"] == 0.5
    assert round(sum(x["fark"] for x in v["makineler"]), 2) == 0.5          # fabrika toplamı setup kadar artar


def test_hatali_aktarimlar_reddedilir(istemci, amir):
    kotu = [
        [{"kaynak": "Mk 100", "parca": "P-1001", "hedef": "Mk 300", "oran": 0.5}],    # alternatif değil
        [{"kaynak": "Mk 170", "parca": "P-1002", "hedef": "Mk 100", "oran": 0.5}],    # kalıp Mk 100'e bağlı değil
        [{"kaynak": "Mk 100", "parca": "P-1001", "hedef": "Mk 170", "oran": 0}],
        [{"kaynak": "Mk 100", "parca": "P-1001", "hedef": "Mk 170", "oran": "x"}],
        [{"kaynak": "Mk 100", "parca": "P-1001", "hedef": "Mk 170", "oran": 0.7}] * 2,  # %140
        [{"kaynak": "Mk 999", "parca": "P-1001", "hedef": "Mk 170", "oran": 0.5}],
    ]
    for a in kotu:
        assert _sim(istemci, amir, a).status_code == 400, a
    assert istemci.post("/rapor/simulasyon", headers=amir, json={"ay": "2026-13", "aktarimlar": []}).status_code == 400
    assert istemci.post("/rapor/simulasyon", json={"ay": AY, "aktarimlar": []}).status_code == 401
    assert _sim(istemci, amir, [], setup_dk=-5).status_code == 400


def test_simulasyon_ve_onizleme_hicbir_sey_yazmaz(istemci, amir):
    once = _baglantilar(istemci, amir)
    assert _sim(istemci, amir, TAM).status_code == 200
    o = _sim(istemci, amir, TAM, yol="/rapor/simulasyon/uygula/onizleme").json()
    assert [(d["kaynak"], d["kalip"], d["hedefler"]) for d in o["degisiklikler"]] == [("Mk 100", "K-001", ["Mk 170"])]
    assert o["engel"] == [] and o["kismi"] == [] and len(o["iz"]) == 64
    assert _baglantilar(istemci, amir) == once


def test_uygula_onaysiz_ya_da_eski_izle_yazmaz(istemci, amir):
    once = _baglantilar(istemci, amir)
    iz = _sim(istemci, amir, TAM, yol="/rapor/simulasyon/uygula/onizleme").json()["iz"]
    govde = {"ay": AY, "setup_dk": 0, "aktarimlar": TAM, "iz": iz}
    u = "/rapor/simulasyon/uygula"
    assert istemci.post(u, headers=amir, json=govde).status_code == 400                         # onay yok
    assert istemci.post(u, headers=amir, json={**govde, "onay": "evet"}).status_code == 400
    assert istemci.post(u, headers=amir, json={**govde, "onay": True, "iz": "0" * 64}).status_code == 409
    yarim = [{**TAM[0], "oran": 0.5}]
    assert istemci.post(u, headers=amir, json={**govde, "onay": True, "aktarimlar": yarim}).status_code == 409  # plan değişti
    assert istemci.post(u, json={**govde, "onay": True}).status_code == 401
    assert _baglantilar(istemci, amir) == once


def test_uygula_tam_aktarimda_baglantiyi_siler_ve_kaydeder(istemci, amir):
    iz = _sim(istemci, amir, TAM, yol="/rapor/simulasyon/uygula/onizleme").json()["iz"]
    r = istemci.post("/rapor/simulasyon/uygula", headers=amir,
                     json={"ay": AY, "setup_dk": 0, "aktarimlar": TAM, "iz": iz, "onay": True})
    assert r.status_code == 200 and r.json() == {"tamam": True, "silinen_baglanti": 1, "kismi": 0}
    assert (1, 1) not in _baglantilar(istemci, amir) and (1, 2) in _baglantilar(istemci, amir)
    from app.db import vt
    from app.kayit_servisi import uygun_parcalar
    with vt.islem() as db:
        assert "P-1001" not in {p["kod"] for p in uygun_parcalar(db, "Mk 100")}   # işçi tarafı da değişti
        kayit = db.sorgu("SELECT tablo, islem, yeni_deger FROM TblIslemKaydi "
                         "WHERE tablo IN ('TblKalipPres', 'Simulasyon') ORDER BY id")
    assert [(k["tablo"], k["islem"]) for k in kayit] == [("TblKalipPres", "SIL"), ("Simulasyon", "ONAYLA")]
    assert json.loads(kayit[1]["yeni_deger"])["silinen_baglantilar"] == [
        {"kaynak": "Mk 100", "kalip": "K-001", "hedefler": ["Mk 170"]}]
    # Geçmiş kayıtlar Mk 100'de kalır (simülasyonda görünür) ama aynı plan bir daha uygulanamaz
    o = _sim(istemci, amir, TAM, yol="/rapor/simulasyon/uygula/onizleme").json()
    assert o["degisiklikler"] == [] and "zaten yok" in o["engel"][0]["sebep"]


def test_uygula_kismi_aktarimda_atama_degismez_plan_kaydedilir(istemci, amir):
    once = _baglantilar(istemci, amir)
    a = [{"kaynak": "Mk 100", "parca": "P-1001", "hedef": "Mk 170", "oran": 0.4}]
    o = _sim(istemci, amir, a, yol="/rapor/simulasyon/uygula/onizleme").json()
    assert o["degisiklikler"] == [] and o["kismi"] == [
        {"kaynak": "Mk 100", "parca": "P-1001", "oran": 0.4, "hedefler": ["Mk 170"]}]
    r = istemci.post("/rapor/simulasyon/uygula", headers=amir,
                     json={"ay": AY, "setup_dk": 0, "aktarimlar": a, "iz": o["iz"], "onay": True})
    assert r.json() == {"tamam": True, "silinen_baglanti": 0, "kismi": 1}
    assert _baglantilar(istemci, amir) == once


def test_uygula_acik_is_varken_engellenir(istemci, amir):
    istemci.post("/basla", data={"sicil": "00123", "makine_kodu": "Mk 100"})   # Mk 100'de açık iş
    o = _sim(istemci, amir, TAM, yol="/rapor/simulasyon/uygula/onizleme").json()
    assert o["degisiklikler"] == [] and "açık iş" in o["engel"][0]["sebep"]
    r = istemci.post("/rapor/simulasyon/uygula", headers=amir,
                     json={"ay": AY, "setup_dk": 0, "aktarimlar": TAM, "iz": o["iz"], "onay": True})
    assert r.status_code == 409 and (1, 1) in _baglantilar(istemci, amir)


def test_is_sadece_kalibin_tanimli_oldugu_prese_aktarilir(istemci, amir):
    """Hedef = kalıbın tanımlı olduğu presler. CNC'ye pres işi gidemez; tanımsız prese aktarım reddedilir."""
    m = _m(_sim(istemci, amir, []).json())
    assert next(p for p in m["Mk 100"]["parcalar"] if p["kod"] == "P-1001")["alternatifler"] == ["Mk 170"]
    cnc = _sim(istemci, amir, [{"kaynak": "Mk 100", "parca": "P-1001", "hedef": "Mk 300", "oran": 1}])
    assert cnc.status_code == 400 and "CNC" in cnc.json()["hata"] and "aktarılamaz" in cnc.json()["hata"]
    # P-1002'nin kalıbı (K-002) sadece Mk 170'te: Mk 100'e aktarılamaz
    tanimsiz = _sim(istemci, amir, [{"kaynak": "Mk 170", "parca": "P-1002", "hedef": "Mk 100", "oran": 0.5}])
    assert tanimsiz.status_code == 400 and "K-002" in tanimsiz.json()["hata"] and "tanımlı değil" in tanimsiz.json()["hata"]
    cnc_is = _sim(istemci, amir, [{"kaynak": "Mk 300", "parca": "C-2001", "hedef": "Mk 100", "oran": 1}])
    assert cnc_is.status_code == 400 and "CNC işi" in cnc_is.json()["hata"]
    o = _sim(istemci, amir, [{"kaynak": "Mk 100", "parca": "P-1001", "hedef": "Mk 300", "oran": 1}],
             yol="/rapor/simulasyon/uygula/onizleme")
    assert o.status_code == 400


def test_uygulamada_takili_kalip_kaynaktan_duser(istemci, amir):
    takili = lambda: {t["kalip"]: t["pres"] for t in istemci.get("/tanimlar/kalip-takili", headers=amir).json()}
    assert takili()["K-001"] == "Mk 100"
    o = _sim(istemci, amir, TAM, yol="/rapor/simulasyon/uygula/onizleme").json()
    assert o["degisiklikler"][0]["takili"] is True
    r = istemci.post("/rapor/simulasyon/uygula", headers=amir,
                     json={"ay": AY, "setup_dk": 0, "aktarimlar": TAM, "iz": o["iz"], "onay": True})
    assert r.status_code == 200, r.text
    assert "K-001" not in takili()                                       # tanım kalktı, takılı bilgisi düştü


def test_aktarimda_yazi_olmayan_alanlar_400(istemci, amir):
    """Debug turu: kaynak/iş/hedef liste ya da sayı gelince sunucu 500 veriyordu (sözlük anahtarı hatası)."""
    for alan, deger in [("kaynak", ["Mk 100"]), ("parca", {"x": 1}), ("hedef", 5), ("kaynak", None)]:
        a = {"kaynak": "Mk 100", "parca": "P-1001", "hedef": "Mk 170", "oran": 0.5, alan: deger}
        r = istemci.post("/rapor/simulasyon", json={"ay": "2026-12", "aktarimlar": [a]}, headers=amir)
        assert r.status_code == 400 and "yazı olmalı" in r.json()["hata"], (alan, r.text)


# ---------- parça süresi (kalıp + pres çiftinin hızı) ----------

def _sure(istemci, amir, kalip, pres, sn):
    b = next(b for b in istemci.get("/tanimlar/kalip_pres", headers=amir).json() if (b["kalip_id"], b["pres_id"]) == (kalip, pres))
    r = istemci.put(f"/tanimlar/kalip_pres/{b['id']}/sure", headers=amir, json={"parca_saniye": sn})
    assert r.status_code == 200, r.text
    return r.json()


def _yuk(istemci, amir, makine="Mk 100", parca="P-1001"):
    v = istemci.get("/rapor/makine-is-yuku", headers=amir, params={"ay": AY}).json()
    m = next(m for m in v["makineler"] if m["makine_kodu"] == makine)
    return m, next(p for p in m["parcalar"] if p["kod"] == parca)


def test_is_yuku_kalip_pres_suresiyle_hesaplanir(istemci, amir):
    """İstek: hız makineye göre değişir. 1200 parça × 12,5 sn = 4,17 saat; girilmemişse gerçek süre (8,03) ve uyarı."""
    m, p = _yuk(istemci, amir)
    assert (p["saat"], p["parca_saniye"], m["suresiz_parca"]) == (8.03, None, 1)
    _sure(istemci, amir, 1, 1, "12,5")
    m, p = _yuk(istemci, amir)
    assert (p["saat"], p["gercek_saat"], p["parca_saniye"], m["suresiz_parca"]) == (4.17, 8.03, 12.5, 0)
    assert p["haftalar"]["H51"] == {"adet": 1200, "saat": 4.17} and m["toplam"]["saat"] == 4.17
    _sure(istemci, amir, 1, 1, None)                                     # silinince eski hâline döner
    assert _yuk(istemci, amir)[1]["saat"] == 8.03


def test_parca_sayisi_yazilmamis_is_gercek_suresiyle_sayilir(istemci, amir):
    _sure(istemci, amir, 1, 1, 10)
    with vt.islem() as db:
        db.ekle("TblIsciVardiyaKayit", {"sicil_no": "00123", "vardiya_tarih": "2026-12-15", "giris_zamani": "2026-12-15 07:00:00",
                                        "kapanis_zamani": "2026-12-15 09:00:00", "makine_kodu": "Mk 100", "parca_kodu": "P-1001", "adet": 0})
    assert _yuk(istemci, amir)[1]["saat"] == round(1200 * 10 / 3600 + 2, 2)
    _sure(istemci, amir, 1, 2, 5)                                        # taşınınca da: 1200 × 5 sn + 2 saat
    assert _sim(istemci, amir, TAM).json()["aktarimlar"][0]["hedef_saat"] == round(1200 * 5 / 3600 + 2, 2)


def test_simulasyon_hedef_presin_hizini_kullanir(istemci, amir):
    _sure(istemci, amir, 1, 1, 12)
    _sure(istemci, amir, 1, 2, 6)                                        # Mk 170 iki kat hızlı
    v = _sim(istemci, amir, TAM).json()
    m, a = _m(v), v["aktarimlar"][0]
    assert (a["saat"], a["hedef_saat"], a["hedef_saniye"], a["sure_girilmemis"]) == (4.0, 2.0, 6, [])
    assert m["Mk 100"]["fark"] == -4.0 and m["Mk 170"]["fark"] == 2.0
    p = next(p for p in m["Mk 100"]["parcalar"] if p["kod"] == "P-1001")
    assert p["hedefte"]["Mk 170"]["saniye"] == 6 and p["hedefte"]["Mk 170"]["haftalar"]["H51"] == 2.0
    yari = _sim(istemci, amir, [{**TAM[0], "oran": 0.5}]).json()["aktarimlar"][0]
    assert (yari["saat"], yari["hedef_saat"]) == (2.0, 1.0)


def test_simulasyonda_hizi_girilmemis_hedef_ayni_sureyle_ve_uyariyla(istemci, amir):
    a = _sim(istemci, amir, TAM).json()["aktarimlar"][0]
    assert (a["saat"], a["hedef_saat"], a["sure_girilmemis"]) == (8.03, 8.03, ["Mk 100", "Mk 170"])
    _sure(istemci, amir, 1, 1, 12)
    a = _sim(istemci, amir, TAM).json()["aktarimlar"][0]
    assert (a["saat"], a["hedef_saat"], a["sure_girilmemis"]) == (4.0, 4.0, ["Mk 170"])


def test_hiz_onaydan_sonra_degisirse_uygulanmaz(istemci, amir):
    o = _sim(istemci, amir, TAM, yol="/rapor/simulasyon/uygula/onizleme").json()
    _sure(istemci, amir, 1, 2, 6)
    r = istemci.post("/rapor/simulasyon/uygula", headers=amir, json={"ay": AY, "setup_dk": 0, "aktarimlar": TAM, "iz": o["iz"], "onay": True})
    assert r.status_code == 409


def test_sure_girisi_denetlenir_ve_gecmise_yazilir(istemci, amir):
    b = istemci.get("/tanimlar/kalip_pres", headers=amir).json()[0]
    yol = f"/tanimlar/kalip_pres/{b['id']}/sure"
    for kotu in (0, -3, "abc", "1e3", "nan", 90_000, True, [5], "0,001"):
        r = istemci.put(yol, headers=amir, json={"parca_saniye": kotu})
        assert r.status_code == 400 and "Parça süresi" in r.json()["hata"], (kotu, r.text)
    assert istemci.put(yol, json={"parca_saniye": 5}).status_code == 401
    assert istemci.put("/tanimlar/kalip_pres/99999/sure", headers=amir, json={"parca_saniye": 5}).status_code == 404
    for sn in ("7,25", 7.25):                                            # aynı değer ikinci kez geçmişe yazılmaz
        assert istemci.put(yol, headers=amir, json={"parca_saniye": sn}).json()["parca_saniye"] == 7.25
    with vt.islem() as db:
        k = db.sorgu("SELECT yeni_deger FROM TblIslemKaydi WHERE tablo = 'TblKalipPres'")
    assert [json.loads(x["yeni_deger"]) for x in k] == [{"kalip": "K-001", "pres": "Mk 100", "parca_saniye": 7.25}]


def test_cnc_parcasinin_suresi_parcada(istemci, amir):
    p = {x["kod"]: x for x in istemci.get("/tanimlar/parca", headers=amir).json()}
    r = istemci.put(f"/tanimlar/parca/{p['P-1001']['id']}", headers=amir, json={"parca_saniye": 5})
    assert r.status_code == 400 and "Kalıp tanımları" in r.json()["hata"]
    yol = f"/tanimlar/parca/{p['C-2001']['id']}"
    assert istemci.put(yol, headers=amir, json={"parca_saniye": 90}).json()["parca_saniye"] == 90
    with vt.islem() as db:
        db.ekle("TblIsciVardiyaKayit", {"sicil_no": "00150", "vardiya_tarih": "2026-12-15", "giris_zamani": "2026-12-15 07:00:00",
                                        "kapanis_zamani": "2026-12-15 15:00:00", "makine_kodu": "Mk 300", "parca_kodu": "C-2001", "adet": 200})
    assert _yuk(istemci, amir, "Mk 300", "C-2001")[1]["saat"] == 5.0
    # Prese taşınan parçada eski CNC süresi kalmaz
    assert istemci.put(yol, headers=amir, json={"kalip_id": 1, "cnc_id": None}).json()["parca_saniye"] is None


def _cok_isli(n):
    """Mk 100'e bağlı K-001 kalıbında n parça, her birinde bir iş; ilk 5'ini aynı müşteri sipariş etmiş."""
    with vt.islem() as db:
        kalip = db.tek("SELECT id FROM TblKalip WHERE referans_id = 'K-001'")["id"]
        musteri = db.ekle("TblMusteri", {"ad": "Sınır Müşteri"})
        for i in range(n):
            pid = db.ekle("TblParca", {"kod": f"S-{i:03d}", "ad": f"Sınır {i}", "kalip_id": kalip})
            db.ekle("TblIsciVardiyaKayit", {"sicil_no": "00123", "vardiya_tarih": "2026-12-08", "giris_zamani": "2026-12-08 07:00:00",
                    "kapanis_zamani": f"2026-12-08 {8 + i // 60:02d}:{i % 60:02d}:00", "makine_kodu": "Mk 100", "parca_kodu": f"S-{i:03d}", "adet": 10 + i})
            if i < 5:
                db.ekle("TblSiparis", {"siparis_no": f"SN-{i}", "musteri_id": musteri, "parca_id": pid, "miktar": 7, "siparis_tarihi": "2026-12-08",
                                       "teslim_tarihi": "2026-12-20"})
    return musteri


def test_satir_siniri_toplamlari_degistirmez(istemci, amir):
    """Çok parçalı makinede ekran en çok saat tutan satırları alır; toplam, doluluk ve sayılar bütün işlerden kalır."""
    _kapasite(istemci, amir, "Mk 100", 40)
    musteri = _cok_isli(12)
    al = lambda **p: istemci.get("/rapor/makine-is-yuku", headers=amir, params={"ay": AY, **p})
    tam, az = al().json(), al(en_cok=3).json()
    for t, a in zip(tam["makineler"], az["makineler"]):
        assert a["parcalar"] == t["parcalar"][:3]
        assert {k: v for k, v in a.items() if k != "parcalar"} == {k: v for k, v in t.items() if k != "parcalar"}
        assert t["parca_sayisi"] == len(t["parcalar"]) and t["isli_parca"] == sum(1 for p in t["parcalar"] if p["adet"] or p["saat"])
    # Grafikteki müşteri filtresi: sunucunun toplamı, o müşterinin parçalarının toplamıdır
    m = next(x for x in al(ozet=True, musteri=musteri).json()["makineler"] if x["makine_kodu"] == "Mk 100")
    onun = [p for p in _m(tam)["Mk 100"]["parcalar"] if musteri in p["musteriler"]]
    assert len(onun) == 5 and m["toplam"]["adet"] == sum(p["adet"] for p in onun) and abs(m["toplam"]["saat"] - sum(p["saat"] for p in onun)) < 0.03
    assert al(musteri=musteri).status_code == 400 and al(en_cok=0).status_code in (400, 422)


def test_simulasyonda_satir_siniri_hesabi_degistirmez(istemci, amir):
    _cok_isli(12)
    son = "S-000"                                # en az saat tutan iş: sınırın dışında kalır ama senaryodadır
    a = [{"kaynak": "Mk 100", "parca": son, "hedef": "Mk 170", "oran": 0.5}]
    gonder = lambda **e: istemci.post("/rapor/simulasyon", headers=amir, json={"ay": AY, "aktarimlar": a, **e})
    tam, az, tum = gonder().json(), gonder(en_cok=3).json(), gonder(en_cok=3, tum="Mk 100").json()
    for x in (az, tum):
        assert x["aktarimlar"] == tam["aktarimlar"] and x["ozet"] == tam["ozet"]
        for p, q in zip(x["makineler"], tam["makineler"]):
            assert {k: v for k, v in p.items() if k != "parcalar"} == {k: v for k, v in q.items() if k != "parcalar"}
    assert [p["kod"] for p in _m(az)["Mk 100"]["parcalar"]][-1] == son and len(_m(az)["Mk 100"]["parcalar"]) == 4
    assert _m(tum)["Mk 100"]["parcalar"] == _m(tam)["Mk 100"]["parcalar"] and len(_m(tum)["Mk 170"]["parcalar"]) == 3
    assert gonder(en_cok="x").status_code == 400
