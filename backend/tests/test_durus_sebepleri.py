"""Duruş sebepleri: amir listeyi düzenler; işçi yalnız makinesine ve takılı kalıbına uyan sebepleri görür."""
import re
from pathlib import Path

import pytest
import vt_hazirla
from app import durus
from app.db import vt

DB = Path(__file__).resolve().parents[2] / "db"
YENI = {"ad": "Sensör arızası", "kaynak": "MAKINE"}


@pytest.fixture()
def ekle(istemci, amir):
    def f(**v):
        r = istemci.post("/durus-sebepleri", headers=amir, json={**YENI, **v})
        assert r.status_code == 201, r.text
        return r.json()
    return f


def _basla(istemci, sicil="00101", makine="Mk 100"):
    assert istemci.post("/basla", data={"sicil": sicil, "makine_kodu": makine}, follow_redirects=False).status_code == 303


def _form(istemci, sicil="00101"):
    return istemci.get("/form", params={"sicil": sicil}).text


def _kapat(istemci, sicil="00101", parca="P-1001", **v):
    return istemci.post("/kapat", data={"sicil": sicil, "parca_kodu": parca, "adet": "10", **v})


def _son(istemci, amir):
    return istemci.get("/kayitlar", headers=amir, params={"adet": 1}).json()[0]


def _rapor(istemci, amir):
    return istemci.get("/rapor/durus?bas=2026-01-01&bit=2099-12-31", headers=amir).json()


def test_ilk_liste_her_yerde_ayni(istemci, amir):
    """Kurulum dosyaları, test şeması ve kod aynı 13 sebebi, aynı kaynakla taşır."""
    satir = re.compile(r"\(N?'([^']+)', (?:'(\w+)'|NULL), '(\w+)'\)")
    beklenen = [(ad, k or "", s) for s, ad, k in durus.TEMEL_SEBEPLER]
    for dosya in (DB / "schema.sql", DB / "kurulum_sqlexpress.sql", Path(__file__).parent / "schema_sqlite.sql"):
        metin = dosya.read_text(encoding="utf-8-sig").split("INSERT INTO TblDurusSebebi (ad, kaynak, sutun) VALUES")[1].split(";")[0]
        assert satir.findall(metin) == beklenen, dosya.name
    liste = istemci.get("/durus-sebepleri", headers=amir).json()
    assert [(s["etiket"], s["kaynak"] or "", s["ad"]) for s in liste] == beklenen and all(s["aktif"] for s in liste)


def test_amir_ve_mudur_ekler_girissiz_eklenemez(istemci, amir, mudur):
    assert istemci.post("/durus-sebepleri", json=YENI).status_code == 401
    assert istemci.get("/durus-sebepleri").status_code == 401
    r = istemci.post("/durus-sebepleri", headers=amir, json=YENI).json()
    assert r["ad"] == f"s{r['id']}" and r["kaynak"] == "MAKINE" and r["aktif"] and r["makine"] is None
    assert istemci.put(f"/durus-sebepleri/{r['id']}", headers=mudur, json={"kaynak": "ISCI"}).json()["kaynak"] == "ISCI"
    with vt.islem() as db:
        assert [x["islem"] for x in db.sorgu("SELECT islem FROM TblIslemKaydi WHERE tablo = 'TblDurusSebebi' ORDER BY id")] == ["EKLE", "DUZELT"]


@pytest.mark.parametrize("veri, mesaj", [
    ({"ad": ""}, "Sebep boş"), ({"ad": "x" * 61}, "en fazla 60"), ({"kaynak": None}, "Kaynak boş"), ({"kaynak": "HAVA"}, "ISCI, KALIP, MAKINE"),
    ({"makine_id": 99}, "makine kayıtlı değil"), ({"kalip_id": 99}, "kalıp kayıtlı değil"), ({"makine_id": 3, "kalip_id": 1}, "takılamaz"),
    ({"ad": "PRES ARIZASI"}, "zaten var"), ({"sutun": "adet"}, "Tanınmayan alan")])
def test_hatali_sebep_reddedilir(istemci, amir, veri, mesaj):
    r = istemci.post("/durus-sebepleri", headers=amir, json={**YENI, **veri})
    assert r.status_code == 400 and mesaj in r.json()["hata"], r.text


