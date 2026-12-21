"""İşçi iş kaydı (TblIsciVardiyaKayit) iş kuralları.

İşçi gelince sicilini girip makinesini seçer: giriş zamanı yazılır (iş açık).
İşi bitince tekrar sicilini girip adet ve duruşları yazar: kapanış zamanı yazılır.
Saatleri hep sunucu yazar; işçi değiştiremez. Amir düzeltme ekranı aynı kuralları kullanır.
"""
import datetime as dt

from . import islem_kaydi
from .db import Islem
from .durus import DIGER, DIGER_ACIKLAMA, DURUS_SEBEPLERI, DURUS_SINIRI_DK, DURUS_SUTUNLARI
from .hatalar import VeriHatasi
from .tablolar import Alan, Tanim, donustur

KAYIT = Tanim("kayit", "TblIsciVardiyaKayit", "Vardiya kayıtları", {
    "sicil_no": Alan("Sicil no", zorunlu=True, uzunluk=5),
    "vardiya_tarih": Alan("Tarih", "tarih", True),
    "giris_zamani": Alan("Giriş zamanı", "zaman", True),
    "kapanis_zamani": Alan("Kapanış zamanı", "zaman"),
    "makine_kodu": Alan("Makine", zorunlu=True, uzunluk=50),
    "parca_kodu": Alan("Parça", uzunluk=50),
    "adet": Alan("Adet", "tamsayi"),
    **{s: Alan(e, "tamsayi") for s, e in DURUS_SEBEPLERI},
    DIGER_ACIKLAMA: Alan("Diğer duruşun sebebi", uzunluk=200),
})

LISTE_SQL = (
    "SELECT k.id, k.sicil_no, i.ad AS isci_ad, i.usta_mi AS isci_usta, k.vardiya_tarih, k.giris_zamani, k.kapanis_zamani, "
    "k.makine_kodu, k.parca_kodu, k.adet, " + ", ".join(f"k.{s}" for s in DURUS_SUTUNLARI) + f", k.{DIGER_ACIKLAMA}, "
    "k.toplam_durus, k.girilme_zamani, k.onay_durumu, k.onaylayan_kullanici_id, u.ad_soyad AS onaylayan "
    "FROM TblIsciVardiyaKayit k "
    "JOIN TblIsci i ON i.SicilNo = k.sicil_no "
    "LEFT JOIN TblKullanici u ON u.id = k.onaylayan_kullanici_id"
)


def uygun_parcalar(db: Islem, makine_kodu: str) -> list[dict]:
    """Makinede üretilebilen parçalar: preste, kalıbı o prese bağlı olanlar (TblKalipPres);
    CNC'de, o CNC makinesine bağlı olanlar."""
    return db.sorgu(
        "SELECT p.kod, p.ad FROM TblParca p "
        "JOIN TblKalipPres kp ON kp.kalip_id = p.kalip_id JOIN TblMakine m ON m.id = kp.pres_id "
        "WHERE m.makine_kodu = ? "
        "UNION "
        "SELECT p.kod, p.ad FROM TblParca p JOIN TblMakine m ON m.id = p.cnc_id WHERE m.makine_kodu = ? "
        "ORDER BY 1", [makine_kodu, makine_kodu])


def _parca_makine_kontrol(db: Islem, makine_kodu: str, parca_kodu: str | None) -> None:
    if not parca_kodu:
        return
    if not db.tek("SELECT id FROM TblParca WHERE kod = ?", [parca_kodu]):
        raise VeriHatasi("Seçilen parça kayıtlı değil.")
    if parca_kodu not in {p["kod"] for p in uygun_parcalar(db, makine_kodu)}:
        raise VeriHatasi(f"{parca_kodu} parçası {makine_kodu} makinesinde üretilemez "
                         "(kalıbı bu prese bağlı değil). Doğru makineyi ya da parçayı seçin.")


def isci_bul(db: Islem, sicil_no: str) -> dict | None:
    return db.tek("SELECT id, SicilNo, ad, operator_turu, aktif FROM TblIsci WHERE SicilNo = ?",
                  [str(sicil_no).strip()])


def _sayilar_kontrol(veri: dict) -> None:
    for s in ["adet", *DURUS_SUTUNLARI]:
        if veri.get(s) is not None and veri[s] < 0:
            raise VeriHatasi(f"{KAYIT.alanlar[s].etiket} eksi olamaz.")
        if s in DURUS_SUTUNLARI and veri.get(s) is not None and veri[s] > DURUS_SINIRI_DK:
            raise VeriHatasi(f"{KAYIT.alanlar[s].etiket}: bir duruş en fazla {DURUS_SINIRI_DK} dakika (11 saat) olabilir.")


