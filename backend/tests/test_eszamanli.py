"""Aynı anda gelen istekler (vardiya başı, çift dokunma, kesintili ağ) ve büyük veri sayıları."""
import datetime as dt
import threading
from concurrent.futures import ThreadPoolExecutor

from app import kayit_servisi as ks
from app.db import vt


def _sql(sorgu, p=()):
    with vt.islem() as db:
        return db.sorgu(sorgu, p)


def _ayni_anda(n, is_):
    """n isteği aynı anda başlatır (hepsi hazır olunca birden)."""
    bariyer = threading.Barrier(n)

    def calis(i):
        bariyer.wait()
        return is_(i)
    with ThreadPoolExecutor(n) as ex:
        return list(ex.map(calis, range(n)))


def test_ayni_makinede_ayni_anda_baslayan_tek_is_acar(istemci):
    """Vardiya başı: iki işçi aynı anda aynı makinede "Başla"ya basar → yalnız biri açılır."""
    kodlar = _ayni_anda(2, lambda i: istemci.post("/basla", data={"sicil": ["00123", "00101"][i], "makine_kodu": "Mk 100"},
                                                  follow_redirects=False).status_code)
    assert sorted(kodlar) == [303, 400]
    assert len(_sql("SELECT id FROM TblIsciVardiyaKayit WHERE makine_kodu = 'Mk 100' AND kapanis_zamani IS NULL")) == 1


def test_cift_dokunmada_tek_is_ve_baslat_ekrani(istemci):
    """Ağ kesilip "Başla" tekrar gönderilir: ikinci istek hata değil, "işe başladın" ekranına gider."""
    kodlar = _ayni_anda(3, lambda i: istemci.post("/basla", data={"sicil": "00123", "makine_kodu": "Mk 100"},
                                                  follow_redirects=False).status_code)
    assert kodlar == [303, 303, 303]
    assert len(_sql("SELECT id FROM TblIsciVardiyaKayit WHERE sicil_no = '00123' AND kapanis_zamani IS NULL")) == 1
    r = istemci.post("/basla", data={"sicil": "00123", "makine_kodu": "Mk 100"})
    assert r.status_code == 200 and "İşe başladın" in r.text and "Açık bir işin var" not in r.text
    # Başka makine seçip basarsa bu bir tekrar değildir: kural mesajı yine çıkar
    r = istemci.post("/basla", data={"sicil": "00123", "makine_kodu": "Mk 170"})
    assert r.status_code == 400 and "Açık bir işin var" in r.text


def test_cift_kapatmada_is_bir_kez_kapanir(istemci):
    """Aynı anda iki "İşi kapat": iş bir kez kapanır, adet bir kez yazılır, işlem kaydı tek."""
    istemci.post("/basla", data={"sicil": "00123", "makine_kodu": "Mk 100"})
    veri = {"sicil": "00123", "parca_kodu": "P-1001", "adet": "800"}
    kodlar = _ayni_anda(4, lambda i: istemci.post("/kapat", data=veri).status_code)
    assert kodlar == [200] * 4
    kapanan = _sql("SELECT id, adet FROM TblIsciVardiyaKayit WHERE sicil_no = '00123' AND id > 1")
    assert [k["adet"] for k in kapanan] == [800]
    assert len(_sql("SELECT id FROM TblIslemKaydi WHERE tablo = 'TblIsciVardiyaKayit' AND kayit_id = ? "
                    "AND islem = 'DUZELT'", [kapanan[0]["id"]])) == 1
    # Ağ gelince sayfa yeniden gönderilirse: "açık işin yok" değil, "zaten kapatılmıştı"
    r = istemci.post("/kapat", data=veri)
    assert r.status_code == 200 and "zaten kapatılmıştı" in r.text and "800 parça" in r.text
    # Uzun süre sonra (10 dk dışında) gelen kapat, gerçekten açık işi olmayan işçidir
    with vt.islem() as db:
        once = lambda dk: (dt.datetime.now() - dt.timedelta(minutes=dk)).strftime("%Y-%m-%d %H:%M:%S")
        db.calistir("UPDATE TblIsciVardiyaKayit SET giris_zamani = ?, kapanis_zamani = ? WHERE id = ?",
                    [once(90), once(30), kapanan[0]["id"]])
    r = istemci.post("/kapat", data=veri)
    assert r.status_code == 400 and "Açık bir işin yok" in r.text


