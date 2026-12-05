# Debug Raporu – 27 Ekim 2026

Kapsam: Adım 1 (yeni Kapasite sekmesi: vardiya × saat × gün, hafta bazında gün) + hızlandırma sonrası tüm program.
Yöntem: Gerçek pencere (Windows, Python 3.14, Tk 9.0, customtkinter 6.0, pandas 3.0) kodla çalıştırıldı.
Testlerin hepsi `kapasite.db`'nin **kopyasıyla** ve geçici ayar dosyasıyla yapıldı; asıl dosyalara dokunulmadı.

**Durum:** P1 ✓ ve P2 ✓ düzeltildi (27 Ekim, aşağıda "Yapılan düzeltmeler"). P3–P9 açık.

---

## Özet

| No | Seviye | Sorun |
|----|--------|-------|
| P1 ✓ | ORTA | Ayar dosyasında bir alan eksikse program hiç açılmıyor |
| P2 ✓ | DÜŞÜK–ORTA | Varsayılan değişince makine kutularındaki gri ipucu eski değeri gösteriyor |
| P3 | DÜŞÜK | Plandan çıkan haftaya yazılmış değer "kaydedilmemiş" sayılıyor ama ekranda bulunamıyor |
| P4 | DÜŞÜK | Geçersiz kapasite uyarısı arka arkaya 3 kez çıkıyor (eski D2 büyüdü) |
| P5 | DÜŞÜK | Veri yokken "Kaydet" → yanıltıcı "En az bir ay seçin" uyarısı |
| P6 | DÜŞÜK | Eski makineye özel kapasiteler çevrilirken küçük yuvarlama farkı |
| P7 | DÜŞÜK (hız) | Kapasite sekmesi ilk açılış ~1 sn; büyük veride hafta listesi / Siparişler penceresi ~0,5–0,7 sn |
| P8 | BİLGİ | Büyük veride pandas "PerformanceWarning" (sonuca etkisi yok) |
| P9 | BİLGİ | Tk 9 çökmesi: pencere açıldığı anda yok edilirse (kullanıcı tetikleyemez) |

---

## Ayrıntılar

### P1 [ORTA] Ayar dosyasında bir alan eksikse program hiç açılmıyor
- **Nasıl oluşur:** `kapasite_ayarlari.json` içinde `cap_default` var ama içinden bir alan eksik
  (ör. elle düzenlenip `"gun"` silinmiş, ya da dosya yarım kaydedilmiş).
- **Ne oluyor:** Program açılırken `KeyError: 'gun'` ile kapanıyor; exe'de pencere hiç gelmez.
- **Test:** `{"cap_default": {"vardiya": 3, "saat": 7}}` → açılmadı. (Dosya tamamen bozuksa sorun yok:
  o durumda varsayılanlarla açılıyor – test edildi.)
- **Neden:** `load_settings()` sadece `cap_default` hiç yoksa dolduruyor; içindeki eksik alanları tamamlamıyor.
- **Öneri:** `load_settings()` içinde eksik alanları varsayılanla tamamla (3 / 7 / 5); sayı olmayan değerleri de at.

### P2 [DÜŞÜK–ORTA] Varsayılan değişince makine kutularındaki ipucu eski kalıyor
- **Nasıl oluşur:** Kapasite'de varsayılan vardiya süresini 7 → 8 yap, Kaydet. Sonra Verileri Yükle / Excel'den Aktar.
- **Ne oluyor:** Hesap doğru (8 saat kullanılıyor) ama boş makine kutularında gri ipucu hâlâ **"7"** yazıyor → yanıltıcı.
- **Neden:** Hızlandırmada "makine listesi aynıysa kutuları yeniden kurma" yapıldı; ipucu yazısı sadece kurulurken veriliyor.
- **Öneri:** Kaydet'te (ve varsayılan değişince) kutuların ipucunu güncelle.

