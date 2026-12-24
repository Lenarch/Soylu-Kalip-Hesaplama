"""tablolar.TANIMLAR'daki her tablo için otomatik uç noktalar.

GET    <url>          liste (referanslar için <alan>_ad sütunuyla)
GET    <url>/{id}     tek kayıt
POST   <url>          ekle          (Tanim.yazabilen: amir ve müdür)
PUT    <url>/{id}     düzelt        (aynı)
DELETE <url>/{id}     sil           (Tanim.sil_rolleri: makinede yalnız müdür, diğerlerinde aynı)

Ek: PUT /tanimlar/makine/{id}/tek-acik-is  (amir ve müdür) makinede aynı anda tek açık iş ayarı.
    PUT /tanimlar/kalip_pres/{id}/sure  (amir ve müdür) kalıbın o preste bir parçayı kaç saniyede bastığı.
    GET /tanimlar/kalip-takili, PUT /tanimlar/kalip/{id}/takili  (amir ve müdür) kalıbın takılı olduğu pres.
"""
from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import JSONResponse

from .. import islem_kaydi
from ..db import Islem, DB
from ..guvenlik import AMIR_MUDUR, rol
from ..hatalar import VeriHatasi
from ..tablolar import TANIMLAR, Tanim, ad_anahtari, deger_donustur, degisen, donustur, siralama_anahtari


def _liste_sql(t: Tanim) -> str:
    secim = ["t.id"] + [f"t.{a}" for a in t.alanlar]
    birlesim = []
    for i, (a, f) in enumerate(t.alanlar.items()):
        if f.referans:
            hedef = TANIMLAR[f.referans[0]]
            birlesim.append(f"LEFT JOIN {hedef.tablo} r{i} ON r{i}.id = t.{a}")
            secim.append(f"r{i}.{f.referans[1]} AS {a}_ad")
    sira = ", ".join(f"t.{p.strip()}" for p in t.sirala.split(","))
    return f"SELECT {', '.join(secim)} FROM {t.tablo} t {' '.join(birlesim)}", sira


def _takili_engel(db: Islem, t: Tanim, kayit_id: int, veri: dict | None = None) -> None:
    """Kalıp–pres bağlantısı, kalıp o prese TAKILIYKEN silinemez / başka kalıba ya da prese çevrilemez.
    (Veritabanı kısıtı da engeller ama SQLite'ta ve genel silme mesajında kısıt adı kaybolur; kullanıcı ne
    yapacağını bilsin diye burada açıkça söylenir.)"""
    if t.tablo != "TblKalipPres":
        return
    if veri is not None and not {"kalip_id", "pres_id"} & set(veri):
        return
    takili = db.tek("SELECT k.referans_id AS kalip, m.makine_kodu AS pres FROM TblKalipPres kp "
                    "JOIN TblKalipTakili tk ON tk.kalip_id = kp.kalip_id AND tk.pres_id = kp.pres_id "
                    "JOIN TblKalip k ON k.id = kp.kalip_id JOIN TblMakine m ON m.id = kp.pres_id WHERE kp.id = ?",
                    [kayit_id])
    if takili:
        raise VeriHatasi(f"{takili['kalip']} kalıbı şu an {takili['pres']} presine takılı. "
                         "Önce Makine tanımları ekranından kalıbı sök, sonra bu bağlantıyı değiştir ya da sil.")


def _siparis_tarih_kontrol(t: Tanim, kayit: dict) -> None:
    """Teslim tarihi sipariş tarihinden önce olamaz (elle eklenen / düzeltilen siparişlerde de)."""
    if t.tablo != "TblSiparis":
        return
    teslim, siparis = kayit.get("teslim_tarihi"), kayit.get("siparis_tarihi")
    if teslim and siparis and str(teslim)[:10] < str(siparis)[:10]:
        raise VeriHatasi("Teslim tarihi sipariş tarihinden önce olamaz.")


