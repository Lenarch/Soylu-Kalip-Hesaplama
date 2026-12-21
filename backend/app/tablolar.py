"""Tanım tabloları – tek yerden tarif edilir.

Buraya bir `Tanim` eklemek, o tablo için listeleme/ekleme/düzeltme/silme
uç noktalarını ve /meta'daki form tarifini kendiliğinden oluşturur.
Masaüstü uygulaması formlarını /meta'dan okur; yeni tablo için ekran kodu
yazmak gerekmez.
"""
import datetime as dt
import re
from dataclasses import dataclass, field

from .hatalar import VeriHatasi


@dataclass
class Alan:
    etiket: str
    tip: str = "metin"            # metin | tamsayi | tarih | saat | zaman | bool | secim | referans
    zorunlu: bool = False
    uzunluk: int | None = None
    secenekler: list[str] = field(default_factory=list)
    referans: tuple[str, str] | None = None   # (tanım adı, gösterilecek sütun)
    referans_filtre: dict | None = None       # örn. {"makine_turu": "PRES"}


@dataclass
class Tanim:
    ad: str                       # URL'deki ad
    tablo: str                    # veritabanındaki tablo
    baslik: str                   # ekranda görünen ad
    alanlar: dict[str, Alan]
    sirala: str = "id"
    yol: str | None = None        # varsayılan /tanimlar/<ad>
    yazabilen: tuple[str, ...] = ("AMIR", "MUDUR")   # ekleme/düzeltme/silme yapabilen roller

    @property
    def url(self) -> str:
        return self.yol or f"/tanimlar/{self.ad}"

    def meta(self) -> dict:
        return {
            "ad": self.ad, "baslik": self.baslik, "url": self.url, "yazabilen": list(self.yazabilen),
            "alanlar": [
                {"ad": a, "etiket": f.etiket, "tip": f.tip, "zorunlu": f.zorunlu,
                 "uzunluk": f.uzunluk, "secenekler": f.secenekler,
                 "referans": {"tanim": f.referans[0], "goster": f.referans[1],
                              "filtre": f.referans_filtre} if f.referans else None}
                for a, f in self.alanlar.items()
            ],
        }


OPERATOR_TURLERI = ["PRES", "CNC", "KALITE_KONTROL", "AMBAR", "KALIP_USTASI",
                    "KALIP_BAKIM_ONARIM", "MAKINE_BAKIM_ONARIM", "DIGER"]

TANIMLAR: dict[str, Tanim] = {t.ad: t for t in [
    Tanim("makine", "TblMakine", "Makineler", {
        "makine_kodu": Alan("Makine kodu", zorunlu=True, uzunluk=50),
        "makine_turu": Alan("Makine türü", "secim", True, secenekler=["PRES", "CNC"]),
        "pres_turu": Alan("Pres türü", uzunluk=50),
        "cnc_turu": Alan("CNC türü", uzunluk=50),
        "tonaj": Alan("Tonaj", "tamsayi"),
        "son_bakim_tarihi": Alan("Son bakım tarihi", "tarih"),
        "bakim_periyodu_gun": Alan("Bakım periyodu (gün)", "tamsayi"),
        "kapasite": Alan("Kapasite", "tamsayi"),
        "tek_acik_is": Alan("Aynı anda tek açık iş", "bool"),
    }, sirala="makine_kodu"),
    Tanim("kalip", "TblKalip", "Kalıplar", {
        "referans_id": Alan("Referans", zorunlu=True, uzunluk=50),
    }, sirala="referans_id"),
    Tanim("kalip_pres", "TblKalipPres", "Kalıp – pres bağlantıları", {
        "kalip_id": Alan("Kalıp", "referans", True, referans=("kalip", "referans_id")),
        "pres_id": Alan("Pres", "referans", True, referans=("makine", "makine_kodu"),
                        referans_filtre={"makine_turu": "PRES"}),
    }),
    Tanim("parca", "TblParca", "Parçalar", {
        "kod": Alan("Parça kodu", zorunlu=True, uzunluk=50),
        "ad": Alan("Parça adı", uzunluk=100),
        "kalip_id": Alan("Kalıp (preste üretiliyorsa)", "referans", referans=("kalip", "referans_id")),
        "cnc_id": Alan("CNC (CNC'de üretiliyorsa)", "referans", referans=("makine", "makine_kodu"),
                       referans_filtre={"makine_turu": "CNC"}),
    }, sirala="kod"),
    Tanim("isci", "TblIsci", "İşçiler", {
        "SicilNo": Alan("Sicil no", zorunlu=True, uzunluk=5),
        "ad": Alan("Ad soyad", zorunlu=True, uzunluk=100),
        "operator_turu": Alan("Görev", "secim", True, secenekler=OPERATOR_TURLERI),
        "usta_mi": Alan("Usta", "bool"),
        "aktif": Alan("Aktif", "bool"),
    }, sirala="ad"),
    Tanim("isci_pres", "TblIsciPres", "Pres yetkileri", {
        "isci_id": Alan("İşçi", "referans", True, referans=("isci", "ad"),
                        referans_filtre={"operator_turu": "PRES"}),
        "pres_id": Alan("Pres", "referans", True, referans=("makine", "makine_kodu"),
                        referans_filtre={"makine_turu": "PRES"}),
    }),
    Tanim("vardiya", "TblVardiya", "Vardiyalar", {
        "sistem": Alan("Sistem", "secim", True, secenekler=["3_VARDIYA", "2_VARDIYA"]),
        "sira": Alan("Sıra", "tamsayi", True),
        "baslangic": Alan("Başlangıç", "saat", True),
        "bitis": Alan("Bitiş", "saat", True),
    }, sirala="sistem, sira"),
    Tanim("musteri", "TblMusteri", "Müşteriler", {
        "ad": Alan("Müşteri adı", zorunlu=True, uzunluk=100),
    }, sirala="ad"),
    Tanim("siparis", "TblSiparis", "Siparişler", {
        "siparis_no": Alan("Sipariş no", uzunluk=30),
        "musteri_id": Alan("Müşteri", "referans", True, referans=("musteri", "ad")),
        "parca_id": Alan("Parça", "referans", True, referans=("parca", "kod")),
        "miktar": Alan("Miktar", "tamsayi", True),
        "siparis_tarihi": Alan("Sipariş tarihi", "tarih"),
        "teslim_tarihi": Alan("Teslim tarihi", "tarih"),
    }, sirala="siparis_tarihi DESC, id DESC", yol="/siparis"),
]}