def test_ayni_ad_baska_makinede_olur_kaldirilan_yeniden_acilir(istemci, amir, ekle):
    ekle(makine_id=1)
    ekle(makine_id=2)
    s = ekle()
    istemci.put(f"/durus-sebepleri/{s['id']}", headers=amir, json={"aktif": False})
    r = istemci.post("/durus-sebepleri", headers=amir, json=YENI)
    assert r.status_code == 400 and "yeniden açabilirsin" in r.json()["hata"]
    assert istemci.put(f"/durus-sebepleri/{s['id']}", headers=amir, json={"aktif": True}).json()["aktif"]


def test_diger_degistirilemez(istemci, amir):
    d = istemci.get("/durus-sebepleri", headers=amir).json()[-1]
    assert d["sabit"] and istemci.put(f"/durus-sebepleri/{d['id']}", headers=amir, json={"aktif": False}).status_code == 400
    assert istemci.put("/durus-sebepleri/999", headers=amir, json={"aktif": False}).status_code == 404


def test_isci_yalniz_makinesine_ve_takili_kalibina_uyani_gorur(istemci, amir, ekle):
    """Seed: K-001 Mk 100'e, K-002 Mk 170'e takılı. Mk 300 CNC."""
    ekle(ad="Genel sebep")
    ekle(ad="Yüz makinesi", makine_id=1)
    ekle(ad="Yüzyetmiş makinesi", makine_id=2)
    ekle(ad="Birinci kalıp", kalip_id=1)
    ekle(ad="İkinci kalıp", kalip_id=2)
    ekle(ad="Birinci kalıp yüzyetmişte", kalip_id=1, makine_id=2)
    _basla(istemci)
    f = _form(istemci)
    assert all(a in f for a in ("Genel sebep", "Yüz makinesi", "Birinci kalıp", "Pres arızası"))
    assert not any(a in f for a in ("Yüzyetmiş makinesi", "İkinci kalıp", "Birinci kalıp yüzyetmişte"))
    _basla(istemci, "00150", "Mk 300")
    f = _form(istemci, "00150")
    assert "Genel sebep" in f and not any(a in f for a in ("Yüz makinesi", "Birinci kalıp", "İkinci kalıp"))


def test_eklenen_sebep_kayda_toplama_gecmise_ve_rapora_girer(istemci, amir, ekle):
    s, k = ekle(), ekle(ad="Kalıp sıkışması", kaynak="KALIP", kalip_id=1)
    once = {y["kaynak"]: y["dakika"] for y in _rapor(istemci, amir)["kaynaklar"]}
    _basla(istemci)
    assert _kapat(istemci, **{s["ad"]: "40", k["ad"]: "5", "pres_arizasi": "10"}).status_code == 200
    x = _son(istemci, amir)
    assert x[s["ad"]] == 40 and x[k["ad"]] == 5 and x["pres_arizasi"] == 10 and x["toplam_durus"] == 55
    g = " ".join(str(y["yeni_deger"]) for y in istemci.get(f"/kayitlar/{x['id']}/gecmis", headers=amir).json())
    assert s["ad"] in g and "ek_durus" not in g
    r = _rapor(istemci, amir)
    assert {"ad": s["ad"], "etiket": "Sensör arızası", "kaynak": "MAKINE", "dakika": 40} in r["sebepler"]
    sonra = {y["kaynak"]: y["dakika"] for y in r["kaynaklar"]}
    assert {a: sonra[a] - once[a] for a in sonra} == {"ISCI": 0, "KALIP": 5, "MAKINE": 50, None: 0}
    assert sum(sonra.values()) == sum(m["toplam_durus"] for m in r["makineler"])


def test_sinirlar_eklenen_sebepte_de_gecerli(istemci, ekle):
    s = ekle()
    _basla(istemci)
    for v in ("661", "-1", "1,5"):
        r = _kapat(istemci, **{s["ad"]: v})
        assert r.status_code == 400 and "Sensör arızası" in r.text
    assert _kapat(istemci, **{s["ad"]: "660"}).status_code == 200