def router_olustur(t: Tanim) -> APIRouter:
    r = APIRouter(prefix=t.url, tags=[t.baslik])
    secim_sql, sira = _liste_sql(t)
    YAZAR = rol(*t.yazabilen)
    SILER = rol(*t.sil_rolleri)

    def _getir(db: Islem, kayit_id: int) -> dict:
        kayit = db.tek(f"{secim_sql} WHERE t.id = ?", [kayit_id])
        if not kayit:
            raise HTTPException(404, "Kayıt bulunamadı.")
        return kayit

    @r.get("", dependencies=[Depends(AMIR_MUDUR)])
    def liste(db: Islem = DB):
        return JSONResponse(db.sorgu(f"{secim_sql} ORDER BY {sira}"))      # satırlar zaten sade JSON; yeniden dönüştürmek büyük listede yavaştı

    @r.get("/{kayit_id}", dependencies=[Depends(AMIR_MUDUR)])
    def tek(kayit_id: int, db: Islem = DB):
        return _getir(db, kayit_id)

    @r.post("", status_code=201)
    def ekle(veri: dict = Body(...), k: dict = Depends(YAZAR), db: Islem = DB):
        temiz = donustur(t, veri, tam=True)
        _siparis_tarih_kontrol(t, temiz)
        _tonaj_kontrol(db, t, None, temiz)
        _parca_uretilebilir(db, t, temiz)
        _parca_sure_kontrol(t, {}, temiz)
        _tekil_ad_kontrol(db, t, temiz)
        yeni_id = db.ekle(t.tablo, temiz)
        islem_kaydi.yaz(db, t.tablo, yeni_id, "EKLE", yeni=temiz, kullanici_id=k["id"])
        return _getir(db, yeni_id)

    @r.put("/{kayit_id}")
    def duzelt(kayit_id: int, veri: dict = Body(...), k: dict = Depends(YAZAR),
               db: Islem = DB):
        db.satir_kilidi(t.tablo, kayit_id)
        eski = _getir(db, kayit_id)
        temiz = donustur(t, degisen(t, veri, eski), tam=False)
        _parca_sure_kontrol(t, eski, temiz)
        e, y = islem_kaydi.fark(eski, temiz)
        if y:
            _takili_engel(db, t, kayit_id, y)
            _siparis_tarih_kontrol(t, {**eski, **y})
            _tekil_ad_kontrol(db, t, y, kayit_id)
            _pasife_alma_kontrol(db, t, eski, y)
            _gorev_degisimi_kontrol(db, t, eski, y)
            _tur_degisimi_kontrol(db, t, kayit_id, y)
            _tonaj_kontrol(db, t, kayit_id, {**eski, **y} if t.tablo == "TblKalipPres" else y)
            if "kalip_id" in y:
                _parca_uretilebilir(db, t, y)
                _son_baglanti_engel(db, t, kayit_id)
            try:
                db.guncelle(t.tablo, kayit_id, y)
            except VeriHatasi as hata:
                _kod_degisimi_hatasi(t, y, hata)
                raise
            _kod_yazimi_yay(db, t, eski, y)
            islem_kaydi.yaz(db, t.tablo, kayit_id, "DUZELT", e, y, kullanici_id=k["id"])
        return _getir(db, kayit_id)

    @r.delete("/{kayit_id}", status_code=204)
    def sil(kayit_id: int, k: dict = Depends(SILER), db: Islem = DB):
        eski = _getir(db, kayit_id)
        _takili_engel(db, t, kayit_id)
        _is_kaydi_engel(db, t, eski)
        _kalip_silme_engel(db, t, eski)
        _son_baglanti_engel(db, t, kayit_id)
        _parca_silme_engel(db, t, eski)
        _isci_silme_engel(db, t, eski)
        try:
            silinen = db.calistir(f"DELETE FROM {t.tablo} WHERE id = ?", [kayit_id])
        except VeriHatasi:
            raise VeriHatasi(SILINEMEZ) from None
        if not silinen:     # aynı anda başkası sildi: geçmişe ikinci kez "sildi" yazılmasın
            raise HTTPException(404, "Kayıt bulunamadı.")
        islem_kaydi.yaz(db, t.tablo, kayit_id, "SIL", eski=eski, kullanici_id=k["id"])

    return r


