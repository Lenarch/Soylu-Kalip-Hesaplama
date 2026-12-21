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
        referans_id   NVARCHAR(50) NOT NULL UNIQUE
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

        toplam_durus AS (
            vardiya_basi_olcum + ara_olcum + kalipci_mudahelesi + transfer_kol_ayari +
            cift_basma_onleme + kalip_temizlik + pres_arizasi + destacker_ayari +
            kalip_degisimi + parca_kasasi_bekleme + hurda_kasasi_bekleme + yanlis_basma_olcusel_ayar +
            diger_durus
        ) PERSISTED,

        -- YENİ: kayıt ve onay bilgisi
        girilme_zamani              DATETIME2(0) NOT NULL DEFAULT SYSDATETIME(),
        onay_durumu                 NVARCHAR(12) NOT NULL DEFAULT 'BEKLIYOR'
                                    CHECK (onay_durumu IN ('BEKLIYOR','ONAYLANDI','DUZELTILDI')),
        onaylayan_kullanici_id      INT NULL FOREIGN KEY REFERENCES TblKullanici(id),

        CONSTRAINT ck_diger_aciklama CHECK (diger_durus = 0 OR diger_aciklama IS NOT NULL),
        CONSTRAINT ck_kapanis CHECK (kapanis_zamani IS NULL OR kapanis_zamani >= giris_zamani),
        CONSTRAINT ck_kayit_parca CHECK (kapanis_zamani IS NULL OR parca_kodu IS NOT NULL)  -- kapanan işte parça zorunlu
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

/* ---------- İndeksler (yoksa) ---------- */
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'uq_isci_acik_is' AND object_id = OBJECT_ID(N'dbo.TblIsciVardiyaKayit'))
    CREATE UNIQUE INDEX uq_isci_acik_is ON TblIsciVardiyaKayit (sicil_no) WHERE kapanis_zamani IS NULL;
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'ix_kayit_tarih' AND object_id = OBJECT_ID(N'dbo.TblIsciVardiyaKayit'))
    CREATE INDEX ix_kayit_tarih  ON TblIsciVardiyaKayit (vardiya_tarih, makine_kodu);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'ix_kayit_onay' AND object_id = OBJECT_ID(N'dbo.TblIsciVardiyaKayit'))
    CREATE INDEX ix_kayit_onay   ON TblIsciVardiyaKayit (onay_durumu);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'ix_islem_kayit' AND object_id = OBJECT_ID(N'dbo.TblIslemKaydi'))
    CREATE INDEX ix_islem_kayit  ON TblIslemKaydi (tablo, kayit_id);
GO

/* ---------- 3) GEÇİŞ: ck_kayit_parca (kapanan işte parça zorunlu) ---------- */
IF NOT EXISTS (SELECT 1 FROM sys.check_constraints
               WHERE name = N'ck_kayit_parca' AND parent_object_id = OBJECT_ID(N'dbo.TblIsciVardiyaKayit'))
BEGIN
    DECLARE @eksik INT = (SELECT COUNT(*) FROM dbo.TblIsciVardiyaKayit
                          WHERE kapanis_zamani IS NOT NULL AND parca_kodu IS NULL);
    IF @eksik > 0
        RAISERROR(N'ck_kayit_parca EKLENMEDİ: %d kapanmış kayıtta parça boş. Bul: SELECT * FROM TblIsciVardiyaKayit WHERE kapanis_zamani IS NOT NULL AND parca_kodu IS NULL. Parça girip bu dosyayı yeniden çalıştır.', 16, 1, @eksik);
    ELSE
    BEGIN
        ALTER TABLE dbo.TblIsciVardiyaKayit WITH CHECK
            ADD CONSTRAINT ck_kayit_parca CHECK (kapanis_zamani IS NULL OR parca_kodu IS NOT NULL);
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

/* ---------- Son kontrol: 13 / 2 / 1 görmelisin ---------- */
SELECT
    (SELECT COUNT(*) FROM sys.tables WHERE name LIKE N'Tbl%' AND name <> N'TblSemaSurumu')            AS tablo_sayisi,
    (SELECT COUNT(*) FROM sys.triggers WHERE name IN (N'trg_atama_isci_turu', N'trg_iscipres_turu'))   AS trigger_sayisi,
    (SELECT COUNT(*) FROM sys.check_constraints WHERE name = N'ck_kayit_parca' AND is_not_trusted = 0) AS ck_kayit_parca;
GO
