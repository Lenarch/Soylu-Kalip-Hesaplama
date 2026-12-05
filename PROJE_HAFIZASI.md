# PROJE HAFIZASI – Pres Kapasite Uygulaması

Bu dosya Cowork'teki uzun konuşmanın ayrıntılı özetidir: ne yapıldı, NEDEN öyle yapıldı, kullanıcının verisi
neye benziyor, kullanıcıya ne anlatıldı. Kodla birlikte okununca kaldığımız yerden devam edilebilir.
(Kısa kurallar ve dosya listesi: CLAUDE.md. Hata listesi: HATA_RAPORU.txt.)

---------------------------------------------------------------------------------------------------
## 1. Kullanıcı ve çalışma şekli
- Berkay, Soylu Kalıp / Soylu Makine'de çalışıyor. Programcı değil ama kodu görmek ve anlamak istiyor.
- Türkçe, samimi ("dostum") konuşuyor. Kısa, adım adım açıklama ister; her adımı görmek ister.
- Önemli geri bildirimleri (tekrarlanmamalı):
  - "Bunların hepsini bana bırakmanı isteyecektim niye kendin yapıyorsun" → Kendi dosyalarını / klasörünü
    kendisi yönetmek istiyor. Excel'lerine, veritabanına izinsiz dokunma, yerleştirme işini ona bırak.
  - "Sadece istediğim numaralı sorunları düzelt" → Liste verip numarayla seçtirmek iyi çalışıyor
    (önce bul + numaralı listele + önem sırasına diz → o seçer → sırayla düzelt).
  - "Excel tablosu şablonlarımıza bağlı kalalım" → Ayrı makine listesi gibi yeni tablolar/yapılar dayatma;
    plan Excel'i ve REFERANS PRES'in sütun adları esas.
  - Belirsiz kalınca sor; ama soru sayısını az tut, seçenekli sor.
- Kullanıcı bilgisayarı: Windows, kullanıcı adı MONSTER, klasör C:\Users\MONSTER\OneDrive\Masaüstü\hesap
  (kaynak + dist\KapasiteHesaplama.exe). Masaüstü OneDrive'da → veritabanı OneDrive'da olabilir (uyarı var).

## 2. Kullanıcının verileri
- Plan Excel'i: "Kopya Soylu Kalıp bakiye1808 xls.xlsx" (ayrıca "- YEDEK.xlsx", "- EKİM TEST.xlsx").
  - Asıl sayfa: "Diğer müşteriler DAHİL". Ayrıca "valeo bursa" vb. müşteri sayfaları var.
  - Düzen: başlık satırında "REFERANS"; bir üst satırda ay başlığı ("2026 AĞUSTOS", birleşik hücre);
    sütunlar: Firma | REFERANS | ... | Backlog | Güncel Backlog | Saat | W34 | Saat | W35 | ... | Stok Durumu.
    Aylar YANA doğru uzar (her ay kendi hafta blokları). Alt satırlarda farklı düzende bloklar olabilir
    (Valeo Brezilya, Hindistan…): orada "Backlog" boş, "Güncel Backlog" dolu → backlog = güncel + stok kabul edildi.
  - Yinelenen başlıklar var ("Saat", "TOPLAM") → okurken .1/.2 ile benzersizleştiriliyor (eskiden boş tablo hatası).
  - Test için Ekim 2026 rastgele siparişleri eklendi (doğru yer: sağa, sayfanın düzenine uygun; ilk denemeler
    yanlış yere – aşağıya / AW sütununa – eklenmişti, kullanıcı kızmıştı).
- REFERANS PRES.xlsx, sayfa "Uyum Operasyon Bazlı Saniyeler": BİTMİŞ ÜRÜN KODU, OPERASYON STOK KODU,
  BASILDIĞI PRES TONAJI, Üretim presi, alternatif 1–4, ÜRETİM SANİYE (~512 operasyon). Uygulamada
  "Operasyonlar" penceresine bir kez "Excel'den Al" ile alınır, sonra uygulamada yönetilir.
- Kontrol değerleri (Ağustos–Ekim 2026, test verisi): toplam 9.914,1 saat; MK066 1.473,2 saat, kapasite
  105 × 11 hafta = 1.155 saat → %127,6.

