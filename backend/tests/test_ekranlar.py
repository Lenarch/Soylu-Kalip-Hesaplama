"""Menüde "yakında" duran ekranların sunucu uçları: Makineler, Kalıp tanımları, Parça tanımları, Çalışanlar, Raporlar.

Örnek veri (db/seed.sql): Mk 100 ve Mk 170 pres, Mk 300 CNC. Mehmet Yılmaz (00101, usta) Mk 100 ve Mk 170 yetkili,
Burak (00123) yalnız Mk 100, Ahmet Demir (00150) CNC operatörü. 2026-12-14 1. vardiyada Burak Mk 100'e, Ahmet Demir Mk 300'e atanmış.
"""
import datetime as dt

from app.db import vt


# ---------- 1) Makineler (vardiya ataması) ----------

def _gun(c, kim, tarih="2026-12-14", **p):
    return c.get("/atama/gun", headers=kim, params={"tarih": tarih, **p})


def test_makineler_gunun_plani(istemci, amir):
    v = _gun(istemci, amir).json()
    assert v["sistem"] == "3_VARDIYA" and v["sistemler"] == ["3_VARDIYA", "2_VARDIYA"]
    assert [x["sira"] for x in v["vardiyalar"]] == [1, 2, 3]
    assert [m["makine_kodu"] for m in v["makineler"]] == ["Mk 100", "Mk 170", "Mk 300"]     # presler önce
    m = {x["makine_kodu"]: x for x in v["makineler"]}
    assert m["Mk 100"]["takili_kalip"] == "K-001" and m["Mk 300"]["takili_kalip"] is None
    # Prese yalnız yetkililer, CNC'ye CNC operatörleri
    assert [i["ad"] for i in m["Mk 100"]["uygun_isciler"]] == ["Burak", "Mehmet Yılmaz"]
    assert [i["ad"] for i in m["Mk 170"]["uygun_isciler"]] == ["Mehmet Yılmaz"]
    assert [i["ad"] for i in m["Mk 300"]["uygun_isciler"]] == ["Ahmet Demir"]
    assert [(a["isci_ad"], a["makine_kodu"], a["sira"]) for a in v["atamalar"]] == [("Ahmet Demir", "Mk 300", 1), ("Burak", "Mk 100", 1)]
    # 1. vardiyada 2 kişi var, usta yok: uyarı verisi; boş vardiyada uyarı yok
    u = {x["vardiya_id"]: x for x in v["ustalar"]}
    assert v["en_az_usta"] == 2
    assert (u[1]["atanan"], u[1]["sayi"]) == (2, 0) and (u[2]["atanan"], u[2]["sayi"]) == (0, 0)


def test_makineler_usta_sayisi_ve_atama(istemci, amir):
    r = istemci.post("/atama", headers=amir, json={"tarih": "2026-12-14", "vardiya_id": 1, "isci_id": 1, "makine_id": 2})
    assert r.status_code == 201, r.text
    v = _gun(istemci, amir).json()
    u = next(x for x in v["ustalar"] if x["vardiya_id"] == 1)
    assert (u["atanan"], u["sayi"], u["adlar"]) == (3, 1, ["Mehmet Yılmaz"])
    assert {a["isci_ad"]: a["usta_mi"] for a in v["atamalar"]} == {"Ahmet Demir": 0, "Burak": 0, "Mehmet Yılmaz": 1}
    # Uyarı engel değildir: usta azken de atama yapılır; atama kaldırılınca plan güncellenir
    assert istemci.delete(f"/atama/{r.json()['id']}", headers=amir).status_code == 204
    assert len(_gun(istemci, amir).json()["atamalar"]) == 2


def test_makineler_secilen_duzen_ve_hatali_girdi(istemci, amir):
    v = _gun(istemci, amir, sistem="2_VARDIYA").json()
    assert v["sistem"] == "2_VARDIYA" and [x["sira"] for x in v["vardiyalar"]] == [1, 2] and v["atamalar"] == []
    # O gün yalnız 2'li düzende atama varsa varsayılan o olur
    r = istemci.post("/atama", headers=amir, json={"tarih": "2026-12-15", "vardiya_id": 4, "isci_id": 1, "makine_id": 1})
    assert r.status_code == 201, r.text
    assert _gun(istemci, amir, tarih="2026-12-15").json()["sistem"] == "2_VARDIYA"
    assert _gun(istemci, amir, sistem="4_VARDIYA").status_code == 400
    assert _gun(istemci, amir, tarih="14.12.2026").status_code == 400
    assert istemci.get("/atama/gun", headers=amir).status_code == 422