### P3 [DÜŞÜK] Plandan çıkan haftaya yazılmış değer görünmeden "kaydedilmemiş" sayılıyor
- **Nasıl oluşur:** MK066 → W34'e 6 yaz, kaydetme. Sonra Ağustos yüklemesini geri al (W34 plandan çıkar).
- **Ne oluyor:** Üstte "● 1 kaydedilmemiş değişiklik" yazıyor ama o kutu artık listede yok; kullanıcı bulamaz.
  (Kaydet'e basınca yine de kaydedilir – veri kaybı yok.)
- **Öneri:** Plandaki haftalarda olmayan taslakları sayma ya da uyarıda hangi makine/hafta olduğunu yaz.

### P4 [DÜŞÜK] Geçersiz kapasite uyarısı 3 kez çıkıyor (eski D2)
- **Nasıl oluşur:** Simülasyonda bir senaryo varken Kapasite'de bir kutuya "abc" yazıp Kaydet.
- **Ne oluyor:** Aynı "Geçersiz değer" penceresi 3 kez açılıyor (Kaydet + Hesapla + Simülasyon ayrı ayrı okuyor).
  Senaryo yokken 2 kez.
- **Öneri:** Uyarıyı işlem başına bir kez göster.

### P5 [DÜŞÜK] Veri yokken Kaydet → "En az bir ay seçin"
- **Nasıl oluşur:** Boş veritabanı veya bütün yüklemeler geri alınmış; Kapasite'de Kaydet.
- **Ne oluyor:** Ayarlar kaydediliyor ama ardından "Ay seçilmedi – En az bir ay seçin" uyarısı çıkıyor; seçilecek ay yok.
- **Öneri:** Hiç ay yoksa yeniden hesaplamayı sessizce atla. (Bu davranış Adım 1'den önce de vardı.)

### P6 [DÜŞÜK] Eski makineye özel kapasiteler çevrilirken yuvarlama
- **Nasıl oluşur:** Eski ayar dosyasında makineye özel haftalık değer varsa (ör. MK066 = 100).
- **Ne oluyor:** 100 ÷ (3 vardiya × 5 gün) = 6,67 saat → yeni haftalık 100,05 (0,05 saat fark).
- **Seni etkiliyor mu:** Hayır – senin ayar dosyanda makineye özel değer yoktu, sadece varsayılan 105 (tam 7 saat).
- **Öneri:** Yuvarlamayı kaldır veya bölünemiyorsa vardiya sayısını 1, süreyi haftalık/5 yap.

### P7 [DÜŞÜK – hız] Kalan yavaş noktalar
| İşlem | Bugünkü veri | Büyük veri (1 yıl, her ürün her hafta) |
|---|---|---|
| Açılış + Verileri Yükle | 0,6 sn | 1,0 sn |
| Kapasite sekmesi ilk açılış (oturumda 1 kez) | 0,9 sn | 1,2 sn |
| Hafta listesinde makine değiştirme | ~0,1 sn | 0,5 sn (63 hafta) |
| Siparişler penceresi açma | 0,1 sn | 0,7 sn |
| Hesapla / Haftalık tablo / Simülasyon | < 0,3 sn | < 0,4 sn |
| Kapasite'de tuşa basma | 0,00 sn | 0,00 sn |

Kabul edilebilir. Kökü: CustomTkinter kutuları tek tek çiziliyor. İleride gerekirse Kapasite kutuları
tek bir tablo (Treeview) bileşenine çevrilebilir.

### P8 [BİLGİ] pandas "PerformanceWarning: DataFrame is highly fragmented"
- Büyük veride `capacity_engine._row_hours` sütunları tek tek eklediği için uyarı basılıyor.
- Sonuç doğru, süre 0,4 sn; exe'de görünmez. İstenirse sütunlar toplu eklenerek susturulur.

### P9 [BİLGİ] Tk 9 "access violation" çökmesi
- Siparişler / Operasyonlar penceresi **açıldığı anda, ekrana çizilmeden** yok edilirse program tamamen kapanıyor
  (ana pencere görünürken; tekrarlanabilir).
- 50 ms sonra bile kapatınca 12 denemede hiç çökmedi → kullanıcı elle tetikleyemez; kodda da böyle bir yol yok.
- Kaynak: Tk 9.0 + customtkinter 6.0. Program kendiliğinden kapanırsa ilk şüpheli bu olmalı.

---

## Geçen testler (sorun yok)
- Bugünkü veri: toplam 9.914,1 saat, MK066 %127,6 (değişmedi).
- Eski ayar çevirisi: 105 sa/hafta → 3 × 7 × 5; tamamen bozuk ayar dosyası → varsayılanlarla açılıyor;
  çok eski aylık ayar (455/ay) → 105/hafta.
- Hafta bazında gün: 6 gün (+21 sa), 0 gün (tatil → kapasite 0), kutuyu boşaltınca varsayılana dönüş, geçersiz gün (9) reddi.
- Makine bazında vardiya (2 vardiya → 14 sa/gün, 70 sa/hafta).
- Yıl geçişi: Aralık 2026 (W52, W53) + Ocak 2027 (W1, W2) → hafta kimlikleri benzersiz, 2027-W02'ye gün ayarı doğru.
- Boş veritabanı ve bütün yüklemeler geri alınmış durumda çökme yok.
- Makine adına tıklayınca sağdaki hafta listesi o makineye geçiyor.
- Simülasyon, "Sadece aktarılabilir işler", Excel raporu (Simülasyon sayfası dahil), Siparişler / Operasyonlar
  pencereleri, Geri Al.
- Kaydedilmemiş kapasite → simülasyon rapora eski haliyle girmiyor (H1 düzeltmesi korunuyor).

## Yapılan düzeltmeler (27 Ekim)

**P1 ✓** `load_settings()` artık ayar dosyasındaki kapasite alanlarını tek tek kontrol ediyor
(`_clean_capacity_settings`): eksik / yazı / sınır dışı varsayılan → 3 vardiya × 7 saat × 5 gün; makine ve hafta
ayarlarındaki geçersiz değerler atılıyor, geçerliler korunuyor. Dosya JSON ama sözlük değilse veya eski alanlar
(`default_weekly_capacity` vb.) bozuksa da varsayılanlarla açılıyor. Sınırlar tek yerde (`CAP_LIMITS`), Kapasite
sekmesiyle aynı.
Test: 7 bozuk dosya çeşidi (alan eksik, yazı değer, sınır dışı, liste, dosya liste, eski alan bozuk, makine/hafta
çöp) → hepsinde program açıldı; geçerli değerler (ör. MK066 2026-W42 = 6 gün) korundu.

**P2 ✓** Boş makine kutularındaki gri ipucu, her değişiklikte çalışan `_mark_cap_dirty` içinde güncel varsayılana
çekiliyor (sadece değiştiyse çiziliyor → hız etkilenmedi: tuş başına 0,01 sn).
Test: varsayılan 8 kaydedilip veri yeniden yüklendi → ipucu "8".

Regresyon: Kapasite testleri, genel arayüz testi, hız ölçümü → hata yok, toplam 9.914,1.

## Hâlâ açık (önceki raporlardan)
- H3: Eşleşmeyenler tablosunda iç sütunlar ("Backlog@AĞUSTOS 2026" …).
- H4: `requirements.txt` sürümleri sabit değil (bugün: Python 3.14, pandas 3.0.6, customtkinter 6.0.0, numpy 2.5.3).
- D1, D3–D8 (HATA_RAPORU.txt). D2 → P4 olarak güncellendi.
- kapasite.db hâlâ OneDrive klasöründe (O6 riski).
