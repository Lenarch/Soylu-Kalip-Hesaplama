/* =====================================================================
   Soylu Kalıp üretim veritabanı – SQL Server Express KURULUM / GEÇİŞ
   SSMS'te yönetici Windows hesabıyla bağlanıp baştan sona bir kez
   çalıştır (F5). Tekrar çalıştırmak zararsızdır: var olan nesneye
   dokunmaz, sadece eksik olanı ekler. Veri silmez, veri değiştirmez.

   Yaptıkları:
   1) SoyluUretim veritabanı yoksa açar; kurtarma modelini SIMPLE yapar
      (her gece tam yedek alınıyor; günlük dosyası şişmez).
   2) Boş veritabanında tüm tabloları, indeksleri, trigger'ları kurar
      (db/schema.sql ile aynı tanımlar).
   3) GEÇİŞ: Eski schema.sql ile kurulmuş bir veritabanına eksik olan
      ck_kayit_parca kısıtını ekler (kapanan işte parça zorunlu).
      Kurala uymayan eski kayıt varsa kısıtı EKLEMEZ, hata verip kaç
      kayıt olduğunu yazar; önce o kayıtlara parça girilmeli.
   4) API'nin çalıştığı Windows hesabına (varsayılan NT AUTHORITY\SYSTEM:
      açılışta başlayan zamanlanmış görev bu hesapla çalışır) db_owner
      yetkisi verir. API açılışta migration uygular, gece yedeğini de
      aynı hesap alır.

   Örnek veri (seed.sql) burada YOK. Sonra db/kontrol.sql ile kuralları
   denemek istersen önce seed.sql gerekir; bunu deneme veritabanında yap.
   ===================================================================== */

SET NOCOUNT ON;
-- Betik SSMS dışında (ör. sqlcmd) çalıştırılırsa bu ayarlar kapalı gelebilir; tablolar o zaman yarım kurulur
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
SET ANSI_PADDING ON;
SET ANSI_WARNINGS ON;
SET ARITHABORT ON;
SET CONCAT_NULL_YIELDS_NULL ON;
SET NUMERIC_ROUNDABORT OFF;
GO

/* ---------- 1) Veritabanı ---------- */
USE master;
GO
IF DB_ID(N'SoyluUretim') IS NULL
BEGIN
    CREATE DATABASE SoyluUretim;  -- harf düzeni (collation) sunucunun varsayılanı
    PRINT N'Veritabanı oluşturuldu: SoyluUretim';
END
ELSE
    PRINT N'Veritabanı zaten var: SoyluUretim (sadece eksikler eklenecek)';
GO
ALTER DATABASE SoyluUretim SET RECOVERY SIMPLE;
ALTER DATABASE SoyluUretim SET PAGE_VERIFY CHECKSUM;
ALTER DATABASE SoyluUretim SET AUTO_CLOSE OFF;   -- Express'te varsayılan AÇIK: boşta kapanır, sonraki ilk istek yavaşlar
GO

USE SoyluUretim;
GO

/* ---------- 2) Tablolar (yoksa) ---------- */
IF OBJECT_ID(N'dbo.TblMakine', N'U') IS NULL
BEGIN
    CREATE TABLE TblMakine (
        id                  INT IDENTITY(1,1) PRIMARY KEY,
        makine_kodu         NVARCHAR(50) NOT NULL UNIQUE,
        makine_turu         NVARCHAR(50) NOT NULL CHECK (makine_turu IN ('PRES','CNC')),
        pres_turu           NVARCHAR(50) NULL,
        cnc_turu            NVARCHAR(50) NULL,
        tonaj               INT NULL CHECK (tonaj > 0),
        son_bakim_tarihi    DATE NULL,
        bakim_periyodu_gun  INT NULL CHECK (bakim_periyodu_gun > 0),
        kapasite            INT NULL CHECK (kapasite > 0),
        tek_acik_is         BIT NOT NULL DEFAULT 1,   -- 1: aynı anda tek açık iş; 0: birden fazla işçi aynı anda çalışabilir
        CONSTRAINT uq_makine_id_turu UNIQUE (id, makine_turu),
        CONSTRAINT ck_makine_tur_alanlari CHECK (
            (makine_turu = 'PRES' AND pres_turu IS NOT NULL AND tonaj IS NOT NULL AND cnc_turu IS NULL) OR
            (makine_turu = 'CNC'  AND cnc_turu  IS NOT NULL AND pres_turu IS NULL AND tonaj IS NULL)
        )
    );
    PRINT N'Tablo oluşturuldu: TblMakine';
END
GO