def _simdi(simdi: dt.datetime | None) -> str:
    return (simdi or dt.datetime.now()).replace(microsecond=0).isoformat(sep=" ")


def _aktif_isci(db: Islem, sicil_no: str) -> dict:
    isci = isci_bul(db, sicil_no)
    if not isci or not isci["aktif"]:
        raise VeriHatasi("Bu sicil no ile kayıtlı aktif bir işçi yok.")
    return isci


def acik_is(db: Islem, sicil_no: str) -> dict | None:
    """İşçinin kapatılmamış işi (en fazla bir tane olabilir)."""
    return db.tek(f"{LISTE_SQL} WHERE k.sicil_no = ? AND k.kapanis_zamani IS NULL", [str(sicil_no).strip()])


def is_baslat(db: Islem, sicil_no: str, form: dict, simdi: dt.datetime | None = None) -> int:
    """İşçi geldi: makineyi seçer, giriş zamanı şimdi olarak yazılır. form'dan sadece makine_kodu alınır."""
    isci = _aktif_isci(db, sicil_no)
    if acik_is(db, isci["SicilNo"]):
        raise VeriHatasi("Açık bir işin var. Önce onu kapat.")
    zaman = _simdi(simdi)
    temiz = donustur(KAYIT, {"sicil_no": isci["SicilNo"], "vardiya_tarih": zaman[:10], "giris_zamani": zaman,
                             "makine_kodu": form.get("makine_kodu")}, tam=True)
    # SQL Server'da makine satırı kilitlenir: aynı anda iki kişi aynı makinede iş açamaz
    # (kilit, isteğin işlemi bitince kalkar). SQLite zaten yazmaları sıraya koyar.
    kilit = " WITH (UPDLOCK, HOLDLOCK)" if db.lehce == "mssql" else ""
    makine = db.tek(f"SELECT id, tek_acik_is FROM TblMakine{kilit} WHERE makine_kodu = ?", [temiz["makine_kodu"]])
    if not makine:
        raise VeriHatasi("Makine seçin.")
    # Makinenin ayarı açıksa (varsayılan) o makinede aynı anda tek açık iş olabilir.
    dolu = makine["tek_acik_is"] and db.tek(
        "SELECT i.ad FROM TblIsciVardiyaKayit k JOIN TblIsci i ON i.SicilNo = k.sicil_no "
        "WHERE k.makine_kodu = ? AND k.kapanis_zamani IS NULL", [temiz["makine_kodu"]])
    if dolu:
        raise VeriHatasi(f"{temiz['makine_kodu']} makinesinde {dolu['ad']} adına açık bir iş var. "
                         "Önce o iş kapatılmalı.")
    yeni_id = db.ekle("TblIsciVardiyaKayit", temiz)
    islem_kaydi.yaz(db, "TblIsciVardiyaKayit", yeni_id, "EKLE", yeni=temiz, sicil_no=isci["SicilNo"])
    return yeni_id


def is_kapat(db: Islem, sicil_no: str, form: dict, simdi: dt.datetime | None = None) -> dict:
    """İşçi açık işini kapatır: parça, adet, duruşlar; kapanış zamanı şimdi olarak yazılır."""
    isci = _aktif_isci(db, sicil_no)
    acik = acik_is(db, isci["SicilNo"])
    if not acik:
        raise VeriHatasi("Açık bir işin yok. Önce işe başla.")
    alanlar = ["parca_kodu", "adet", *DURUS_SUTUNLARI, DIGER_ACIKLAMA]
    temiz = donustur(KAYIT, {k: form.get(k) for k in alanlar if k in form}, tam=False)
    for s in ["adet", *DURUS_SUTUNLARI]:
        temiz[s] = temiz.get(s) or 0
    _sayilar_kontrol(temiz)
    if temiz[DIGER] and not temiz.get(DIGER_ACIKLAMA):
        raise VeriHatasi("Diğer duruş için sebep yazın.")
    if temiz.get(DIGER_ACIKLAMA) and not temiz[DIGER]:
        raise VeriHatasi("Diğer duruş için dakika girin.")
    if not temiz.get("parca_kodu"):
        raise VeriHatasi("Parça seç.")
    _parca_makine_kontrol(db, acik["makine_kodu"], temiz.get("parca_kodu"))
    temiz["kapanis_zamani"] = _simdi(simdi)
    db.guncelle("TblIsciVardiyaKayit", acik["id"], temiz)
    e, y = islem_kaydi.fark(acik, temiz)
    islem_kaydi.yaz(db, "TblIsciVardiyaKayit", acik["id"], "DUZELT", e, y, sicil_no=isci["SicilNo"])
    return kayit_getir(db, acik["id"])