def _tonaj_kontrol(db: Islem, t: Tanim, kayit_id: int | None, veri: dict) -> None:
    """Kalıbın istediği pres tonajı girilmişse, daha düşük tonajlı prese bağlanamaz. Üç yoldan denetlenir: bağlantı
    eklenirken, kalıbın tonajı yükseltilirken, presin tonajı düşürülürken. Tonajı boş kalıpta denetim yoktur."""
    if t.tablo == "TblKalipPres" and veri.get("kalip_id") and veri.get("pres_id"):
        k = db.tek("SELECT referans_id, pres_tonaji FROM TblKalip WHERE id = ?", [veri["kalip_id"]])
        m = db.tek("SELECT makine_kodu, tonaj FROM TblMakine WHERE id = ?", [veri["pres_id"]])
        if k and m and k["pres_tonaji"] and m["tonaj"] and m["tonaj"] < k["pres_tonaji"]:
            raise VeriHatasi(f"{k['referans_id']} kalıbı en az {k['pres_tonaji']} tonluk pres ister; "
                             f"{m['makine_kodu']} {m['tonaj']} ton. Bu prese bağlanamaz.")
    elif t.tablo == "TblKalip" and kayit_id and veri.get("pres_tonaji"):
        dusuk = db.sorgu("SELECT m.makine_kodu, m.tonaj FROM TblKalipPres kp JOIN TblMakine m ON m.id = kp.pres_id "
                         "WHERE kp.kalip_id = ? AND m.tonaj < ? ORDER BY m.makine_kodu", [kayit_id, veri["pres_tonaji"]])
        if dusuk:
            raise VeriHatasi(f"Pres tonajı {veri['pres_tonaji']} olamaz: kalıp daha düşük tonajlı preslere bağlı ("
                             + ", ".join(f"{x['makine_kodu']} {x['tonaj']} ton" for x in dusuk) + "). Önce o bağlantıları kaldır.")
    elif t.tablo == "TblMakine" and kayit_id and veri.get("tonaj"):
        buyuk = db.sorgu("SELECT k.referans_id, k.pres_tonaji FROM TblKalipPres kp JOIN TblKalip k ON k.id = kp.kalip_id "
                         "WHERE kp.pres_id = ? AND k.pres_tonaji > ? ORDER BY k.referans_id", [kayit_id, veri["tonaj"]])
        if buyuk:
            raise VeriHatasi(f"Tonaj {veri['tonaj']} olamaz: bu prese bağlı kalıplar daha yüksek tonaj istiyor ("
                             + ", ".join(f"{x['referans_id']} {x['pres_tonaji']} ton" for x in buyuk) + ").")


def _parca_uretilebilir(db: Islem, t: Tanim, veri: dict) -> None:
    """Kalıbı hiçbir prese bağlı olmayan parça hiçbir yerde üretilemez: tanımlanamaz (CNC parçası CNC'ye bağlıdır)."""
    if t.tablo != "TblParca" or not veri.get("kalip_id"):
        return
    k = db.tek("SELECT referans_id, (SELECT COUNT(*) FROM TblKalipPres WHERE kalip_id = ?) AS pres FROM TblKalip WHERE id = ?",
               [veri["kalip_id"], veri["kalip_id"]])
    if k and not k["pres"]:
        raise VeriHatasi(f"{k['referans_id']} kalıbı hiçbir prese bağlı değil; bu parça hiçbir yerde üretilemez. "
                         "Önce Kalıp tanımları ekranından kalıbı bir prese bağla.")


def _parca_sure_kontrol(t: Tanim, eski: dict, y: dict) -> None:
    """Pres parçasının süresi kalıp + pres çiftindedir; parçadaki süre yalnız CNC içindir. CNC'den çıkan (ya da başka
    CNC'ye geçen) parçanın eski süresi, yenisi birlikte yazılmadıysa silinir: o süre eski makineye aitti."""
    if t.tablo != "TblParca":
        return
    cnc = y["cnc_id"] if "cnc_id" in y else eski.get("cnc_id")
    if y.get("parca_saniye") is not None and not cnc:
        raise VeriHatasi("Preste basılan parçanın süresi kalıba ve prese göre girilir: Kalıp tanımları ekranını kullan.")
    if eski.get("parca_saniye") is not None and cnc != eski.get("cnc_id"):
        y.setdefault("parca_saniye", None)


def _son_baglanti_engel(db: Islem, t: Tanim, kayit_id: int) -> None:
    """Parçası olan kalıbın son pres bağlantısı kaldırılamaz: parçalar üretilemez hâle gelirdi."""
    if t.tablo != "TblKalipPres":
        return
    b = db.tek("SELECT kp.kalip_id, k.referans_id FROM TblKalipPres kp JOIN TblKalip k ON k.id = kp.kalip_id WHERE kp.id = ?", [kayit_id])
    if not b:
        return
    kalan = db.tek("SELECT COUNT(*) AS n FROM TblKalipPres WHERE kalip_id = ? AND id <> ?", [b["kalip_id"], kayit_id])["n"]
    parca = db.tek("SELECT MIN(kod) AS kod, COUNT(*) AS n FROM TblParca WHERE kalip_id = ?", [b["kalip_id"]])
    if not kalan and parca["n"]:
        raise VeriHatasi(f"Bu, {b['referans_id']} kalıbının son pres bağlantısı ve kalıbın {parca['n']} parçası var "
                         f"(ör. {parca['kod']}). Kaldırılırsa parçalar hiçbir yerde üretilemez; önce başka bir prese bağla.")


