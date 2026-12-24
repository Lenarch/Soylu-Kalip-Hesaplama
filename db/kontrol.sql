/* Kural kontrolü – seed.sql'den sonra çalıştır.
   Her deneme kurala aykırı; hepsinin "REDDEDİLDİ" yazması gerekir.
   "KABUL EDİLDİ" görürsen o kural çalışmıyor demektir. */

SET NOCOUNT ON;

DECLARE @testler TABLE (ad NVARCHAR(200), sql_kod NVARCHAR(MAX));
INSERT INTO @testler VALUES
 (N'Kalıp, CNC makinesine (pres alanına) bağlanamaz',
  N'INSERT INTO TblKalipPres (kalip_id, pres_id) VALUES (2, 3)'),
 (N'Bir prese aynı anda iki kalıp takılamaz',
  N'UPDATE TblKalipTakili SET pres_id = 2 WHERE kalip_id = 1'),
 (N'Pres yetkisi CNC makinesi için verilemez',
  N'INSERT INTO TblIsciPres (isci_id, pres_id) VALUES (1, 3)'),
 (N'Pres yetkisi CNC operatörüne verilemez',
  N'INSERT INTO TblIsciPres (isci_id, pres_id) VALUES (3, 2)'),
 (N'Atamada pres alanına CNC yazılamaz',
  N'INSERT INTO TblVardiyaAtama (tarih, vardiya_id, isci_id, pres_id) VALUES (''2026-12-15'', 1, 2, 3)'),
 (N'Atamada CNC alanına pres yazılamaz',
  N'INSERT INTO TblVardiyaAtama (tarih, vardiya_id, isci_id, cnc_id) VALUES (''2026-12-15'', 1, 3, 1)'),
 (N'CNC operatörü prese atanamaz',
  N'INSERT INTO TblVardiyaAtama (tarih, vardiya_id, isci_id, pres_id) VALUES (''2026-12-15'', 1, 3, 1)'),
 (N'İşçi aynı vardiyada iki kez atanamaz',
  N'INSERT INTO TblVardiyaAtama (tarih, vardiya_id, isci_id, pres_id) VALUES (''2026-12-14'', 1, 2, 2)'),
 (N'Parça, CNC alanında bir prese bağlanamaz',
  N'INSERT INTO TblParca (cnc_id, kod) VALUES (1, N''X-1'')'),
 (N'Pres tonajsız girilemez',
  N'INSERT INTO TblMakine (makine_kodu, makine_turu, pres_turu) VALUES (N''Mk 999'', ''PRES'', N''Eksantrik'')'),
 (N'Sicil no harf içeremez',
  N'INSERT INTO TblIsci (ad, operator_turu, SicilNo) VALUES (N''Deneme'', ''PRES'', ''12A45'')'),
 (N'Olmayan parça koduyla vardiya kaydı girilemez',
  N'INSERT INTO TblIsciVardiyaKayit (sicil_no, vardiya_tarih, giris_zamani, kapanis_zamani, makine_kodu, parca_kodu) VALUES (''00123'', ''2026-12-15'', ''2026-12-15 07:00'', ''2026-12-15 15:00'', N''Mk 100'', N''YOK-1'')'),
 (N'Duruş dakikası eksi olamaz',
  N'INSERT INTO TblIsciVardiyaKayit (sicil_no, vardiya_tarih, giris_zamani, kapanis_zamani, makine_kodu, parca_kodu, pres_arizasi) VALUES (''00123'', ''2026-12-16'', ''2026-12-16 07:00'', ''2026-12-16 15:00'', N''Mk 100'', N''P-1001'', -5)'),
 (N'Kapanış zamanı giriş zamanından önce olamaz',
  N'INSERT INTO TblIsciVardiyaKayit (sicil_no, vardiya_tarih, giris_zamani, kapanis_zamani, makine_kodu, parca_kodu) VALUES (''00123'', ''2026-12-16'', ''2026-12-16 15:00'', ''2026-12-16 07:00'', N''Mk 100'', N''P-1001'')'),
 (N'Bir işçinin aynı anda iki açık işi olamaz',
  N'INSERT INTO TblIsciVardiyaKayit (sicil_no, vardiya_tarih, giris_zamani, makine_kodu) VALUES (''00101'', ''2026-12-16'', ''2026-12-16 07:00'', N''Mk 170''), (''00101'', ''2026-12-16'', ''2026-12-16 08:00'', N''Mk 100'')'),
 (N'Diğer duruş sebebi yazılmadan girilemez',
  N'INSERT INTO TblIsciVardiyaKayit (sicil_no, vardiya_tarih, giris_zamani, kapanis_zamani, makine_kodu, parca_kodu, diger_durus) VALUES (''00123'', ''2026-12-16'', ''2026-12-16 07:00'', ''2026-12-16 15:00'', N''Mk 100'', N''P-1001'', 20)'),
 (N'Duruş sebebinin kaynağı boş olamaz',
  N'INSERT INTO TblDurusSebebi (ad) VALUES (N''Deneme'')'),
 (N'Bir duruş 660 dakikayı geçemez',
  N'INSERT INTO TblKayitDurus (kayit_id, sebep_id, dakika) VALUES (1, 1, 661)'),
 (N'Kapanan iş parçasız kaydedilemez',
  N'INSERT INTO TblIsciVardiyaKayit (sicil_no, vardiya_tarih, giris_zamani, kapanis_zamani, makine_kodu) VALUES (''00123'', ''2026-12-16'', ''2026-12-16 07:00'', ''2026-12-16 15:00'', N''Mk 100'')');

DECLARE @ad NVARCHAR(200), @kod NVARCHAR(MAX);
DECLARE c CURSOR LOCAL FAST_FORWARD FOR SELECT ad, sql_kod FROM @testler;
OPEN c;
FETCH NEXT FROM c INTO @ad, @kod;
WHILE @@FETCH_STATUS = 0
BEGIN
    BEGIN TRY
        BEGIN TRAN;
        EXEC sp_executesql @kod;
        ROLLBACK TRAN;
        PRINT N'KABUL EDİLDİ (SORUN!) : ' + @ad;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRAN;
        PRINT N'REDDEDİLDİ           : ' + @ad;
    END CATCH;
    FETCH NEXT FROM c INTO @ad, @kod;
END
CLOSE c; DEALLOCATE c;
