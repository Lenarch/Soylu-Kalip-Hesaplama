"""İş aktarma simülasyonu ve onaylı uygula adımı.

Örnek veri: P-1001 (kalıp K-001) Mk 100 ve Mk 170'e bağlı; Aralık H51'de Mk 100'de 1200 adet / 8,03 saat.
P-1002 (K-002) sadece Mk 170'te; C-2001 CNC (Mk 300), alternatifi yok.
"""
import json

from app import simulasyon

AY = "2026-12"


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
        m["Mk 170"]["once"]["haftalar"]["H51"]["saat"] + 8.03 / 2, 2)          # sadece aktarılan pay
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
    assert m["Mk 170"]["sonra"]["haftalar"]["H51"]["saat"] == round(8.03 / 2 + 0.5, 2)   # pay + 1 setup (yarım saat)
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