def _gorev_degisimi_kontrol(db: Islem, t: Tanim, eski: dict, y: dict) -> None:
    """Pres yetkisi ya da bugün/sonrası için ataması olan işçinin görevi değiştirilemez: yetki ve atama göreve bağlıdır
    (pres yetkisi yalnız pres operatörüne; prese pres, CNC'ye CNC operatörü atanır)."""
    if t.tablo != "TblIsci" or "operator_turu" not in y or y["operator_turu"] == eski["operator_turu"]:
        return
    yetki = [r["makine_kodu"] for r in db.sorgu("SELECT m.makine_kodu FROM TblIsciPres y JOIN TblMakine m ON m.id = y.pres_id "
                                                "WHERE y.isci_id = ? ORDER BY m.makine_kodu", [eski["id"]])]
    if yetki:
        raise VeriHatasi(f"Görev değiştirilemez: {eski['ad']} adına pres yetkileri var ({', '.join(yetki)}). Önce yetkileri kaldır.")
    import datetime as _dt
    if db.tek("SELECT MIN(id) AS id FROM TblVardiyaAtama WHERE isci_id = ? AND tarih >= ?",
              [eski["id"], _dt.date.today().isoformat()])["id"] is not None:
        raise VeriHatasi(f"Görev değiştirilemez: {eski['ad']} bugün ya da sonrası için vardiyaya atanmış. "
                         "Önce Makineler ekranından atamalarını kaldır.")


def _isci_silme_engel(db: Islem, t: Tanim, eski: dict) -> None:
    """Pres yetkisi ya da ataması olan işçi silinemez; işten ayrılan işçi pasife alınır (eski kayıtları korunur)."""
    if t.tablo != "TblIsci":
        return
    if (db.tek("SELECT MIN(id) AS id FROM TblIsciPres WHERE isci_id = ?", [eski["id"]])["id"] is not None
            or db.tek("SELECT MIN(id) AS id FROM TblVardiyaAtama WHERE isci_id = ?", [eski["id"]])["id"] is not None):
        raise VeriHatasi(f"{eski['ad']} silinemez: pres yetkisi ya da vardiya ataması var. "
                         "İşten ayrıldıysa Düzenle'den pasife al; eski kayıtları korunur.")


def _parca_silme_engel(db: Islem, t: Tanim, eski: dict) -> None:
    if t.tablo != "TblParca":
        return
    n = db.tek("SELECT COUNT(*) AS n FROM TblSiparis WHERE parca_id = ?", [eski["id"]])["n"]
    if n:
        raise VeriHatasi(f"{eski['kod']} parçası {n} siparişte kullanılıyor; silinemez.")


def _kalip_silme_engel(db: Islem, t: Tanim, eski: dict) -> None:
    """Kalıp silinemiyorsa genel "başka kayıtlarda kullanılıyor" yerine ne yapılacağı söylenir."""
    if t.tablo != "TblKalip":
        return
    ad = eski["referans_id"]
    takili = db.tek("SELECT m.makine_kodu FROM TblKalipTakili tk JOIN TblMakine m ON m.id = tk.pres_id WHERE tk.kalip_id = ?",
                    [eski["id"]])
    if takili:
        raise VeriHatasi(f"{ad} kalıbı şu an {takili['makine_kodu']} presine takılı. Önce kalıbı sök.")
    parca = db.tek("SELECT MIN(kod) AS kod, COUNT(*) AS sayi FROM TblParca WHERE kalip_id = ?", [eski["id"]])
    if parca["sayi"]:
        raise VeriHatasi(f"{ad} kalıbının {parca['sayi']} parçası var (ör. {parca['kod']}). "
                         "Önce Parça tanımlarından parçaları başka kalıba taşı ya da sil.")
    if db.tek("SELECT MIN(id) AS id FROM TblKalipPres WHERE kalip_id = ?", [eski["id"]])["id"] is not None:
        raise VeriHatasi(f"{ad} kalıbı preslere bağlı. Önce pres bağlantılarını kaldır.")


