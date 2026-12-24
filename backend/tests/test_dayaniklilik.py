"""Ön testlerde bulunan hatalar: bağlantı kopması, son anda yazılamayan kayıt, çapraz kalıp takma, garip girişler."""
import datetime as dt
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.db import Islem, vt
from app.hatalar import GeciciHata, SemaEskiHata, VeriHatasi, gecici_mi


def _acik():
    with vt.islem() as db:
        return db.tek("SELECT COUNT(*) AS n FROM TblIsciVardiyaKayit WHERE kapanis_zamani IS NULL")["n"]


class _CommitKopan:
    """Gerçek bağlantı; yalnız commit anında bağlantı kopmuş gibi davranır."""
    def __init__(self, con):
        self._con = con

    def __getattr__(self, ad):
        return getattr(self._con, ad)

    def commit(self):
        raise sqlite3.OperationalError("commit sırasında koptu")


def test_kayit_kesinlesmeden_isciye_basarili_denmez(istemci, monkeypatch):
    """Cevap commit'ten önce gidiyordu: kayıt yazılamasa da işçi "İşe başladın" görüyordu."""
    asil = vt.baglan
    with monkeypatch.context() as m:
        m.setattr(vt, "baglan", lambda: _CommitKopan(asil()))
        r = istemci.post("/basla", data={"sicil": "00123", "makine_kodu": "Mk 100"}, follow_redirects=False)
    assert r.status_code == 503 and "kaydedilmedi" in r.text and 'name="sicil"' in r.text
    assert _acik() == 0
    assert istemci.post("/basla", data={"sicil": "00123", "makine_kodu": "Mk 100"}).status_code == 200
    assert _acik() == 1


def test_veritabani_kapaliyken_anlasilir_mesaj(istemci, amir, monkeypatch):
    def kapali():
        raise GeciciHata()
    with monkeypatch.context() as m:
        m.setattr(vt, "baglan", kapali)
        r = istemci.get("/kayitlar", headers=amir)
        assert r.status_code == 503 and "yeniden dene" in r.json()["hata"]
        r = istemci.get("/form?sicil=00123")
        assert r.status_code == 503 and r.headers["content-type"].startswith("text/html") and "yeniden dene" in r.text
    assert istemci.get("/kayitlar", headers=amir).status_code == 200


@pytest.mark.parametrize("kod, gecici", [("08S01", True), ("08001", True), ("HYT00", True), ("40001", True), ("23000", False), ("42000", False)])
def test_gecici_hata_kodlari(kod, gecici):
    assert gecici_mi(Exception(kod, "…")) is gecici


