"""İşçi iş kaydı (TblIsciVardiyaKayit) iş kuralları.

İşçi gelince sicilini girip makinesini seçer: giriş zamanı yazılır (iş açık).
İşi bitince tekrar sicilini girip adet ve duruşları yazar: kapanış zamanı yazılır.
Saatleri hep sunucu yazar; işçi değiştiremez. Amir düzeltme ekranı aynı kuralları kullanır.
"""
import datetime as dt
import hashlib
import json

from . import durus, islem_kaydi
from .db import Islem
from .durus import DIGER, DIGER_ACIKLAMA, DURUS_SINIRI_DK, DURUS_SUTUNLARI
from .hatalar import VeriHatasi
from .tablolar import INT_EN_BUYUK, Alan, Tanim, donustur

KAYIT = Tanim("kayit", "TblIsciVardiyaKayit", "Vardiya kayıtları", {
    "sicil_no": Alan("Sicil no", zorunlu=True, uzunluk=5, kod=True),
    "vardiya_tarih": Alan("Tarih", "tarih", True),
    "giris_zamani": Alan("Giriş zamanı", "zaman", True),
    "kapanis_zamani": Alan("Kapanış zamanı", "zaman"),
    "makine_kodu": Alan("Makine", zorunlu=True, uzunluk=50, kod=True),
    "parca_kodu": Alan("Parça", uzunluk=50, kod=True),
    "adet": Alan("Parça sayısı", "tamsayi"),
    DIGER_ACIKLAMA: Alan("Diğer duruşun sebebi", uzunluk=200),
})

# Amir düzeltmesinde akla yatkınlık sınırları (yazım hatası iş yükünü bozmasın: ör. giriş yılı 2025 yazılınca
# iş bir yıl sürmüş görünüp makineye ~8.760 saat ekliyordu; vardiya günü 2027 yazılınca iş ayından düşüyordu).
OTOMATIK_KAPAT_SAAT = 24   # bu kadar açık kalan işi sunucu kapatır (Fabrikanın kararı, 18.12.2026)
EN_UZUN_IS_SAAT = 72   # 3 gün: hafta sonu açık kalmış işin düzeltilmesini engellemez