def _pasife_alma_kontrol(db: Islem, t: Tanim, eski: dict, y: dict) -> None:
    """Açık işi olan işçi pasife alınamaz: pasif işçi kendi işini kapatamaz, iş ortada kalırdı."""
    if t.tablo != "TblIsci" or "aktif" not in y or y["aktif"]:
        return
    acik = db.tek("SELECT makine_kodu FROM TblIsciVardiyaKayit WHERE sicil_no = ? AND kapanis_zamani IS NULL", [eski["SicilNo"]])
    if acik:
        raise VeriHatasi(f"{eski['ad']} adına {acik['makine_kodu']} makinesinde açık bir iş var. "
                         "Önce İş kayıtları ekranından işi kapat, sonra işçiyi pasife al.", 409)


# Makinenin türüne (pres / CNC) bağlı tanımlar; veritabanı da engeller ama hangi tanım olduğunu söylemez.
_TURE_BAGLI = [("TblKalipPres", "pres_id", "kalıp bağlantılarında"), ("TblIsciPres", "pres_id", "pres yetkilerinde"),
               ("TblParca", "cnc_id", "parça tanımlarında"), ("TblVardiyaAtama", "pres_id", "vardiya atamalarında"),
               ("TblVardiyaAtama", "cnc_id", "vardiya atamalarında")]


def _tur_degisimi_kontrol(db: Islem, t: Tanim, kayit_id: int, y: dict) -> None:
    if t.tablo != "TblMakine" or "makine_turu" not in y:
        return
    yerler = [yer for tablo, sutun, yer in _TURE_BAGLI
              if db.tek(f"SELECT MIN(id) AS id FROM {tablo} WHERE {sutun} = ?", [kayit_id])["id"] is not None]
    if yerler:
        raise VeriHatasi(f"Makine türü değiştirilemez: bu makine {', '.join(dict.fromkeys(yerler))} kullanılıyor. "
                         "Tür yanlışsa önce oradan kaldır.")


def _tekil_ad_kontrol(db: Islem, t: Tanim, veri: dict, kayit_id: int | None = None) -> None:
    """Aynı adın büyük/küçük harf farkıyla ikinci kez girilmesini engeller ("Güçelik" / "GÜÇELİK")."""
    alan = t.tekil_ad
    if not alan or alan not in veri:
        return
    db.sira(f"tekil_ad_{t.ad}")   # aynı anda iki kişi aynı adı ekleyemesin
    anahtar = ad_anahtari(veri[alan])
    for r in db.sorgu(f"SELECT id, {alan} AS ad FROM {t.tablo}"):
        if r["id"] != kayit_id and ad_anahtari(r["ad"]) == anahtar:
            raise VeriHatasi(f"\"{r['ad']}\" adında bir kayıt zaten var ({t.alanlar[alan].etiket.lower()} "
                             "büyük/küçük harf farkıyla ikinci kez girilemez).")


# Başka tablolarda (iş kayıtları, siparişler…) koduyla anılan tanımlar: kod kullanılıyorsa değiştirilemez.
_KOD_ALANI = {"TblMakine": ("makine_kodu", "Makine kodu"), "TblParca": ("kod", "Parça kodu"),
              "TblIsci": ("SicilNo", "Sicil no")}


def _kod_degisimi_hatasi(t, y: dict, hata: VeriHatasi) -> None:
    """Kod değişince veritabanı "başvuru kısıtı" hatası verir; kullanıcıya "seçilen değer kayıtlı değil"
    diye yanlış yönlendiren mesaj yerine asıl sebebi söyler."""
    alan = _KOD_ALANI.get(t.tablo)
    if not alan or alan[0] not in y:
        return
    ham = str(hata.__cause__ or "").lower()
    if "foreign key constraint failed" in ham or "update statement conflicted with the reference" in ham:
        raise VeriHatasi(f"{alan[1]} değiştirilemez: bu kod iş kayıtlarında ya da başka tanımlarda kullanılıyor.") from None


_IS_KAYDI_SUTUNU = {"TblMakine": "makine_kodu", "TblParca": "parca_kodu", "TblIsci": "sicil_no"}
SILINEMEZ = "Bu kayıt başka kayıtlarda kullanıldığı için silinemez."