def test_makineler_acik_isler_yalniz_bugun(istemci, amir):
    simdi = dt.datetime.now().replace(microsecond=0)
    with vt.islem() as db:
        db.calistir("INSERT INTO TblIsciVardiyaKayit (sicil_no, vardiya_tarih, giris_zamani, makine_kodu) VALUES ('00101', ?, ?, 'Mk 170')",
                    [simdi.date().isoformat(), simdi.isoformat(sep=" ")])
    bugun = {m["makine_kodu"]: m["acik_isler"] for m in _gun(istemci, amir, tarih=simdi.date().isoformat()).json()["makineler"]}
    assert bugun["Mk 170"] == [{"ad": "Mehmet Yılmaz", "sicil_no": "00101"}] and bugun["Mk 100"] == []
    assert all(not m["acik_isler"] for m in _gun(istemci, amir).json()["makineler"])      # geçmiş gün


def test_makineler_pasif_isci_listede_yok(istemci, amir):
    assert istemci.put("/tanimlar/isci/2", headers=amir, json={"aktif": False}).status_code == 200
    m = {x["makine_kodu"]: x for x in _gun(istemci, amir).json()["makineler"]}
    assert [i["ad"] for i in m["Mk 100"]["uygun_isciler"]] == ["Mehmet Yılmaz"]


# ---------- 2) Kalıp tanımları ----------
# Örnek veri: K-001 (Mk 100, Mk 170'e bağlı; Mk 100'e takılı), K-002 (Mk 170'e bağlı ve takılı). Mk 100 160 ton, Mk 170 250 ton.

def test_kalip_pres_tonaji_bos_olabilir_ve_denetlenir(istemci, amir):
    r = istemci.post("/tanimlar/kalip", headers=amir, json={"referans_id": "K-003"})
    assert r.status_code == 201 and r.json()["pres_tonaji"] is None
    kid = r.json()["id"]
    assert istemci.put(f"/tanimlar/kalip/{kid}", headers=amir, json={"pres_tonaji": 200}).json()["pres_tonaji"] == 200
    assert istemci.put(f"/tanimlar/kalip/{kid}", headers=amir, json={"pres_tonaji": 0}).status_code == 400
    # 200 ton isteyen kalıp 160 tonluk Mk 100'e bağlanamaz, 250 tonluk Mk 170'e bağlanır
    r = istemci.post("/tanimlar/kalip_pres", headers=amir, json={"kalip_id": kid, "pres_id": 1})
    assert r.status_code == 400 and "en az 200 tonluk" in r.json()["hata"] and "Mk 100 160 ton" in r.json()["hata"]
    r = istemci.post("/tanimlar/kalip_pres", headers=amir, json={"kalip_id": kid, "pres_id": 2})
    assert r.status_code == 201, r.text
    # Bağlıyken kalıbın tonajı presin üstüne çıkamaz, presin tonajı kalıbın altına inemez
    r = istemci.put(f"/tanimlar/kalip/{kid}", headers=amir, json={"pres_tonaji": 300})
    assert r.status_code == 400 and "Mk 170 250 ton" in r.json()["hata"]
    r = istemci.put("/tanimlar/makine/2", headers=amir, json={"tonaj": 150})
    assert r.status_code == 400 and "K-003 200 ton" in r.json()["hata"]
    assert istemci.put("/tanimlar/makine/2", headers=amir, json={"tonaj": 220}).status_code == 200
    # Tonajı boş kalıpta denetim yok
    assert istemci.post("/tanimlar/kalip_pres", headers=amir, json={"kalip_id": 2, "pres_id": 1}).status_code == 201


def test_kalip_silme_sebebi_soylenir(istemci, amir):
    r = istemci.delete("/tanimlar/kalip/2", headers=amir)
    assert r.status_code == 400 and "Mk 170 presine takılı" in r.json()["hata"]
    assert istemci.put("/tanimlar/kalip/2/takili", headers=amir, json={"pres_id": None}).status_code == 200
    r = istemci.delete("/tanimlar/kalip/2", headers=amir)
    assert r.status_code == 400 and "parçası var" in r.json()["hata"] and "P-1002" in r.json()["hata"]
    kid = istemci.post("/tanimlar/kalip", headers=amir, json={"referans_id": "K-009"}).json()["id"]
    bag = istemci.post("/tanimlar/kalip_pres", headers=amir, json={"kalip_id": kid, "pres_id": 1}).json()["id"]
    r = istemci.delete(f"/tanimlar/kalip/{kid}", headers=amir)
    assert r.status_code == 400 and "pres bağlantılarını kaldır" in r.json()["hata"]
    assert istemci.delete(f"/tanimlar/kalip_pres/{bag}", headers=amir).status_code == 204
    assert istemci.delete(f"/tanimlar/kalip/{kid}", headers=amir).status_code == 204       # amir de siler