IF OBJECT_ID(N'dbo.TblKalip', N'U') IS NULL
BEGIN
    CREATE TABLE TblKalip (
        id            INT IDENTITY(1,1) PRIMARY KEY,
        referans_id   NVARCHAR(50) NOT NULL UNIQUE,
        pres_tonaji   INT NULL CHECK (pres_tonaji > 0)    -- kalıbın istediği en düşük pres tonajı (boş olabilir)
    );
    PRINT N'Tablo oluşturuldu: TblKalip';
END
GO

IF OBJECT_ID(N'dbo.TblKalipPres', N'U') IS NULL
BEGIN
    CREATE TABLE TblKalipPres (
        id        INT IDENTITY(1,1) PRIMARY KEY,
        kalip_id  INT NOT NULL FOREIGN KEY REFERENCES TblKalip(id),
        pres_id   INT NOT NULL,
        pres_tur  AS CAST('PRES' AS NVARCHAR(50)) PERSISTED NOT NULL,                     -- YENİ
        parca_saniye DECIMAL(9,2) NULL CHECK (parca_saniye > 0),   -- bu kalıp bu preste bir parçayı kaç saniyede basar (boş: girilmemiş)
        CONSTRAINT fk_kalippres_pres FOREIGN KEY (pres_id, pres_tur)
            REFERENCES TblMakine(id, makine_turu),                                        -- YENİ
        CONSTRAINT uq_kalip_pres UNIQUE (kalip_id, pres_id)
    );
    PRINT N'Tablo oluşturuldu: TblKalipPres';
END
GO

-- Kalıp tek makineye takılı olabilir (kalip_id birincil anahtar); sadece tanımlı olduğu prese (TblKalipPres).
-- Kalıp takılıyken o presin tanımı (kalıp–pres bağlantısı) silinemez; önce kalıp sökülür.
IF OBJECT_ID(N'dbo.TblKalipTakili', N'U') IS NULL
BEGIN
    CREATE TABLE TblKalipTakili (
        kalip_id        INT PRIMARY KEY,
        pres_id         INT NOT NULL,
        takilma_zamani  DATETIME2(0) NOT NULL DEFAULT SYSDATETIME(),
        CONSTRAINT uq_takili_pres UNIQUE (pres_id),          -- bir prese aynı anda tek kalıp takılır
        CONSTRAINT fk_takili_kalippres FOREIGN KEY (kalip_id, pres_id)
            REFERENCES TblKalipPres(kalip_id, pres_id)
    );
    PRINT N'Tablo oluşturuldu: TblKalipTakili';
END
GO

IF OBJECT_ID(N'dbo.TblIsci', N'U') IS NULL
BEGIN
    CREATE TABLE TblIsci (
        id              INT IDENTITY(1,1) PRIMARY KEY,
        ad              NVARCHAR(100) NOT NULL,
        operator_turu   NVARCHAR(50) NOT NULL CHECK (operator_turu IN ('PRES','CNC','KALITE_KONTROL','AMBAR','KALIP_USTASI','KALIP_BAKIM_ONARIM','MAKINE_BAKIM_ONARIM','DIGER')),
        usta_mi         BIT NOT NULL DEFAULT 0,
        aktif           BIT NOT NULL DEFAULT 1,
        SicilNo         NVARCHAR(5) NOT NULL UNIQUE,
        CONSTRAINT ck_isci_sicil CHECK (SicilNo NOT LIKE '%[^0-9]%')
    );
    PRINT N'Tablo oluşturuldu: TblIsci';
END
GO

IF OBJECT_ID(N'dbo.TblIsciPres', N'U') IS NULL
BEGIN
    CREATE TABLE TblIsciPres (
        id        INT IDENTITY(1,1) PRIMARY KEY,
        isci_id   INT NOT NULL FOREIGN KEY REFERENCES TblIsci(id),
        pres_id   INT NOT NULL,
        pres_tur  AS CAST('PRES' AS NVARCHAR(50)) PERSISTED NOT NULL,                     -- YENİ
        CONSTRAINT fk_iscipres_pres FOREIGN KEY (pres_id, pres_tur)
            REFERENCES TblMakine(id, makine_turu),                                        -- YENİ
        CONSTRAINT uq_isci_pres UNIQUE (isci_id, pres_id)
    );
    PRINT N'Tablo oluşturuldu: TblIsciPres';
END
GO