def _is_kaydi_engel(db: Islem, t: Tanim, eski: dict) -> None:
    """İş kaydı olan makine/parça/işçi silinemez. Bunu yabancı anahtar da engeller, ama DELETE önce satırı kilitleyip
    sonra iş kayıtlarını tarar; o sırada "İşe başla"ya basan işçiyle birbirini bekleyip kilitleniyordu (deadlock)."""
    sutun = _IS_KAYDI_SUTUNU.get(t.tablo)
    if sutun and db.tek(f"SELECT MIN(id) AS id FROM TblIsciVardiyaKayit WHERE {sutun} = ?",
                        [eski[_KOD_ALANI[t.tablo][0]]])["id"] is not None:
        raise VeriHatasi(SILINEMEZ)


def _kod_yazimi_yay(db: Islem, t: Tanim, eski: dict, y: dict) -> None:
    """SQL Server, kullanılan bir kodun yalnız harf büyüklüğünü değiştirmeye izin verir ("Mk 100" → "MK 100") ama
    iş kayıtlarında eski yazım kalırdı. Yeni yazım iş kayıtlarına da geçer. (Gerçek kod değişimini yabancı anahtar engeller.)"""
    sutun = _IS_KAYDI_SUTUNU.get(t.tablo)
    if sutun and _KOD_ALANI[t.tablo][0] in y:
        db.calistir(f"UPDATE TblIsciVardiyaKayit SET {sutun} = ? WHERE {sutun} = ?",
                    [y[_KOD_ALANI[t.tablo][0]], eski[_KOD_ALANI[t.tablo][0]]])


def _makine_ayar_router() -> APIRouter:
    """Vardiya amiri ve üretim müdürü, bir makinede aynı anda birden fazla kişinin
    iş açıp açamayacağını değiştirebilir (makinenin diğer alanlarını değil)."""
    r = APIRouter(prefix="/tanimlar/makine", tags=["Makineler"])

    @r.put("/{kayit_id}/tek-acik-is")
    def tek_acik_is(kayit_id: int, tek_acik_is: bool = Body(..., embed=True), k: dict = Depends(AMIR_MUDUR),
                    db: Islem = DB):
        db.satir_kilidi("TblMakine", kayit_id)
        eski = db.tek("SELECT id, makine_kodu, tek_acik_is FROM TblMakine WHERE id = ?", [kayit_id])
        if not eski:
            raise HTTPException(404, "Kayıt bulunamadı.")
        yeni = {"tek_acik_is": 1 if tek_acik_is else 0}
        e, y = islem_kaydi.fark({"tek_acik_is": int(eski["tek_acik_is"])}, yeni)
        if y:
            db.guncelle("TblMakine", kayit_id, y)
            islem_kaydi.yaz(db, "TblMakine", kayit_id, "DUZELT", e, y, kullanici_id=k["id"])
        return {"id": kayit_id, "makine_kodu": eski["makine_kodu"], **yeni}

    return r


def _kalip_sure_router() -> APIRouter:
    """Bir kalıbın bir preste bir parçayı kaç saniyede bastığı. Aynı kalıp her preste farklı hızda basabilir; makine iş
    yükü ve simülasyon saatleri bundan hesaplanır. Boş gönderilirse süre silinir."""
    r = APIRouter(prefix="/tanimlar/kalip_pres", tags=["Kalıplar"])
    alan = TANIMLAR["kalip_pres"].alanlar["parca_saniye"]

    @r.put("/{kayit_id}/sure")
    def sure(kayit_id: int, parca_saniye=Body(..., embed=True), k: dict = Depends(AMIR_MUDUR), db: Islem = DB):
        db.satir_kilidi("TblKalipPres", kayit_id)
        eski = db.tek("SELECT kp.id, kp.parca_saniye, k.referans_id AS kalip, m.makine_kodu AS pres FROM TblKalipPres kp "
                      "JOIN TblKalip k ON k.id = kp.kalip_id JOIN TblMakine m ON m.id = kp.pres_id WHERE kp.id = ?", [kayit_id])
        if not eski:
            raise HTTPException(404, "Kalıbın bu presle bağlantısı bulunamadı.")
        yeni = {"parca_saniye": deger_donustur(alan, parca_saniye)}
        e, y = islem_kaydi.fark({"parca_saniye": eski["parca_saniye"]}, yeni)
        if y:
            db.guncelle("TblKalipPres", kayit_id, y)
            ad = {"kalip": eski["kalip"], "pres": eski["pres"]}
            islem_kaydi.yaz(db, "TblKalipPres", kayit_id, "DUZELT", {**ad, **e}, {**ad, **y}, kullanici_id=k["id"])
        return {**eski, **yeni}

    return r


