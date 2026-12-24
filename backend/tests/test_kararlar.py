"""Fabrikanın kararları: preste tek kalıp, yetki, çakışan vardiya, 24 saatte otomatik kapanma, sipariş/stok
listeleri, anında haber ve sunucu sürüm kilidi."""
import datetime as dt
import threading
import time

import pytest

from app import kayit_servisi as ks
from app import surum_kilidi
from app.db import vt

YARIN = dt.date.today() + dt.timedelta(days=1)


def _sql(sorgu, p=()):
    with vt.islem() as db:
        return db.sorgu(sorgu, p)


def _yaz(sorgu, p=()):
    with vt.islem() as db:
        return db.calistir(sorgu, p)


def _basla(c, sicil="00123", makine="Mk 100"):
    return c.post("/basla", data={"sicil": sicil, "makine_kodu": makine})


def _acik_id(sicil="00123"):
    return _sql("SELECT id FROM TblIsciVardiyaKayit WHERE sicil_no = ? AND kapanis_zamani IS NULL", [sicil])[0]["id"]


def _eskit(kayit_id, saat):
    giris = (dt.datetime.now() - dt.timedelta(hours=saat)).replace(microsecond=0)
    _yaz("UPDATE TblIsciVardiyaKayit SET giris_zamani = ?, vardiya_tarih = ? WHERE id = ?",
         [giris.isoformat(sep=" "), giris.date().isoformat(), kayit_id])
    return giris


# ---------- 1–4: kalıp ve pres yetkisi ----------

def test_prese_yeni_kalip_takilinca_onceki_sokulur(istemci, amir):
    r = istemci.put("/tanimlar/kalip/1/takili", headers=amir, json={"pres_id": 2})
    assert r.status_code == 200 and r.json()["sokulen"] == "K-002"
    assert _sql("SELECT kalip_id, pres_id FROM TblKalipTakili") == [{"kalip_id": 1, "pres_id": 2}]


def test_acik_isteki_kalip_yenisiyle_degistirilemez(istemci, amir):
    _basla(istemci, "00101", "Mk 170")
    r = istemci.put("/tanimlar/kalip/1/takili", headers=amir, json={"pres_id": 2})
    assert r.status_code == 409 and "K-002" in r.json()["hata"]
    assert len(_sql("SELECT kalip_id FROM TblKalipTakili")) == 2


def test_isci_sadece_takili_kalibin_parcasini_kapatabilir(istemci, amir):
    """K-001 Mk 170'te de üretilebilir ama orada K-002 takılı: P-1001 ile kapatılamaz."""
    _basla(istemci, "00101", "Mk 170")
    sayfa = istemci.get("/form?sicil=00101").text
    assert "P-1002" in sayfa and "P-1001" not in sayfa
    r = istemci.post("/kapat", data={"sicil": "00101", "parca_kodu": "P-1001", "adet": "5"})
    assert r.status_code == 400 and "takılı değil" in r.text


def test_yetkisiz_iscinin_isi_baslamaz(istemci):
    r = _basla(istemci, "00123", "Mk 170")
    assert r.status_code == 400 and "kullanma yetkin yok" in r.text
    assert not _sql("SELECT id FROM TblIsciVardiyaKayit WHERE kapanis_zamani IS NULL")


# ---------- 5–6: atama ----------

def _ata(c, kim, gun, vardiya, isci=1, makine=1):
    return c.post("/atama", headers=kim, json={"tarih": gun.isoformat(), "vardiya_id": vardiya, "isci_id": isci, "makine_id": makine})


def test_yetki_silinince_atama_durur_ve_listelenir(istemci, amir):
    assert _ata(istemci, amir, YARIN, 1, isci=2).status_code == 201
    assert istemci.get("/atama/yetkisiz", headers=amir).json() == []
    yetki = _sql("SELECT id FROM TblIsciPres WHERE isci_id = 2")[0]["id"]
    assert istemci.delete(f"/tanimlar/isci_pres/{yetki}", headers=amir).status_code == 204
    kalan = istemci.get("/atama/yetkisiz", headers=amir).json()
    assert [(a["isci_ad"], a["makine_kodu"], str(a["tarih"])[:10]) for a in kalan] == [("Burak", "Mk 100", YARIN.isoformat())]