def test_ayni_numarayla_ayni_anda_tekrarlanan_siparis_tek(istemci, amir):
    yarin = (dt.date.today() + dt.timedelta(days=1)).isoformat()
    govde = {"kaynak_idler": [1], "siparis_no": "AYNI-NO", "teslim_tarihi": yarin,
             "satirlar": [{"parca_id": 1, "miktar": 5}]}
    kodlar = _ayni_anda(12, lambda i: istemci.post("/siparis/tekrarla", headers=amir, json=govde).status_code)
    assert sorted(kodlar) == [201] + [409] * 11
    assert len(_sql("SELECT id FROM TblSiparis WHERE siparis_no = 'AYNI-NO'")) == 1


def test_bekleyen_sayisi_listeden_bagimsiz_ve_en_eski_once(istemci, amir):
    """Bugün ekranı: onay bekleyen sayısı 500 sınırına takılmaz; "en eski" gerçekten en eskidir."""
    with vt.islem() as db:
        for i in range(30):
            g = f"2026-11-{1 + i % 28:02d} 07:00:00"
            db.calistir("INSERT INTO TblIsciVardiyaKayit (sicil_no, vardiya_tarih, giris_zamani, kapanis_zamani, "
                        "makine_kodu, parca_kodu, adet, girilme_zamani) VALUES ('00123', ?, ?, ?, 'Mk 100', 'P-1001', 1, ?)",
                        [g[:10], g, g[:11] + "15:00:00", f"2026-11-01 08:{i:02d}:00"])
    istemci.post("/basla", data={"sicil": "00101", "makine_kodu": "Mk 170"})   # açık iş sayılmaz
    beklenen = _sql("SELECT COUNT(*) AS n FROM TblIsciVardiyaKayit WHERE onay_durumu <> 'ONAYLANDI' "
                    "AND kapanis_zamani IS NOT NULL")[0]["n"]
    assert istemci.get("/kayitlar/bekleyen-sayisi", headers=amir).json() == {"sayi": beklenen}
    l = istemci.get("/kayitlar", headers=amir, params={"onay_durumu": "BEKLIYOR", "kapali": True,
                                                       "eski_once": True, "adet": 3}).json()
    assert [x["girilme_zamani"][:16] for x in l] == ["2026-11-01 08:00", "2026-11-01 08:01", "2026-11-01 08:02"]
    assert all(x["kapanis_zamani"] for x in l)
    assert istemci.get("/kayitlar/bekleyen-sayisi").status_code == 401


def test_son_24_saatte_kapanan_isleri_sunucu_toplar(istemci, amir):
    """Ekran bu toplam için 5000 kaydı indiriyordu; 5000'i aşan günde toplam eksik çıkıyordu."""
    once = istemci.get("/kayitlar/son-kapanan", headers=amir).json()
    simdi = dt.datetime.now().replace(microsecond=0)
    satir = lambda kapanis, sure, adet: (((kapanis - dt.timedelta(hours=sure)).date() - dt.timedelta(days=1)).isoformat(),
                                         str(kapanis - dt.timedelta(hours=sure)), str(kapanis), adet)
    yeni = [satir(simdi - dt.timedelta(minutes=5), 8, 1)] * 5200                 # 5000 sınırına takılmaz
    yeni += [satir(simdi - dt.timedelta(hours=23, minutes=54), 72, 321),         # 72 saat sürmüş gece işi sayılır
             satir(simdi - dt.timedelta(hours=24, minutes=6), 8, 100000)]        # 24 saatten önce kapanan sayılmaz
    with vt.islem() as db:
        for s in yeni:
            db.calistir("INSERT INTO TblIsciVardiyaKayit (sicil_no, vardiya_tarih, giris_zamani, kapanis_zamani, makine_kodu, "
                        "parca_kodu, adet) VALUES ('00123', ?, ?, ?, 'Mk 100', 'P-1001', ?)", s)
    istemci.post("/basla", data={"sicil": "00101", "makine_kodu": "Mk 170"})     # açık iş sayılmaz
    v = istemci.get("/kayitlar/son-kapanan", headers=amir).json()
    assert v == {"kayit": once["kayit"] + 5201, "adet": once["adet"] + 5200 + 321}
    assert istemci.get("/kayitlar/son-kapanan").status_code == 401