TAKILI_SQL = ("SELECT t.kalip_id, k.referans_id AS kalip, t.pres_id, m.makine_kodu AS pres, t.takilma_zamani "
              "FROM TblKalipTakili t JOIN TblKalip k ON k.id = t.kalip_id JOIN TblMakine m ON m.id = t.pres_id")


def kalip_kullanimda(db: Islem, kalip_id: int, makine_kodu: str) -> dict | None:
    """Makinede bu kalıbın parçasıyla (ya da parçası henüz seçilmemiş) açık iş varsa onu döndürür:
    kalıp o an kullanılıyor olabilir, sökülemez / başka makineye takılamaz."""
    return db.tek(
        "SELECT k.id, i.ad FROM TblIsciVardiyaKayit k JOIN TblIsci i ON i.SicilNo = k.sicil_no "
        "LEFT JOIN TblParca p ON p.kod = k.parca_kodu "
        "WHERE k.makine_kodu = ? AND k.kapanis_zamani IS NULL AND (k.parca_kodu IS NULL OR p.kalip_id = ?)",
        [makine_kodu, kalip_id])


def _kalip_takili_router() -> APIRouter:
    """Bir kalıp birden çok prese TANIMLANABİLİR (TblKalipPres) ama aynı anda tek makineye TAKILI olur
    (TblKalipTakili, kalip_id birincil anahtar). Başka prese takılınca öncekinden düşer; önceki makinede
    kalıbın açık işi varsa izin verilmez. Sadece tanımlı olduğu prese takılabilir."""
    r = APIRouter(prefix="/tanimlar", tags=["Kalıplar"])

    @r.get("/kalip-takili", dependencies=[Depends(AMIR_MUDUR)])
    def liste(db: Islem = DB):
        return db.sorgu(f"{TAKILI_SQL} ORDER BY k.referans_id")

    @r.put("/kalip/{kalip_id}/takili")
    def tak(kalip_id: int, pres_id: int | None = Body(None, embed=True), k: dict = Depends(AMIR_MUDUR),
            db: Islem = DB):
        kalip = db.tek("SELECT id, referans_id FROM TblKalip WHERE id = ?", [kalip_id])
        if not kalip:
            raise HTTPException(404, "Kalıp bulunamadı.")
        ad = kalip["referans_id"]
        db.sira("kalip_takili")     # takma/sökme işlemleri sıraya girer; çapraz takmada SQL Server kilitleniyordu
        eski = db.tek(f"{TAKILI_SQL} WHERE t.kalip_id = ?", [kalip_id])
        if pres_id is not None:
            makine = db.tek("SELECT id, makine_kodu, makine_turu FROM TblMakine WHERE id = ?", [pres_id])
            if not makine:
                raise VeriHatasi("Makine bulunamadı.", 404)
            if makine["makine_turu"] != "PRES":
                raise VeriHatasi(f"{makine['makine_kodu']} bir CNC; kalıp sadece prese takılabilir.")
            if not db.tek("SELECT id FROM TblKalipPres WHERE kalip_id = ? AND pres_id = ?", [kalip_id, pres_id]):
                raise VeriHatasi(f"{ad} kalıbı {makine['makine_kodu']} presine tanımlı değil. "
                                 "Önce kalıp–pres bağlantısını ekle.")
        if eski and eski["pres_id"] == pres_id:
            return eski
        # Bir prese aynı anda tek kalıp takılır: yenisi takılınca presteki öncekini söker (açık işteyse izin verilmez).
        preste = db.tek(f"{TAKILI_SQL} WHERE t.pres_id = ?", [pres_id]) if pres_id is not None else None
        if preste:
            kullanan = kalip_kullanimda(db, preste["kalip_id"], preste["pres"])
            if kullanan:
                raise VeriHatasi(f"{preste['pres']} presinde {preste['kalip']} kalıbı takılı ve {kullanan['ad']} adına açık bir işte. "
                                 f"İş kapanmadan {ad} takılamaz.", 409)
        if eski:
            kullanan = kalip_kullanimda(db, kalip_id, eski["pres"])
            if kullanan:
                raise VeriHatasi(f"{ad} kalıbı şu an {eski['pres']} makinesinde {kullanan['ad']} adına açık bir işte. "
                                 "İş kapanmadan kalıp sökülemez ya da başka makineye takılamaz.", 409)
            db.calistir("DELETE FROM TblKalipTakili WHERE kalip_id = ?", [kalip_id])
        if preste:
            db.calistir("DELETE FROM TblKalipTakili WHERE kalip_id = ?", [preste["kalip_id"]])
            islem_kaydi.yaz(db, "TblKalipTakili", preste["kalip_id"], "SIL",
                            eski={"kalip": preste["kalip"], "pres": preste["pres"]}, kullanici_id=k["id"])
        yeni = None
        if pres_id is not None:
            db.calistir("INSERT INTO TblKalipTakili (kalip_id, pres_id) VALUES (?, ?)", [kalip_id, pres_id])
            yeni = db.tek(f"{TAKILI_SQL} WHERE t.kalip_id = ?", [kalip_id])
        if eski or yeni:    # zaten sökük kalıbı sökmek geçmişe yazılmaz
            islem_kaydi.yaz(db, "TblKalipTakili", kalip_id, "DUZELT" if eski and yeni else "EKLE" if yeni else "SIL",
                            eski={"kalip": ad, "pres": eski["pres"]} if eski else None,
                            yeni={"kalip": ad, "pres": yeni["pres"]} if yeni else None, kullanici_id=k["id"])
        if yeni:
            return {**yeni, "sokulen": preste["kalip"] if preste else None}
        return {"kalip_id": kalip_id, "kalip": ad, "pres_id": None, "pres": None,
                        "onceki": eski["pres"] if eski else None}

    return r