## 3. Tarihçe (kronolojik)
1. Kullanıcının yazdığı CapacityEngine kodu incelendi; istediği 1, 5, 6 numaralı düzeltmeler yapıldı
   (kod normalize, makine adı normalize "mk 5"→"MK5" vb. – kodda "[DÜZELTME n]" yorumları).
2. Masaüstü uygulaması kuruldu (CustomTkinter, tek exe). Kapasite girişi, grafik, simülasyon, eşleşmeyenler.
3. Ekim ayı test için plana eklendi (birkaç yanlış denemeden sonra doğru sayfaya, sağa).
4. Excel yerine SQLite'a geçildi: kullanıcı "daha sağlıklı" olsun dedi. Excel'den Aktar ile plan DB'ye işleniyor,
   işlem kaydı (Aktarımlar), geri alma, yıl+ay ayrımı (2026 Ağustos ≠ 2027 Ağustos), backlog ay ay.
5. Hata taraması → K/Y/O/D listesi → kullanıcı sırayla seçti, düzeltildi. Kapasite HAFTALIK yapıldı.
6. Operasyonlar penceresi (REFERANS PRES şablonu), sonra üst çubukta düğme olarak.
7. Siparişler penceresi: iptal ve YENİ sipariş ekleme/silme ("sadece adet azaltma değil" dedi).
8. İkinci tarama N1–N7 düzeltildi. Masaüstü simgesi (soylu_kapasite.ico, logodan).
9. GitHub: depoya kod + .ico + notlar + .gitignore (Private); Release'e exe + KULLANIM.txt (+ VERITABANI.txt).
10. Simülasyon açıklandı (aşağıda), ardından kullanıcı isteğiyle serbest simülasyon ekranı yapıldı (15 Ekim).

## 4. Önemli tasarım kararları ve nedenleri
- Saat = adet × ÜRETİM SANİYE ÷ 3600; operasyonun ana "Üretim presi"ne yazılır. Bir ürünün birden çok
  operasyonu varsa her operasyon kendi presine yük bindirir.
- Kapasite haftalık girilir (kullanıcı haftalık görmek istedi); ay kapasitesi = haftalık × o ayın planda
  bulunan hafta sayısı. Eski aylık ayarlar 52/12'ye bölünerek çevrilir.
- Backlog toplam saate / doluluğa DAHİL DEĞİL, ayrı sütun (gecikmiş iş; çift sayım olmasın).
- Fazla stok (stok > backlog): Güncel Backlog 0; artan stok aynı ürünün siparişlerinden tarih sırasıyla düşülür
  ("Stoktan karşılanan (saat)"). Bu yüzden bazı işlerin saati 0 görünür (ör. 530957T).
- Yükleme modları: 'yerine' (aynı ayın tam dosyası, öncekilerin yerine geçer) / 'ekle' (başka müşterinin dosyası;
  aynı ürün+firma+yıl+hafta için en yeni yükleme geçerli, toplanmaz; 0 sıfırlar). Hiçbir şey silinmez;
  geçerlilik SQL görünümleriyle (gecerli_*) belirlenir.
- Elle sipariş düzenleme = ay başına mod='ekle' bir "Elle düzenleme" aktarımı → geri alınabilir, iz kalır.
- Firma adları Türkçe büyük harf + tek boşlukla normalize (N1 hatası: aynı sipariş iki kez sayılıyordu).
- Ürün kodu: 12345.0 → "12345", büyük harf.
- ISO hafta; Aralık'taki W1 → sonraki yıl, Ocak'taki W52/53 → önceki yıl (hafta_yili).
- Güvenlik: defusedxml (zararlı xlsx), SQLite başlık kontrolü, ağ/OneDrive uyarısı, "kullanimda" işaret dosyası
  (aynı DB iki bilgisayarda açıksa uyarı).

## 5. Simülasyon
### Eski hali ve kullanıcının kafasını karıştıran şey
Eski ekran: makine + "alternatif 1..4" sütunu + % kaydırıcı. MK066 → alternatif 1, %100 yapınca sadece 7,5 saat
düşüyordu. Kullanıcıya anlatılan:
- %100 = "alternatif 1'i tanımlı işlerin %100'ü", makinenin tüm yükü değil. MK066'da 13 işin sadece 4'ünde alt.1 var.
- MK066'nın ~750+ saati REF3/REF4/REF5'ten (haftada ~15.000 adet × 12 sn) ve bunların alternatifi YOK.
- MK172'ye gidecek iş 530957T: 1.000 adet sipariş, 4.000 fazla stok → saati 0 → MK172 değişmiyor, grafikte yok.
- Doluluk hâlâ ~%127 çünkü kapasite 1.155 saat.
### Yeni hali (15 Ekim) – kullanıcının seçimleri
- İş (ürün × operasyon) bazında; miktar Saat / % / Adet (hangisini isterse); hedef SADECE işin tanımlı
  alternatifleri; birden çok aktarım liste halinde tek senaryo.
