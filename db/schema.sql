/* =====================================================================
   Soylu Kalıp üretim veritabanı – tam şema (SQL Server)
   Boş bir veritabanında baştan sona bir kez çalıştırılır.

   Senin son script'ine göre değişenler ("-- YENİ" ile işaretli):
   1) Makine türü kontrolü: pres alanlarına sadece PRES, CNC alanlarına
      sadece CNC makinesi yazılabilir (sabit değerli gizli sütun +
      iki sütunlu foreign key). INSERT komutların değişmez.
   2) TblKullanici: amir ve müdür hesapları.
   3) TblIslemKaydi: kim, ne zaman, neyi değiştirdi.
   4) TblIsciVardiyaKayit: parca_kodu, adet, girilme_zamani,
      onay_durumu, onaylayan_kullanici_id.
   ===================================================================== */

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

CREATE TABLE TblKalip (
    id            INT IDENTITY(1,1) PRIMARY KEY,
    referans_id   NVARCHAR(50) NOT NULL UNIQUE
);

CREATE TABLE TblKalipPres (
    id        INT IDENTITY(1,1) PRIMARY KEY,
    kalip_id  INT NOT NULL FOREIGN KEY REFERENCES TblKalip(id),
    pres_id   INT NOT NULL,
    pres_tur  AS CAST('PRES' AS NVARCHAR(50)) PERSISTED NOT NULL,                     -- YENİ
    CONSTRAINT fk_kalippres_pres FOREIGN KEY (pres_id, pres_tur)
        REFERENCES TblMakine(id, makine_turu),                                        -- YENİ
    CONSTRAINT uq_kalip_pres UNIQUE (kalip_id, pres_id)
);

-- Kalıp tek makineye takılı olabilir (kalip_id birincil anahtar); sadece tanımlı olduğu prese (TblKalipPres).
-- Kalıp takılıyken o presin tanımı (kalıp–pres bağlantısı) silinemez; önce kalıp sökülür.
CREATE TABLE TblKalipTakili (
    kalip_id        INT PRIMARY KEY,
    pres_id         INT NOT NULL,
    takilma_zamani  DATETIME2(0) NOT NULL DEFAULT SYSDATETIME(),
    CONSTRAINT fk_takili_kalippres FOREIGN KEY (kalip_id, pres_id)
        REFERENCES TblKalipPres(kalip_id, pres_id)
);

CREATE TABLE TblIsci (
    id              INT IDENTITY(1,1) PRIMARY KEY,
    ad              NVARCHAR(100) NOT NULL,
    operator_turu   NVARCHAR(50) NOT NULL CHECK (operator_turu IN ('PRES','CNC','KALITE_KONTROL','AMBAR','KALIP_USTASI','KALIP_BAKIM_ONARIM','MAKINE_BAKIM_ONARIM','DIGER')),
    usta_mi         BIT NOT NULL DEFAULT 0,
    aktif           BIT NOT NULL DEFAULT 1,
    SicilNo         NVARCHAR(5) NOT NULL UNIQUE,
    CONSTRAINT ck_isci_sicil CHECK (SicilNo NOT LIKE '%[^0-9]%')
);

CREATE TABLE TblIsciPres (
    id        INT IDENTITY(1,1) PRIMARY KEY,
    isci_id   INT NOT NULL FOREIGN KEY REFERENCES TblIsci(id),
    pres_id   INT NOT NULL,
    pres_tur  AS CAST('PRES' AS NVARCHAR(50)) PERSISTED NOT NULL,                     -- YENİ
    CONSTRAINT fk_iscipres_pres FOREIGN KEY (pres_id, pres_tur)
        REFERENCES TblMakine(id, makine_turu),                                        -- YENİ
    CONSTRAINT uq_isci_pres UNIQUE (isci_id, pres_id)
);

CREATE TABLE TblVardiya (
    id          INT IDENTITY(1,1) PRIMARY KEY,
    sistem      NVARCHAR(20) NOT NULL CHECK (sistem IN ('3_VARDIYA','2_VARDIYA')),
    sira        TINYINT NOT NULL,
    baslangic   TIME NOT NULL,
    bitis       TIME NOT NULL,
    CONSTRAINT uq_vardiya_sira UNIQUE (sistem, sira)
);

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

CREATE TABLE TblMusteri (
    id   INT IDENTITY(1,1) PRIMARY KEY,
    ad   NVARCHAR(100) NOT NULL
);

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

CREATE TABLE TblSiparis (
    id              INT IDENTITY(1,1) PRIMARY KEY,
    siparis_no      NVARCHAR(30) NULL,
    musteri_id      INT NOT NULL FOREIGN KEY REFERENCES TblMusteri(id),
    parca_id        INT NOT NULL FOREIGN KEY REFERENCES TblParca(id),
    miktar          INT NOT NULL CHECK (miktar > 0),
    siparis_tarihi  DATE NOT NULL DEFAULT CAST(GETDATE() AS DATE),
    teslim_tarihi   DATE NULL
);

-- YENİ: amir ve müdür hesapları (işçiler sicil no ile girer, burada yer almaz)
CREATE TABLE TblKullanici (
    id              INT IDENTITY(1,1) PRIMARY KEY,
    kullanici_adi   NVARCHAR(50)  NOT NULL UNIQUE,
    ad_soyad        NVARCHAR(100) NOT NULL,
    sifre_ozeti     NVARCHAR(200) NOT NULL,          -- şifrenin kendisi değil, özeti tutulur
    rol             NVARCHAR(10)  NOT NULL CHECK (rol IN ('AMIR','MUDUR')),
    aktif           BIT NOT NULL DEFAULT 1
);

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

-- Bir işçinin aynı anda tek açık işi olabilir.
-- (Makinedeki tek açık iş kuralı makineye göre açılıp kapandığı için API'de kontrol edilir: TblMakine.tek_acik_is)
CREATE UNIQUE INDEX uq_isci_acik_is ON TblIsciVardiyaKayit (sicil_no) WHERE kapanis_zamani IS NULL;

-- YENİ: değişiklik geçmişi. Yazma işini uygulama (API) yapar.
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

CREATE INDEX ix_kayit_tarih  ON TblIsciVardiyaKayit (vardiya_tarih, makine_kodu);
CREATE INDEX ix_kayit_onay   ON TblIsciVardiyaKayit (onay_durumu);
CREATE INDEX ix_islem_kayit  ON TblIslemKaydi (tablo, kayit_id);
GO

-- Atamada işçinin türü makineyle uyuşmalı
CREATE TRIGGER trg_atama_isci_turu ON TblVardiyaAtama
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
CREATE TRIGGER trg_iscipres_turu ON TblIsciPres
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
