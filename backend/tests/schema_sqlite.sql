-- Sadece testler için: db/schema.sql'in SQLite karşılığı.
-- Kısıt adları SQL Server şemasıyla aynı tutulur (hata çevirisi aynı çalışsın diye).

CREATE TABLE TblMakine (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    makine_kodu TEXT NOT NULL UNIQUE,
    makine_turu TEXT NOT NULL CHECK (makine_turu IN ('PRES','CNC')),
    pres_turu TEXT, cnc_turu TEXT,
    tonaj INTEGER CHECK (tonaj > 0),
    son_bakim_tarihi TEXT,
    bakim_periyodu_gun INTEGER CHECK (bakim_periyodu_gun > 0),
    kapasite INTEGER CHECK (kapasite > 0),
    tek_acik_is INTEGER NOT NULL DEFAULT 1,
    CONSTRAINT ck_makine_tur_alanlari CHECK (
        (makine_turu = 'PRES' AND pres_turu IS NOT NULL AND tonaj IS NOT NULL AND cnc_turu IS NULL) OR
        (makine_turu = 'CNC'  AND cnc_turu  IS NOT NULL AND pres_turu IS NULL AND tonaj IS NULL))
);
CREATE TABLE TblKalip (id INTEGER PRIMARY KEY AUTOINCREMENT, referans_id TEXT NOT NULL UNIQUE,
    pres_tonaji INTEGER CHECK (pres_tonaji > 0));