def test_is_yuku_ozeti_tam_raporla_ayni_toplami_verir(istemci, amir):
    """Bugün grafiği yalnız makine toplamlarını ister; toplam, tam rapordakiyle aynı olmalı."""
    al = lambda **p: istemci.get("/rapor/makine-is-yuku", headers=amir, params={"ay": "2026-12", "yalniz_isli": True, **p}).json()
    tam, ozet = al(), al(ozet=True)
    assert ozet["haftalar"] == tam["haftalar"] and [m["makine_kodu"] for m in ozet["makineler"]] == [m["makine_kodu"] for m in tam["makineler"]]
    for o, t in zip(ozet["makineler"], tam["makineler"]):
        assert o["toplam"] == t["toplam"] and o["haftalik_kapasite"] == t["haftalik_kapasite"] and o["parcalar"] == []
    assert any(h["saat"] for m in ozet["makineler"] for h in m["toplam"]["haftalar"].values())


def test_gece_yarisi_ve_yil_gecisinde_acik_is(istemci):
    """31 Aralık gecesi açılıp 1 Ocak'ta kapanan iş: vardiya günü açıldığı gün kalır, süre doğru."""
    with vt.islem() as db:
        kid = ks.is_baslat(db, "00123", {"makine_kodu": "Mk 100"}, simdi=dt.datetime(2026, 12, 31, 23, 30))
    with vt.islem() as db:
        ks.is_kapat(db, "00123", {"parca_kodu": "P-1001", "adet": "50"}, simdi=dt.datetime(2027, 1, 1, 1, 15))
    k = _sql("SELECT vardiya_tarih, giris_zamani, kapanis_zamani FROM TblIsciVardiyaKayit WHERE id = ?", [kid])[0]
    assert str(k["vardiya_tarih"]) == "2026-12-31"
    assert str(k["kapanis_zamani"]).startswith("2027-01-01 01:15")


def test_kullanilan_kod_degistirilemez_mesaji_anlasilir(istemci, mudur):
    """Debug turu 3: iş kaydı olan makinenin/parçanın/işçinin kodu değişince "Seçilen değerlerden biri
    kayıtlı değil" diyordu (kullanıcı hiçbir şey seçmemişti)."""
    for yol, veri, ad in [("/tanimlar/makine/1", {"makine_kodu": "Mk 100X"}, "Makine kodu"),
                          ("/tanimlar/parca/1", {"kod": "P-1001X"}, "Parça kodu"),
                          ("/tanimlar/isci/2", {"SicilNo": "00999"}, "Sicil no")]:
        r = istemci.put(yol, headers=mudur, json=veri)
        assert r.status_code == 400 and r.json()["hata"].startswith(f"{ad} değiştirilemez"), r.text
    # Kullanılmayan kod değişebilir; gerçekten kayıtlı olmayan seçimde eski mesaj kalır
    yeni = istemci.post("/tanimlar/musteri", headers=mudur, json={"ad": "Deneme"}).json()
    assert istemci.put(f"/tanimlar/musteri/{yeni['id']}", headers=mudur, json={"ad": "Deneme 2"}).status_code == 200
    r = istemci.put("/tanimlar/parca/1", headers=mudur, json={"kalip_id": 999})
    assert r.status_code == 400 and "değiştirilemez" not in r.json()["hata"]


def test_amir_duzeltmesinde_akla_yatkin_sure_ve_vardiya_gunu(istemci, amir):
    """Debug turu 3: yazım hatası iş yükünü bozmasın (seed kaydı: 14.12.2026 07:02 – 15:04)."""
    u = "/kayitlar/1"
    for veri in [{"giris_zamani": "2025-12-14 07:02:00"}, {"kapanis_zamani": "2026-12-17 07:03:00"},
                 {"vardiya_tarih": "2020-01-01"}, {"vardiya_tarih": "2026-12-15"}]:
        r = istemci.put(u, headers=amir, json=veri)
        assert r.status_code == 400, (veri, r.text)
    assert _sql("SELECT giris_zamani, vardiya_tarih FROM TblIsciVardiyaKayit WHERE id = 1")[0]["vardiya_tarih"] == "2026-12-14"
    # Sınırın içi: gece vardiyası (bir önceki gün), 72 saate kadar süre, sadece adet düzeltmesi
    for veri in [{"vardiya_tarih": "2026-12-13"}, {"kapanis_zamani": "2026-12-17 07:02:00"}, {"adet": 1300}]:
        assert istemci.put(u, headers=amir, json=veri).status_code == 200, veri