def test_kalip_preste_tek_kalip_amir_elle_takar(istemci, amir):
    """Mk 170'te K-002 takılı; amir K-001'i Mk 170'e takınca K-002 sökülür, K-001 Mk 100'den düşer."""
    r = istemci.put("/tanimlar/kalip/1/takili", headers=amir, json={"pres_id": 2})
    assert r.status_code == 200 and r.json()["pres"] == "Mk 170" and r.json()["sokulen"] == "K-002"
    takili = istemci.get("/tanimlar/kalip-takili", headers=amir).json()
    assert [(t["kalip"], t["pres"]) for t in takili] == [("K-001", "Mk 170")]


# ---------- 3) Parça tanımları ----------
# Örnek veri: P-1001 (K-001), P-1002 (K-002), C-2001 (CNC Mk 300). PO-5501 siparişi P-1001'i, örnek iş kaydı P-1001'i kullanır.

def test_parca_ozeti(istemci, amir):
    o = istemci.get("/tanimlar/parca-ozet", headers=amir).json()
    p = {x["kod"]: x for x in o["parcalar"]}
    assert list(p) == ["C-2001", "P-1001", "P-1002"]
    assert (p["P-1001"]["kalip"], p["P-1001"]["presler"], p["P-1001"]["takili_pres"]) == ("K-001", ["Mk 100", "Mk 170"], "Mk 100")
    assert (p["P-1001"]["siparis_sayisi"], p["P-1001"]["is_sayisi"]) == (1, 1)
    assert (p["P-1002"]["presler"], p["P-1002"]["takili_pres"], p["P-1002"]["siparis_sayisi"]) == (["Mk 170"], "Mk 170", 0)
    assert (p["C-2001"]["cnc"], p["C-2001"]["kalip"], p["C-2001"]["presler"]) == ("Mk 300", None, [])
    assert [(k["referans_id"], k["presler"]) for k in o["kaliplar"]] == [("K-001", ["Mk 100", "Mk 170"]), ("K-002", ["Mk 170"])]
    assert [m["makine_kodu"] for m in o["cncler"]] == ["Mk 300"]


def test_yapilamayan_parca_reddedilir(istemci, amir):
    """Kalıbı hiçbir prese bağlı olmayan parça tanımlanamaz; parçası olan kalıbın son pres bağlantısı kaldırılamaz."""
    kid = istemci.post("/tanimlar/kalip", headers=amir, json={"referans_id": "K-005"}).json()["id"]
    r = istemci.post("/tanimlar/parca", headers=amir, json={"kod": "P-5", "kalip_id": kid})
    assert r.status_code == 400 and "hiçbir prese bağlı değil" in r.json()["hata"]
    r = istemci.put("/tanimlar/parca/2", headers=amir, json={"kalip_id": kid, "cnc_id": None})
    assert r.status_code == 400 and "hiçbir prese bağlı değil" in r.json()["hata"]
    bag = istemci.post("/tanimlar/kalip_pres", headers=amir, json={"kalip_id": kid, "pres_id": 1}).json()["id"]
    r = istemci.post("/tanimlar/parca", headers=amir, json={"kod": "P-5", "ad": "Kapak", "kalip_id": kid})
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    r = istemci.delete(f"/tanimlar/kalip_pres/{bag}", headers=amir)
    assert r.status_code == 400 and "son pres bağlantısı" in r.json()["hata"] and "P-5" in r.json()["hata"]
    # Ne kalıp ne CNC / ikisi birden: veritabanı kuralı
    assert istemci.post("/tanimlar/parca", headers=amir, json={"kod": "P-6"}).status_code == 400
    assert istemci.post("/tanimlar/parca", headers=amir, json={"kod": "P-6", "kalip_id": 1, "cnc_id": 3}).status_code == 400
    # Kalıptan CNC'ye taşınabilir (ikisi birlikte değişir); CNC olmayan makineye bağlanamaz
    assert istemci.put(f"/tanimlar/parca/{pid}", headers=amir, json={"kalip_id": None, "cnc_id": 1}).status_code == 400
    r = istemci.put(f"/tanimlar/parca/{pid}", headers=amir, json={"kalip_id": None, "cnc_id": 3})
    assert r.status_code == 200 and r.json()["cnc_id_ad"] == "Mk 300"


