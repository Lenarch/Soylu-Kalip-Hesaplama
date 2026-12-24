"""Veritabanı hatalarını kullanıcının anlayacağı Türkçe mesajlara çevirir."""
import re


def sql_uzunluk(metin: str) -> int:
    """SQL Server'ın saydığı karakter sayısı: emoji gibi karakterler iki sayılır (NVARCHAR, UTF-16)."""
    return len(metin) + sum(c > "\uffff" for c in metin)


class VeriHatasi(Exception):
    def __init__(self, mesaj: str, durum: int = 400):
        super().__init__(mesaj)
        self.mesaj = mesaj
        self.durum = durum


class GeciciHata(Exception):
    """Veritabanına ulaşılamıyor, bağlantı koptu ya da SQL Server iki çakışan işlemden birini iptal etti.
    Hiçbir şey kaydedilmemiştir; kullanıcı biraz sonra yeniden dener. (VeriHatasi değildir: "kullanıldığı için
    silinemez" gibi özel mesajlara çevrilmesin.)"""
    mesaj = "Sunucu şu an veritabanına ulaşamıyor ya da çok meşgul; işlem kaydedilmedi. Biraz sonra yeniden dene."


class KilitlenmeHata(GeciciHata):
    """SQL Server iki çakışan işlemden birini iptal etti ve tamamını geri aldı: istek baştan çalıştırılır (tekrar.py)."""


class YerYokHata(GeciciHata):
    """Disk ya da veritabanı dosyası doldu: yer açılana kadar hiçbir şey kaydedilemez. Yeniden denemek işe yaramaz."""
    mesaj = "Sunucuda yer kalmadı (disk ya da veritabanı dolu); işlem kaydedilmedi. Bilgi işlem sorumlusuna haber ver."


class SemaEskiHata(GeciciHata):
    """Yeni sunucu kuruldu ama veritabanı güncellenmedi (tablo ya da sütun eksik)."""
    mesaj = ("Veritabanı bu sunucu sürümüne göre güncellenmemiş. Bilgi işlem sorumlusu db\\kurulum_sqlexpress.sql "
             "dosyasını çalıştırmalı.")


class KaydaKapaliHata(GeciciHata):
    """Veritabanı salt okunur ya da sunucunun SQL hesabının yazma yetkisi yok. Girilen bilgiyle ilgisi yoktur."""
    mesaj = ("Veritabanı şu an kayda kapalı (salt okunur ya da yetki eksik); işlem kaydedilmedi. "
             "Bilgi işlem sorumlusuna haber ver.")


def kayda_kapali_mi(hata: Exception) -> bool:
    """SQL Server: 3906 salt okunur veritabanı, 229/230 tablo/sütun yetkisi yok. SQLite: salt okunur dosya."""
    metin = str(hata)
    return any(f"({n})" in metin for n in (3906, 229, 230)) or "readonly database" in metin


def sema_eski_mi(hata: Exception) -> bool:
    """SQLSTATE 42S02 tablo yok, 42S22 sütun yok."""
    return str(hata.args[0] if hata.args else "") in ("42S02", "42S22") or str(hata).startswith(("no such table", "no such column"))


def yer_yok_mu(hata: Exception) -> bool:
    """SQL Server: 1101/1105 veri dosyası, 9002 günlük dosyası, 1827 Express boyut sınırı. SQLite: disk dolu."""
    metin = str(hata)
    return any(f"({n})" in metin for n in (1101, 1105, 1827, 9002)) or "database or disk is full" in metin


def gecici_mi(hata: Exception) -> bool:
    """SQLSTATE: 08xxx bağlantı koptu, HYTxx zaman aşımı, 40001 kilit çakışması (deadlock).
    Kilit bekleme süresi dolunca (SQL Server hatası 1222) SQLSTATE genel 42000'dir; hata numarasından tanınır."""
    kod = str(hata.args[0]) if hata.args else ""
    return kod.startswith(("08", "HYT", "40001")) or (kod == "42000" and "(1222)" in str(hata))


def tarih_param(deger, ad: str = "Tarih"):
    """Liste/rapor süzgeçlerindeki tarih: boşsa None, değilse tam 'YYYY-AA-GG' olmalı.
    (SQLite tarihi metin olarak karşılaştırır: '2026-12-1' sessizce yanlış süzerdi; SQL Server'da bozuk tarih 500 verirdi.)"""
    import datetime as dt
    if deger in (None, ""):
        return None
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(deger)):
            return dt.date.fromisoformat(str(deger)).isoformat()
    except ValueError:
        pass
    raise VeriHatasi(f"{ad} YYYY-AA-GG biçiminde olmalı (ör. 2026-12-01).")


# Adı verilmiş kısıtlar (schema.sql ile aynı adlar)
KISITLAR = {
    "uq_atama_isci": "Bu işçi bu tarih ve vardiyada zaten bir makineye atanmış.",
    "uq_isci_acik_is": "Açık bir işin var. Önce onu kapat.",
    "ck_kapanis": "Kapanış zamanı giriş zamanından önce olamaz.",
    "ck_kayit_parca": "Parça seç. Kapanan işte parça zorunlu.",
    "ck_diger_aciklama": "Diğer duruş için sebep yazın.",
    "uq_kalip_pres": "Bu kalıp bu prese zaten bağlı.",
    "uq_takili_pres": "Bu preste zaten takılı bir kalıp var; bir prese aynı anda tek kalıp takılır.",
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
    "ck_sebep_kaynak": "Duruş sebebinin kaynağını seç (işçi, kalıp ya da makine).",
}

# Trigger'ların kendi Türkçe mesajları
TRIGGER_MESAJLARI = [
    "İşçinin operatör türü atanan makineyle uyuşmuyor.",
    "Pres yetkisi sadece PRES operatörüne verilebilir.",
]

ALAN_ADLARI = {
    "SicilNo": "Sicil no", "sicil_no": "Sicil no", "makine_kodu": "Makine kodu",
    "parca_kodu": "Parça kodu", "kod": "Parça kodu", "referans_id": "Kalıp referansı",
    "kullanici_adi": "Kullanıcı adı", "adet": "Parça sayısı", "miktar": "Miktar", "tonaj": "Tonaj",
    "kapasite": "Kapasite", "bakim_periyodu_gun": "Bakım periyodu",
}


def _alan(ad: str) -> str:
    return ALAN_ADLARI.get(ad, ad)


# SQLite benzersizlik hatasında kısıt adını değil sütunları yazar (testler için).
_SQLITE_UNIQUE = {
    "UNIQUE constraint failed: TblIsciVardiyaKayit.sicil_no": "uq_isci_acik_is",
    "TblVardiyaAtama.tarih, TblVardiyaAtama.vardiya_id": "uq_atama_isci",
    "UNIQUE constraint failed: TblKalipTakili.pres_id": "uq_takili_pres",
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
    # pyodbc hatasının yazısında tek tırnaklar \\' biçiminde gelebilir; sütun adı bulunamıyordu.
    metin = str(hata).replace("\\'", "'")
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
    if "ntext are incompatible" in alt:     # SQL Server 4000 karakterden uzun metni sütunla karşılaştıramaz
        return VeriHatasi("Girilen değerlerden biri çok uzun.")
    if "foreign key" in alt or "reference constraint" in alt:
        if sutun and sutun.group(1) != "id":     # SQL Server başvurulan tablonun sütununu yazar; "id" bir şey anlatmaz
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