IF OBJECT_ID(N'dbo.TblVardiya', N'U') IS NULL
BEGIN
    CREATE TABLE TblVardiya (
        id          INT IDENTITY(1,1) PRIMARY KEY,
        sistem      NVARCHAR(20) NOT NULL CHECK (sistem IN ('3_VARDIYA','2_VARDIYA')),
        sira        TINYINT NOT NULL,
        baslangic   TIME NOT NULL,
        bitis       TIME NOT NULL,
        CONSTRAINT uq_vardiya_sira UNIQUE (sistem, sira)
    );
    PRINT N'Tablo oluşturuldu: TblVardiya';
END
GO

IF OBJECT_ID(N'dbo.TblVardiyaAtama', N'U') IS NULL
BEGIN
    CREATE TABLE TblVardiyaAtama (
        id          INT IDENTITY(1,1) PRIMARY KEY,
        tarih       DATE NOT NULL,
        vardiya_id  INT NOT NULL FOREIGN KEY REFERENCES TblVardiya(id),
        isci_id     INT NOT NULL FOREIGN KEY REFERENCES TblIsci(id),
        pres_id     INT NULL,
        cnc_id      INT NULL,
        pres_tur    AS CAST('PRES' AS NVARCHAR(50)) PERSISTED NOT NULL,                   -- YENİ
        cnc_tur     AS CAST('CNC'  AS NVARCHAR(50)) PERSISTED NOT NULL,                   -- YENİ
        CONSTRAINT fk_atama_pres FOREIGN KEY (pres_id, pres_tur)
            REFERENCES TblMakine(id, makine_turu),                                        -- YENİ
        CONSTRAINT fk_atama_cnc  FOREIGN KEY (cnc_id, cnc_tur)
            REFERENCES TblMakine(id, makine_turu),                                        -- YENİ
        CONSTRAINT uq_atama_isci UNIQUE (tarih, vardiya_id, isci_id),
        CONSTRAINT ck_atama_makine CHECK (
            (pres_id IS NOT NULL AND cnc_id IS NULL) OR
            (pres_id IS NULL AND cnc_id IS NOT NULL)
        )
    );
    PRINT N'Tablo oluşturuldu: TblVardiyaAtama';
END
GO

IF OBJECT_ID(N'dbo.TblMusteri', N'U') IS NULL
BEGIN
    CREATE TABLE TblMusteri (
        id   INT IDENTITY(1,1) PRIMARY KEY,
        ad   NVARCHAR(100) NOT NULL
    );
    PRINT N'Tablo oluşturuldu: TblMusteri';
END
GO

IF OBJECT_ID(N'dbo.TblParca', N'U') IS NULL
BEGIN
    CREATE TABLE TblParca (
        id        INT IDENTITY(1,1) PRIMARY KEY,
        kalip_id  INT NULL FOREIGN KEY REFERENCES TblKalip(id),
        cnc_id    INT NULL,
        cnc_tur   AS CAST('CNC' AS NVARCHAR(50)) PERSISTED NOT NULL,                      -- YENİ
        kod       NVARCHAR(50) NOT NULL UNIQUE,
        ad        NVARCHAR(100) NULL,
        parca_saniye DECIMAL(9,2) NULL CHECK (parca_saniye > 0),   -- yalnız CNC parçasında: bir parça kaç saniye (boş: girilmemiş)
        CONSTRAINT fk_parca_cnc FOREIGN KEY (cnc_id, cnc_tur)
            REFERENCES TblMakine(id, makine_turu),                                        -- YENİ
        CONSTRAINT ck_parca_uretim CHECK (
            (kalip_id IS NOT NULL AND cnc_id IS NULL) OR
            (kalip_id IS NULL AND cnc_id IS NOT NULL)
        )
    );
    PRINT N'Tablo oluşturuldu: TblParca';
END
GO

IF OBJECT_ID(N'dbo.TblSiparis', N'U') IS NULL
BEGIN
    CREATE TABLE TblSiparis (
        id              INT IDENTITY(1,1) PRIMARY KEY,
        siparis_no      NVARCHAR(30) NULL,
        musteri_id      INT NOT NULL FOREIGN KEY REFERENCES TblMusteri(id),
        parca_id        INT NOT NULL FOREIGN KEY REFERENCES TblParca(id),
        miktar          INT NOT NULL CHECK (miktar > 0),
        siparis_tarihi  DATE NOT NULL DEFAULT CAST(GETDATE() AS DATE),
        teslim_tarihi   DATE NULL
    );
    PRINT N'Tablo oluşturuldu: TblSiparis';
END
GO

