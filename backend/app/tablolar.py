"""Tanım tabloları – tek yerden tarif edilir.

Buraya bir `Tanim` eklemek, o tablo için listeleme/ekleme/düzeltme/silme
uç noktalarını ve /meta'daki form tarifini kendiliğinden oluşturur.
Masaüstü uygulaması formlarını /meta'dan okur; yeni tablo için ekran kodu
yazmak gerekmez.
"""
import datetime as dt
import re
import unicodedata
from dataclasses import dataclass, field

from .hatalar import VeriHatasi, sql_uzunluk


@dataclass
class Alan:
    etiket: str
    tip: str = "metin"            # metin | tamsayi | ondalik | tarih | saat | zaman | bool | secim | referans
    zorunlu: bool = False
    uzunluk: int | None = None
    rakam: bool = False            # yalnız 0-9 (SQL Server'ın [^0-9] kuralı １２, ٣٤ gibi yazıları da rakam sayar)
    secenekler: list[str] = field(default_factory=list)
    referans: tuple[str, str] | None = None   # (tanım adı, gösterilecek sütun)
    referans_filtre: dict | None = None       # örn. {"makine_turu": "PRES"}
    en_az: float | None = None                # sayı alt / üst sınırı (dahil)
    en_cok: float | None = None
    ileri_tarih: bool = True                  # False: tarih bugünden sonra olamaz
    kod: bool = False                         # kayıtlı bir makine / parça / işçinin kodu: temizlenmez, olduğu gibi aranır


@dataclass
class Tanim:
    ad: str                       # URL'deki ad
    tablo: str                    # veritabanındaki tablo
    baslik: str                   # ekranda görünen ad
    alanlar: dict[str, Alan]
    sirala: str = "id"
    yol: str | None = None        # varsayılan /tanimlar/<ad>
    yazabilen: tuple[str, ...] = ("AMIR", "MUDUR")   # ekleme/düzeltme (ve aksi yazılmadıkça silme) yapabilen roller
    tekil_ad: str | None = None   # bu alan büyük/küçük harf farkı gözetmeden tekildir (ad_anahtari)
    silebilen: tuple[str, ...] | None = None         # silme ayrı yetkiyse (makine: yalnız müdür); None = yazabilen

    @property
    def url(self) -> str:
        return self.yol or f"/tanimlar/{self.ad}"

    @property
    def sil_rolleri(self) -> tuple[str, ...]:
        return self.silebilen or self.yazabilen

    def meta(self) -> dict:
        return {
            "ad": self.ad, "baslik": self.baslik, "url": self.url, "yazabilen": list(self.yazabilen),
            "silebilen": list(self.sil_rolleri),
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
        "son_bakim_tarihi": Alan("Son bakım tarihi", "tarih", ileri_tarih=False),
        "bakim_periyodu_gun": Alan("Bakım periyodu (gün)", "tamsayi", en_az=1, en_cok=3650),   # en çok 10 yıl
        "kapasite": Alan("Kapasite", "tamsayi", en_az=1, en_cok=168),   # saat / hafta (bir hafta 168 saat)
        "tek_acik_is": Alan("Aynı anda tek açık iş", "bool"),
    }, sirala="makine_kodu", silebilen=("MUDUR",)),     # Fabrikanın kararı: amir makine ekler/düzenler, silme müdürde
    Tanim("kalip", "TblKalip", "Kalıplar", {
        "referans_id": Alan("Referans", zorunlu=True, uzunluk=50),
        "pres_tonaji": Alan("Pres tonajı (ton)", "tamsayi", en_az=1, en_cok=100_000),   # şimdilik boş olabilir
    }, sirala="referans_id"),
    Tanim("kalip_pres", "TblKalipPres", "Kalıp – pres bağlantıları", {
        "kalip_id": Alan("Kalıp", "referans", True, referans=("kalip", "referans_id")),
        "pres_id": Alan("Pres", "referans", True, referans=("makine", "makine_kodu"),
                        referans_filtre={"makine_turu": "PRES"}),
        "parca_saniye": Alan("Parça süresi (saniye)", "ondalik", en_az=0.01, en_cok=86_400),   # boş: girilmemiş
    }),
    Tanim("parca", "TblParca", "Parçalar", {
        "kod": Alan("Parça kodu", zorunlu=True, uzunluk=50),
        "ad": Alan("Parça adı", uzunluk=100),
        "kalip_id": Alan("Kalıp (preste üretiliyorsa)", "referans", referans=("kalip", "referans_id")),
        "cnc_id": Alan("CNC (CNC'de üretiliyorsa)", "referans", referans=("makine", "makine_kodu"),
                       referans_filtre={"makine_turu": "CNC"}),
        "parca_saniye": Alan("Parça süresi (saniye, yalnız CNC)", "ondalik", en_az=0.01, en_cok=86_400),   # boş: girilmemiş
    }, sirala="kod"),
    Tanim("isci", "TblIsci", "İşçiler", {
        "SicilNo": Alan("Sicil no", zorunlu=True, uzunluk=5, rakam=True),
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
        "sira": Alan("Sıra", "tamsayi", True, en_az=1, en_cok=255),
        "baslangic": Alan("Başlangıç", "saat", True),
        "bitis": Alan("Bitiş", "saat", True),
    }, sirala="sistem, sira"),
    Tanim("musteri", "TblMusteri", "Müşteriler", {
        "ad": Alan("Müşteri adı", zorunlu=True, uzunluk=100),
    }, sirala="ad", tekil_ad="ad"),
    Tanim("siparis", "TblSiparis", "Siparişler", {
        "siparis_no": Alan("Sipariş no", uzunluk=30),
        "musteri_id": Alan("Müşteri", "referans", True, referans=("musteri", "ad")),
        "parca_id": Alan("Parça", "referans", True, referans=("parca", "kod")),
        "miktar": Alan("Miktar", "tamsayi", True),
        "siparis_tarihi": Alan("Sipariş tarihi", "tarih"),
        "teslim_tarihi": Alan("Teslim tarihi", "tarih"),
    }, sirala="siparis_tarihi DESC, id DESC", yol="/siparis"),
]}