def donustur(tanim: Tanim, veri: dict, tam: bool) -> dict:
    """Gelen veriyi doğrular ve veritabanına yazılacak hâle getirir.
    tam=True: ekleme (zorunlu alanlar şart). tam=False: kısmi düzeltme."""
    bilinmeyen = set(veri) - set(tanim.alanlar)
    if bilinmeyen:
        raise VeriHatasi(f"Tanınmayan alan: {', '.join(sorted(bilinmeyen))}")
    sonuc = {}
    for ad, alan in tanim.alanlar.items():
        if ad not in veri:
            if tam and alan.zorunlu:
                raise VeriHatasi(f"{alan.etiket} boş bırakılamaz.")
            continue
        sonuc[ad] = deger_donustur(alan, veri[ad])
    return sonuc


INT_EN_BUYUK = 2_147_483_647   # SQL Server INT sınırı


def deger_donustur(alan: Alan, v):
    if isinstance(v, (dict, list, tuple, set)):
        raise VeriHatasi(f"{alan.etiket}: geçersiz değer.")
    if isinstance(v, str):
        v = v.strip()
    if v is None or v == "":
        if alan.zorunlu:
            raise VeriHatasi(f"{alan.etiket} boş bırakılamaz.")
        return 0 if alan.tip == "bool" else None
    try:
        if alan.tip in ("tamsayi", "referans"):
            if isinstance(v, float) and not v.is_integer():
                raise ValueError
            n = int(v)
            if not -INT_EN_BUYUK <= n <= INT_EN_BUYUK:
                raise ValueError
            return n
        if alan.tip == "bool":
            return 1 if v in (True, 1, "1", "true", "on", "evet") else 0
        if alan.tip == "tarih":
            return dt.date.fromisoformat(str(v)).isoformat()
        if alan.tip == "zaman":  # tarih ve saat: 2026-12-16 07:05
            return dt.datetime.fromisoformat(str(v)).replace(microsecond=0).isoformat(sep=" ")
        if alan.tip == "saat":
            if not re.fullmatch(r"\d{1,2}:\d{2}(:\d{2})?", str(v)):
                raise ValueError
            return dt.time.fromisoformat(str(v).zfill(5)).strftime("%H:%M")
    except (ValueError, TypeError):
        raise VeriHatasi(f"{alan.etiket}: geçersiz değer.") from None
    if alan.tip == "secim" and v not in alan.secenekler:
        raise VeriHatasi(f"{alan.etiket}: {', '.join(alan.secenekler)} değerlerinden biri olmalı.")
    v = str(v)
    if alan.uzunluk and len(v) > alan.uzunluk:
        raise VeriHatasi(f"{alan.etiket} en fazla {alan.uzunluk} karakter olabilir.")
    return v