IF OBJECT_ID(N'dbo.TblKullanici', N'U') IS NULL
BEGIN
    CREATE TABLE TblKullanici (
        id              INT IDENTITY(1,1) PRIMARY KEY,
        kullanici_adi   NVARCHAR(50)  NOT NULL UNIQUE,
        ad_soyad        NVARCHAR(100) NOT NULL,
        sifre_ozeti     NVARCHAR(200) NOT NULL,          -- şifrenin kendisi değil, özeti tutulur
        rol             NVARCHAR(10)  NOT NULL CHECK (rol IN ('AMIR','MUDUR')),
        aktif           BIT NOT NULL DEFAULT 1
    );
    PRINT N'Tablo oluşturuldu: TblKullanici';
END
GO

IF OBJECT_ID(N'dbo.TblIsciVardiyaKayit', N'U') IS NULL
BEGIN
    CREATE TABLE TblIsciVardiyaKayit (
        id                          INT IDENTITY(1,1) PRIMARY KEY,
        sicil_no                    NVARCHAR(5)  NOT NULL FOREIGN KEY REFERENCES TblIsci(SicilNo),
        vardiya_tarih               DATE NOT NULL,            -- işe başladığı gün
        giris_zamani                DATETIME2(0) NOT NULL,    -- gelip makinede işe başladığı an (sunucu yazar)
        kapanis_zamani              DATETIME2(0) NULL,        -- o makinede işi kapattığı an; boşsa iş açık
        makine_kodu                 NVARCHAR(50) NOT NULL FOREIGN KEY REFERENCES TblMakine(makine_kodu),
        parca_kodu                  NVARCHAR(50) NULL FOREIGN KEY REFERENCES TblParca(kod),
        adet                        INT NOT NULL DEFAULT 0 CHECK (adet >= 0),

        -- Duruş sebepleri (dakika)
        vardiya_basi_olcum          INT NOT NULL DEFAULT 0 CHECK (vardiya_basi_olcum >= 0),
        ara_olcum                   INT NOT NULL DEFAULT 0 CHECK (ara_olcum >= 0),
        kalipci_mudahelesi          INT NOT NULL DEFAULT 0 CHECK (kalipci_mudahelesi >= 0),
        transfer_kol_ayari          INT NOT NULL DEFAULT 0 CHECK (transfer_kol_ayari >= 0),
        cift_basma_onleme           INT NOT NULL DEFAULT 0 CHECK (cift_basma_onleme >= 0),
        kalip_temizlik              INT NOT NULL DEFAULT 0 CHECK (kalip_temizlik >= 0),
        pres_arizasi                INT NOT NULL DEFAULT 0 CHECK (pres_arizasi >= 0),
        destacker_ayari             INT NOT NULL DEFAULT 0 CHECK (destacker_ayari >= 0),
        kalip_degisimi              INT NOT NULL DEFAULT 0 CHECK (kalip_degisimi >= 0),
        parca_kasasi_bekleme        INT NOT NULL DEFAULT 0 CHECK (parca_kasasi_bekleme >= 0),
        hurda_kasasi_bekleme        INT NOT NULL DEFAULT 0 CHECK (hurda_kasasi_bekleme >= 0),
        yanlis_basma_olcusel_ayar   INT NOT NULL DEFAULT 0 CHECK (yanlis_basma_olcusel_ayar >= 0),
        diger_durus                 INT NOT NULL DEFAULT 0 CHECK (diger_durus >= 0),
        diger_aciklama              NVARCHAR(200) NULL,       -- "Diğer" duruşun sebebi
        ek_durus                    INT NOT NULL DEFAULT 0 CHECK (ek_durus >= 0),    -- TblKayitDurus'taki dakikaların toplamı (API yazar)

        toplam_durus AS (
            vardiya_basi_olcum + ara_olcum + kalipci_mudahelesi + transfer_kol_ayari +
            cift_basma_onleme + kalip_temizlik + pres_arizasi + destacker_ayari +
            kalip_degisimi + parca_kasasi_bekleme + hurda_kasasi_bekleme + yanlis_basma_olcusel_ayar +
            diger_durus + ek_durus
        ) PERSISTED,

        -- YENİ: kayıt ve onay bilgisi
        girilme_zamani              DATETIME2(0) NOT NULL DEFAULT SYSDATETIME(),
        onay_durumu                 NVARCHAR(12) NOT NULL DEFAULT 'BEKLIYOR'
                                    CHECK (onay_durumu IN ('BEKLIYOR','ONAYLANDI','DUZELTILDI')),
        onaylayan_kullanici_id      INT NULL FOREIGN KEY REFERENCES TblKullanici(id),
        otomatik_kapandi            BIT NOT NULL DEFAULT 0,   -- 1: 24 saat açık kaldığı için sunucu kapattı; parça sayısı ve duruşu amir girer

        CONSTRAINT ck_diger_aciklama CHECK (diger_durus = 0 OR diger_aciklama IS NOT NULL),
        CONSTRAINT ck_kapanis CHECK (kapanis_zamani IS NULL OR kapanis_zamani >= giris_zamani),
        CONSTRAINT ck_kayit_parca CHECK (kapanis_zamani IS NULL OR parca_kodu IS NOT NULL OR otomatik_kapandi = 1)  -- kapanan işte parça zorunlu (otomatik kapananda amir sonra girer)
    );
    PRINT N'Tablo oluşturuldu: TblIsciVardiyaKayit';