def test_bakim_periyodunda_yazim_hatasi_bugun_ekranini_dusurmez(istemci, mudur):
    """99999999 gün yazılınca kaydediliyor, sonra /rapor/bakim (ve onunla Bugün ekranı) 500 veriyordu."""
    m = istemci.get("/tanimlar/makine", headers=mudur).json()[0]
    r = istemci.put(f"/tanimlar/makine/{m['id']}", headers=mudur,
                    json={"bakim_periyodu_gun": 99999999, "son_bakim_tarihi": "2026-12-01"})
    assert r.status_code == 400 and "Bakım periyodu" in r.json()["hata"]
    assert istemci.put(f"/tanimlar/makine/{m['id']}", headers=mudur, json={"bakim_periyodu_gun": 0}).status_code == 400
    # Eski/bozuk veri zaten varsa rapor o makineyi atlar, diğerlerini verir.
    with vt.islem() as db:
        db.calistir("UPDATE TblMakine SET bakim_periyodu_gun = 99999999, son_bakim_tarihi = '2026-12-01' WHERE id = ?", [m["id"]])
    b = istemci.get("/rapor/bakim", headers=mudur, params={"gun": 7})
    assert b.status_code == 200 and all(x["id"] != m["id"] for x in b.json())


def test_onaylanmis_kayit_tekrar_onaylaninca_ilk_onay_kalir(istemci, amir, mudur):
    """Yavaş ağda çift tıklama ya da ikinci amir: ikinci onay işlem kaydına yazılmamalı, onaylayan değişmemeli."""
    assert istemci.post("/kayitlar/1/onayla", headers=amir).json()["onaylayan"] == "Amir"
    for b in (amir, mudur):
        r = istemci.post("/kayitlar/1/onayla", headers=b)
        assert r.status_code == 200 and r.json()["onaylayan"] == "Amir"
    gecmis = istemci.get("/kayitlar/1/gecmis", headers=amir).json()
    assert [g["islem"] for g in gecmis].count("ONAYLA") == 1


def test_amir_duzeltmesi_acik_is_kurallarini_asamaz(istemci, amir):
    """Açık iş başka işçiye/makineye taşınınca 'işçinin tek açık işi' ve 'makinede tek açık iş' kuralları delinmesin."""
    for sicil, makine in (("00123", "Mk 100"), ("00101", "Mk 170")):
        assert istemci.post("/basla", data={"sicil": sicil, "makine_kodu": makine}, follow_redirects=False).status_code == 303
    acik = {x["sicil_no"]: x["id"] for x in _sql("SELECT id, sicil_no FROM TblIsciVardiyaKayit WHERE kapanis_zamani IS NULL")}
    r = istemci.put(f"/kayitlar/{acik['00123']}", headers=amir, json={"sicil_no": "00101"})
    assert r.status_code == 400 and "Açık bir işin var" in r.json()["hata"]
    r = istemci.put(f"/kayitlar/{acik['00123']}", headers=amir, json={"makine_kodu": "Mk 170"})
    assert r.status_code == 400 and "Mk 170 makinesinde" in r.json()["hata"]
    assert len(_sql("SELECT id FROM TblIsciVardiyaKayit WHERE sicil_no = '00101' AND kapanis_zamani IS NULL")) == 1


