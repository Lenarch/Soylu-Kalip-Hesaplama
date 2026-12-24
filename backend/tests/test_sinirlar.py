"""Girdi denetimlerinin sınırları. Denetimler tek tek kaldırılarak yapılan taramada hiçbir testin korumadığı
bulunanlar buraya yazıldı; mesaj da denenir, çünkü çoğunda veritabanı kısıtı başka bir mesajla yine 400 verir."""
import datetime as dt

import pytest

from app.db import Islem, vt
from app.hatalar import GeciciHata, VeriHatasi
from app.simulasyon import EN_COK_AKTARIM
from app.surum_kilidi import surum_sayisi
from app.tablolar import Alan, deger_donustur

YARIN = (dt.date.today() + dt.timedelta(days=1)).isoformat()
AKTARIM = {"kaynak": "Mk 100", "parca": "P-1001", "hedef": "Mk 170", "oran": 1}


def _bekle(r, durum, mesaj):
    assert r.status_code == durum and mesaj in r.json()["hata"], (r.status_code, r.text[:300])


@pytest.mark.parametrize("veri,mesaj", [({"rol": "ISCI"}, "Rol AMIR ya da MUDUR"), ({"sifre": "12345"}, "en az 6 karakter")])
def test_yeni_kullanici_sinirlari(istemci, mudur, veri, mesaj):
    yeni = {"kullanici_adi": "yeni", "ad_soyad": "Yeni", "rol": "AMIR", "sifre": "sifre123"}
    _bekle(istemci.post("/kullanicilar", headers=mudur, json=yeni | veri), 400, mesaj)


@pytest.mark.parametrize("kid,veri,durum,mesaj", [
    (999, {"aktif": False}, 404, "Kullanıcı bulunamadı"), (2, {"ad_soyad": "  "}, 400, "boş bırakılamaz"),
    (2, {"rol": "ISCI"}, 400, "Rol AMIR ya da MUDUR"), (2, {"sifre": "12345"}, 400, "en az 6 karakter")])
def test_kullanici_duzeltme_sinirlari(istemci, mudur, kid, veri, durum, mesaj):
    _bekle(istemci.put(f"/kullanicilar/{kid}", headers=mudur, json=veri), durum, mesaj)


@pytest.mark.parametrize("veri,mesaj", [({"vardiya_id": 999}, "Vardiya bulunamadı"), ({"makine_id": 999}, "Makine bulunamadı"),
                                        ({"isci_id": 999}, "İşçi bulunamadı")])
def test_atamada_olmayan_kayit(istemci, amir, veri, mesaj):
    g = {"tarih": "2026-12-20", "vardiya_id": 1, "isci_id": 1, "makine_id": 1}
    _bekle(istemci.post("/atama", headers=amir, json=g | veri), 400, mesaj)


def test_olmayan_kayitlar_404(istemci, amir):
    _bekle(istemci.delete("/atama/999", headers=amir), 404, "Atama bulunamadı")
    _bekle(istemci.get("/musteriler/999/siparisler", headers=amir), 404, "Müşteri bulunamadı")
    _bekle(istemci.put("/tanimlar/kalip/1/takili", headers=amir, json={"pres_id": 999}), 404, "Makine bulunamadı")


@pytest.mark.parametrize("veri,mesaj", [
    ({"kaynak_idler": []}, "Tekrarlanacak siparişi seç"), ({"kaynak_idler": "1"}, "Tekrarlanacak siparişi seç"),
    ({"kaynak_idler": [1] * 51}, "Tekrarlanacak siparişi seç"), ({"kaynak_idler": [True]}, "tam sayı olmalı"),
    ({"teslim_tarihi": None}, "Teslim tarihi zorunlu"), ({"siparis_no": "x" * 31}, "en çok 30 karakter"),
    ({"satirlar": [{"parca_id": 1, "miktar": 1}] * 51}, "En çok 50 satır"), ({"satirlar": ["x"]}, "1. satır geçersiz"),
    ({"satirlar": [{"parca_id": 1, "miktar": 10_000_001}]}, "1 ile 10.000.000 arasında"),
    ({"satirlar": [{"parca_id": 1, "miktar": 0}]}, "1 ile 10.000.000 arasında"),
    ({"satirlar": [{"parca_id": 1, "miktar": 1.5}]}, "tam sayı olmalı"),
    ({"satirlar": [{"parca_id": 999, "miktar": 1}]}, "1. satırın parçası bulunamadı")])
