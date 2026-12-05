# Soylu Makine – Pres Kapasite Hesaplama (proje notları, Claude için)

Bu dosya, Cowork'teki önceki konuşmanın devamıdır. Claude her oturumda bunu okur.

**Oturum başında mutlaka PROJE_HAFIZASI.md'yi de oku** (ayrıntılı geçmiş, kararların nedenleri, kullanıcının
verisi, simülasyon açıklaması). Ardından ilgili kodu oku; tahmin etme.

## Çalışma kuralları (kullanıcı Berkay'ın isteği – kesinlikle uy)
- Türkçe konuş. Kısa ve anlaşılır anlat, adım adım ilerle, her değişikliği göster ("seni görebileyim").
- Sadece istenen işi yap; istenmeyen düzeltme/özellik ekleme. Belirsizse önce sor.
- Excel şablonlarına (plan Excel'i ve REFERANS PRES sütun adları/düzeni) bağlı kal; yeni yapı dayatma.
- Kullanıcının Excel dosyalarını ve kapasite.db'yi kendiliğinden değiştirme / silme. Gerekirse önce sor.
- Veri gizliliği: *.db, *.xlsx/xls, kapasite_ayarlari.json, hata_kaydi.txt GitHub'a gitmez (.gitignore hazır). Depo Private.
- Commit/push sadece kullanıcı isteyince.

## Ne yapıyor
Plan Excel'lerindeki haftalık sipariş adetlerini (REFERANS × W hafta) REFERANS PRES'teki operasyon saniyeleriyle
birleştirip pres (makine) bazında saat / kapasite / doluluk hesaplar; darboğaz simülasyonu yapar.
- Saat = adet × ÜRETİM SANİYE ÷ 3600, operasyonun "Üretim presi"ne yazılır.
- Kapasite HAFTALIK saat (varsayılan 105); ay kapasitesi = haftalık × o ayın planda hafta sayısı.
- ISO hafta; hafta_yili (Aralık W1 → yıl+1, Ocak W52/53 → yıl−1).
- Backlog ay ay saklanır; seçili dönemin ilk ayınınki kullanılır; toplam/doluluğa dahil değil.
- Fazla stok (stok > backlog): Güncel Backlog 0, artan stok aynı ürünün siparişlerinden tarih sırasıyla düşülür.

## Dosyalar
- app.py – CustomTkinter arayüz (sekmeler: Makine Yükü, Grafik, Simülasyon, Kapasite, Eşleşmeyenler, Aktarımlar;
  ayrı pencereler: Operasyonlar, Siparişler, Excel'den Aktar).
- capacity_engine.py – CapacityEngine: load_from_db, calculate_workload / _row_hours, apply_capacity,
  job_list, job_targets, simulate_plan (iş bazında senaryo), simulate_transfer (eski, kullanılmıyor), export_to_excel.
- excel_aktar.py – plan Excel'i okuma (başlık satırı "REFERANS", üstünde ay başlığı, W\d+ haftalar), REFERANS PRES okuma,
  defusedxml koruması, .xls (xlrd).
- veritabani.py – SQLite şema v3: aktarimlar, siparisler, backlog, operasyonlar, urunler; görünümler gecerli_aktarimlar /
  gecerli_siparisler / gecerli_backlog. Yükleme modları 'yerine' / 'ekle'; geri alma; elle düzenleme; oturum işaret dosyası.
- build_exe.bat – PyInstaller tek exe (dist\KapasiteHesaplama.exe), simge soylu_kapasite.ico.
- KULLANIM.txt, VERITABANI.txt – kullanıcı belgeleri. HATA_RAPORU.txt – hata listesi (git dışı).

## Çalıştırma
- `python app.py` (Python 3.10+, `pip install -r requirements.txt`). Exe: build_exe.bat.

## Son durum (30 Ekim 2026)
- Kapasite (Claude Code, 27 Ekim): vardiya/gün × vardiya saati × gün/hafta, makine ve hafta bazında (CapacityPlan);
  ayrıntı DEBUG_RAPORU.md.
- SETUP SÜRESİ eklendi (Cowork, 30 Ekim): operasyonlar.setup_dk (dakika, şema v4). Siparişi olan her hafta 1 setup
  (_row_hours: {w}_Setup, SETUP_SAAT, URETIM_SAAT, SETUP_SAYISI; {w}_Saat setup DAHİL). Operasyonlar penceresi + OpDialog'da
  girilir; Excel'de setup sütunu yoksa Excel'den Al mevcut setup'ları korur. Simülasyonda miktar 'Saat' = üretim saati;
  kısmi aktarımda iki makinede de setup (ek setup özet satırında). Setup 0 iken sonuçlar eskisiyle aynı (9.914,1).

## Önceki durum (15 Ekim 2026)
- Simülasyon sekmesi yeniden yapıldı: makine seç → işler listelenir → iş seç, hedef = işin tanımlı alternatifleri,
  miktar Saat / % / Adet → Listeye Ekle; çoklu aktarım senaryosu; sonuç otomatik (grafik + Toplam/Aylık/Haftalık tablo,
  yeni taşan hafta uyarısı); Excel raporunda Simülasyon + Simülasyon_Senaryo sayfaları.
  Motor 60 rastgele senaryoda doğrulandı; arayüz gerçek Windows'ta HENÜZ denenmedi → kullanıcı deneyince geri bildirim bekleniyor.
- Hatalar: K1, K2, Y1, Y2, O1–O6, N1–N7 düzeltildi. Açık (düşük): D1–D8 (HATA_RAPORU.txt), Makine Yükü tablosunda dar sütunlar.
- Veri sorunları (kullanıcı düzeltecek): pres adları M171 / MK0170 / MK; REFERANS PRES'te 15 boş pres, 1 boş saniye;
  kod farkları (1025246C↔10125246C, 170666CI↔170666C, SB 0156↔SB 156); ~70 eşleşmeyen ürün;
  REF3/REF4/REF5 MK066'nın ~750 saatini oluşturuyor ve alternatifleri yok (yer tutucu olabilir).
- Örnek kontrol değeri: test planında 3 ay (Ağustos–Ekim 2026) toplam saat 9.914,1.