- Uygulama: CapacityEngine.job_list(makine, aylar) → işler (SATIR = merged_df index, TOPLAM_ADET stok düşülmüş,
  TOPLAM_SAAT); job_targets(iş) → tanımlı alternatifler (tekrarsız, ana pres hariç);
  simulate_plan([{row, target, ratio}], aylar) → işin tüm adet sütunları (haftalar + backlog + stok) ratio ile
  bölünür, pay hedef prese yazılır, aynı saniye. Stok mahsubu doğrusal olduğu için saatler tam orantılı bölünür.
- Senaryo PAY (ratio) olarak saklanır; ay seçimi değişince saat/adet karşılığı yeniden hesaplanır.
  Verileri Yükle senaryoyu sıfırlar (SATIR numaraları değişebilir).
- app.py: _build_sim_tab, _update_sim_info, _show_jobs, _on_job_select, _amount_ratio, _update_amount_hint,
  _add_transfer, _transfers_view, _run_simulation(force) → gerekirse _recalculate (o da _simulate_now çağırır),
  _simulate_now, _sim_summary_text (yeni taşan haftalar uyarısı), _sim_view_df (Toplam/Aylık/Haftalık).
  summary_key / sim_key: "önce" değerleri ile simülasyonun aynı ay + kapasiteyle yapıldığını garanti eder.
- Doğrulama: 60 rastgele senaryoda (çoklu hedef, bölünmüş işler) her makinenin farkı beklenenle birebir,
  toplam saat korunuyor. Arayüz gerçek Windows'ta henüz denenmedi.

## 5b. Setup süresi (30 Ekim, Cowork)
- Kullanıcı: "her sipariş için setup süresi" istedi. Seçimleri: operasyon bazında (Operasyonlar'da tek tek de girilebilsin),
  siparişi olan her hafta 1 kez, birim dakika. İkinci giriş fikrinden vazgeçti.
- Karar: aynı hafta birden çok firma = 1 setup (plan ürün bazında birleşik). Backlog'a setup yok.
  Kısmi simülasyon aktarımında iki makinede de setup (gerçekte kalıp iki yere bağlanır) → toplam saat artar.
- REFERANS PRES'te setup sütunu YOK; başlık "SETUP SÜRESİ" / "SETUP SÜRESİ (DK)" / "SETUP" eklenirse okunur.
- Test: setup 0 → 9.914,1 (değişmedi); her operasyona 45 dk → 2.137 setup = 1.602,8 saat; tam aktarımda toplam korunur,
  %50 aktarımda ek setup = işin setup saati.

## 6. Açık işler
- Kullanıcı yeni simülasyon ekranını deneyecek → düzen/boyut geri bildirimi.
- D1–D8 (HATA_RAPORU.txt), Makine Yükü tablosunda dar sütunlar – kullanıcı isterse.
- Veri sorunları (kullanıcı kendisi düzeltecek, bilgi verildi): pres adları M171 / MK0170 / MK; REFERANS PRES'te
  15 boş pres, 1 boş saniye; kod farkları 1025246C↔10125246C, 170666CI↔170666C, SB 0156↔SB 156; ~70 eşleşmeyen ürün;
  3 işte alternatif 1 = ana pres (MK002, MK020, MK078); REF3/4/5 yer tutucu olabilir.
- Kullanıcı her sürümde build_exe.bat ile exe'yi yeniden oluşturmalı ve GitHub'ı güncellemeli.

## 7. Test notları (Cowork ortamında yapılanlar)
- Bulut ortamında tkinter yoktu; arayüz, tkinter/customtkinter'ı taklit eden "Dummy" sınıflarıyla test edildi
  (pencere açılmadan fonksiyonlar çağrıldı). Motor testleri gerçek veriyle (plan + REFERANS PRES → geçici DB).
- Kullanıcının bilgisayarında artık gerçek pencereyle denenebilir: `python app.py`.