def _parca_ozet_router() -> APIRouter:
    """Parça tanımları ekranı: her parçanın nerede üretildiği (kalıbın presleri / CNC), şu an takılı olduğu pres,
    sipariş ve iş kaydı sayısı; form için kalıplar (presleriyle) ve CNC makineleri. Tek istekte."""
    r = APIRouter(prefix="/tanimlar", tags=["Parçalar"])

    @r.get("/parca-ozet", dependencies=[Depends(AMIR_MUDUR)])
    def ozet(db: Islem = DB):
        presler: dict[int, list[str]] = {}
        for b in db.sorgu("SELECT kp.kalip_id, m.makine_kodu FROM TblKalipPres kp JOIN TblMakine m ON m.id = kp.pres_id"):
            presler.setdefault(b["kalip_id"], []).append(b["makine_kodu"])
        for liste in presler.values():
            liste.sort(key=siralama_anahtari)
        takili = {x["kalip_id"]: x["makine_kodu"] for x in db.sorgu(
            "SELECT t.kalip_id, m.makine_kodu FROM TblKalipTakili t JOIN TblMakine m ON m.id = t.pres_id")}
        siparis = {x["parca_id"]: x["n"] for x in db.sorgu("SELECT parca_id, COUNT(*) AS n FROM TblSiparis GROUP BY parca_id")}
        isler = {x["kod"]: x["n"] for x in db.sorgu(
            "SELECT parca_kodu AS kod, COUNT(*) AS n FROM TblIsciVardiyaKayit WHERE parca_kodu IS NOT NULL GROUP BY parca_kodu")}
        parcalar = [{**p, "presler": presler.get(p["kalip_id"], []) if p["kalip_id"] else [],
                     "takili_pres": takili.get(p["kalip_id"]) if p["kalip_id"] else None,
                     "siparis_sayisi": siparis.get(p["id"], 0), "is_sayisi": isler.get(p["kod"], 0)}
                    for p in db.sorgu("SELECT p.id, p.kod, p.ad, p.kalip_id, p.cnc_id, p.parca_saniye, k.referans_id AS kalip, m.makine_kodu AS cnc "
                                      "FROM TblParca p LEFT JOIN TblKalip k ON k.id = p.kalip_id LEFT JOIN TblMakine m ON m.id = p.cnc_id")]
        parcalar.sort(key=lambda p: siralama_anahtari(p["kod"]))
        kaliplar = [{**k, "presler": presler.get(k["id"], [])} for k in db.sorgu("SELECT id, referans_id FROM TblKalip")]
        kaliplar.sort(key=lambda k: siralama_anahtari(k["referans_id"]))
        cncler = db.sorgu("SELECT id, makine_kodu FROM TblMakine WHERE makine_turu = 'CNC' ORDER BY makine_kodu")
        return JSONResponse({"parcalar": parcalar, "kaliplar": kaliplar, "cncler": cncler})

    return r


ROUTERLAR = [router_olustur(t) for t in TANIMLAR.values()] + [_makine_ayar_router(), _kalip_sure_router(), _kalip_takili_router(), _parca_ozet_router()]