def gizli_temizle(metin) -> str:
    """Ekranda görünmeyen farkları siler (Excel'den ya da web sayfasından kopyalanan metin): sıfır genişlikli karakterler,
    yumuşak tire, yön işaretleri; bölünmez boşluk ve sekme düz boşluk, ayrık harfler (s + çengel) tek harf olur."""
    s = str(metin if metin is not None else "").strip()
    if s.isascii() and s.isprintable():
        return s
    s = "".join(" " if c.isspace() else c for c in unicodedata.normalize("NFC", s) if unicodedata.category(c) != "Cf")
    return s.strip()


def ad_anahtari(ad) -> str:
    """Yalnız büyük/küçük harf farkı olan adları eşler (İstek: "Güçelik" ile "GÜÇELİK" aynı müşteri).
    Türkçe I/İ/ı/i hepsi aynı sayılır ("GÜÇELIK" de eşleşir); fazla boşluklar tek boşluk sayılır."""
    s = " ".join(gizli_temizle(ad or "").split())
    s = s.replace("İ", "i").replace("I", "i").replace("ı", "i")
    return s.casefold().replace("i̇", "i")


_TR_SADE = str.maketrans("şğüöçâîû", "sguocaiu")


_ALFABE = {h: i for i, h in enumerate("abcçdefgğhıijklmnoöpqrsştuüvwxyz")}


def siralama_anahtari(metin: str) -> list[tuple[int, int]]:
    """Türk alfabesine göre sıralama (c, ç, d … ı, i …); rakam ve işaretler harflerden önce."""
    kucuk = metin.replace("İ", "i").replace("I", "ı").lower()
    return [(1, _ALFABE[h]) if h in _ALFABE else (0, ord(h)) for h in kucuk]