END
GO

IF OBJECT_ID(N'dbo.TblIslemKaydi', N'U') IS NULL
BEGIN
    CREATE TABLE TblIslemKaydi (
        id              BIGINT IDENTITY(1,1) PRIMARY KEY,
        zaman           DATETIME2(0)  NOT NULL DEFAULT SYSDATETIME(),
        kullanici_id    INT NULL FOREIGN KEY REFERENCES TblKullanici(id),   -- işçi girişinde boş
        sicil_no        NVARCHAR(5)  NULL,                                  -- işçi girişinde dolu
        tablo           NVARCHAR(50)  NOT NULL,
        kayit_id        INT NOT NULL,
        islem           NVARCHAR(10)  NOT NULL CHECK (islem IN ('EKLE','DUZELT','SIL','ONAYLA')),
        eski_deger      NVARCHAR(MAX) NULL,                                 -- JSON
        yeni_deger      NVARCHAR(MAX) NULL                                  -- JSON
    );
    PRINT N'Tablo oluşturuldu: TblIslemKaydi';
END
GO

IF OBJECT_ID(N'dbo.TblDurusSebebi', N'U') IS NULL
BEGIN
    CREATE TABLE TblDurusSebebi (
        id         INT IDENTITY(1,1) PRIMARY KEY,
        ad         NVARCHAR(60) NOT NULL,
        kaynak     NVARCHAR(10) NULL CHECK (kaynak IN ('ISCI','KALIP','MAKINE')),
        makine_id  INT NULL FOREIGN KEY REFERENCES TblMakine(id),     -- doluysa yalnız bu makinede görünür
        kalip_id   INT NULL FOREIGN KEY REFERENCES TblKalip(id),      -- doluysa yalnız bu kalıp takılıyken görünür
        aktif      BIT NOT NULL DEFAULT 1,                            -- 0: listeden kaldırıldı; eski kayıtlarda okunur
        sutun      NVARCHAR(40) NULL,                                 -- ilk 13 sebebin dakikası TblIsciVardiyaKayit'ın bu sütunundadır
        CONSTRAINT ck_sebep_kaynak CHECK (kaynak IS NOT NULL OR (sutun IS NOT NULL AND sutun = 'diger_durus'))
    );
    PRINT N'Tablo oluşturuldu: TblDurusSebebi';
END
GO
IF NOT EXISTS (SELECT 1 FROM TblDurusSebebi)
    INSERT INTO TblDurusSebebi (ad, kaynak, sutun) VALUES
        (N'Vardiya başı ölçüm', 'ISCI', 'vardiya_basi_olcum'),
        (N'Ara ölçüm', 'ISCI', 'ara_olcum'),
        (N'Kalıpçı müdahalesi', 'KALIP', 'kalipci_mudahelesi'),
        (N'Transfer kol ayarı', 'MAKINE', 'transfer_kol_ayari'),
        (N'Çift basma önleme', 'MAKINE', 'cift_basma_onleme'),
        (N'Kalıp temizlik', 'KALIP', 'kalip_temizlik'),
        (N'Pres arızası', 'MAKINE', 'pres_arizasi'),
        (N'Destacker ayarı', 'MAKINE', 'destacker_ayari'),
        (N'Kalıp değişimi', 'KALIP', 'kalip_degisimi'),
        (N'Parça kasası bekleme', 'ISCI', 'parca_kasasi_bekleme'),
        (N'Hurda kasası bekleme', 'ISCI', 'hurda_kasasi_bekleme'),
        (N'Yanlış basma / ölçüsel ayar', 'ISCI', 'yanlis_basma_olcusel_ayar'),
        (N'Diğer', NULL, 'diger_durus');
GO

IF OBJECT_ID(N'dbo.TblKayitDurus', N'U') IS NULL
BEGIN
    CREATE TABLE TblKayitDurus (
        kayit_id   INT NOT NULL FOREIGN KEY REFERENCES TblIsciVardiyaKayit(id),
        sebep_id   INT NOT NULL FOREIGN KEY REFERENCES TblDurusSebebi(id),
        dakika     INT NOT NULL CHECK (dakika BETWEEN 1 AND 660),
        CONSTRAINT pk_kayit_durus PRIMARY KEY (kayit_id, sebep_id)
    );
    PRINT N'Tablo oluşturuldu: TblKayitDurus';