def test_tarih_suzgeci_bicimi_denetlenir(istemci, amir):
    """'2026-12-1' SQLite'ta metin karşılaştırmasıyla sessizce yanlış süzüyordu; SQL Server'da bozuk tarih 500 verirdi."""
    tum = istemci.get("/kayitlar", headers=amir, params={"bas": "2000-01-01"}).json()
    assert tum
    for yol, p in (("/kayitlar", {"bas": "2026-12-1"}), ("/kayitlar", {"bit": "abc"}),
                   ("/rapor/durus", {"bas": "2026-13-01", "bit": "2026-12-31"}),
                   ("/rapor/uretim", {"bas": "2026-12-01", "bit": "31.12.2026"}),
                   ("/rapor/isci", {"bas": "2026-02-30", "bit": "2026-12-31"}),
                   ("/atama", {"tarih": "2026-12-1"})):
        r = istemci.get(yol, headers=amir, params=p)
        assert r.status_code == 400 and "YYYY-AA-GG" in r.json()["hata"], (yol, p, r.text)
    assert istemci.get("/rapor/durus", headers=amir, params={"bas": "2000-01-01", "bit": "2100-12-31"}).status_code == 200


def test_iki_mudur_ayni_anda_birbirini_kapatamaz(istemci, mudur):
    """"Son aktif müdür kapatılamaz" kuralı aynı anda gelen iki istekte de geçerli: en az bir müdür kalır."""
    r = istemci.post("/kullanicilar", headers=mudur, json={"kullanici_adi": "mudur2", "ad_soyad": "İkinci", "rol": "MUDUR", "sifre": "sifre123"})
    iki = r.json()["id"]
    bir = istemci.get("/oturum/ben", headers=mudur).json()["id"]
    token = istemci.post("/oturum/giris", json={"kullanici_adi": "mudur2", "sifre": "sifre123"}).json()["token"]
    basliklar = [mudur, {"Authorization": f"Bearer {token}"}]
    for _ in range(15):
        _ayni_anda(2, lambda i: istemci.put(f"/kullanicilar/{[iki, bir][i]}", headers=basliklar[i], json={"aktif": False}).status_code)
        assert _sql("SELECT COUNT(*) AS n FROM TblKullanici WHERE rol = 'MUDUR' AND aktif = 1")[0]["n"] >= 1
        with vt.islem() as db:
            db.calistir("UPDATE TblKullanici SET aktif = 1 WHERE rol = 'MUDUR'")


def test_kullanici_ekle_araci_anlasilir_mesaj_verir(istemci, monkeypatch, capsys):
    """Kurulumda ilk müdürü açan araç: boş ad kabul etmez, aynı adda ve veritabanı kapalıyken hata dökümü basmaz."""
    import pytest
    import kullanici_ekle
    from app.hatalar import GeciciHata

    def calistir(*girdi):
        g = iter(girdi)
        monkeypatch.setattr("builtins.input", lambda _="": next(g))
        monkeypatch.setattr(kullanici_ekle.getpass, "getpass", lambda _="": "demo12345")
        kullanici_ekle.main()

    calistir("ilk", "İlk Müdür", "mudur")
    assert "Veritabanı:" in capsys.readouterr().out
    assert istemci.post("/oturum/giris", json={"kullanici_adi": "ilk", "sifre": "demo12345"}).status_code == 200
    for girdi, beklenen in ((("ilk", "X", "MUDUR"), "zaten kayıtlı"), (("  ", "X", "MUDUR"), "boş bırakılamaz"),
                            (("ali", " ", "MUDUR"), "boş bırakılamaz")):
        with pytest.raises(SystemExit, match=beklenen):
            calistir(*girdi)

    def kapali():
        raise GeciciHata()
    monkeypatch.setattr(vt, "baglan", kapali)
    with pytest.raises(SystemExit, match="bağlanılamadı"):
        calistir("can", "Can", "AMIR")


def test_ayni_kaydi_ayni_anda_silen_kisilerden_yalniz_biri_siler(istemci, mudur):
    for yol, tablo in (("/tanimlar/isci_pres/1", "TblIsciPres"), ("/atama/1", "TblVardiyaAtama")):
        kodlar = _ayni_anda(4, lambda _: istemci.delete(yol, headers=mudur).status_code)
        assert sorted(kodlar) == [204, 404, 404, 404], (yol, kodlar)
        assert len(_sql("SELECT id FROM TblIslemKaydi WHERE tablo = ? AND islem = 'SIL'", [tablo])) == 1


