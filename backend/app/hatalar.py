"""Veritabanı hatalarını kullanıcının anlayacağı Türkçe mesajlara çevirir."""
import re


class VeriHatasi(Exception):
    def __init__(self, mesaj: str, durum: int = 400):
        super().__init__(mesaj)
        self.mesaj = mesaj
        self.durum = durum


# Adı verilmiş kısıtlar (schema.sql ile aynı adlar)
KISITLAR = {
    "uq_atama_isci": "Bu işçi bu tarih ve vardiyada zaten bir makineye atanmış.",
    "uq_isci_acik_is": "Açık bir işin var. Önce onu kapat.",
    "ck_kapanis": "Kapanış zamanı giriş zamanından önce olamaz.",
    "ck_kayit_parca": "Parça seç. Kapanan işte parça zorunlu.",
    "ck_diger_aciklama": "Diğer duruş için sebep yazın.",
    "uq_kalip_pres": "Bu kalıp bu prese zaten bağlı.",
    "fk_takili_kalippres": "Kalıp sadece tanımlı olduğu bir prese takılabilir; takılı olduğu presin tanımı silinemez (önce kalıbı sök).",
    "uq_isci_pres": "Bu işçiye bu pres için zaten yetki verilmiş.",
    "uq_vardiya_sira": "Bu vardiya sisteminde bu sıra zaten var.",
    "fk_kalippres_pres": "Seçilen makine bir pres değil.",
    "fk_iscipres_pres": "Seçilen makine bir pres değil.",
    "fk_atama_pres": "Seçilen makine bir pres değil.",
    "fk_atama_cnc": "Seçilen makine bir CNC değil.",
    "fk_parca_cnc": "Seçilen makine bir CNC değil.",
    "ck_makine_tur_alanlari": "Preste pres türü ve tonaj, CNC'de CNC türü dolu olmalı; diğer alanlar boş kalmalı.",
    "ck_isci_sicil": "Sicil no sadece rakamlardan oluşmalı.",
    "ck_atama_makine": "Atamada ya bir pres ya bir CNC seçilmeli.",
    "ck_parca_uretim": "Parça ya bir kalıba ya bir CNC makinesine bağlı olmalı.",
}

# Trigger'ların kendi Türkçe mesajları
TRIGGER_MESAJLARI = [
    "İşçinin operatör türü atanan makineyle uyuşmuyor.",
    "Pres yetkisi sadece PRES operatörüne verilebilir.",
]

ALAN_ADLARI = {
    "SicilNo": "Sicil no", "sicil_no": "Sicil no", "makine_kodu": "Makine kodu",
    "parca_kodu": "Parça kodu", "kod": "Parça kodu", "referans_id": "Kalıp referansı",
    "kullanici_adi": "Kullanıcı adı", "adet": "Adet", "miktar": "Miktar", "tonaj": "Tonaj",
    "kapasite": "Kapasite", "bakim_periyodu_gun": "Bakım periyodu",
}


def _alan(ad: str) -> str:
    return ALAN_ADLARI.get(ad, ad)


# SQLite benzersizlik hatasında kısıt adını değil sütunları yazar (testler için).
_SQLITE_UNIQUE = {
    "UNIQUE constraint failed: TblIsciVardiyaKayit.sicil_no": "uq_isci_acik_is",
    "TblVardiyaAtama.tarih, TblVardiyaAtama.vardiya_id": "uq_atama_isci",
    "TblKalipPres.kalip_id, TblKalipPres.pres_id": "uq_kalip_pres",
    "TblIsciPres.isci_id, TblIsciPres.pres_id": "uq_isci_pres",
    "TblVardiya.sistem, TblVardiya.sira": "uq_vardiya_sira",
}


# SQL Server, adı verilmemiş UNIQUE kısıtlarda rastgele ad üretir; tablodan hangi alan olduğunu buluruz.
_TABLO_BENZERSIZ_ALAN = {
    "TblMakine": "Makine kodu", "TblKalip": "Kalıp referansı", "TblParca": "Parça kodu",
    "TblIsci": "Sicil no", "TblKullanici": "Kullanıcı adı",
}


def cevir(hata: Exception) -> VeriHatasi:
    metin = str(hata)
    alt = metin.lower()
    # Silme çakışması önce: mesajda adı verilmiş bir FK (örn. fk_atama_pres) geçse de anlamı "silinemez"dir.
    if "delete statement conflicted with the reference" in alt:
        return VeriHatasi("Bu kayıt başka kayıtlarda kullanıldığı için silinemez.")
    for sutunlar, kisit in _SQLITE_UNIQUE.items():
        if sutunlar in metin:
            metin = kisit
            break
    for kisit, mesaj in KISITLAR.items():
        if kisit in metin:
            return VeriHatasi(mesaj)
    for mesaj in TRIGGER_MESAJLARI:
        if mesaj in metin:
            return VeriHatasi(mesaj)

    sutun = re.search(r"column '([^']+)'", metin)
    if "would be truncated" in alt:
        return VeriHatasi(f"{_alan(sutun.group(1)) if sutun else 'Bir alan'}: girilen değer çok uzun.")
    if "foreign key" in alt or "reference constraint" in alt:
        if sutun:
            return VeriHatasi(f"{_alan(sutun.group(1))}: seçilen değer kayıtlı değil.")
        return VeriHatasi("Seçilen değerlerden biri kayıtlı değil.")
    if "unique" in alt or "duplicate key" in alt:
        m = re.search(r"UNIQUE constraint failed: \w+\.(\w+)", metin)
        tablo = re.search(r"object 'dbo\.(\w+)'", metin)
        ad = _alan(m.group(1)) if m else _TABLO_BENZERSIZ_ALAN.get(tablo.group(1)) if tablo else None
        return VeriHatasi(f"{ad} zaten kayıtlı." if ad else "Bu kayıt zaten var.")
    if "check constraint" in alt:
        m = sutun or re.search(r"CHECK constraint failed: (\w+)", metin)
        if m:
            return VeriHatasi(f"{_alan(m.group(1))}: girilen değer geçersiz.")
        return VeriHatasi("Girilen değerlerden biri geçersiz.")
    if "cannot insert the value null" in alt or "not null constraint" in alt:
        m = sutun or re.search(r"NOT NULL constraint failed: \w+\.(\w+)", metin)
        return VeriHatasi(f"{_alan(m.group(1)) if m else 'Bir alan'} boş bırakılamaz.")
    return VeriHatasi("Kayıt yapılamadı. Girilen bilgileri kontrol edin.", 500)