def test_parca_silme_sebebi(istemci, amir):
    r = istemci.delete("/tanimlar/parca/1", headers=amir)        # P-1001: iş kaydı ve sipariş var
    assert r.status_code == 400 and "silinemez" in r.json()["hata"]
    with vt.islem() as db:
        db.calistir("INSERT INTO TblSiparis (siparis_no, musteri_id, parca_id, miktar) VALUES ('PO-9', 1, 2, 10)")
    r = istemci.delete("/tanimlar/parca/2", headers=amir)        # P-1002: yalnız sipariş
    assert r.status_code == 400 and "P-1002 parçası 1 siparişte kullanılıyor" in r.json()["hata"]
    assert istemci.delete("/tanimlar/parca/3", headers=amir).status_code == 204     # C-2001: kullanılmıyor


def test_isci_yalniz_takili_kalibin_parcalarini_gorur(istemci, amir):
    from app import kayit_servisi as ks
    simdi = dt.datetime.now()
    with vt.islem() as db:
        oncesi = {p["kod"] for p in ks.form_listeleri(db, "00123", simdi)["parcalar"] if p["makine_kodu"] == "Mk 100"}
    assert oncesi == {"P-1001"}
    assert istemci.put("/tanimlar/kalip/1/takili", headers=amir, json={"pres_id": None}).status_code == 200      # K-001 sökülür
    with vt.islem() as db:
        assert not [p for p in ks.form_listeleri(db, "00123", simdi)["parcalar"] if p["makine_kodu"] == "Mk 100"]
        assert ks.takili_parcalar(db, "Mk 100") == []
        assert [p["kod"] for p in ks.uygun_parcalar(db, "Mk 100")] == ["P-1001"]      # tanımlı ama takılı değil


# ---------- 4) Çalışanlar ----------
# Örnek veri: Mehmet Yılmaz (id 1, PRES, usta, Mk 100 + Mk 170 yetkili), Burak (id 2, PRES, Mk 100), Ahmet Demir (id 3, CNC).

def test_gorev_yetki_ve_atamayla_degismez(istemci, amir):
    r = istemci.put("/tanimlar/isci/2", headers=amir, json={"operator_turu": "CNC"})
    assert r.status_code == 400 and "pres yetkileri var (Mk 100)" in r.json()["hata"]
    # Ahmet'in yalnız geçmiş günde ataması var: görevi değişir
    assert istemci.put("/tanimlar/isci/3", headers=amir, json={"operator_turu": "AMBAR"}).status_code == 200
    yeni = istemci.post("/tanimlar/isci", headers=amir, json={"SicilNo": "00778", "ad": "Cnc İki", "operator_turu": "CNC"}).json()
    yarin = (dt.date.today() + dt.timedelta(days=1)).isoformat()
    r = istemci.post("/atama", headers=amir, json={"tarih": yarin, "vardiya_id": 1, "isci_id": yeni["id"], "makine_id": 3})
    assert r.status_code == 201, r.text
    r = istemci.put(f"/tanimlar/isci/{yeni['id']}", headers=amir, json={"operator_turu": "PRES"})
    assert r.status_code == 400 and "vardiyaya atanmış" in r.json()["hata"]
    # Pres yetkisi yalnız pres operatörüne (veritabanı kuralı)
    r = istemci.post("/tanimlar/isci_pres", headers=amir, json={"isci_id": yeni["id"], "pres_id": 1})
    assert r.status_code == 400 and "PRES operatörüne" in r.json()["hata"]


def test_isci_silme_sebebi(istemci, amir):
    i = istemci.post("/tanimlar/isci", headers=amir, json={"SicilNo": "00779", "ad": "Yanlış Kayıt", "operator_turu": "PRES"}).json()
    y = istemci.post("/tanimlar/isci_pres", headers=amir, json={"isci_id": i["id"], "pres_id": 1}).json()
    r = istemci.delete(f"/tanimlar/isci/{i['id']}", headers=amir)
    assert r.status_code == 400 and "pasife al" in r.json()["hata"]
    assert istemci.delete(f"/tanimlar/isci_pres/{y['id']}", headers=amir).status_code == 204
    assert istemci.delete(f"/tanimlar/isci/{i['id']}", headers=amir).status_code == 204
    assert istemci.delete("/tanimlar/isci/2", headers=amir).status_code == 400          # İstek: iş kaydı var