@pytest.mark.parametrize("once, sonra, gun_farki, olur", [
    (1, 4, 0, False),    # 07–15 ile 07–17
    (2, 5, 0, False),    # 15–23 ile 17–03
    (3, 1, 1, True),     # 23–07, ertesi gün 07–15: art arda
    (5, 1, 1, True),     # 17–03, ertesi gün 07–15
    (3, 5, 0, False),    # 23–07 ile 17–03: gece yarısını aşan ikisi
    (1, 2, 0, True),     # 07–15, 15–23: art arda
])
def test_cakisan_vardiya_verilemez(istemci, amir, once, sonra, gun_farki, olur):
    assert _ata(istemci, amir, YARIN, once).status_code == 201
    r = _ata(istemci, amir, YARIN + dt.timedelta(days=gun_farki), sonra, makine=2)
    assert r.status_code == (201 if olur else 400), r.text
    if not olur:
        assert "çakışan vardiya verilemez" in r.json()["hata"]


# ---------- 7–8: otomatik kapanma, pasife alma ----------

def test_acik_is_24_saat_sonra_otomatik_kapanir_amir_doldurur(istemci, amir):
    _basla(istemci)
    kayit = _acik_id()
    _eskit(kayit, 23)
    with vt.islem() as db:
        assert ks.otomatik_kapat(db) == 0          # 24 saat dolmadı
    giris = _eskit(kayit, 25)
    with vt.islem() as db:
        assert ks.otomatik_kapat(db) == 1
        assert ks.otomatik_kapat(db) == 0          # ikinci tarama dokunmaz
    k = istemci.get(f"/kayitlar/{kayit}", headers=amir).json()
    assert k["otomatik_kapandi"] and k["parca_kodu"] is None
    assert dt.datetime.fromisoformat(k["kapanis_zamani"]) == giris + dt.timedelta(hours=24)
    assert [x["id"] for x in istemci.get("/kayitlar?bilgi_bekleyen=true", headers=amir).json()] == [kayit]
    r = istemci.post(f"/kayitlar/{kayit}/onayla", headers=amir)
    assert r.status_code == 400 and "otomatik kapandı" in r.json()["hata"]
    r = istemci.put(f"/kayitlar/{kayit}", headers=amir, json={"parca_kodu": "P-1001", "adet": 700, "pres_arizasi": 30})
    assert r.status_code == 200, r.text
    assert istemci.get("/kayitlar?bilgi_bekleyen=true", headers=amir).json() == []
    assert istemci.post(f"/kayitlar/{kayit}/onayla", headers=amir).status_code == 200


def test_suresi_dolan_is_yeni_isi_engellemez(istemci):
    _basla(istemci)
    _eskit(_acik_id(), 30)
    assert _basla(istemci).status_code == 200
    assert len(_sql("SELECT id FROM TblIsciVardiyaKayit WHERE otomatik_kapandi = 1")) == 1


def test_acik_isi_olan_isci_pasife_alinamaz(istemci, amir):
    _basla(istemci)
    r = istemci.put("/tanimlar/isci/2", headers=amir, json={"aktif": False})
    assert r.status_code == 409 and "Mk 100" in r.json()["hata"]
    istemci.post("/kapat", data={"sicil": "00123", "parca_kodu": "P-1001", "adet": "5"})
    assert istemci.put("/tanimlar/isci/2", headers=amir, json={"aktif": False}).status_code == 200


# ---------- 9: sipariş ve stok listeleri ----------

def _siparisler(n):
    with vt.islem() as db:
        for i in range(n):
            for parca in (1, 2):
                db.ekle("TblSiparis", {"siparis_no": f"AB_{i:03d}", "musteri_id": 1, "parca_id": parca, "miktar": 10,
                                       "siparis_tarihi": "2026-12-01", "teslim_tarihi": "2026-12-30"})


def test_siparis_listesi_parti_parti_eksiksiz_ve_tekrarsiz(istemci, amir):
    _siparisler(23)
    gelen, once = [], None
    while True:
        y = istemci.get("/siparis/liste", headers=amir, params={"adet": 10, **({"once": once} if once else {})}).json()
        gelen += y["siparisler"]
        once = y["sonraki"]
        if not y["devami"]:
            break
    assert [g["no"] for g in gelen] == [f"AB_{i:03d}" for i in reversed(range(23))] + ["PO-5501"]
    assert all(len(g["satirlar"]) == 2 for g in gelen[:-1])     # sipariş iki partiye bölünmez


@pytest.mark.parametrize("ara, beklenen", [
    ("ab_00", 10), ("AB_007", 1), ("%", 0), ("[", 0), ("abx007", 0),     # _ ve % düz karakter
    ("örnek", 24), ("ORNEK OTO", 24), ("p-1002", 23), ("baglanti", 23), ("po-55", 1), ("yok böyle", 0)])