LISTE_SQL = (
    "SELECT k.id, k.sicil_no, i.ad AS isci_ad, i.usta_mi AS isci_usta, k.vardiya_tarih, k.giris_zamani, k.kapanis_zamani, "
    "k.makine_kodu, k.parca_kodu, k.adet, " + ", ".join(f"k.{s}" for s in DURUS_SUTUNLARI) + f", k.{DIGER_ACIKLAMA}, k.ek_durus, "
    "k.toplam_durus, k.girilme_zamani, k.onay_durumu, k.otomatik_kapandi, k.onaylayan_kullanici_id, u.ad_soyad AS onaylayan "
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


def takili_parcalar(db: Islem, makine_kodu: str) -> list[dict]:
    """İşçinin görebildiği parçalar: preste yalnız ŞU AN TAKILI kalıbın parçaları (TblKalipTakili); CNC'de
    o CNC'ye bağlı parçalar. Takılı kalıbı amir girer (Makine tanımları ekranı)."""
    return db.sorgu(
        "SELECT p.kod, p.ad FROM TblParca p "
        "JOIN TblKalipTakili t ON t.kalip_id = p.kalip_id JOIN TblMakine m ON m.id = t.pres_id WHERE m.makine_kodu = ? "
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


def _kayitli_yazim(db: Islem, temiz: dict) -> None:
    """SQL Server harf büyüklüğüne bakmaz: "mk 100" ile "Mk 100" aynı makinedir ve yazıldığı gibi kaydedilirdi.
    Raporlar kodu Python'da eşlediği için öyle kaydedilen iş makine iş yükünden düşüyordu; tanımdaki yazım kullanılır."""
    for alan, tablo, sutun in (("makine_kodu", "TblMakine", "makine_kodu"), ("parca_kodu", "TblParca", "kod"),
                               ("sicil_no", "TblIsci", "SicilNo")):
        if temiz.get(alan):
            r = db.tek(f"SELECT {sutun} AS kod FROM {tablo} WHERE {sutun} = ?", [temiz[alan]])
            if r:
                temiz[alan] = r["kod"]


def isci_bul(db: Islem, sicil_no: str) -> dict | None:
    sicil = str(sicil_no).strip()
    if len(sicil) > 5:      # sütun 5 karakter; SQL Server çok uzun metni karşılaştırırken hata verir
        return None
    return db.tek("SELECT id, SicilNo, ad, operator_turu, aktif FROM TblIsci WHERE SicilNo = ?", [sicil])


def _sebepli_tanim(sebepler: list[dict]) -> Tanim:
    """Kayıt alanları + tanımlı bütün duruş sebepleri (kaldırılmışlar dahil: eski kaydın düzeltilmesi için)."""
    return Tanim(KAYIT.ad, KAYIT.tablo, KAYIT.baslik, {**KAYIT.alanlar, **{s["ad"]: Alan(s["etiket"], "tamsayi") for s in sebepler}})


def _ek_yaz(db: Islem, kayit_id: int, ek: dict[str, int]) -> None:
    """Amirin eklediği sebeplerin ("s<id>") dakikalarını yazar."""
    for ad, dakika in ek.items():
        db.calistir("DELETE FROM TblKayitDurus WHERE kayit_id = ? AND sebep_id = ?", [kayit_id, int(ad[1:])])
        if dakika:
            db.calistir("INSERT INTO TblKayitDurus (kayit_id, sebep_id, dakika) VALUES (?, ?, ?)", [kayit_id, int(ad[1:]), dakika])


def kayit_listesi(db: Islem, sql: str, params=()) -> list[dict]:
    """LISTE_SQL'li sorgunun kayıtları; amirin eklediği sebeplerin dakikaları "s<id>" anahtarıyla eklenmiş olarak."""
    kayitlar = db.sorgu(sql, params)
    dolu = {k["id"]: k for k in kayitlar if k["ek_durus"]}
    if dolu:
        for d in db.sorgu(f"SELECT kayit_id, sebep_id, dakika FROM TblKayitDurus WHERE kayit_id IN ({db.id_listesi()})", [json.dumps(list(dolu))]):
            dolu[d["kayit_id"]][f"s{d['sebep_id']}"] = d["dakika"]
    return kayitlar


def _sayilar_kontrol(veri: dict, tanim: Tanim, sebepler: list[dict]) -> None:
    for s in ["adet", *(x["ad"] for x in sebepler)]:
        if veri.get(s) is not None and veri[s] < 0:
            raise VeriHatasi(f"{tanim.alanlar[s].etiket} eksi olamaz.")
        if s != "adet" and veri.get(s) is not None and veri[s] > DURUS_SINIRI_DK:
            raise VeriHatasi(f"{tanim.alanlar[s].etiket}: bir duruş en fazla {DURUS_SINIRI_DK} dakika (11 saat) olabilir.")


def _simdi(simdi: dt.datetime | None) -> str:
    return (simdi or dt.datetime.now()).replace(microsecond=0).isoformat(sep=" ")


def _aktif_isci(db: Islem, sicil_no: str) -> dict:
    isci = isci_bul(db, sicil_no)
    if not isci or not isci["aktif"]:
        raise VeriHatasi("Bu sicil no ile kayıtlı aktif bir işçi yok.")
    return isci


def otomatik_kapat(db: Islem, simdi: dt.datetime | None = None) -> int:
    """24 saattir açık işleri kapatır: kapanış = giriş + 24 saat, "otomatik kapandı" işaretli. Parça, parça sayısı
    ve duruşu sonra amir girer; girilene kadar iş onaylanamaz ve makine iş yüküne sayılmaz.
    Koşullu UPDATE: işçi ya da başka bir sunucu süreci aynı anda kapatırsa iki kez kapanmaz."""
    sinir = _simdi((simdi or dt.datetime.now()) - dt.timedelta(hours=OTOMATIK_KAPAT_SAAT))
    n = 0
    for k in db.sorgu("SELECT id, giris_zamani FROM TblIsciVardiyaKayit WHERE kapanis_zamani IS NULL AND giris_zamani <= ?",
                      [sinir]):
        kapanis = _simdi(dt.datetime.fromisoformat(str(k["giris_zamani"])) + dt.timedelta(hours=OTOMATIK_KAPAT_SAAT))
        if db.calistir("UPDATE TblIsciVardiyaKayit SET kapanis_zamani = ?, otomatik_kapandi = 1 "
                       "WHERE id = ? AND kapanis_zamani IS NULL", [kapanis, k["id"]]):
            islem_kaydi.yaz(db, "TblIsciVardiyaKayit", k["id"], "DUZELT", {"kapanis_zamani": None, "otomatik_kapandi": 0},
                            {"kapanis_zamani": kapanis, "otomatik_kapandi": 1})
            n += 1
    return n


def son_kapanan(db: Islem, sicil_no: str, dakika: int = 10, simdi: dt.datetime | None = None) -> dict | None:
    """İşçinin son `dakika` içinde kapanan işi (ağ kesilip "kapat" tekrar gönderilince işçiye gösterilir)."""
    sinir = _simdi((simdi or dt.datetime.now()) - dt.timedelta(minutes=dakika))
    return db.tek(f"{LISTE_SQL} WHERE k.sicil_no = ? AND k.kapanis_zamani >= ? AND k.otomatik_kapandi = 0 "
                  + db.sinir("ORDER BY k.kapanis_zamani DESC", 1), [str(sicil_no).strip(), sinir])


def acik_is(db: Islem, sicil_no: str) -> dict | None:
    """İşçinin kapatılmamış işi (en fazla bir tane olabilir)."""
    return next(iter(kayit_listesi(db, f"{LISTE_SQL} WHERE k.sicil_no = ? AND k.kapanis_zamani IS NULL", [str(sicil_no).strip()])), None)


def makine_kilitle(db: Islem, makine_kodu: str) -> None:
    """Makine satırını kilitler: aynı anda iki kişi aynı makinede iş açamaz (kilit, isteğin işlemi bitince kalkar).
    Kilit koddan değil id'den alınır: koddan alınınca makine kodunu düzelten amirle ters sırada kilitleniyordu."""
    r = db.tek("SELECT id FROM TblMakine WHERE makine_kodu = ?", [makine_kodu])
    if r:
        db.satir_kilidi("TblMakine", r["id"])


def is_baslat(db: Islem, sicil_no: str, form: dict, simdi: dt.datetime | None = None) -> int:
    """İşçi geldi: makineyi seçer, giriş zamanı şimdi olarak yazılır. form'dan sadece makine_kodu alınır."""
    db.yazma_kilidi()
    db.satir_kilidi("TblIsci", _aktif_isci(db, sicil_no)["id"])     # işe başlarken pasife alınamasın
    isci = _aktif_isci(db, sicil_no)
    otomatik_kapat(db, simdi)   # süresi dolmuş iş, dakikalık taramayı beklemeden kapansın
    if acik_is(db, isci["SicilNo"]):
        raise VeriHatasi("Açık bir işin var. Önce onu kapat.")
    zaman = _simdi(simdi)
    temiz = donustur(KAYIT, {"sicil_no": isci["SicilNo"], "vardiya_tarih": zaman[:10], "giris_zamani": zaman,
                             "makine_kodu": form.get("makine_kodu")}, tam=True)
    makine_kilitle(db, temiz["makine_kodu"])
    makine = db.tek("SELECT id, makine_kodu, makine_turu, tek_acik_is FROM TblMakine WHERE makine_kodu = ?", [temiz["makine_kodu"]])
    if not makine:
        raise VeriHatasi("Makine seçin.")
    temiz["makine_kodu"] = makine.get("makine_kodu", temiz["makine_kodu"])   # tanımdaki yazım (bkz. _kayitli_yazim)
    if makine["makine_turu"] == "PRES" and not db.tek(
            "SELECT id FROM TblIsciPres WHERE isci_id = ? AND pres_id = ?", [isci["id"], makine["id"]]):
        raise VeriHatasi(f"{temiz['makine_kodu']} presini kullanma yetkin yok. Amirine haber ver.")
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


class EskiSayfa(VeriHatasi):
    """Gönderilen "İşi kapat" sayfası şu an açık olan işin değil, öncekinin."""


def is_kapat(db: Islem, sicil_no: str, form: dict, simdi: dt.datetime | None = None) -> dict:
    """İşçi açık işini kapatır: parça, adet, duruşlar; kapanış zamanı şimdi olarak yazılır."""
    db.yazma_kilidi()
    isci = _aktif_isci(db, sicil_no)
    acik = acik_is(db, isci["SicilNo"])
    if not acik:
        raise VeriHatasi("Açık bir işin yok. Önce işe başla.")
    if form.get("kayit_id") not in (None, "", str(acik["id"])):
        raise EskiSayfa("Gönderdiğin sayfa önceki işin içindi; o iş zaten kapanmış. "
                        "Aşağıda şu an açık olan işin var, bitince bilgileri bu iş için gir.")
    if _simdi(simdi) < str(acik["giris_zamani"]).replace("T", " "):     # sunucu saati geri kalmış ya da giriş ileri yazılmış
        raise VeriHatasi("İşin giriş saati şu andan ileri görünüyor; sunucunun saati yanlış olabilir. İş kapatılmadı. Amirine haber ver.")
    sebepler = durus.makinede(db, acik["makine_kodu"], yalniz_takili=True)
    tanim = _sebepli_tanim(sebepler)
    adlar = [s["ad"] for s in sebepler]
    temiz = donustur(tanim, {k: form.get(k) for k in ["parca_kodu", "adet", *adlar, DIGER_ACIKLAMA] if k in form}, tam=False)
    for s in ["adet", *adlar]:
        temiz[s] = temiz.get(s) or 0
    _sayilar_kontrol(temiz, tanim, sebepler)
    for s in sebepler:      # sayfa açıkken amir sebebi kaldırdıysa: dakika sessizce kaybolmasın
        if temiz[s["ad"]] and not s["uygun"]:
            raise VeriHatasi(f"\"{s['etiket']}\" artık bu makinenin duruş listesinde yok. {temiz[s['ad']]} dakikayı başka bir sebebe yaz.")
    if temiz[DIGER] and not temiz.get(DIGER_ACIKLAMA):
        raise VeriHatasi("Diğer duruş için sebep yazın.")
    if temiz.get(DIGER_ACIKLAMA) and not temiz[DIGER]:
        raise VeriHatasi("Diğer duruş için dakika girin.")
    if not temiz.get("parca_kodu"):
        raise VeriHatasi("Parça seç.")
    _kayitli_yazim(db, temiz)
    if temiz["parca_kodu"] not in {p["kod"] for p in takili_parcalar(db, acik["makine_kodu"])}:
        _parca_makine_kontrol(db, acik["makine_kodu"], temiz["parca_kodu"])   # hiç üretilemiyorsa onun mesajı
        raise VeriHatasi(f"{temiz['parca_kodu']} parçasının kalıbı şu an {acik['makine_kodu']} makinesinde takılı değil.")
    temiz["kapanis_zamani"] = _simdi(simdi)
    # İş yalnız bir kez kapanır: aynı anda iki "kapat" (ağ tekrarı, çift dokunma) gelirse ikincisi boşa düşer.
    # (SQL Server'da ikinci UPDATE ilkinin satır kilidini bekler, sonra koşul tutmaz → 0 satır.)
    # Bütün alanlar tek UPDATE'te yazılır (kapanmış işte parça zorunlu kuralı ara adımda bozulmasın).
    ek = {ad: temiz.pop(ad) for ad in adlar if ad not in DURUS_SUTUNLARI}
    temiz["ek_durus"] = sum(ek.values())
    atama = ", ".join(f"{k} = ?" for k in temiz)
    if not db.calistir(f"UPDATE TblIsciVardiyaKayit SET {atama} WHERE id = ? AND kapanis_zamani IS NULL",
                       [*temiz.values(), acik["id"]]):
        raise VeriHatasi("Bu iş az önce kapatıldı. Tekrar kapatmana gerek yok.")
    _ek_yaz(db, acik["id"], ek)
    del temiz["ek_durus"]       # geçmişte sebeplerin kendisi yazar
    e, y = islem_kaydi.fark({**dict.fromkeys(ek, 0), **acik}, {**temiz, **ek})
    islem_kaydi.yaz(db, "TblIsciVardiyaKayit", acik["id"], "DUZELT", e, y, sicil_no=isci["SicilNo"])
    return kayit_getir(db, acik["id"])


def kayit_getir(db: Islem, kayit_id: int) -> dict | None:
    return next(iter(kayit_listesi(db, f"{LISTE_SQL} WHERE k.id = ?", [kayit_id])), None)


def amir_duzelt(db: Islem, kayit_id: int, veri: dict, kullanici_id: int) -> dict:
    if isinstance(veri.get("makine_kodu"), str):    # önce makine, sonra iş kaydı (bkz. db.satir_kilidi)
        makine_kilitle(db, veri["makine_kodu"].strip()[:50])
    db.satir_kilidi("TblIsciVardiyaKayit", kayit_id)
    eski = kayit_getir(db, kayit_id)
    if not eski:
        raise VeriHatasi("Kayıt bulunamadı.", 404)
    sebepler = durus.sebepler(db)
    tanim = _sebepli_tanim(sebepler)
    temiz = donustur(tanim, veri, tam=False)
    ekler = [s["ad"] for s in sebepler if s["ad"] not in DURUS_SUTUNLARI]
    eski = {**dict.fromkeys(ekler, 0), **eski}
    temiz.update({a: 0 for a in ekler if a in temiz and temiz[a] is None})
    _kayitli_yazim(db, temiz)
    _sayilar_kontrol(temiz, tanim, sebepler)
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
    if {"giris_zamani", "kapanis_zamani", "vardiya_tarih"} & y.keys():
        giris = dt.datetime.fromisoformat(str(y.get("giris_zamani", eski["giris_zamani"])))
        kapanis = y.get("kapanis_zamani", eski["kapanis_zamani"])
        if kapanis and dt.datetime.fromisoformat(str(kapanis)) - giris > dt.timedelta(hours=EN_UZUN_IS_SAAT):
            raise VeriHatasi(f"Bir iş {EN_UZUN_IS_SAAT} saatten uzun olamaz. Giriş ve kapanış tarihlerini kontrol et.")
        vardiya = dt.date.fromisoformat(str(y.get("vardiya_tarih", eski["vardiya_tarih"]))[:10])
        if not giris.date() - dt.timedelta(days=1) <= vardiya <= giris.date():
            raise VeriHatasi("Vardiya tarihi, işin giriş günü ya da bir önceki gün (gece vardiyası) olmalı.")
    if "makine_kodu" in y and not y.get("kapanis_zamani", eski["kapanis_zamani"]):
        # Açık iş başka makineye taşınıyor: işe başlarkenki "makinede tek açık iş" kuralı burada da geçerli
        # (makine yukarıda kilitlendi).
        makine = db.tek("SELECT tek_acik_is FROM TblMakine WHERE makine_kodu = ?", [y["makine_kodu"]])
        dolu = makine and makine["tek_acik_is"] and db.tek(
            "SELECT i.ad FROM TblIsciVardiyaKayit k JOIN TblIsci i ON i.SicilNo = k.sicil_no "
            "WHERE k.makine_kodu = ? AND k.kapanis_zamani IS NULL AND k.id <> ?", [y["makine_kodu"], kayit_id])
        if dolu:
            raise VeriHatasi(f"{y['makine_kodu']} makinesinde {dolu['ad']} adına açık bir iş var. "
                             "Açık iş bu makineye taşınamaz; önce o iş kapatılmalı.")
    if "makine_kodu" in y or "parca_kodu" in y:  # parça, kaydın (yeni) makinesinde üretilebilmeli
        _parca_makine_kontrol(db, y.get("makine_kodu", eski["makine_kodu"]),
                              y.get("parca_kodu", eski["parca_kodu"]))
    yeni_sebep = [s["ad"] for s in sebepler if y.get(s["ad"]) and not eski[s["ad"]]]
    if yeni_sebep:      # kayıtta zaten olan sebep, sonradan kaldırılmış olsa da düzeltilebilir
        makine_kodu = y.get("makine_kodu", eski["makine_kodu"])
        for s in durus.makinede(db, makine_kodu, yalniz_takili=False):
            if s["ad"] in yeni_sebep and not s["uygun"]:
                raise VeriHatasi(f"\"{s['etiket']}\" {makine_kodu} makinesinin duruş listesinde yok (kaldırılmış ya da başka makineye / kalıba bağlı).")
    # Onaylanmış bir kayıt düzeltilirse tekrar onay bekler.
    if eski["onay_durumu"] in ("ONAYLANDI", "DUZELTILDI"):
        y_db = {**y, "onay_durumu": "DUZELTILDI", "onaylayan_kullanici_id": None}
    else:
        y_db = dict(y)
    ek = {a: y_db.pop(a) for a in ekler if a in y_db}
    if ek:
        y_db["ek_durus"] = sum({**{a: eski[a] for a in ekler}, **ek}.values())
    db.guncelle("TblIsciVardiyaKayit", kayit_id, y_db)
    _ek_yaz(db, kayit_id, ek)
    if eski["onay_durumu"] == "ONAYLANDI":      # düzeltme onayı da kaldırdı: geçmişte görünsün
        e, y = {**e, "onay_durumu": "ONAYLANDI"}, {**y, "onay_durumu": "DUZELTILDI"}
    islem_kaydi.yaz(db, "TblIsciVardiyaKayit", kayit_id, "DUZELT", e, y, kullanici_id=kullanici_id)
    return kayit_getir(db, kayit_id)


_IZ_ALANLARI = ("sicil_no", "vardiya_tarih", "giris_zamani", "kapanis_zamani", "makine_kodu", "parca_kodu", "adet",
                *DURUS_SUTUNLARI, DIGER_ACIKLAMA)


def iz(kayit: dict) -> str:
    """Kaydın içeriğinin kısa özeti. Onaylayan, ekranda gördüğü hali onayladığını bununla söyler."""
    ek = sorted((a, d) for a, d in kayit.items() if a[0] == "s" and a[1:].isdigit() and d)
    return hashlib.blake2b(repr([str(kayit[a]) for a in _IZ_ALANLARI] + ek).encode(), digest_size=6).hexdigest()


ONAY_PARTISI = 500      # toplu onayda bir seferde kilitlenip yazılan kayıt


def _onaylanacak_mi(eski: dict | None, gorulen_iz: str | None) -> bool:
    """Onay kuralları. False: zaten onaylı, yapılacak iş yok."""
    if not eski:
        raise VeriHatasi("Kayıt bulunamadı.", 404)
    if not eski["kapanis_zamani"]:
        raise VeriHatasi(f"{eski['isci_ad']} adına açık iş onaylanamaz. Önce iş kapatılmalı.")
    if not eski["parca_kodu"]:
        raise VeriHatasi(f"{eski['isci_ad']} adına iş {OTOMATIK_KAPAT_SAAT} saat sonra otomatik kapandı. "
                         "Onaylamadan önce parçayı, parça sayısını ve duruşu gir.")
    if eski["onay_durumu"] == "ONAYLANDI":
        return False   # çift tıklama / ikinci amir: ilk onaylayan ve işlem kaydı değişmesin
    if gorulen_iz and gorulen_iz != iz(eski):
        raise VeriHatasi(f"{eski['isci_ad']} adına {eski['makine_kodu']} kaydı sen bakarken değiştirilmiş. "
                         "Onay yapılmadı; kaydın yeni haline bakıp tekrar onayla.", 409)
    return True


def onayla(db: Islem, kayit_id: int, kullanici_id: int, gorulen_iz: str | None = None) -> dict:
    db.satir_kilidi("TblIsciVardiyaKayit", kayit_id)
    eski = kayit_getir(db, kayit_id)
    if not _onaylanacak_mi(eski, gorulen_iz):
        return eski
    db.guncelle("TblIsciVardiyaKayit", kayit_id,
                {"onay_durumu": "ONAYLANDI", "onaylayan_kullanici_id": kullanici_id})
    islem_kaydi.yaz(db, "TblIsciVardiyaKayit", kayit_id, "ONAYLA",
                    {"onay_durumu": eski["onay_durumu"]}, {"onay_durumu": "ONAYLANDI"},
                    kullanici_id=kullanici_id)
    return kayit_getir(db, kayit_id)


def toplu_onayla(db: Islem, idler: list[int], kullanici_id: int, izler: dict[str, str]) -> dict[int, dict]:
    """onayla() ile aynı kurallar, ama partiler hâlinde: kayıt başına dört sorguyla 5.000 onay 34 saniye sürüyor,
    masaüstü beklemekten vazgeçiyordu. Biri onaylanamazsa hiçbiri onaylanmaz."""
    sirali, sonuc = sorted(set(idler)), {}
    if sirali and not 0 < sirali[0] <= sirali[-1] <= INT_EN_BUYUK:
        raise VeriHatasi("Kayıt bulunamadı.", 404)
    liste = f"IN ({db.id_listesi()})"
    for b in range(0, len(sirali), ONAY_PARTISI):
        parti = sirali[b:b + ONAY_PARTISI]
        oku = lambda: {k["id"]: k for k in kayit_listesi(db, f"{LISTE_SQL} WHERE k.id {liste}", [json.dumps(parti)])}  # noqa: B023, E731
        db.satirlari_kilitle("TblIsciVardiyaKayit", parti)
        eski, durumlar = oku(), {}
        for i in parti:
            if _onaylanacak_mi(eski.get(i), izler.get(str(i))):
                durumlar.setdefault(eski[i]["onay_durumu"], []).append(i)
        for durum, grup in durumlar.items():
            db.calistir("INSERT INTO TblIslemKaydi (kullanici_id, tablo, kayit_id, islem, eski_deger, yeni_deger) "
                        f"SELECT ?, 'TblIsciVardiyaKayit', id, 'ONAYLA', ?, ? FROM TblIsciVardiyaKayit WHERE id {liste} ORDER BY id",
                        [kullanici_id, json.dumps({"onay_durumu": durum}), json.dumps({"onay_durumu": "ONAYLANDI"}), json.dumps(grup)])
            db.calistir(f"UPDATE TblIsciVardiyaKayit SET onay_durumu = 'ONAYLANDI', onaylayan_kullanici_id = ? WHERE id {liste}",
                        [kullanici_id, json.dumps(grup)])
        sonuc.update(oku() if durumlar else eski)
    return sonuc


def form_listeleri(db: Islem, sicil_no: str, simdi: dt.datetime) -> dict:
    """İşçi formundaki açılır listeler ve o günkü ataması (makineyi önceden seçmek için). Gece yarısından sonra gelen
    işçide, dün başlayıp hâlâ süren gece vardiyasının ataması önce gelir."""
    makineler = db.sorgu("SELECT id, makine_kodu, makine_turu FROM TblMakine ORDER BY makine_kodu")
    parcalar = db.sorgu(
        "SELECT p.kod, p.ad, m.makine_kodu FROM TblParca p "
        "JOIN TblKalipTakili t ON t.kalip_id = p.kalip_id JOIN TblMakine m ON m.id = t.pres_id "   # yalnız takılı kalıp
        "UNION ALL "
        "SELECT p.kod, p.ad, m.makine_kodu FROM TblParca p JOIN TblMakine m ON m.id = p.cnc_id "
        "ORDER BY 1")
    bugun, dun = simdi.date().isoformat(), (simdi.date() - dt.timedelta(days=1)).isoformat()
    atamalar = db.sorgu(
        "SELECT m.makine_kodu, a.tarih, v.baslangic, v.bitis FROM TblVardiyaAtama a "
        "JOIN TblVardiya v ON v.id = a.vardiya_id "
        "JOIN TblIsci i ON i.id = a.isci_id "
        "JOIN TblMakine m ON m.id = COALESCE(a.pres_id, a.cnc_id) "
        "WHERE i.SicilNo = ? AND a.tarih IN (?, ?) ORDER BY v.baslangic", [sicil_no, bugun, dun])
    suren = [a for a in atamalar if a["tarih"] == dun and simdi.strftime("%H:%M") < a["bitis"] < a["baslangic"]]
    atama = next(iter(suren + [a for a in atamalar if a["tarih"] == bugun]), None)
    return {"makineler": makineler, "parcalar": parcalar, "atama": atama}