def arama_anahtari(metin) -> str:
    """Arama için: büyük/küçük harf ve Türkçe harf duyarsız ("MAVERA", "mavera"; "Şahin"/"sahin")."""
    s = ad_anahtari(metin).translate(_TR_SADE)
    return "".join(c for c in s if not c.isspace())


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


def degisen(tanim: Tanim, veri: dict, eski: dict) -> dict:
    """Düzeltme formu bütün alanları geri gönderir. Dokunulmayan metin, içinde eskiden kalma görünmeyen karakter olsa
    bile olduğu gibi kalır; yoksa kullanımdaki bir kod, başka alan düzeltilirken değiştirilmeye çalışılırdı."""
    return {a: v for a, v in veri.items()
            if not (a in tanim.alanlar and tanim.alanlar[a].tip == "metin" and v is not None and v == eski.get(a))}


INT_EN_BUYUK = 2_147_483_647   # SQL Server INT sınırı


def deger_donustur(alan: Alan, v):
    if isinstance(v, (dict, list, tuple, set)):
        raise VeriHatasi(f"{alan.etiket}: geçersiz değer.")
    if isinstance(v, str):
        v = v.strip()
        if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", v):
            raise VeriHatasi(f"{alan.etiket}: geçersiz karakter var.")
        if alan.tip == "metin" and not alan.kod:
            v = gizli_temizle(v)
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
            if alan.en_az is not None and n < alan.en_az or alan.en_cok is not None and n > alan.en_cok:
                raise VeriHatasi(f"{alan.etiket} {alan.en_az if alan.en_az is not None else '…'} ile "
                                 f"{alan.en_cok if alan.en_cok is not None else '…'} arasında olmalı.")
            return n
        if alan.tip == "ondalik":
            if isinstance(v, bool) or not re.fullmatch(r"\d{1,9}([.,]\d+)?", str(v)):
                raise ValueError
            n = round(float(str(v).replace(",", ".")), 2)
            if alan.en_az is not None and n < alan.en_az or alan.en_cok is not None and n > alan.en_cok:
                raise VeriHatasi(f"{alan.etiket} {alan.en_az} ile {alan.en_cok} arasında olmalı.".replace(".", ",", 1))
            return n
        if alan.tip == "bool":
            return 1 if v in (True, 1, "1", "true", "on", "evet") else 0
        if alan.tip == "tarih":
            t = dt.date.fromisoformat(str(v))
            if not alan.ileri_tarih and t > dt.date.today():
                raise VeriHatasi(f"{alan.etiket} bugünden sonra olamaz.")
            return t.isoformat()
        if alan.tip == "zaman":  # tarih ve saat: 2026-12-16 07:05
            return dt.datetime.fromisoformat(str(v)).replace(microsecond=0).isoformat(sep=" ")
        if alan.tip == "saat":
            if not re.fullmatch(r"\d{1,2}:\d{2}(:\d{2})?", str(v)):
                raise ValueError
            return dt.time.fromisoformat(str(v).zfill(5)).strftime("%H:%M")
    except (ValueError, TypeError):
        ek = ""
        if alan.tip == "tamsayi":
            ek = " Sayı çok büyük." if re.fullmatch(r"[+-]?\d{10,}", str(v)) else \
                " Yalnız rakam yaz; nokta ve virgül kullanma (örn. 1200)."
        elif alan.tip == "ondalik":
            ek = " Saniyeyi sayıyla yaz (örn. 12 ya da 12,5)."
        raise VeriHatasi(f"{alan.etiket}: geçersiz değer.{ek}") from None
    if alan.tip == "secim" and v not in alan.secenekler:
        raise VeriHatasi(f"{alan.etiket}: {', '.join(alan.secenekler)} değerlerinden biri olmalı.")
    v = str(v)
    if alan.rakam and not (v.isascii() and v.isdigit()):
        raise VeriHatasi(f"{alan.etiket} sadece rakamlardan oluşmalı.")
    if alan.uzunluk and sql_uzunluk(v) > alan.uzunluk:
        raise VeriHatasi(f"{alan.etiket} en fazla {alan.uzunluk} karakter olabilir.")
    return v