def test_siparis_tekrarlama_sinirlari(istemci, amir, veri, mesaj):
    g = {"kaynak_idler": [1], "siparis_no": "YENİ-1", "teslim_tarihi": YARIN, "satirlar": [{"parca_id": 1, "miktar": 10}]}
    _bekle(istemci.post("/siparis/tekrarla", headers=amir, json=g | veri), 400, mesaj)


def test_iki_musterinin_siparisi_birlikte_tekrarlanmaz(istemci, amir):
    with vt.islem() as db:
        musteri = db.ekle("TblMusteri", {"ad": "Öteki"})
        ikinci = db.ekle("TblSiparis", {"siparis_no": "PO-9", "musteri_id": musteri, "parca_id": 1, "miktar": 1,
                                        "siparis_tarihi": "2026-12-10", "teslim_tarihi": "2026-12-24"})
    _bekle(istemci.post("/siparis/tekrarla", headers=amir, json={
        "kaynak_idler": [1, ikinci], "siparis_no": "YENİ-1", "teslim_tarihi": YARIN,
        "satirlar": [{"parca_id": 1, "miktar": 10}]}), 400, "aynı müşterinin olmalı")


@pytest.mark.parametrize("aktarimlar,mesaj", [
    ("x", "liste olmalı"), (["x"], "liste olmalı"), ([AKTARIM | {"oran": 0.0001}] * (EN_COK_AKTARIM + 1), "en çok"),
    ([AKTARIM | {"parca": "C-2001"}], "işi Mk 100 makinesinde yok"), ([AKTARIM | {"hedef": "Mk 100"}], "kaynakla aynı olamaz")])
def test_senaryo_sinirlari(istemci, amir, aktarimlar, mesaj):
    _bekle(istemci.post("/rapor/simulasyon", headers=amir, json={"ay": "2026-12", "aktarimlar": aktarimlar}), 400, mesaj)


def test_bos_senaryo_uygulanamaz(istemci, amir):
    _bekle(istemci.post("/rapor/simulasyon/uygula/onizleme", headers=amir, json={"ay": "2026-12", "aktarimlar": []}),
           400, "aktarım yok")


@pytest.mark.parametrize("tip,deger", [("tamsayi", 2**31), ("referans", -2**31 - 1), ("saat", "07:15+03:00"), ("saat", "T07:15")])
def test_alan_degeri_sinirlari(tip, deger):
    with pytest.raises(VeriHatasi, match="geçersiz değer"):
        deger_donustur(Alan("Alan", tip), deger)


@pytest.mark.parametrize("surum", ["", None, "1.x", "1.2.3.4.5", "1.-2", "1234567"])
def test_bozuk_surum_numarasi(surum):
    with pytest.raises(ValueError, match="Sürüm numarası geçersiz"):
        surum_sayisi(surum)


def test_sira_gelmezse_islem_surmez(monkeypatch):
    """SQL Server'da 10 sn'de sıra gelmezse denetim ile yazma korumasız kalırdı."""
    db = Islem(None, "mssql")
    monkeypatch.setattr(db, "tek", lambda *a: {"r": -1})
    with pytest.raises(GeciciHata):
        db.sira("siparis_no")


@pytest.mark.parametrize("sicil", ["１２", "٣٤", "1²", "12a", "-1"])
def test_sicil_yalniz_0_9(istemci, mudur, sicil):
    """SQL Server'ın veritabanı kuralı tam genişlikli ve Arapça rakamları da kabul ediyordu; işçi o sicille giremezdi."""
    yeni = {"ad": "Yeni", "operator_turu": "CNC", "SicilNo": sicil}
    _bekle(istemci.post("/tanimlar/isci", headers=mudur, json=yeni), 400, "sadece rakamlardan")
    _bekle(istemci.put("/tanimlar/isci/1", headers=mudur, json={"SicilNo": sicil}), 400, "sadece rakamlardan")


def test_hatali_alanin_adi_yazilir(istemci, mudur):
    """SQL Server'da "Girilen değerlerden biri geçersiz" deniyor, hangisi olduğu anlaşılmıyordu."""
    _bekle(istemci.put("/tanimlar/makine/1", headers=mudur, json={"tonaj": -1}), 400, "Tonaj: girilen değer geçersiz")
    _bekle(istemci.post("/siparis", headers=mudur, json={"musteri_id": 1, "parca_id": 1, "miktar": 0}), 400, "Miktar: girilen değer geçersiz")
    r = istemci.post("/siparis", headers=mudur, json={"musteri_id": 999, "parca_id": 1, "miktar": 1})
    assert r.status_code == 400 and not r.json()["hata"].startswith("id")