def test_siparis_arama(istemci, amir, ara, beklenen):
    _siparisler(23)
    y = istemci.get("/siparis/liste", headers=amir, params={"ara": ara, "adet": 200}).json()
    assert len(y["siparisler"]) == beklenen
    # Parti parti de aynı sonuç
    nolar, once = [], None
    while beklenen:
        p = istemci.get("/siparis/liste", headers=amir, params={"ara": ara, "adet": 4, **({"once": once} if once else {})}).json()
        nolar += [s["no"] for s in p["siparisler"]]
        once = p["sonraki"]
        if not p["devami"]:
            break
    assert nolar == [s["no"] for s in y["siparisler"]]


def test_siparis_no_aramasi_turkce_harf(istemci, amir):
    _yaz("UPDATE TblSiparis SET siparis_no = N'SİP-9'" if vt.lehce == "mssql" else "UPDATE TblSiparis SET siparis_no = 'SIP-9'")
    assert len(istemci.get("/siparis/liste", headers=amir, params={"ara": "sip-9"}).json()["siparisler"]) == 1


def test_yeni_siparis_no_onerisi(istemci, amir):
    oner = lambda eski: istemci.get("/siparis/yeni-no", headers=amir, params={"eski": eski}).json()["no"]  # noqa: E731
    assert oner("PO-5501") == "PO-5501-T1"
    _yaz("UPDATE TblSiparis SET siparis_no = 'PO-5501-T1'")
    assert oner("PO-5501") == oner("PO-5501-T1") == "PO-5501-T2"
    assert len(oner("X" * 30)) <= 30


def test_stok_uretilen_eksi_siparis(istemci, amir):
    y = istemci.get("/stok", headers=amir, params={"adet": 2}).json()
    assert [s["kod"] for s in y["satirlar"]] == ["C-2001", "P-1001"] and y["devami"]
    assert (y["satirlar"][1]["uretilen"], y["satirlar"][1]["siparis"], y["satirlar"][1]["fark"]) == (1200, 5000, -3800)
    y = istemci.get("/stok", headers=amir, params={"sonra": "P-1001"}).json()
    assert [s["kod"] for s in y["satirlar"]] == ["P-1002"] and not y["devami"]
    assert [s["kod"] for s in istemci.get("/stok", headers=amir, params={"ara": "BAĞLANTI"}).json()["satirlar"]] == ["P-1002"]


# ---------- 11: anında haber ----------

def test_is_kapaninca_bekleyen_masaustune_hemen_haber_gider(istemci, amir):
    _basla(istemci)
    sayi = istemci.get("/kayitlar/bekleyen-izle", headers=amir, params={"sure": 0}).json()["sayi"]
    sonuc = {}

    def izle():
        t = time.monotonic()
        sonuc["sayi"] = istemci.get("/kayitlar/bekleyen-izle", headers=amir, params={"bilinen": sayi, "sure": 20}).json()["sayi"]
        sonuc["sure"] = time.monotonic() - t
    is_ = threading.Thread(target=izle)
    is_.start()
    time.sleep(1.2)
    assert is_.is_alive()                    # değişiklik yokken bekler
    assert istemci.post("/kapat", data={"sicil": "00123", "parca_kodu": "P-1001", "adet": "5"}).status_code == 200
    is_.join(15)
    assert sonuc["sayi"] == sayi + 1 and sonuc["sure"] < 10


# ---------- 12: eski sunucu sürümü açılmaz ----------

def test_eski_sunucu_surumu_acilmaz(istemci):
    surum_kilidi.denetle(vt, "9.0.0")
    with pytest.raises(surum_kilidi.EskiSurum, match="9.0.0"):
        surum_kilidi.denetle(vt, "1.9.9")
    assert _sql("SELECT surum FROM TblSunucuSurumu") == [{"surum": "9.0.0"}]
    surum_kilidi.denetle(vt, "9.0")          # aynı sürüm
    surum_kilidi.denetle(vt, "9.0.1")
    assert _sql("SELECT surum FROM TblSunucuSurumu") == [{"surum": "9.0.1"}]


PRES_YAP = {"makine_turu": "PRES", "cnc_turu": None, "pres_turu": "Hidrolik", "tonaj": 100}
CNC_YAP = {"makine_turu": "CNC", "cnc_turu": "TORNA", "pres_turu": None, "tonaj": None}