def test_usta_isaretinin_yetkisi_yok(istemci, mudur):
    """Usta işaretli işçi programa giremez (işçiler kullanıcı değildir); usta yalnız vardiya uyarısında sayılır."""
    assert istemci.post("/oturum/giris", json={"kullanici_adi": "00101", "sifre": "00101"}).status_code == 401
    kullanicilar = {k["kullanici_adi"] for k in istemci.get("/kullanicilar", headers=mudur).json()}
    assert kullanicilar == {"amir", "mudur"}


# ---------- 5) Raporlar ----------
# Örnek veri: 2026-12-14 Mk 100'de Burak'ın işi: 1200 parça, ara ölçüm 10 dk (işçi kaynaklı), pres arızası 25 dk.

def test_duruslar_kaynaga_gore(istemci, amir):
    r = istemci.get("/rapor/durus-kaynak", headers=amir, params={"bas": "2026-12-01", "bit": "2026-12-31"})
    assert r.status_code == 200, r.text
    v = r.json()
    assert (v["toplam_dakika"], v["kayit"]) == (35, 1)
    k = {x["kaynak"]: x for x in v["kaynaklar"]}
    assert set(k) == {"ISCI", "KALIP", "MAKINE", "YOK"}
    assert k["ISCI"]["dakika"] == 10 and [s["etiket"] for s in k["ISCI"]["sebepler"]] == ["Ara ölçüm"]
    # Toplamlar /rapor/durus ile aynı; kaynakların toplamı toplam duruş
    eski = {(x["kaynak"] or "YOK"): x["dakika"] for x in istemci.get("/rapor/durus", headers=amir,
                                                                       params={"bas": "2026-12-01", "bit": "2026-12-31"}).json()["kaynaklar"]}
    assert {a: x["dakika"] for a, x in k.items()} == eski and sum(eski.values()) == 35
    assert v["makineler"] == [{"makine_kodu": "Mk 100", "kayit": 1, "toplam": 35, "kaynaklar": {a: x["dakika"] for a, x in k.items()}}]
    # Performans yüzdesi yok
    assert "%" not in r.text and "yuzde" not in r.text and "performans" not in r.text.lower()


def test_duruslar_bos_aralik_ve_hatali_tarih(istemci, amir):
    v = istemci.get("/rapor/durus-kaynak", headers=amir, params={"bas": "2026-11-01", "bit": "2026-11-30"}).json()
    assert v["toplam_dakika"] == 0 and v["makineler"] == [] and all(not k["sebepler"] for k in v["kaynaklar"])
    assert istemci.get("/rapor/durus-kaynak", headers=amir, params={"bas": "2026-12-31", "bit": "2026-12-01"}).status_code == 400
    assert istemci.get("/rapor/durus-kaynak", headers=amir, params={"bas": "1.12.2026", "bit": "2026-12-31"}).status_code == 400


def test_isci_aylik_uretim_parca_sayisi_ve_ortalama(istemci, amir):
    v = istemci.get("/rapor/isci-aylik", headers=amir, params={"bas_ay": "2026-11", "bit_ay": "2026-12"}).json()
    b = next(x for x in v["satirlar"] if x["sicil_no"] == "00123")
    assert b["aylar"] == {"2026-11": 0, "2026-12": 1200} and b["toplam"] == 1200 and b["ortalama"] == 600


def test_ekranlarda_adet_degil_parca_sayisi(istemci, amir):
    """Görünen yazılarda "adet" yerine "parça sayısı" (veritabanı sütunu adet kalır)."""
    from pathlib import Path
    kok = Path(__file__).resolve().parents[2]
    js = (kok / "masaustu" / "arayuz" / "uygulama.js").read_text(encoding="utf-8")
    html = (kok / "backend" / "app" / "templates" / "form.html").read_text(encoding="utf-8")
    import re
    gorunen = re.findall(r'"[^"\n]*\b[Aa]det\b[^"\n]*"|`[^`\n]*\b[Aa]det\b[^`\n]*`', js)
    assert not [g for g in gorunen if not re.fullmatch(r'["`](adet|ADET)["`]', g) and "x.adet" not in g and "p.adet" not in g
                and "toplam_adet" not in g and "{adet:" not in g], gorunen
    assert "Üretilen parça sayısı" in html and "Üretilen adet" not in html
    r = istemci.put("/kayitlar/1", headers=amir, json={"adet": "x"})
    assert r.status_code == 400 and "Parça sayısı" in r.json()["hata"]