END
GO

IF OBJECT_ID(N'dbo.TblSunucuSurumu', N'U') IS NULL
BEGIN
    CREATE TABLE TblSunucuSurumu (
        id       INT PRIMARY KEY CHECK (id = 1),
        surum    NVARCHAR(20)  NOT NULL,
        zaman    DATETIME2(0)  NOT NULL DEFAULT SYSDATETIME()
    );
    PRINT N'Tablo oluşturuldu: TblSunucuSurumu';
END
GO

IF OBJECT_ID(N'dbo.TblKapaliOturum', N'U') IS NULL
BEGIN
    CREATE TABLE TblKapaliOturum (
        anahtar  CHAR(32) PRIMARY KEY,
        bitis    BIGINT   NOT NULL          -- saniye (Unix); bu andan sonra satır silinebilir
    );
    PRINT N'Tablo oluşturuldu: TblKapaliOturum';
END
GO

/* ---------- İndeksler (yoksa) ---------- */
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'uq_isci_acik_is' AND object_id = OBJECT_ID(N'dbo.TblIsciVardiyaKayit'))
    CREATE UNIQUE INDEX uq_isci_acik_is ON TblIsciVardiyaKayit (sicil_no) WHERE kapanis_zamani IS NULL;
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'ix_kayit_tarih' AND object_id = OBJECT_ID(N'dbo.TblIsciVardiyaKayit'))
    CREATE INDEX ix_kayit_tarih  ON TblIsciVardiyaKayit (vardiya_tarih, makine_kodu);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'ix_kayit_onay' AND object_id = OBJECT_ID(N'dbo.TblIsciVardiyaKayit'))
    CREATE INDEX ix_kayit_onay   ON TblIsciVardiyaKayit (onay_durumu);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'ix_islem_kayit' AND object_id = OBJECT_ID(N'dbo.TblIslemKaydi'))
    CREATE INDEX ix_islem_kayit  ON TblIslemKaydi (tablo, kayit_id);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'ix_kayit_parca' AND object_id = OBJECT_ID(N'dbo.TblIsciVardiyaKayit'))
    CREATE INDEX ix_kayit_parca  ON TblIsciVardiyaKayit (parca_kodu) INCLUDE (adet, kapanis_zamani);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'ix_kayit_girilme' AND object_id = OBJECT_ID(N'dbo.TblIsciVardiyaKayit'))
    CREATE INDEX ix_kayit_girilme ON TblIsciVardiyaKayit (girilme_zamani, id) INCLUDE (kapanis_zamani, vardiya_tarih);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'ix_kayit_bekleyen' AND object_id = OBJECT_ID(N'dbo.TblIsciVardiyaKayit'))
    CREATE INDEX ix_kayit_bekleyen ON TblIsciVardiyaKayit (onay_durumu, girilme_zamani, id) INCLUDE (kapanis_zamani);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'ix_siparis_musteri' AND object_id = OBJECT_ID(N'dbo.TblSiparis'))
    CREATE INDEX ix_siparis_musteri ON TblSiparis (musteri_id, id);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'ix_siparis_parca' AND object_id = OBJECT_ID(N'dbo.TblSiparis'))
    CREATE INDEX ix_siparis_parca ON TblSiparis (parca_id, id) INCLUDE (miktar);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'ix_siparis_no' AND object_id = OBJECT_ID(N'dbo.TblSiparis'))
    CREATE INDEX ix_siparis_no ON TblSiparis (siparis_no);
GO

/* ---------- GEÇİŞ: otomatik kapanan işler ve preste tek kalıp (eski veritabanına eklenir) ---------- */
-- Amirin eklediği duruş sebepleri: dakikaları toplam duruşa da girer (eski kayıtların toplamı değişmez)
IF COL_LENGTH(N'dbo.TblIsciVardiyaKayit', N'ek_durus') IS NULL
    ALTER TABLE TblIsciVardiyaKayit ADD ek_durus INT NOT NULL DEFAULT 0 CHECK (ek_durus >= 0);
GO
IF NOT EXISTS (SELECT 1 FROM sys.computed_columns WHERE object_id = OBJECT_ID(N'dbo.TblIsciVardiyaKayit')
               AND name = N'toplam_durus' AND definition LIKE N'%ek_durus%')