def test_simulasyon_uygulanirken_araya_kimse_giremez(istemci, amir, monkeypatch):
    """Plan denetlendikten sonra gelen "uygula" ve "işe başla" bekler: plan iki kez uygulanmaz, denetim ile yazma
    arasında iş başlamaz."""
    from app import simulasyon
    govde = {"ay": "2026-12", "setup_dk": 0, "aktarimlar": [{"kaynak": "Mk 100", "parca": "P-1001", "hedef": "Mk 170", "oran": 1}]}
    u = "/rapor/simulasyon/uygula"
    govde |= {"iz": istemci.post(u + "/onizleme", headers=amir, json=govde).json()["iz"], "onay": True}
    asil, bitti, sonuc, isler = simulasyon._plan, threading.Event(), {}, []

    def araya_gir(ad, is_):
        def calis():
            r = is_()
            sonuc[ad] = (r.status_code, bitti.is_set())
        isler.append(threading.Thread(target=calis))
        isler[-1].start()

    def plan(*a):
        p = asil(*a)
        if not isler:
            araya_gir("uygula", lambda: istemci.post(u, headers=amir, json=govde))
            araya_gir("basla", lambda: istemci.post("/basla", data={"sicil": "00123", "makine_kodu": "Mk 100"}, follow_redirects=False))
            isler[0].join(0.5)
            isler[1].join(0.5)
            assert not sonuc, sonuc     # ikisi de ilk uygulamanın bitmesini bekliyor
            bitti.set()
        return p
    monkeypatch.setattr(simulasyon, "_plan", plan)
    assert istemci.post(u, headers=amir, json=govde).status_code == 200
    for i in isler:
        i.join(15)
    assert sonuc == {"uygula": (409, True), "basla": (303, True)}
    assert len(_sql("SELECT id FROM TblIslemKaydi WHERE tablo = 'Simulasyon'")) == 1
    assert len(_sql("SELECT id FROM TblIslemKaydi WHERE tablo = 'TblKalipPres' AND islem = 'SIL'")) == 1


def _araya_gir(monkeypatch, ilk, ikinci):
    """`ilk` istek ilk yazmasından hemen önce durur, `ikinci` gelir (en çok 0,7 sn beklenir), sonra `ilk` sürer."""
    import re
    from app.db import Islem
    asil, durdu, devam, sonuc = Islem._calistir, threading.Event(), threading.Event(), {}

    def calistir(self, sql, params=()):
        if not durdu.is_set() and re.match(r"\s*(INSERT|UPDATE|DELETE|SET NOCOUNT ON; DECLARE @t)", sql):
            durdu.set()
            devam.wait(5)
        return asil(self, sql, params)
    with monkeypatch.context() as m:
        m.setattr(Islem, "_calistir", calistir)
        a = threading.Thread(target=lambda: sonuc.update(a=ilk()))
        b = threading.Thread(target=lambda: sonuc.update(b=ikinci()))
        a.start()
        assert durdu.wait(10)
        b.start()
        b.join(0.7)
        devam.set()
        a.join(15)
        b.join(15)
    return sonuc["a"].status_code, sonuc["b"].status_code


def test_pasife_alinan_iscinin_ustunde_acik_is_kalmaz(istemci, mudur, monkeypatch):
    basla = lambda: istemci.post("/basla", data={"sicil": "00123", "makine_kodu": "Mk 100"}, follow_redirects=False)
    pasif = lambda: istemci.put("/tanimlar/isci/2", headers=mudur, json={"aktif": False})
    assert _araya_gir(monkeypatch, pasif, basla)[0] == 200          # işçi pasif oldu, iş açılmadı
    acik = "SELECT id FROM TblIsciVardiyaKayit WHERE sicil_no = '00123' AND kapanis_zamani IS NULL"
    assert not _sql(acik)
    assert istemci.put("/tanimlar/isci/2", headers=mudur, json={"aktif": True}).status_code == 200
    assert _araya_gir(monkeypatch, basla, pasif) == (303, 409)      # iş açıldı, işçi pasif olmadı
    assert len(_sql(acik)) == 1 and _sql("SELECT aktif FROM TblIsci WHERE id = 2")[0]["aktif"]


