/* Örnek veri – denemek için. Gerçek veriyi girmeden önce silinebilir.
   schema.sql'den sonra çalıştırılır. Kullanıcı (amir/müdür) hesapları
   burada yok; onları backend'deki kullanici_ekle.py ile oluştur. */

INSERT INTO TblMakine (makine_kodu, makine_turu, pres_turu, tonaj, son_bakim_tarihi, bakim_periyodu_gun) VALUES
    (N'Mk 100', 'PRES', N'Eksantrik', 160, '2026-11-20', 30),
    (N'Mk 170', 'PRES', N'Hidrolik',  250, '2026-12-01', 45);
INSERT INTO TblMakine (makine_kodu, makine_turu, cnc_turu, son_bakim_tarihi, bakim_periyodu_gun) VALUES
    (N'Mk 300', 'CNC', N'TORNA', '2026-12-05', 60);

INSERT INTO TblKalip (referans_id) VALUES (N'K-001'), (N'K-002');
INSERT INTO TblKalipPres (kalip_id, pres_id) VALUES (1, 1), (1, 2), (2, 2);
-- Şu an takılı kalıplar (bir kalıp tek makinede)
INSERT INTO TblKalipTakili (kalip_id, pres_id) VALUES (1, 1), (2, 2);

INSERT INTO TblIsci (ad, operator_turu, usta_mi, SicilNo) VALUES
    (N'Mehmet Yılmaz', 'PRES', 1, '00101'),
    (N'Burak',        'PRES', 0, '00123'),
    (N'Ahmet Demir',   'CNC',  0, '00150');
INSERT INTO TblIsciPres (isci_id, pres_id) VALUES (1, 1), (1, 2), (2, 1);

INSERT INTO TblVardiya (sistem, sira, baslangic, bitis) VALUES
    ('3_VARDIYA', 1, '07:00', '15:00'),
    ('3_VARDIYA', 2, '15:00', '23:00'),
    ('3_VARDIYA', 3, '23:00', '07:00'),
    ('2_VARDIYA', 1, '07:00', '17:00'),
    ('2_VARDIYA', 2, '17:00', '03:00');

INSERT INTO TblMusteri (ad) VALUES (N'Örnek Otomotiv');
INSERT INTO TblParca (kalip_id, kod, ad) VALUES (1, N'P-1001', N'Braket');
INSERT INTO TblParca (kalip_id, kod, ad) VALUES (2, N'P-1002', N'Bağlantı sacı');
INSERT INTO TblParca (cnc_id,   kod, ad) VALUES (3, N'C-2001', N'Mil');

INSERT INTO TblSiparis (siparis_no, musteri_id, parca_id, miktar, siparis_tarihi, teslim_tarihi) VALUES
    (N'PO-5501', 1, 1, 5000, '2026-12-10', '2026-12-24');

INSERT INTO TblVardiyaAtama (tarih, vardiya_id, isci_id, pres_id) VALUES ('2026-12-14', 1, 2, 1);
INSERT INTO TblVardiyaAtama (tarih, vardiya_id, isci_id, cnc_id)  VALUES ('2026-12-14', 1, 3, 3);

INSERT INTO TblIsciVardiyaKayit
    (sicil_no, vardiya_tarih, giris_zamani, kapanis_zamani, makine_kodu, parca_kodu, adet, ara_olcum, pres_arizasi)
VALUES ('00123', '2026-12-14', '2026-12-14 07:02:00', '2026-12-14 15:04:00', N'Mk 100', N'P-1001', 1200, 10, 25);