BEGIN
    SET XACT_ABORT ON;
    BEGIN TRAN;
    IF COL_LENGTH(N'dbo.TblIsciVardiyaKayit', N'toplam_durus') IS NOT NULL
        ALTER TABLE TblIsciVardiyaKayit DROP COLUMN toplam_durus;
    EXEC (N'ALTER TABLE TblIsciVardiyaKayit ADD toplam_durus AS (
            vardiya_basi_olcum + ara_olcum + kalipci_mudahelesi + transfer_kol_ayari +
            cift_basma_onleme + kalip_temizlik + pres_arizasi + destacker_ayari +
            kalip_degisimi + parca_kasasi_bekleme + hurda_kasasi_bekleme + yanlis_basma_olcusel_ayar +
            diger_durus + ek_durus) PERSISTED');
    COMMIT;
    PRINT N'Toplam duruş formülü güncellendi.';
END
GO
IF COL_LENGTH(N'dbo.TblIsciVardiyaKayit', N'otomatik_kapandi') IS NULL
    ALTER TABLE dbo.TblIsciVardiyaKayit ADD otomatik_kapandi BIT NOT NULL DEFAULT 0;
GO
-- Kalıbın istediği pres tonajı (Kalıp tanımları ekranı; eski kalıplarda boş kalır)
IF COL_LENGTH(N'dbo.TblKalip', N'pres_tonaji') IS NULL
    ALTER TABLE dbo.TblKalip ADD pres_tonaji INT NULL CHECK (pres_tonaji > 0);
GO
-- Bir parçanın kaç saniyede basıldığı: preste kalıp + pres çiftinde, CNC'de parçada (eskilerde boş kalır)
IF COL_LENGTH(N'dbo.TblKalipPres', N'parca_saniye') IS NULL
    ALTER TABLE dbo.TblKalipPres ADD parca_saniye DECIMAL(9,2) NULL CHECK (parca_saniye > 0);
IF COL_LENGTH(N'dbo.TblParca', N'parca_saniye') IS NULL
    ALTER TABLE dbo.TblParca ADD parca_saniye DECIMAL(9,2) NULL CHECK (parca_saniye > 0);
GO
-- ck_kayit_parca'nın eski hâli otomatik kapanan işe izin vermez: kaldırılır, aşağıda yeni hâliyle eklenir.
IF EXISTS (SELECT 1 FROM sys.check_constraints WHERE name = N'ck_kayit_parca' AND definition NOT LIKE N'%otomatik_kapandi%')
    ALTER TABLE dbo.TblIsciVardiyaKayit DROP CONSTRAINT ck_kayit_parca;
GO
IF NOT EXISTS (SELECT 1 FROM sys.key_constraints WHERE name = N'uq_takili_pres')
BEGIN
    IF EXISTS (SELECT pres_id FROM dbo.TblKalipTakili GROUP BY pres_id HAVING COUNT(*) > 1)
        RAISERROR(N'uq_takili_pres EKLENMEDİ: aynı prese birden çok kalıp takılı görünüyor. Makine tanımları ekranından fazlasını söküp bu dosyayı yeniden çalıştır.', 16, 1);
    ELSE
        ALTER TABLE dbo.TblKalipTakili ADD CONSTRAINT uq_takili_pres UNIQUE (pres_id);
END
GO

/* ---------- 3) GEÇİŞ: ck_kayit_parca (kapanan işte parça zorunlu) ---------- */
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints
               WHERE name = N'ck_kayit_parca' AND parent_object_id = OBJECT_ID(N'dbo.TblIsciVardiyaKayit'))
BEGIN
    DECLARE @eksik INT = (SELECT COUNT(*) FROM dbo.TblIsciVardiyaKayit
                          WHERE kapanis_zamani IS NOT NULL AND parca_kodu IS NULL AND otomatik_kapandi = 0);
    IF @eksik > 0
        RAISERROR(N'ck_kayit_parca EKLENMEDİ: %d kapanmış kayıtta parça boş. Bul: SELECT * FROM TblIsciVardiyaKayit WHERE kapanis_zamani IS NOT NULL AND parca_kodu IS NULL. Parça girip bu dosyayı yeniden çalıştır.', 16, 1, @eksik);
    ELSE
    BEGIN
        ALTER TABLE dbo.TblIsciVardiyaKayit WITH CHECK
            ADD CONSTRAINT ck_kayit_parca CHECK (kapanis_zamani IS NULL OR parca_kodu IS NOT NULL OR otomatik_kapandi = 1);
        PRINT N'Kısıt eklendi: ck_kayit_parca';
    END
END
GO