def test_sayfa_acikken_kaldirilan_sebebin_dakikasi_kaybolmaz(istemci, amir, ekle):
    s = ekle()
    _basla(istemci)
    istemci.put(f"/durus-sebepleri/{s['id']}", headers=amir, json={"aktif": False})
    assert "Sensör arızası" not in _form(istemci)
    r = _kapat(istemci, **{s["ad"]: "30", "ara_olcum": "7"})
    assert r.status_code == 400 and "artık bu makinenin duruş listesinde yok. 30 dakikayı" in r.text and 'value="7"' in r.text
    assert _kapat(istemci, **{s["ad"]: "", "ara_olcum": "37"}).status_code == 200


def test_kaldirilan_sebep_eski_kayitta_okunur_ve_duzeltilir(istemci, amir, ekle):
    s = ekle()
    _basla(istemci)
    _kapat(istemci, **{s["ad"]: "30"})
    kid = _son(istemci, amir)["id"]
    pres = next(x["id"] for x in istemci.get("/durus-sebepleri", headers=amir).json() if x["ad"] == "pres_arizasi")
    for sid in (s["id"], pres):
        istemci.put(f"/durus-sebepleri/{sid}", headers=amir, json={"aktif": False})
    assert istemci.get(f"/kayitlar/{kid}", headers=amir).json()[s["ad"]] == 30
    assert istemci.get("/kayitlar/1", headers=amir).json()["pres_arizasi"] == 25
    r = istemci.put(f"/kayitlar/{kid}", headers=amir, json={s["ad"]: 20})
    assert r.json()[s["ad"]] == 20 and r.json()["toplam_durus"] == 20
    r = istemci.put("/kayitlar/1", headers=amir, json={s["ad"]: 5})
    assert r.status_code == 400 and "duruş listesinde yok" in r.json()["hata"]
    r = istemci.put(f"/kayitlar/{kid}", headers=amir, json={s["ad"]: None})
    assert r.json()["toplam_durus"] == 0 and istemci.get(f"/kayitlar/{kid}", headers=amir).json().get(s["ad"], 0) == 0


def test_amir_takili_olmayan_ama_prese_tanimli_kalibin_sebebini_yazabilir(istemci, amir, ekle):
    """Eski iş düzeltilirken o günkü kalıp sökülmüş olabilir. K-001 Mk 170'e de tanımlı, ama Mk 100'de takılı."""
    s = ekle(kalip_id=1)
    d = ekle(ad="Yalnız 170", makine_id=2)
    once = istemci.get("/kayitlar/1", headers=amir).json()["toplam_durus"]
    assert istemci.put("/kayitlar/1", headers=amir, json={s["ad"]: 5}).json()["toplam_durus"] == once + 5
    assert istemci.put("/kayitlar/1", headers=amir, json={d["ad"]: 5}).status_code == 400
    uygun = {x["ad"]: x["uygun"] for x in istemci.get("/durus-sebepleri", headers=amir, params={"makine_kodu": "Mk 170"}).json()}
    assert uygun[s["ad"]] and uygun[d["ad"]]
    assert istemci.put("/kayitlar/1", headers=amir, json={"makine_kodu": "Mk 170", d["ad"]: 5}).json()["toplam_durus"] == once + 10


def test_onay_izi_eklenen_sebebi_de_kapsar(istemci, amir, ekle):
    s = ekle()
    iz = istemci.get("/kayitlar/1", headers=amir).json()["iz"]
    istemci.put("/kayitlar/1", headers=amir, json={s["ad"]: 5})
    assert istemci.post("/kayitlar/1/onayla", headers=amir, json={"iz": iz}).status_code == 409
    liste = istemci.get("/kayitlar", headers=amir).json()
    assert istemci.post("/kayitlar/1/onayla", headers=amir, json={"iz": next(x["iz"] for x in liste if x["id"] == 1)}).status_code == 200


def test_sebebe_bagli_makine_silinemez(istemci, amir, mudur, ekle):
    r = istemci.post("/tanimlar/makine", headers=mudur, json={"makine_kodu": "Mk 9", "makine_turu": "CNC", "cnc_turu": "TORNA"})
    assert r.status_code == 201, r.text
    ekle(makine_id=r.json()["id"])
    r = istemci.delete(f"/tanimlar/makine/{r.json()['id']}", headers=mudur)
    assert 400 <= r.status_code < 500, r.text