CREATE TABLE TblKalipPres (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kalip_id INTEGER NOT NULL REFERENCES TblKalip(id),
    pres_id INTEGER NOT NULL REFERENCES TblMakine(id),
    parca_saniye REAL CHECK (parca_saniye > 0),
    CONSTRAINT uq_kalip_pres UNIQUE (kalip_id, pres_id)
);
CREATE TABLE TblKalipTakili (
    kalip_id INTEGER PRIMARY KEY,
    pres_id INTEGER NOT NULL,
    takilma_zamani TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    CONSTRAINT uq_takili_pres UNIQUE (pres_id),
    CONSTRAINT fk_takili_kalippres FOREIGN KEY (kalip_id, pres_id)
        REFERENCES TblKalipPres(kalip_id, pres_id)
);
CREATE TABLE TblIsci (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ad TEXT NOT NULL,
    operator_turu TEXT NOT NULL CHECK (operator_turu IN ('PRES','CNC','KALITE_KONTROL','AMBAR','KALIP_USTASI','KALIP_BAKIM_ONARIM','MAKINE_BAKIM_ONARIM','DIGER')),
    usta_mi INTEGER NOT NULL DEFAULT 0,
    aktif INTEGER NOT NULL DEFAULT 1,
    SicilNo TEXT NOT NULL UNIQUE,
    CONSTRAINT ck_isci_sicil CHECK (SicilNo NOT GLOB '*[^0-9]*' AND length(SicilNo) <= 5)
);
CREATE TABLE TblIsciPres (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    isci_id INTEGER NOT NULL REFERENCES TblIsci(id),
    pres_id INTEGER NOT NULL REFERENCES TblMakine(id),
    CONSTRAINT uq_isci_pres UNIQUE (isci_id, pres_id)
);
CREATE TABLE TblVardiya (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sistem TEXT NOT NULL CHECK (sistem IN ('3_VARDIYA','2_VARDIYA')),
    sira INTEGER NOT NULL, baslangic TEXT NOT NULL, bitis TEXT NOT NULL,
    CONSTRAINT uq_vardiya_sira UNIQUE (sistem, sira)
);
CREATE TABLE TblVardiyaAtama (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tarih TEXT NOT NULL,
    vardiya_id INTEGER NOT NULL REFERENCES TblVardiya(id),
    isci_id INTEGER NOT NULL REFERENCES TblIsci(id),
    pres_id INTEGER REFERENCES TblMakine(id),
    cnc_id INTEGER REFERENCES TblMakine(id),
    CONSTRAINT uq_atama_isci UNIQUE (tarih, vardiya_id, isci_id),
    CONSTRAINT ck_atama_makine CHECK ((pres_id IS NOT NULL AND cnc_id IS NULL) OR (pres_id IS NULL AND cnc_id IS NOT NULL))
);
CREATE TABLE TblMusteri (id INTEGER PRIMARY KEY AUTOINCREMENT, ad TEXT NOT NULL);
CREATE TABLE TblParca (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kalip_id INTEGER REFERENCES TblKalip(id),
    cnc_id INTEGER REFERENCES TblMakine(id),
    kod TEXT NOT NULL UNIQUE, ad TEXT,
    parca_saniye REAL CHECK (parca_saniye > 0),
    CONSTRAINT ck_parca_uretim CHECK ((kalip_id IS NOT NULL AND cnc_id IS NULL) OR (kalip_id IS NULL AND cnc_id IS NOT NULL))
);
CREATE TABLE TblSiparis (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    siparis_no TEXT,
    musteri_id INTEGER NOT NULL REFERENCES TblMusteri(id),
    parca_id INTEGER NOT NULL REFERENCES TblParca(id),
    miktar INTEGER NOT NULL CHECK (miktar > 0),
    siparis_tarihi TEXT NOT NULL DEFAULT (date('now')),
    teslim_tarihi TEXT
);
CREATE TABLE TblKullanici (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kullanici_adi TEXT NOT NULL UNIQUE, ad_soyad TEXT NOT NULL, sifre_ozeti TEXT NOT NULL,
    rol TEXT NOT NULL CHECK (rol IN ('AMIR','MUDUR')), aktif INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE TblIsciVardiyaKayit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sicil_no TEXT NOT NULL REFERENCES TblIsci(SicilNo),
    vardiya_tarih TEXT NOT NULL, giris_zamani TEXT NOT NULL, kapanis_zamani TEXT,
    makine_kodu TEXT NOT NULL REFERENCES TblMakine(makine_kodu),
    parca_kodu TEXT REFERENCES TblParca(kod),
    adet INTEGER NOT NULL DEFAULT 0 CHECK (adet >= 0),
    vardiya_basi_olcum INTEGER NOT NULL DEFAULT 0 CHECK (vardiya_basi_olcum >= 0),
    ara_olcum INTEGER NOT NULL DEFAULT 0 CHECK (ara_olcum >= 0),
    kalipci_mudahelesi INTEGER NOT NULL DEFAULT 0 CHECK (kalipci_mudahelesi >= 0),
    transfer_kol_ayari INTEGER NOT NULL DEFAULT 0 CHECK (transfer_kol_ayari >= 0),
    cift_basma_onleme INTEGER NOT NULL DEFAULT 0 CHECK (cift_basma_onleme >= 0),
    kalip_temizlik INTEGER NOT NULL DEFAULT 0 CHECK (kalip_temizlik >= 0),
    pres_arizasi INTEGER NOT NULL DEFAULT 0 CHECK (pres_arizasi >= 0),
    destacker_ayari INTEGER NOT NULL DEFAULT 0 CHECK (destacker_ayari >= 0),
    kalip_degisimi INTEGER NOT NULL DEFAULT 0 CHECK (kalip_degisimi >= 0),
    parca_kasasi_bekleme INTEGER NOT NULL DEFAULT 0 CHECK (parca_kasasi_bekleme >= 0),
    hurda_kasasi_bekleme INTEGER NOT NULL DEFAULT 0 CHECK (hurda_kasasi_bekleme >= 0),
    yanlis_basma_olcusel_ayar INTEGER NOT NULL DEFAULT 0 CHECK (yanlis_basma_olcusel_ayar >= 0),
    diger_durus INTEGER NOT NULL DEFAULT 0 CHECK (diger_durus >= 0),
    diger_aciklama TEXT,
    ek_durus INTEGER NOT NULL DEFAULT 0 CHECK (ek_durus >= 0),
    toplam_durus INTEGER GENERATED ALWAYS AS (
        vardiya_basi_olcum + ara_olcum + kalipci_mudahelesi + transfer_kol_ayari +
        cift_basma_onleme + kalip_temizlik + pres_arizasi + destacker_ayari +
        kalip_degisimi + parca_kasasi_bekleme + hurda_kasasi_bekleme + yanlis_basma_olcusel_ayar +
        diger_durus + ek_durus) STORED,
    girilme_zamani TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    onay_durumu TEXT NOT NULL DEFAULT 'BEKLIYOR' CHECK (onay_durumu IN ('BEKLIYOR','ONAYLANDI','DUZELTILDI')),
    onaylayan_kullanici_id INTEGER REFERENCES TblKullanici(id),
    otomatik_kapandi INTEGER NOT NULL DEFAULT 0,
    CONSTRAINT ck_diger_aciklama CHECK (diger_durus = 0 OR diger_aciklama IS NOT NULL),
    CONSTRAINT ck_kapanis CHECK (kapanis_zamani IS NULL OR kapanis_zamani >= giris_zamani),
    CONSTRAINT ck_kayit_parca CHECK (kapanis_zamani IS NULL OR parca_kodu IS NOT NULL OR otomatik_kapandi = 1)
);
CREATE UNIQUE INDEX uq_isci_acik_is ON TblIsciVardiyaKayit (sicil_no) WHERE kapanis_zamani IS NULL;
CREATE INDEX ix_kayit_onay ON TblIsciVardiyaKayit (onay_durumu);
CREATE INDEX ix_kayit_parca ON TblIsciVardiyaKayit (parca_kodu);
CREATE INDEX ix_kayit_girilme ON TblIsciVardiyaKayit (girilme_zamani, id);
CREATE INDEX ix_kayit_bekleyen ON TblIsciVardiyaKayit (onay_durumu, girilme_zamani, id);
CREATE INDEX ix_siparis_musteri ON TblSiparis (musteri_id, id);
CREATE INDEX ix_siparis_parca ON TblSiparis (parca_id, id);
CREATE INDEX ix_siparis_no ON TblSiparis (siparis_no);
CREATE TABLE TblDurusSebebi (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ad TEXT NOT NULL COLLATE NOCASE,
    kaynak TEXT CHECK (kaynak IN ('ISCI','KALIP','MAKINE')),
    makine_id INTEGER REFERENCES TblMakine(id), kalip_id INTEGER REFERENCES TblKalip(id),
    aktif INTEGER NOT NULL DEFAULT 1, sutun TEXT,
    CONSTRAINT ck_sebep_kaynak CHECK (kaynak IS NOT NULL OR (sutun IS NOT NULL AND sutun = 'diger_durus'))
);
INSERT INTO TblDurusSebebi (ad, kaynak, sutun) VALUES
    ('Vardiya başı ölçüm', 'ISCI', 'vardiya_basi_olcum'),
    ('Ara ölçüm', 'ISCI', 'ara_olcum'),
    ('Kalıpçı müdahalesi', 'KALIP', 'kalipci_mudahelesi'),
    ('Transfer kol ayarı', 'MAKINE', 'transfer_kol_ayari'),
    ('Çift basma önleme', 'MAKINE', 'cift_basma_onleme'),
    ('Kalıp temizlik', 'KALIP', 'kalip_temizlik'),
    ('Pres arızası', 'MAKINE', 'pres_arizasi'),
    ('Destacker ayarı', 'MAKINE', 'destacker_ayari'),
    ('Kalıp değişimi', 'KALIP', 'kalip_degisimi'),
    ('Parça kasası bekleme', 'ISCI', 'parca_kasasi_bekleme'),
    ('Hurda kasası bekleme', 'ISCI', 'hurda_kasasi_bekleme'),
    ('Yanlış basma / ölçüsel ayar', 'ISCI', 'yanlis_basma_olcusel_ayar'),
    ('Diğer', NULL, 'diger_durus');