def test_iki_kalip_ayni_anda_capraz_takilir(istemci, amir):
    """SQL Server'da iki istek birbirini kilitliyordu (11 sn bekleme, 500)."""
    with vt.islem() as db:
        db.ekle("TblKalipPres", {"kalip_id": 2, "pres_id": 1})
    bariyer = threading.Barrier(12)

    def tak(i):
        bariyer.wait()
        return istemci.put(f"/tanimlar/kalip/{i % 2 + 1}/takili", headers=amir, json={"pres_id": i // 2 % 2 + 1}).status_code
    with ThreadPoolExecutor(12) as ex:
        assert list(ex.map(tak, range(12))) == [200] * 12
    with vt.islem() as db:
        takili = db.sorgu("SELECT kalip_id, pres_id FROM TblKalipTakili")
    assert len({t["pres_id"] for t in takili}) == len({t["kalip_id"] for t in takili}) == len(takili)


def test_cok_uzun_ve_bozuk_girisler(istemci, amir):
    uzun = "Ğ" * 5000
    assert istemci.post("/giris", data={"sicil": uzun}).status_code == 400
    assert istemci.post("/oturum/giris", json={"kullanici_adi": uzun, "sifre": "x"}).status_code == 401
    r = istemci.post("/tanimlar/musteri", headers=amir, json={"ad": "a\0b"})
    assert r.status_code == 400 and "geçersiz karakter" in r.json()["hata"]
    r = istemci.post("/tanimlar/musteri", headers={**amir, "Content-Type": "application/json"}, content='{"ad": "x\\ud83d"}')
    assert r.status_code == 400 and "geçersiz" in r.json()["hata"]
    assert istemci.post("/tanimlar/musteri", headers=amir, json={"ad": "Şırnak Çelik İğne"}).json()["ad"] == "Şırnak Çelik İğne"


def _yuk(istemci, amir, makine):
    ay = dt.date.today().isoformat()[:7]
    d = istemci.get("/rapor/makine-is-yuku", params={"ay": ay}, headers=amir).json()
    return next((m for m in d["makineler"] if m["makine_kodu"] == makine), None)


def test_farkli_harfle_yazilan_kod_is_yukunden_dusmez(istemci, amir):
    """SQL Server "mk 100"u kabul edip öyle kaydediyordu; iş, makine iş yükünde hiç görünmüyordu."""
    if vt.lehce != "mssql":
        pytest.skip("SQLite harf büyüklüğünü ayırır; bu kod zaten reddedilir")
    with vt.islem() as db:
        db.calistir("DELETE FROM TblKalipTakili")
        db.calistir("INSERT INTO TblKalipTakili (kalip_id, pres_id) VALUES (1, 1)")
    assert istemci.post("/basla", data={"sicil": "00123", "makine_kodu": "mk 100"}).status_code == 200
    r = istemci.post("/kapat", data={"sicil": "00123", "parca_kodu": "p-1001", "adet": "40"})
    assert r.status_code == 200, r.text
    with vt.islem() as db:
        k = db.tek("SELECT id, makine_kodu, parca_kodu FROM TblIsciVardiyaKayit WHERE adet = 40")
        # ay sınırında hafta komşu aya sayılabilir: kayıt ayın ortasına alınır
        db.calistir("UPDATE TblIsciVardiyaKayit SET vardiya_tarih = ? WHERE id = ?",
                    [dt.date.today().replace(day=15).isoformat(), k["id"]])
    assert (k["makine_kodu"], k["parca_kodu"]) == ("Mk 100", "P-1001")
    onceki = _yuk(istemci, amir, "Mk 100")["toplam"]["adet"]
    assert onceki >= 40
    # makine kodunun yalnız harfi değişince geçmiş işler yeni yazımla devam eder
    assert istemci.put("/tanimlar/makine/1", headers=amir, json={"makine_kodu": "MK 100"}).status_code == 200
    assert _yuk(istemci, amir, "MK 100")["toplam"]["adet"] == onceki
    with vt.islem() as db:
        assert {x["makine_kodu"] for x in db.sorgu("SELECT makine_kodu FROM TblIsciVardiyaKayit WHERE makine_kodu = 'Mk 100'")} == {"MK 100"}


def test_is_kaydi_olan_tanim_silinirken_satir_kilitlenmez(istemci, mudur, monkeypatch):
    """Silme denemesi "İşe başla" ile kilitleniyordu: iş kaydı varsa DELETE hiç çalıştırılmamalı."""
    istemci.post("/basla", data={"sicil": "00123", "makine_kodu": "Mk 100"})
    istemci.post("/kapat", data={"sicil": "00123", "parca_kodu": "P-1001", "adet": "5"})
    with vt.islem() as db:
        idler = {"isci": db.tek("SELECT id FROM TblIsci WHERE SicilNo = '00123'")["id"],
                 "makine": db.tek("SELECT id FROM TblMakine WHERE makine_kodu = 'Mk 100'")["id"],
                 "parca": db.tek("SELECT id FROM TblParca WHERE kod = 'P-1001'")["id"]}
    sqller, asil = [], Islem.calistir
    monkeypatch.setattr(Islem, "calistir", lambda self, sql, params=(): (sqller.append(sql), asil(self, sql, params))[1])
    for yol, kid in idler.items():
        r = istemci.delete(f"/tanimlar/{yol}/{kid}", headers=mudur)
        assert r.status_code == 400 and "silinemez" in r.json()["hata"], (yol, r.text)
    assert not [s for s in sqller if s.startswith("DELETE")]


def test_gecici_hatanin_sebebi_gunluge_yazilir(caplog):
    class Con:
        def cursor(self): return self
        def execute(self, sql, p): raise sqlite3.OperationalError("40001", "deadlock victim")
    with pytest.raises(GeciciHata):
        Islem(Con(), "mssql").calistir("SELECT 1")
    assert "deadlock victim" in caplog.text


@pytest.mark.parametrize("kod, metin", [
    ("42000", "Could not allocate a new page for database 'x' because the 'PRIMARY' filegroup is full. (1105) (SQLExecDirectW)"),
    ("42000", "The transaction log for database 'x' is full due to 'ACTIVE_TRANSACTION'. (9002) (SQLExecDirectW)"),
    ("HY000", "database or disk is full")])
def test_yer_kalmayinca_dogru_mesaj_ve_gunluk(istemci, amir, monkeypatch, caplog, kod, metin):
    """Disk dolunca "girilen bilgileri kontrol edin" denmez; hiçbir şey kaydedilmez, sebep günlüğe yazılır."""
    asil = vt.baglan

    class Dolu:
        def __init__(self): self._con = asil()
        def __getattr__(self, ad): return getattr(self._con, ad)
        def cursor(self):
            imlec = self._con.cursor()

            class Imlec:
                def __getattr__(self, ad): return getattr(imlec, ad)
                def execute(self, sql, p=()):
                    if "INSERT" in sql:
                        raise sqlite3.OperationalError(kod, metin)
                    return imlec.execute(sql, p)
            return Imlec()
    with monkeypatch.context() as m:
        m.setattr(vt, "baglan", Dolu)
        r = istemci.post("/tanimlar/musteri", headers=amir, json={"ad": "Yeni"})
        assert r.status_code == 503 and "yer kalmadı" in r.json()["hata"]
        r = istemci.post("/basla", data={"sicil": "00123", "makine_kodu": "Mk 100"})
        assert r.status_code == 503 and "yer kalmadı" in r.text and "kontrol edin" not in r.text
        assert istemci.get("/kayitlar", headers=amir).status_code == 200      # ekranlar açılmaya devam eder
    assert metin in caplog.text and _acik() == 0


def test_form_adresi_eksik_ya_da_bozuksa_isci_sicil_sayfasina_doner(istemci):
    for yol in ("/form", "/form?sicil=", "/form?sicil=x&basladi=abc"):
        r = istemci.get(yol, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/", yol
    istemci.post("/basla", data={"sicil": "00123", "makine_kodu": "Mk 100"})
    assert "İşe başladın" in istemci.get("/form?sicil=00123&basladi=1").text


def test_sunucu_saati_geri_kalinca_isciye_anlasilir_mesaj(istemci):
    from app import kayit_servisi as ks
    assert istemci.post("/basla", data={"sicil": "00123", "makine_kodu": "Mk 100"}).status_code == 200
    with pytest.raises(VeriHatasi, match="saati yanlış olabilir"), vt.islem() as db:
        ks.is_kapat(db, "00123", {"parca_kodu": "P-1001", "adet": "5"}, dt.datetime.now() - dt.timedelta(hours=1))
    assert _acik() == 1
    r = istemci.post("/kapat", data={"sicil": "00123", "parca_kodu": "P-1001", "adet": "5"})      # saat düzelince
    assert r.status_code == 200 and _acik() == 0


def test_taninmayan_veritabani_hatasinin_sebebi_gunluge_yazilir(caplog):
    class Con:
        def cursor(self): return self
        def execute(self, sql, p): raise sqlite3.OperationalError("42000", "hiç görülmemiş hata")
    with pytest.raises(VeriHatasi):
        Islem(Con(), "mssql").calistir("SELECT 1")
    assert "hiç görülmemiş hata" in caplog.text


def test_ssmste_yarim_kalan_islem_sunucuyu_dondurmaz(istemci, monkeypatch):
    """Başka bir program satırı kilitli tutarsa istek sonsuza dek beklemez; "yeniden dene" der."""
    if vt.lehce != "mssql":
        pytest.skip("SQL Server'ın satır kilidi")
    from app import db as db_modulu
    monkeypatch.setattr(db_modulu, "KILIT_BEKLEME_MS", 300)
    ssms = vt.baglan()
    try:
        ssms.execute("UPDATE TblMakine SET kapasite = kapasite WHERE makine_kodu = N'Mk 100'")
        r = istemci.post("/basla", data={"sicil": "00123", "makine_kodu": "Mk 100"})
        assert r.status_code == 503 and "kaydedilmedi" in r.text
    finally:
        ssms.rollback()
        ssms.close()
    assert _acik() == 0
    assert istemci.post("/basla", data={"sicil": "00123", "makine_kodu": "Mk 100"}).status_code == 200


def test_bildirim_sayisi_yenilenirken_digerleri_beklemez(istemci, amir):
    """Bir ekranın sayı sorgusu takılınca bekleyen bütün ekranlar sıraya girip sunucuyu donduruyordu."""
    from app.routers import kayitlar
    sayi = istemci.get("/kayitlar/bekleyen-izle", headers=amir, params={"sure": 0}).json()["sayi"]
    with kayitlar._sayi_kilidi:     # başka bir istek sayıyı yeniliyor ve veritabanını bekliyor
        sonuc = []
        t = threading.Thread(target=lambda: sonuc.append(kayitlar._guncel_sayi()), daemon=True)
        t.start()
        t.join(3)
        assert sonuc == [sayi]
        kayitlar._son_sayi["anahtar"] = None    # hiç sayı bilinmiyorsa: sonsuz bekleme yok
        with pytest.raises(GeciciHata):
            kayitlar._guncel_sayi()


def test_bildirim_istekleri_gunlugu_sisirmez():
    import logging
    from app.main import _SikIstekSuzgeci
    yazilir = lambda yol, durum: _SikIstekSuzgeci().filter(logging.LogRecord(
        "uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d', ("1.2.3.4:5", "GET", yol, "1.1", durum), None))
    assert not yazilir("/kayitlar/bekleyen-izle?bilinen=3&sure=20", 200) and not yazilir("/saglik", 200)
    assert yazilir("/kayitlar/bekleyen-izle?bilinen=3", 503) and yazilir("/kayitlar", 200)


def test_kilit_bekleme_suresi_dolmasi_gecici_hatadir():
    assert gecici_mi(Exception("42000", "Lock request time out period exceeded. (1222) (SQLExecDirectW)"))


def test_satir_okunurken_cikan_kilitlenme_de_gecici_hatadir():
    """SQL Server kilitlenmeyi satır okunurken bildirince çevrilmiyor, kullanıcı çıplak 500 görüyordu."""
    class Cur:
        description = [("id",)]
        def execute(self, sql, p): pass
        def fetchall(self): raise sqlite3.OperationalError("40001", "deadlock")
    class Con:
        def cursor(self): return Cur()
    with pytest.raises(GeciciHata):
        Islem(Con(), "mssql").sorgu("SELECT 1")


def test_veritabani_guncellenmemisse_mesaj_ne_yapilacagini_soyler(istemci, amir, monkeypatch):
    """Yeni sunucu + eski veritabanı: 'girilen bilgileri kontrol edin' yerine kurulum dosyasını söyler."""
    from app import guvenlik
    from app.db import vt
    for sql in ("SELECT 1 AS x FROM TblOlmayan", "SELECT olmayan_sutun FROM TblMakine"):
        with pytest.raises(SemaEskiHata), vt.islem() as db:
            db.sorgu(sql)

    def eksik(*_):
        raise SemaEskiHata()
    monkeypatch.setattr(guvenlik, "oturumu_kapat", eksik)
    from app.routers import oturum
    monkeypatch.setattr(oturum, "oturumu_kapat", eksik)
    r = istemci.post("/oturum/cikis", headers=amir)
    assert r.status_code == 503 and "kurulum_sqlexpress.sql" in r.json()["hata"]


def test_cok_uzun_metin_sunucu_hatasi_vermez(istemci, amir):
    """SQL Server 4000 karakterden uzun metni sütunla karşılaştıramaz; işçi sayfası 500 veriyordu."""
    for yol in ("/giris", "/basla", "/kapat"):
        r = istemci.post(yol, data={"sicil": "x" * 5000, "makine_kodu": "Mk 100", "parca_kodu": "P-1001", "adet": "1"})
        assert r.status_code < 500 and 'name="sicil"' in r.text, (yol, r.status_code)      # sicil sayfasına döner
    assert istemci.get("/kayitlar", params={"onay_durumu": "x" * 5000}, headers=amir).status_code < 500


def test_cok_buyuk_toplam_raporlari_dusurmez(istemci, amir):
    """SQL Server INT toplamı 2,1 milyarı aşınca hata verir; iki yazım hatası bütün ekranı açılmaz yapıyordu."""
    buyuk = 2_000_000_000
    with vt.islem() as db:
        for g in ("15", "16"):
            db.ekle("TblIsciVardiyaKayit", {
                "sicil_no": "00123", "vardiya_tarih": f"2026-12-{g}", "giris_zamani": f"2026-12-{g} 07:00:00",
                "kapanis_zamani": f"2026-12-{g} 08:00:00", "makine_kodu": "Mk 100", "parca_kodu": "P-1001", "adet": buyuk})
            db.ekle("TblSiparis", {"siparis_no": "DEV", "musteri_id": 1, "parca_id": 1, "miktar": buyuk,
                                   "siparis_tarihi": "2026-12-15"})
    def al(yol, **p):
        r = istemci.get(yol, params=p, headers=amir)
        assert r.status_code == 200, (yol, r.text)
        return r.json()
    aralik = {"bas": "2026-12-15", "bit": "2026-12-31"}
    m = next(x for x in al("/rapor/makine-is-yuku", ay="2026-12")["makineler"] if x["makine_kodu"] == "Mk 100")
    p = next(x for x in m["parcalar"] if x["kod"] == "P-1001")
    assert p["adet"] == 2 * buyuk + 1200 and p["siparis"] == 2 * buyuk + 5000
    assert al("/rapor/isci-aylik", bas_ay="2026-12", bit_ay="2026-12")["satirlar"][0]["toplam"] == 2 * buyuk + 1200
    assert al("/musteriler/1")["toplam_adet"] == 2 * buyuk + 5000
    assert al("/rapor/uretim", **aralik)[0]["adet"] == al("/rapor/isci", **aralik)[0]["adet"] == 2 * buyuk
    assert al("/rapor/durus", **aralik)["makineler"][0]["adet"] == 2 * buyuk
    with vt.islem() as db:
        db.calistir("UPDATE TblIsciVardiyaKayit SET vardiya_tarih = '2026-12-16' WHERE vardiya_tarih = '2026-12-15'")
    assert al("/kayitlar/ozet", tarih="2026-12-16")["toplam_adet"] == 2 * buyuk


@pytest.mark.parametrize("tarih", ["x", "2026-12-1", "2026-13-45", "14.12.2026", "2026-12-14T00:00"])
def test_gunluk_ozette_bozuk_tarih(istemci, amir, tarih):
    """SQL Server'da 500 veriyor, SQLite'ta sessizce sıfır gösteriyordu."""
    r = istemci.get("/kayitlar/ozet", params={"tarih": tarih}, headers=amir)
    assert r.status_code == 400 and "YYYY-AA-GG" in r.json()["hata"]


@pytest.mark.parametrize("kod, metin", [
    ("25000", "[SQL Server]Failed to update database \"x\" because the database is read-only. (3906) (SQLExecDirectW)"),
    ("42000", "[SQL Server]The INSERT permission was denied on the object 'TblMusteri', database 'x', schema 'dbo'. (229) (SQLExecDirectW)"),
    ("attempt to write a readonly database", "")])
def test_kayda_kapali_veritabaninda_dogru_mesaj(kod, metin, caplog):
    """Salt okunur kalan veritabanında "girilen bilgileri kontrol edin" deniyordu; işçi aynı formu boşuna düzeltirdi."""
    from app.db import Islem
    from app.hatalar import KaydaKapaliHata

    class Baglanti:
        def cursor(self): return self
        def execute(self, *a): raise sqlite3.OperationalError(*[x for x in (kod, metin) if x])
    with pytest.raises(KaydaKapaliHata) as h:
        Islem(Baglanti(), "sqlite").calistir("UPDATE TblMakine SET kapasite = 1")
    assert "kayda kapalı" in h.value.mesaj and "kayda kapalı" in caplog.text


@pytest.mark.parametrize("kodlama", ["utf-8", "utf-8-sig", "utf-16", "cp1254"])
def test_ayar_dosyasi_not_defterinin_her_bicimiyle_okunur(tmp_path, kodlama):
    """"UTF-8 (BOM)" ile kaydedilen ayarlar.ini yüzünden sunucu hiç açılmıyordu."""
    from app import config
    yol = tmp_path / "ayarlar.ini"
    yol.write_bytes("; Şirket ayarı: ğüşıöç İ\r\n[veritabani]\r\nbaglanti = SERVER=x;PWD=a%b%%c\r\n[sunucu]\r\nport = 8010\r\n".encode(kodlama))
    ini = config.ini_oku(yol)
    assert ini.get("veritabani", "baglanti") == "SERVER=x;PWD=a%b%%c" and ini.get("sunucu", "port") == "8010"


def test_bozuk_ayar_dosyasinda_neden_yazilir(tmp_path):
    from app import config
    assert config.ini_oku(tmp_path / "yok.ini").sections() == []     # dosya yoksa varsayılanlar
    yol = tmp_path / "ayarlar.ini"
    yol.write_text("port = 8000\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="biçimi bozuk"):
        config.ini_oku(yol)
    with pytest.raises(SystemExit, match="okunamadı"):      # okunamayan dosya (burada: klasör) varsayılan sayılmaz
        config.ini_oku(tmp_path)
    assert config.port_oku(" 8443 ") == 8443
    for kotu in ("abc", "", "0", "70000", "-1", "80.5"):
        with pytest.raises(SystemExit, match="port"):
            config.port_oku(kotu)


def test_eski_kalmis_sayfa_sonraki_isi_kapatmaz(istemci):
    """Tablette açık kalan (ya da geri tuşuyla dönülen) "İşi kapat" sayfası, işçinin sonradan başladığı işi
    eski sayılarla kapatıyordu: sayfa hangi işi kapattığını göndermiyordu."""
    import re
    from app.db import vt
    no = lambda metin: re.search(r'name="kayit_id" value="(\d+)"', metin).group(1)
    veri = {"sicil": "00123", "parca_kodu": "P-1001", "adet": "40"}
    istemci.post("/basla", data={"sicil": "00123", "makine_kodu": "Mk 100"})
    eski = no(istemci.get("/form?sicil=00123").text)
    assert "İşin kapatıldı" in istemci.post("/kapat", data={**veri, "kayit_id": eski}).text
    assert "zaten kapatılmıştı" in istemci.post("/kapat", data={**veri, "kayit_id": eski}).text    # ağ tekrarı: eskisi gibi
    istemci.post("/basla", data={"sicil": "00123", "makine_kodu": "Mk 100"})
    r = istemci.post("/kapat", data={**veri, "kayit_id": eski})
    assert r.status_code == 400 and "önceki iş" in r.text and 'action="/kapat"' in r.text
    assert 'value="40"' not in r.text and no(r.text) != eski        # eski sayılar yeni işin formuna taşınmaz
    with vt.islem() as db:
        assert db.tek("SELECT COUNT(*) AS n FROM TblIsciVardiyaKayit WHERE sicil_no = '00123' AND kapanis_zamani IS NULL")["n"] == 1
    assert istemci.post("/kapat", data={**veri, "kayit_id": "bozuk"}).status_code == 400
    assert "İşin kapatıldı" in istemci.post("/kapat", data={**veri, "adet": "7", "kayit_id": no(r.text)}).text


def test_bakarken_degisen_kayit_gorulmeden_onaylanmaz(istemci, amir, mudur):
    """Amir listeye bakarken müdür sayıyı düzeltirse, amir görmediği sayıyı onaylamış oluyordu."""
    for n in (40, 50):
        istemci.post("/basla", data={"sicil": "00123", "makine_kodu": "Mk 100"})
        istemci.post("/kapat", data={"sicil": "00123", "parca_kodu": "P-1001", "adet": str(n)})
    gorulen = [x for x in istemci.get("/kayitlar", headers=amir).json() if x["sicil_no"] == "00123" and x["adet"] in (40, 50)]
    a, b = sorted(gorulen, key=lambda x: x["adet"])
    oku = lambda x: istemci.get(f"/kayitlar/{x['id']}", headers=amir).json()
    assert oku(a)["iz"] == a["iz"] != b["iz"]
    assert istemci.put(f"/kayitlar/{a['id']}", headers=mudur, json={"adet": 400}).status_code == 200
    r = istemci.post(f"/kayitlar/{a['id']}/onayla", headers=amir, json={"iz": a["iz"]})
    assert r.status_code == 409 and "değiştirilmiş" in r.json()["hata"]
    # Toplu onayda biri değiştiyse hiçbiri onaylanmaz
    r = istemci.post("/kayitlar/onayla", headers=amir, json={"idler": [b["id"], a["id"]], "izler": {str(x["id"]): x["iz"] for x in (a, b)}})
    assert r.status_code == 409 and oku(a)["onay_durumu"] != "ONAYLANDI" and oku(b)["onay_durumu"] == "BEKLIYOR"
    # Yeni hali görülünce onaylanır; iz göndermeyen eski masaüstü sürümü eskisi gibi çalışır
    assert istemci.post(f"/kayitlar/{a['id']}/onayla", headers=amir, json={"iz": oku(a)["iz"]}).json()["onay_durumu"] == "ONAYLANDI"
    assert istemci.post(f"/kayitlar/{b['id']}/onayla", headers=amir).json()["onay_durumu"] == "ONAYLANDI"


def test_is_tasinirken_makine_kayittan_once_kilitlenir(istemci, mudur):
    """İşe başlama ve simülasyon önce makineyi, sonra iş kaydını kilitler. Taşıma ters sırayla kilitleyince SQL Server
    ikisinden birini iptal ediyor, kullanıcı "çok meşgul" görüyordu."""
    import threading
    import time
    from app.db import vt
    from app.kayit_servisi import makine_kilitle
    if vt.lehce == "sqlite":
        pytest.skip("satır kilidi yalnız SQL Server'da var")
    assert istemci.post("/basla", data={"sicil": "00123", "makine_kodu": "Mk 100"}).status_code == 200
    with vt.islem() as db:
        no = db.tek("SELECT id FROM TblIsciVardiyaKayit WHERE sicil_no = '00123' AND kapanis_zamani IS NULL")["id"]
    cevap = []
    with vt.islem() as db:
        makine_kilitle(db, "Mk 170")
        t = threading.Thread(target=lambda: cevap.append(
            istemci.put(f"/kayitlar/{no}", headers=mudur, json={"makine_kodu": "Mk 170"})))
        t.start()
        time.sleep(1)                                   # taşıma makinenin sırasını bekliyor
        assert not cevap
        db.satir_kilidi("TblIsciVardiyaKayit", no)      # iş kaydı boşta olmalı; eskiden kilitlenme burada oluyordu
    t.join(20)
    assert cevap[0].status_code == 200, cevap[0].text
    assert cevap[0].json()["makine_kodu"] == "Mk 170"


def _kilitlenen(monkeypatch, kez, hata):
    """İlk `kez` satır kilidi isteğinde hata verir; kaç kez denendiğini sayar."""
    asil, sayac = Islem.satir_kilidi, []

    def kilit(self, tablo, kayit_id):
        sayac.append(tablo)
        if len(sayac) <= kez:
            raise hata()
        return asil(self, tablo, kayit_id)
    monkeypatch.setattr(Islem, "satir_kilidi", kilit)
    return sayac


def test_kilitlenen_istek_bastan_calisir(istemci, mudur, monkeypatch):
    """Bekleyen işler listelenirken onay yapılınca SQL Server birini iptal ediyor, kullanıcı "çok meşgul" görüyordu."""
    from app.hatalar import KilitlenmeHata
    with vt.islem() as db:
        once = db.tek("SELECT COUNT(*) AS n FROM TblIslemKaydi")["n"]
    sayac = _kilitlenen(monkeypatch, 2, KilitlenmeHata)
    r = istemci.put("/kayitlar/1", headers=mudur, json={"adet": 4321})      # gövde her denemede yeniden okunur
    assert r.status_code == 200 and r.json()["adet"] == 4321 and len(sayac) == 3
    with vt.islem() as db:
        assert db.tek("SELECT COUNT(*) AS n FROM TblIslemKaydi")["n"] == once + 1


def test_kilitlenen_isci_sayfasi_bastan_calisir(istemci, monkeypatch):
    from app.hatalar import KilitlenmeHata
    once = _acik()
    _kilitlenen(monkeypatch, 1, KilitlenmeHata)
    assert istemci.post("/basla", data={"sicil": "00123", "makine_kodu": "Mk 100"}).status_code == 200
    assert _acik() == once + 1


def test_surekli_kilitlenirse_uc_denemede_birakilir(istemci, mudur, monkeypatch):
    from app.hatalar import KilitlenmeHata
    sayac = _kilitlenen(monkeypatch, 99, KilitlenmeHata)
    r = istemci.put("/kayitlar/1", headers=mudur, json={"adet": 4321})
    assert r.status_code == 503 and "kaydedilmedi" in r.json()["hata"] and len(sayac) == 3


def test_sonucu_belirsiz_hata_tekrarlanmaz(istemci, mudur, monkeypatch):
    sayac = _kilitlenen(monkeypatch, 99, GeciciHata)
    assert istemci.put("/kayitlar/1", headers=mudur, json={"adet": 4321}).status_code == 503 and len(sayac) == 1


def test_yalniz_40001_kilitlenme_sayilir():
    from app.hatalar import KilitlenmeHata
    for kod, beklenen in (("40001", True), ("08S01", False), ("HYT00", False)):
        with pytest.raises(GeciciHata) as h:
            with Islem(None, "sqlite")._hata_cevir():
                raise sqlite3.OperationalError(kod, "x")
        assert isinstance(h.value, KilitlenmeHata) is beklenen