def kayit_getir(db: Islem, kayit_id: int) -> dict | None:
    return db.tek(f"{LISTE_SQL} WHERE k.id = ?", [kayit_id])


def amir_duzelt(db: Islem, kayit_id: int, veri: dict, kullanici_id: int) -> dict:
    eski = kayit_getir(db, kayit_id)
    if not eski:
        raise VeriHatasi("Kayıt bulunamadı.", 404)
    temiz = donustur(KAYIT, veri, tam=False)
    _sayilar_kontrol(temiz)
    e, y = islem_kaydi.fark(eski, temiz)
    if not y:
        return eski
    sinir = _simdi(dt.datetime.now() + dt.timedelta(minutes=5))
    for alan, ad in [("giris_zamani", "Giriş"), ("kapanis_zamani", "Kapanış")]:
        if y.get(alan) and y[alan] > sinir:
            raise VeriHatasi(f"{ad} saati ileri bir zaman olamaz.")
    if eski["kapanis_zamani"] and "kapanis_zamani" in y and not y["kapanis_zamani"]:
        raise VeriHatasi("Kapanmış işin kapanış saati silinemez.")
    if y.get("kapanis_zamani", eski["kapanis_zamani"]) and not y.get("parca_kodu", eski["parca_kodu"]):
        raise VeriHatasi("Kapanmış işte parça boş bırakılamaz.")
    if "makine_kodu" in y or "parca_kodu" in y:  # parça, kaydın (yeni) makinesinde üretilebilmeli
        _parca_makine_kontrol(db, y.get("makine_kodu", eski["makine_kodu"]),
                              y.get("parca_kodu", eski["parca_kodu"]))
    # Onaylanmış bir kayıt düzeltilirse tekrar onay bekler.
    if eski["onay_durumu"] in ("ONAYLANDI", "DUZELTILDI"):
        y_db = {**y, "onay_durumu": "DUZELTILDI", "onaylayan_kullanici_id": None}
    else:
        y_db = dict(y)
    db.guncelle("TblIsciVardiyaKayit", kayit_id, y_db)
    islem_kaydi.yaz(db, "TblIsciVardiyaKayit", kayit_id, "DUZELT", e, y, kullanici_id=kullanici_id)
    return kayit_getir(db, kayit_id)


def onayla(db: Islem, kayit_id: int, kullanici_id: int) -> dict:
    eski = kayit_getir(db, kayit_id)
    if not eski:
        raise VeriHatasi("Kayıt bulunamadı.", 404)
    if not eski["kapanis_zamani"]:
        raise VeriHatasi(f"{eski['isci_ad']} adına açık iş onaylanamaz. Önce iş kapatılmalı.")
    db.guncelle("TblIsciVardiyaKayit", kayit_id,
                {"onay_durumu": "ONAYLANDI", "onaylayan_kullanici_id": kullanici_id})
    islem_kaydi.yaz(db, "TblIsciVardiyaKayit", kayit_id, "ONAYLA",
                    {"onay_durumu": eski["onay_durumu"]}, {"onay_durumu": "ONAYLANDI"},
                    kullanici_id=kullanici_id)
    return kayit_getir(db, kayit_id)


def form_listeleri(db: Islem, sicil_no: str, tarih: str) -> dict:
    """İşçi formundaki açılır listeler ve o günkü ataması (makineyi önceden seçmek için)."""
    makineler = db.sorgu("SELECT id, makine_kodu, makine_turu FROM TblMakine ORDER BY makine_kodu")
    parcalar = db.sorgu(
        "SELECT p.kod, p.ad, m.makine_kodu FROM TblParca p "
        "JOIN TblKalipPres kp ON kp.kalip_id = p.kalip_id JOIN TblMakine m ON m.id = kp.pres_id "
        "UNION ALL "
        "SELECT p.kod, p.ad, m.makine_kodu FROM TblParca p JOIN TblMakine m ON m.id = p.cnc_id "
        "ORDER BY 1")
    atama = db.tek(
        "SELECT m.makine_kodu FROM TblVardiyaAtama a "
        "JOIN TblIsci i ON i.id = a.isci_id "
        "JOIN TblMakine m ON m.id = COALESCE(a.pres_id, a.cnc_id) "
        "WHERE i.SicilNo = ? AND a.tarih = ?", [sicil_no, tarih])
    return {"makineler": makineler, "parcalar": parcalar, "atama": atama}