CREATE TABLE TblKayitDurus (
    kayit_id INTEGER NOT NULL REFERENCES TblIsciVardiyaKayit(id), sebep_id INTEGER NOT NULL REFERENCES TblDurusSebebi(id),
    dakika INTEGER NOT NULL CHECK (dakika BETWEEN 1 AND 660), PRIMARY KEY (kayit_id, sebep_id)
);
CREATE TABLE TblSunucuSurumu (
    id INTEGER PRIMARY KEY CHECK (id = 1), surum TEXT NOT NULL,
    zaman TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE TblKapaliOturum (anahtar TEXT PRIMARY KEY, bitis INTEGER NOT NULL);
CREATE TABLE TblIslemKaydi (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    zaman TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    kullanici_id INTEGER REFERENCES TblKullanici(id),
    sicil_no TEXT, tablo TEXT NOT NULL, kayit_id INTEGER NOT NULL,
    islem TEXT NOT NULL CHECK (islem IN ('EKLE','DUZELT','SIL','ONAYLA')),
    eski_deger TEXT, yeni_deger TEXT
);

-- SQL Server'daki iki sütunlu FK + trigger kurallarının karşılığı
CREATE TRIGGER t_kalippres BEFORE INSERT ON TblKalipPres
WHEN (SELECT makine_turu FROM TblMakine WHERE id = NEW.pres_id) <> 'PRES'
BEGIN SELECT RAISE(ABORT, 'fk_kalippres_pres'); END;

CREATE TRIGGER t_iscipres_m BEFORE INSERT ON TblIsciPres
WHEN (SELECT makine_turu FROM TblMakine WHERE id = NEW.pres_id) <> 'PRES'
BEGIN SELECT RAISE(ABORT, 'fk_iscipres_pres'); END;
CREATE TRIGGER t_iscipres_i BEFORE INSERT ON TblIsciPres
WHEN (SELECT operator_turu FROM TblIsci WHERE id = NEW.isci_id) <> 'PRES'
BEGIN SELECT RAISE(ABORT, 'Pres yetkisi sadece PRES operatörüne verilebilir.'); END;

CREATE TRIGGER t_atama_p BEFORE INSERT ON TblVardiyaAtama
WHEN NEW.pres_id IS NOT NULL AND (SELECT makine_turu FROM TblMakine WHERE id = NEW.pres_id) <> 'PRES'
BEGIN SELECT RAISE(ABORT, 'fk_atama_pres'); END;
CREATE TRIGGER t_atama_c BEFORE INSERT ON TblVardiyaAtama
WHEN NEW.cnc_id IS NOT NULL AND (SELECT makine_turu FROM TblMakine WHERE id = NEW.cnc_id) <> 'CNC'
BEGIN SELECT RAISE(ABORT, 'fk_atama_cnc'); END;
CREATE TRIGGER t_atama_i BEFORE INSERT ON TblVardiyaAtama
WHEN (NEW.pres_id IS NOT NULL AND (SELECT operator_turu FROM TblIsci WHERE id = NEW.isci_id) <> 'PRES')
  OR (NEW.cnc_id  IS NOT NULL AND (SELECT operator_turu FROM TblIsci WHERE id = NEW.isci_id) <> 'CNC')
BEGIN SELECT RAISE(ABORT, 'İşçinin operatör türü atanan makineyle uyuşmuyor.'); END;

CREATE TRIGGER t_parca_c BEFORE INSERT ON TblParca
WHEN NEW.cnc_id IS NOT NULL AND (SELECT makine_turu FROM TblMakine WHERE id = NEW.cnc_id) <> 'CNC'
BEGIN SELECT RAISE(ABORT, 'fk_parca_cnc'); END;

-- Aynı kurallar düzeltmede de geçerli (SQL Server'daki yabancı anahtar ve trigger'lar gibi)
CREATE TRIGGER t_kalippres_d BEFORE UPDATE ON TblKalipPres
WHEN (SELECT makine_turu FROM TblMakine WHERE id = NEW.pres_id) <> 'PRES'
BEGIN SELECT RAISE(ABORT, 'fk_kalippres_pres'); END;
CREATE TRIGGER t_iscipres_m_d BEFORE UPDATE ON TblIsciPres
WHEN (SELECT makine_turu FROM TblMakine WHERE id = NEW.pres_id) <> 'PRES'
BEGIN SELECT RAISE(ABORT, 'fk_iscipres_pres'); END;
CREATE TRIGGER t_iscipres_i_d BEFORE UPDATE ON TblIsciPres
WHEN (SELECT operator_turu FROM TblIsci WHERE id = NEW.isci_id) <> 'PRES'
BEGIN SELECT RAISE(ABORT, 'Pres yetkisi sadece PRES operatörüne verilebilir.'); END;
CREATE TRIGGER t_parca_c_d BEFORE UPDATE ON TblParca
WHEN NEW.cnc_id IS NOT NULL AND (SELECT makine_turu FROM TblMakine WHERE id = NEW.cnc_id) <> 'CNC'
BEGIN SELECT RAISE(ABORT, 'fk_parca_cnc'); END;