/* ---------- Trigger'lar (her çalıştırmada güncel hâli yazılır) ---------- */
-- Atamada işçinin türü makineyle uyuşmalı
CREATE OR ALTER TRIGGER trg_atama_isci_turu ON TblVardiyaAtama
AFTER INSERT, UPDATE
AS
BEGIN
    IF EXISTS (
        SELECT 1
        FROM inserted a
        JOIN TblIsci i ON i.id = a.isci_id
        WHERE (a.pres_id IS NOT NULL AND i.operator_turu <> 'PRES')
           OR (a.cnc_id  IS NOT NULL AND i.operator_turu <> 'CNC')
    )
    BEGIN
        RAISERROR(N'İşçinin operatör türü atanan makineyle uyuşmuyor.', 16, 1);
        ROLLBACK TRANSACTION;
    END
END;
GO

-- Pres yetkisi sadece pres operatörüne verilebilir
CREATE OR ALTER TRIGGER trg_iscipres_turu ON TblIsciPres
AFTER INSERT, UPDATE
AS
BEGIN
    IF EXISTS (
        SELECT 1
        FROM inserted x
        JOIN TblIsci i ON i.id = x.isci_id
        WHERE i.operator_turu <> 'PRES'
    )
    BEGIN
        RAISERROR(N'Pres yetkisi sadece PRES operatörüne verilebilir.', 16, 1);
        ROLLBACK TRANSACTION;
    END
END;
GO

/* ---------- 4) API hesabının yetkisi ----------
   API'yi başka bir Windows hesabıyla çalıştıracaksan aşağıdaki adı değiştir
   (örnek: N'SUNUCU-PC\soylu'). */
DECLARE @hesap SYSNAME = N'NT AUTHORITY\SYSTEM';
DECLARE @sql NVARCHAR(MAX);
IF SUSER_ID(@hesap) IS NULL
BEGIN
    SET @sql = N'CREATE LOGIN ' + QUOTENAME(@hesap) + N' FROM WINDOWS;';
    EXEC (@sql);
END
IF USER_ID(@hesap) IS NULL
BEGIN
    SET @sql = N'CREATE USER ' + QUOTENAME(@hesap) + N' FOR LOGIN ' + QUOTENAME(@hesap) + N';';
    EXEC (@sql);
END
SET @sql = N'ALTER ROLE db_owner ADD MEMBER ' + QUOTENAME(@hesap) + N';';
EXEC (@sql);
PRINT N'Yetki verildi (db_owner): ' + @hesap;
GO

/* ---------- Son kontrol: 18 / 2 / 1 görmelisin ---------- */
SELECT
    (SELECT COUNT(*) FROM sys.tables WHERE name LIKE N'Tbl%' AND name <> N'TblSemaSurumu')            AS tablo_sayisi,
    (SELECT COUNT(*) FROM sys.triggers WHERE name IN (N'trg_atama_isci_turu', N'trg_iscipres_turu'))   AS trigger_sayisi,
    (SELECT COUNT(*) FROM sys.check_constraints WHERE name = N'ck_kayit_parca' AND is_not_trusted = 0) AS ck_kayit_parca;
GO

/* ---------- Rapor indeksleri (en sonda: yukarıda eski veritabanına eklenen sütunları da kapsar) ---------- */
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'cs_kayit' AND object_id = OBJECT_ID(N'dbo.TblIsciVardiyaKayit'))
   AND CAST(SERVERPROPERTY('ProductMajorVersion') AS INT) >= 14      -- SQL Server 2017 ve sonrası; eskisinde raporlar yalnız daha yavaş olur
    EXEC (N'CREATE NONCLUSTERED COLUMNSTORE INDEX cs_kayit ON TblIsciVardiyaKayit (vardiya_tarih, makine_kodu, parca_kodu, sicil_no, adet, giris_zamani, kapanis_zamani, otomatik_kapandi, vardiya_basi_olcum, ara_olcum, kalipci_mudahelesi, transfer_kol_ayari, cift_basma_onleme, kalip_temizlik, pres_arizasi, destacker_ayari, kalip_degisimi, parca_kasasi_bekleme, hurda_kasasi_bekleme, yanlis_basma_olcusel_ayar, diger_durus, ek_durus)');
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'cs_siparis' AND object_id = OBJECT_ID(N'dbo.TblSiparis'))
   AND CAST(SERVERPROPERTY('ProductMajorVersion') AS INT) >= 14      -- SQL Server 2017 ve sonrası; eskisinde raporlar yalnız daha yavaş olur
    EXEC (N'CREATE NONCLUSTERED COLUMNSTORE INDEX cs_siparis ON TblSiparis (parca_id, musteri_id, miktar, siparis_tarihi)');
GO