@pytest.mark.skipif(not vt_hazirla.MSSQL, reason="SQL Server gerekir")
def test_kurulum_eski_veritabanini_yukseltir(istemci):
    """Sütunu ve tabloları olmayan eski veritabanı: kurulum ekler, eski kaydın toplamı değişmez."""
    import veritabani_kur
    d = vt_hazirla.Dogrudan(vt)
    try:
        once = d.execute("SELECT toplam_durus FROM TblIsciVardiyaKayit WHERE id = 1").fetchone()[0]
        d.execute("DROP TABLE TblKayitDurus")
        d.execute("DROP TABLE TblDurusSebebi")
        d.execute("DROP INDEX cs_kayit ON TblIsciVardiyaKayit")      # eski veritabanında yok; ek_durus'u da kapsar
        d.execute("ALTER TABLE TblIsciVardiyaKayit DROP COLUMN toplam_durus")
        for (ad,) in d.execute("SELECT c.name FROM sys.objects c WHERE c.parent_object_id = OBJECT_ID('TblIsciVardiyaKayit') AND c.type IN ('C','D') "
                               "AND (OBJECT_DEFINITION(c.object_id) LIKE '%ek_durus%' OR EXISTS (SELECT 1 FROM sys.default_constraints x "
                               "WHERE x.object_id = c.object_id AND COL_NAME(x.parent_object_id, x.parent_column_id) = 'ek_durus'))").fetchall():
            d.execute(f"ALTER TABLE TblIsciVardiyaKayit DROP CONSTRAINT [{ad}]")
        d.execute("ALTER TABLE TblIsciVardiyaKayit DROP COLUMN ek_durus")
        d.execute("ALTER TABLE TblIsciVardiyaKayit ADD toplam_durus AS (ara_olcum + pres_arizasi) PERSISTED")
        for _ in range(2):                                  # ikinci çalıştırma zararsız
            veritabani_kur.kur(vt.cs, yaz=lambda m: None)
        assert d.execute("SELECT toplam_durus FROM TblIsciVardiyaKayit WHERE id = 1").fetchone()[0] == once
        assert d.execute("SELECT COUNT(*) FROM TblDurusSebebi").fetchone()[0] == 13
        assert d.execute("SELECT COUNT(*) FROM sys.indexes WHERE name IN ('cs_kayit', 'cs_siparis')").fetchone()[0] == 2
        d.execute("UPDATE TblIsciVardiyaKayit SET ek_durus = 4 WHERE id = 1")
        assert d.execute("SELECT toplam_durus FROM TblIsciVardiyaKayit WHERE id = 1").fetchone()[0] == once + 4
    finally:
        veritabani_kur.kur(vt.cs, yaz=lambda m: None)
        d.close()


def test_kaynaksiz_sebep_veritabaninda_da_reddedilir(istemci):
    """Kural "sutun = 'diger_durus'" diyordu; sutun boşken sonuç "bilinmiyor" çıkıyor, veritabanı da bunu kabul ediyordu."""
    import vt_hazirla
    from app.db import vt
    con = vt_hazirla.Dogrudan(vt)
    with pytest.raises(Exception, match="ck_sebep_kaynak"):
        con.execute("INSERT INTO TblDurusSebebi (ad) VALUES ('Kaynaksız')")


def test_kontrol_sql_butun_kurallari_calisir_bulur(istemci):
    """db/kontrol.sql her satıra "REDDEDİLDİ" yazmalı (belgedeki kurulum denetimi)."""
    from pathlib import Path
    from app.db import vt
    if vt.lehce == "sqlite":
        pytest.skip("SQL Server betiği")
    import pyodbc
    metin = (Path(__file__).resolve().parents[2] / "db" / "kontrol.sql").read_text(encoding="utf-8-sig")
    con = pyodbc.connect(vt.cs, autocommit=True)
    try:
        cur = con.execute(metin)
        yazilan = [m[1] for m in cur.messages or []]
        while cur.nextset():
            yazilan += [m[1] for m in cur.messages or []]
    finally:
        con.close()
    assert len([m for m in yazilan if "REDDEDİLDİ" in m]) == metin.count("\n (N'"), yazilan
    assert not [m for m in yazilan if "KABUL" in m]