@pytest.mark.parametrize("ad,yeni,nerede", [("Mk 100", CNC_YAP, "kalıp bağlantılarında"), ("Mk 300", PRES_YAP, "parça tanımlarında")])
def test_kullanilan_makinenin_turu_degistirilemez_mesaji_anlasilir(istemci, amir, ad, yeni, nerede):
    """"Seçilen makine bir pres değil" diyordu; oysa kimse makine seçmiyor, makinenin türü değiştiriliyor."""
    mid = _sql("SELECT id FROM TblMakine WHERE makine_kodu = ?", [ad])[0]["id"]
    r = istemci.put(f"/tanimlar/makine/{mid}", headers=amir, json=yeni)
    assert r.status_code == 400 and r.json()["hata"].startswith("Makine türü değiştirilemez") and nerede in r.json()["hata"]
    assert _sql("SELECT makine_turu FROM TblMakine WHERE id = ?", [mid])[0]["makine_turu"] != yeni["makine_turu"]


def test_kullanilmayan_makinenin_turu_degisir(istemci, amir):
    yeni = istemci.post("/tanimlar/makine", headers=amir, json={"makine_kodu": "Mk 900", **CNC_YAP}).json()
    r = istemci.put(f"/tanimlar/makine/{yeni['id']}", headers=amir, json=PRES_YAP)
    assert r.status_code == 200 and r.json()["makine_turu"] == "PRES", r.text


def test_kapanirken_bekleyen_ekranlar_sunucuyu_tutmaz(istemci, amir, monkeypatch):
    """Açık masaüstü ekranı varken sunucunun kapanması 20 saniyeyi buluyor, bu sürede tabletler bağlanamıyordu."""
    import signal
    import time
    import sunucu
    from app import config
    monkeypatch.setattr(config, "KAPANIYOR", False, raising=False)
    s = sunucu.hazirla()
    s.handle_exit(signal.SIGINT, None)
    assert s.should_exit
    sayi = istemci.get("/kayitlar/bekleyen-izle", headers=amir, params={"sure": 0}).json()["sayi"]
    basla = time.monotonic()
    r = istemci.get("/kayitlar/bekleyen-izle", headers=amir, params={"bilinen": sayi, "sure": 8})
    assert r.json() == {"sayi": sayi} and time.monotonic() - basla < 4


def test_cok_parcali_makinede_toplam_saat_kaymaz(istemci):
    """Her parça önce yuvarlanıp sonra toplanıyordu: 10 dakikalık 6 iş 1 saat yerine 1,02 saat çıkıyor, tam dolu makine
    taşmış görünüyor, iş yükü ile simülasyon aynı makineye başka toplam yazıyordu."""
    from app.makine_is_yuku import makine_is_yuku
    from app.simulasyon import simule
    with vt.islem() as db:
        db.calistir("UPDATE TblMakine SET kapasite = 1 WHERE makine_kodu = 'Mk 100'")
        for hafta in ("2026-10-05", "2026-10-12"):
            for i in range(6):
                if hafta == "2026-10-05":
                    db.ekle("TblParca", {"kod": f"KY-{i}", "kalip_id": 1})
                db.ekle("TblIsciVardiyaKayit", {"sicil_no": "00101", "vardiya_tarih": hafta, "giris_zamani": f"{hafta} 08:00:00",
                        "kapanis_zamani": f"{hafta} 08:10:00", "makine_kodu": "Mk 100", "parca_kodu": f"KY-{i}", "adet": 1})
        yuk = next(m for m in makine_is_yuku(db, "2026-10")["makineler"] if m["makine_kodu"] == "Mk 100")
        sim = {m["makine_kodu"]: m for m in simule(db, "2026-10", [
            {"kaynak": "Mk 100", "parca": f"KY-{i}", "hedef": "Mk 170", "oran": 1} for i in range(3)])["makineler"]}
    t = yuk["toplam"]
    assert t["saat"] == 2 and t["haftalar"]["H41"] == {"adet": 6, "saat": 1, "doluluk": 100}
    assert sim["Mk 100"]["once"]["saat"] == 2 and sim["Mk 100"]["once"]["haftalar"]["H41"] == {"saat": 1, "doluluk": 100}
    assert sim["Mk 100"]["sonra"]["saat"] == sim["Mk 170"]["sonra"]["saat"] == 1
    assert yuk["parcalar"][0]["haftalar"]["H41"]["saat"] == 0.17         # satırlar ekrandaki gibi yuvarlı kalır