def test_pres_yetkisi_duzeltilirken_de_kurallar_gecerli(istemci, mudur):
    for veri in ({"pres_id": 3}, {"isci_id": 3}):       # 3: CNC makinesi / CNC operatörü
        assert istemci.put("/tanimlar/isci_pres/1", headers=mudur, json=veri).status_code == 400, veri


@pytest.mark.parametrize("yazilan,beklenen", [("1.200", "nokta ve virgül kullanma"), ("12,5", "nokta ve virgül kullanma"),
                                              ("1e3", "nokta ve virgül kullanma"), ("99999999999", "çok büyük")])
def test_noktali_yazilan_sayida_ne_yapilacagi_yazar(istemci, yazilan, beklenen):
    """İşçi 1.200 yazınca yalnız "geçersiz değer" görüyordu. İş kapanmaz, yanlış sayı da kaydedilmez."""
    istemci.post("/basla", data={"sicil": "00123", "makine_kodu": "Mk 100"})
    r = istemci.post("/kapat", data={"sicil": "00123", "parca_kodu": "P-1001", "adet": yazilan})
    assert r.status_code == 400 and beklenen in r.text and 'action="/kapat"' in r.text


# ---------- emoji: SQL Server iki karakter sayar ----------

def test_uzun_emoji_sunucuyu_kapatmaz(istemci, mudur):
    """"x" + çok sayıda emoji: SQL Server metni emojinin ortasından kesiyor, sürücü çöküp bütün sunucuyu kapatıyordu.
    İşçi sayfasından, giriş yapmadan tek istekle olabiliyordu. (Bozulursa bu testin kendisi çöker.)"""
    from app.db import vt
    e = "\U0001F600"
    istemci.post("/basla", data={"sicil": "00123", "makine_kodu": "Mk 100"})
    with vt.islem() as db:
        kid = db.tek("SELECT id FROM TblIsciVardiyaKayit WHERE sicil_no = '00123' AND kapanis_zamani IS NULL")["id"]
    form = {"sicil": "00123", "kayit_id": kid, "parca_kodu": "P-1001", "adet": "5", "diger_durus": "5"}
    r = istemci.post("/kapat", data={**form, "diger_aciklama": "x" + e * 150})
    assert r.status_code == 400 and "en fazla 200 karakter" in r.text
    assert istemci.put(f"/kayitlar/{kid}", headers=mudur, json={"diger_aciklama": "x" + e * 100}).status_code == 400
    for url, veri in (("/tanimlar/musteri", {"ad": "x" + e * 60}), ("/tanimlar/kalip", {"referans_id": "x" + e * 30}),
                      ("/tanimlar/parca", {"kod": "x" + e * 30, "kalip_id": 1}), ("/durus-sebepleri", {"ad": "x" + e * 40, "kaynak": "KALIP"})):
        assert istemci.post(url, headers=mudur, json=veri).status_code == 400, url
    r = istemci.post("/kullanicilar", headers=mudur, json={"kullanici_adi": "x" + e * 45, "ad_soyad": "x" + e * 90, "rol": "AMIR", "sifre": "sifre123"})
    assert r.status_code < 500
    assert istemci.post("/kapat", data={**form, "diger_aciklama": e * 100}).status_code == 200      # tam 200: sığar


def test_veritabani_katmani_sigmayan_emojiyi_surucuye_vermez(istemci):
    """Uzunluk denetimi unutulan bir uç olsa bile sürücüye ulaşmamalı."""
    from app.db import vt
    from app.hatalar import VeriHatasi
    if vt.lehce == "sqlite":
        pytest.skip("SQLite'ta sütun uzunluğu yok")
    e = "\U0001F600"
    for is_ in (lambda db: db.ekle("TblMusteri", {"ad": "x" + e * 80}), lambda db: db.guncelle("TblIsci", 1, {"SicilNo": e * 4})):
        with pytest.raises(VeriHatasi, match="çok uzun"), vt.islem() as db:
            is_(db)


def test_sacma_tarihli_tek_kayit_is_yuku_raporunu_dusurmez(istemci, mudur):
    """SSMS'ten elle yazılmış 68 yıldan uzun bir iş, SQL Server'da bütün raporu hataya düşürüyordu."""
    from app.db import vt
    with vt.islem() as db:
        x = db.tek("SELECT id, vardiya_tarih FROM TblIsciVardiyaKayit WHERE kapanis_zamani IS NOT NULL")
        db.calistir("UPDATE TblIsciVardiyaKayit SET kapanis_zamani = '9999-12-31 23:59:59' WHERE id = ?", [x["id"]])
    assert istemci.get("/rapor/makine-is-yuku", headers=mudur, params={"ay": str(x["vardiya_tarih"])[:7]}).status_code == 200