def test_ayni_anda_ayni_duzeltme_gecmise_bir_kez_yazilir(istemci, mudur, amir, monkeypatch):
    for is_ in (lambda h: istemci.put("/kayitlar/1", headers=h, json={"adet": 999}),
                lambda h: istemci.post("/kayitlar/1/onayla", headers=h),
                lambda h: istemci.put("/tanimlar/isci/2", headers=h, json={"ad": "Yeni Ad"}),
                lambda h: istemci.put("/tanimlar/makine/1/tek-acik-is", headers=h, json={"tek_acik_is": False})):
        once = len(_sql("SELECT id FROM TblIslemKaydi"))
        assert _araya_gir(monkeypatch, lambda: is_(mudur), lambda: is_(amir)) == (200, 200)
        assert len(_sql("SELECT id FROM TblIslemKaydi")) == once + 1
    assert _sql("SELECT onaylayan_kullanici_id AS k FROM TblIsciVardiyaKayit WHERE id = 1")[0]["k"] == 1   # ilk onaylayan


def test_gecmise_yalniz_gercek_degisiklik_yazilir(istemci, mudur, amir):
    """Hiçbir şey değişmeyen istek geçmişe satır eklemez; kullanıcı düzeltmesinde eski değer de yazılır."""
    say = lambda: _sql("SELECT COUNT(*) AS n FROM TblIslemKaydi")[0]["n"]
    assert istemci.put("/tanimlar/kalip/1/takili", headers=amir, json={"pres_id": None}).status_code == 200
    once = say()
    assert istemci.put("/tanimlar/kalip/1/takili", headers=amir, json={"pres_id": None}).status_code == 200   # zaten sökük
    assert istemci.put("/kullanicilar/2", headers=mudur, json={"rol": "AMIR", "aktif": True}).status_code == 200
    # İşçi ve makine formu hiçbir şey değiştirilmeden kaydedilir (SQL Server False döndürür, form 0 gönderir)
    for yol, alanlar in (("isci", ["ad", "usta_mi", "aktif"]), ("makine", ["tonaj", "kapasite", "bakim_periyodu_gun"])):
        eski = istemci.get(f"/tanimlar/{yol}/1", headers=amir).json()
        assert istemci.put(f"/tanimlar/{yol}/1", headers=mudur, json={a: eski[a] for a in alanlar}).status_code == 200
    assert say() == once
    assert istemci.put("/kullanicilar/2", headers=mudur, json={"rol": "MUDUR", "aktif": True}).status_code == 200
    son = _sql("SELECT eski_deger, yeni_deger FROM TblIslemKaydi ORDER BY id DESC")[0]
    assert son == {"eski_deger": '{"rol": "AMIR"}', "yeni_deger": '{"rol": "MUDUR"}'}
    assert istemci.put("/kullanicilar/2", headers=mudur, json={"sifre": "yeniSifre1"}).status_code == 200
    son = _sql("SELECT eski_deger, yeni_deger FROM TblIslemKaydi ORDER BY id DESC")[0]
    assert "yeniSifre1" not in str(son) and "değiştirildi" in son["yeni_deger"]


def test_duzeltilen_kayit_yeniden_onay_bekleyenlerde_sayilir(istemci, amir):
    """Onaylı kayıt düzeltilince tekrar onaya düşer; "onay bekleyen" sayısı ve listesi onu atlıyordu."""
    with vt.islem() as db:
        i = db.ekle("TblIsciVardiyaKayit", {"sicil_no": "00123", "vardiya_tarih": "2026-11-03", "giris_zamani": "2026-11-03 07:00:00",
                    "kapanis_zamani": "2026-11-03 15:00:00", "makine_kodu": "Mk 100", "parca_kodu": "P-1001", "adet": 5})
    sayi = lambda: istemci.get("/kayitlar/bekleyen-sayisi", headers=amir).json()["sayi"]
    liste = lambda: [x["id"] for x in istemci.get("/kayitlar", headers=amir, params={"onay_bekleyen": True, "adet": 5000}).json()]
    n = sayi()
    assert i in liste() and len(liste()) == n
    assert istemci.post(f"/kayitlar/{i}/onayla", headers=amir, json={}).status_code == 200
    assert sayi() == n - 1 and i not in liste()
    assert istemci.put(f"/kayitlar/{i}", headers=amir, json={"adet": 6}).json()["onay_durumu"] == "DUZELTILDI"
    assert sayi() == n and i in liste()
