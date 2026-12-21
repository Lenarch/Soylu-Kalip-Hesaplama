# Sunucu bilgisayarı kurulumu (SQL Server Express + Python API)

Tek bilgisayar, sürekli açık. SQL Server Express ve Python API aynı makinede.
İşçi tabletleri ve amir/müdür bilgisayarları yalnızca API'ye bağlanır
(`https://<sunucu-ip>:8000`, HTTPS kurulumu bölüm 7a'da). SQL Server dışarıya açılmaz.

Klasör düzeni (bu notta hep bu yollar kullanılır):

```
C:\SoyluUretim\
  backend\        API (bu projedeki backend klasörü)
  db\             SQL dosyaları
  deploy\         bu not ve betikler
  yedek\          gece yedekleri (betik oluşturur)
  gunluk\         API günlüğü (betik oluşturur)
  guncellemeler\  masaüstü uygulamasının yeni sürümleri
```

Toplam süre: yaklaşık 1–1,5 saat.

---

## 1. Bilgisayarın hazırlığı

1. **UPS:** UPS'i USB kablosuyla bilgisayara bağla, üreticinin yazılımını kur.
   "Pil %20'nin altına düşünce bilgisayarı kapat" ayarını yap.
   Yazılım yoksa: Denetim Masası → Güç Seçenekleri → Gelişmiş → Pil → Kritik pil eylemi: **Kapat**.
   Böylece elektrik uzun kesilirse SQL Server düzgün kapanır.
2. **BIOS:** "Restore on AC Power Loss" ya da "AC Back" ayarını **Power On** yap.
   Elektrik gelince bilgisayar kendiliğinden açılır.
3. **Uyku kapalı:** Ayarlar → Sistem → Güç → Ekran kapanabilir, ama **uyku: Hiçbir zaman**.
4. **Sabit IP:** Modem/ağ yöneticisinden bu bilgisayara sabit IP ver (DHCP rezervasyonu).
   Örnek: `192.168.1.50`. Tabletler hep bu adresi kullanacak.
5. **Saat:** Saat dilimi (UTC+03:00) İstanbul, "Saati otomatik ayarla" açık.
   Kayıt zamanlarını sunucu yazar; saat yanlışsa kayıtlar da yanlış olur.
6. **Windows Update:** Etkin saatler 06:00–24:00. Güncelleme yeniden başlatması gece olur,
   açılışta API kendiliğinden başlar.

## 2. Dosyaları kopyala

Bu projeden `backend`, `db`, `deploy` klasörlerini `C:\SoyluUretim\` altına kopyala.
**Kopyalama:** `backend\.venv`, `backend\demo.db`, `backend\yerel.db`, `backend\gizli_anahtar.txt`
(bunlar geliştirme bilgisayarına ait).

## 3. SQL Server Express

1. Microsoft'un sitesinden **SQL Server 2022 Express**'i indir, **Basic (Temel)** kurulumu seç.
   Örnek adı `SQLEXPRESS` olur, Windows oturumuyla bağlanılır. Kuran hesap yönetici olur.
2. **SQL Server Management Studio (SSMS)**'i kur.
3. **ODBC Driver 18 for SQL Server**'ı kur (Microsoft sitesinden, x64).
4. Express sınırı: veritabanı en fazla 10 GB. Bu uygulama için yıllarca yeter;
   SSMS'te veritabanı → Properties → Size ile ara sıra bak.

## 4. Veritabanını kur

1. SSMS'i aç, sunucu adı `localhost\SQLEXPRESS`, Windows Authentication ile bağlan.
2. File → Open → `C:\SoyluUretim\db\kurulum_sqlexpress.sql` → **Execute (F5)**.
3. En alttaki sonuç satırı: `tablo_sayisi 13`, `trigger_sayisi 2`, `ck_kayit_parca 1` olmalı.

Bu dosya tekrar çalıştırılabilir. Var olanı bozmaz, veri silmez, sadece eksikleri ekler.
Eski `schema.sql` ile kurulmuş bir veritabanında çalıştırılırsa `ck_kayit_parca` kısıtını ekler
(geçiş). Parçası boş kapanmış kayıt varsa kısıtı eklemez; kaç kayıt olduğunu yazar.

`seed.sql` (örnek veri) gerçek veritabanına **çalıştırılmaz**.

## 5. Python ve API

1. python.org'dan **Python 3.12 (64-bit)** indir. Kurulumda:
   - "Add python.exe to PATH" işaretle,
   - **Customize installation → "Install Python for all users"** işaretle
     (API, oturum açılmadan SYSTEM hesabıyla çalışacak; bu yüzden şart).
2. **Yönetici** PowerShell aç:
   ```powershell
   cd C:\SoyluUretim\backend
   py -3.12 -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   copy ayarlar.ini.ornek ayarlar.ini
   ```
   `ayarlar.ini` hazır değerlerle çalışır (`localhost\SQLEXPRESS`, `SoyluUretim`, port 8000).
3. İlk müdür hesabı:
   ```powershell
   .venv\Scripts\python kullanici_ekle.py
   ```
4. Elle bir kez dene: `deploy\sunucu_baslat.bat` dosyasını çift tıkla, tarayıcıda
   `http://localhost:8000/` aç; sicil sayfası gelmeli. Sonra pencereyi kapat.

## 6. Açılışta otomatik başlatma, gece yedeği, ağ erişimi

**Yönetici** PowerShell'de tek komut:

```powershell
powershell -ExecutionPolicy Bypass -File C:\SoyluUretim\deploy\gorevleri_kur.ps1 -KopyaKlasoru 'D:\SoyluYedek'
```

`-KopyaKlasoru`: yedeğin ikinci kopyası. Başka bir disk ya da ağ klasörü olmalı
(aynı disk bozulursa yedek de gider). İkinci disk yoksa bu kısmı yazmadan çalıştır;
sonra eklemek için komutu bu parametreyle yeniden çalıştır.

Betiğin kurduğu:

| Ne | Ayrıntı |
|---|---|
| **SoyluUretim API** görevi | Bilgisayar açılınca, kimse oturum açmasa da başlar (SYSTEM hesabı, 30 sn gecikmeli). API kapanırsa 10 sn sonra yeniden açılır. Günlük: `C:\SoyluUretim\gunluk\api.log` |
| **SoyluUretim Gece Yedegi** görevi | Her gece **02:30**. Tam yedek + doğrulama. Dosya: `C:\SoyluUretim\yedek\SoyluUretim_YYYY-AA-GG_SSDD.bak`. 30 günden eskileri siler, en yeni 7 yedek her zaman kalır. Günlük: `yedek\yedek.log` |
| **Güvenlik duvarı** | TCP 8000 sadece aynı yerel ağdan (Özel/Etki alanı ağ profili). SQL Server portu açılmaz. |
| **İzin** | SQL Server servis hesabı (`NT Service\MSSQL$SQLEXPRESS`) yedek klasörüne yazabilir. |

Saati değiştirmek için `-YedekSaati '03:15'` ekleyip yeniden çalıştır.

## 7. Fabrika ağından erişim

1. Sunucunun IP'sini öğren: `ipconfig` → IPv4 adresi (ör. `192.168.1.50`).
2. Ağ profili **Özel** olmalı. Betik "Ortak (Public)" uyarısı verdiyse uyarıdaki komutu çalıştır.
3. Bir tablette tarayıcıda `http://192.168.1.50:8000/` aç → sicil sayfası gelmeli.
   Bu adresi tabletlerde ana sayfa / yer imi yap.
4. Amir/müdür masaüstü uygulamasında sunucu adresi: `http://192.168.1.50:8000`.

Açılmıyorsa sırayla:
- Sunucuda `http://localhost:8000/` açılıyor mu? Açılmıyorsa `gunluk\api.log`'a bak.
- Tablet aynı ağda mı (misafir Wi-Fi'si değil)?
- `Get-NetFirewallRule -DisplayName 'SoyluUretim API'` kuralı var mı?

## 7a. HTTPS (şifreli bağlantı) — önerilir

HTTPS olmadan şifreler ve kayıtlar ağda açık metin olarak gider; aynı Wi-Fi'deki biri okuyabilir.
Kurulum bir kez yapılır, sertifika 5 yıl geçerlidir.

1. **Yönetici** PowerShell'de sertifikayı üret (IP'yi kendi sunucunla değiştir):
   ```powershell
   cd C:\SoyluUretim\backend
   .venv\Scripts\python sertifika_olustur.py 192.168.1.50
   ```
   `backend\sertifika\` içinde üç dosya oluşur:
   - `sunucu.key`: özel anahtar. **Sunucudan dışarı çıkmaz, kimseye verilmez, yedeğe/USB'ye kopyalanmaz.**
   - `sunucu.crt`: sunucunun kullandığı sertifika.
   - `sunucu.cer`: amir/müdür bilgisayarlarına ve tabletlere yüklenecek dosya (gizli değil).
2. `backend\ayarlar.ini` → `[sunucu]` bölümüne ekle:
   ```ini
   sertifika = C:\SoyluUretim\backend\sertifika\sunucu.crt
   sertifika_anahtari = C:\SoyluUretim\backend\sertifika\sunucu.key
   ```
3. `gorevleri_kur.ps1`'i yeniden çalıştır (sertifika klasörünü sadece yöneticilere açar) ve
   bilgisayarı yeniden başlat. Sertifika dosyası bulunamazsa API açılmaz; `gunluk\api.log`'a yazar
   (yanlışlıkla şifresiz çalışmasın diye).
4. **Amir/müdür bilgisayarları:** `sunucu.cer`'i kopyala, **yönetici** PowerShell'de:
   ```powershell
   certutil -addstore -f Root C:\Yol\sunucu.cer
   ```
   Masaüstü uygulamasında sunucu adresi: `https://192.168.1.50:8000`.
5. **Tabletler:** `sunucu.cer`'i tablete at, Ayarlar → Güvenlik → *Sertifika yükle* →
   *CA sertifikası*. Sonra yer imini `https://192.168.1.50:8000/` yap.
6. Kontrol: tarayıcıda `https://192.168.1.50:8000/` kilit simgesiyle, uyarısız açılmalı.
   `http://` ile açılmaz (sunucu artık sadece HTTPS konuşur).

Sunucunun IP'si değişirse 1. adımı yeni IP ve `--yenile` ile tekrarla, 4–5. adımları yeni
`sunucu.cer` ile yap.

## 7b. Masaüstü güncellemeleri: imza zorunlu

Sunucu, **imzalı olmayan** bir güncelleme paketini dağıtmaz. Böylece `guncellemeler` klasörüne
dosya koyabilen ya da ağda araya giren biri, amir/müdür bilgisayarlarına başka bir program kurduramaz.

**Kurallar**
- İmza Ed25519 ile atılır. İmzalanan metin sürüm numarasını, dosya adını ve dosyanın SHA-256
  özetini birlikte bağlar; imza başka bir dosyaya ya da başka bir sürüme taşınamaz.
- **Özel anahtar** sadece sürümü hazırlayan bilgisayarda durur. Sunucuya, e-postaya, OneDrive'a,
  USB'ye kopyalanmaz. Kaybolursa yeni anahtar üretilir ve uygulama yeni açık anahtarla elle
  yeniden kurulur.
- **Açık anahtar** gizli değildir: sunucunun `ayarlar.ini` dosyasına ve masaüstü uygulamasının
  koduna yazılır.
- Sunucu şu durumlarda güncellemeyi vermez (503, sebebi `gunluk\api.log`'da):
  `ayarlar.ini`'de `[guncelleme] acik_anahtar` yok, `surum.json`'da imza yok, imza tutmuyor,
  dosya imzalanandan farklı ya da sürüm numarası elle değiştirilmiş.

**Bir kez: anahtar**
```powershell
cd <proje>\backend
python guncelleme_imzala.py anahtar-uret C:\GizliAnahtarlar\guncelleme_ozel.key
```
Ekrana yazılan açık anahtarı sunucuda `ayarlar.ini` → `[guncelleme]` → `acik_anahtar = ...`
satırına yaz ve bilgisayarı yeniden başlat.

**Her sürümde: imzala ve yayınla**
```powershell
python guncelleme_imzala.py imzala C:\GizliAnahtarlar\guncelleme_ozel.key dist\SoyluUretim-1.2.0-kurulum.exe 1.2.0 --notlar "Ne değişti"
```
Kurulum dosyasının yanına `surum.json` yazılır. İkisini sunucunun `C:\SoyluUretim\guncellemeler\`
klasörüne kopyala. Kontrol: `http://<sunucu>:8000/guncelleme/son` sürümü göstermeli (503 değil).

**Masaüstü güncelleyicisi için zorunlu kural (güncelleyici yazılırken uyulacak)**
1. Açık anahtar uygulamanın **içine gömülür** (kodda sabit). Sunucudan, ayar dosyasından ya da
   `/guncelleme/son` cevabından alınmaz; yoksa sunucuyu ele geçiren anahtarı da değiştirir.
2. `/guncelleme/son`'dan `surum`, `dosya`, `sha256`, `imza` alınır; dosya `/guncelleme/indir`'den
   indirilir.
3. **Kurmadan önce:** indirilen dosyanın SHA-256 özeti hesaplanır, `sha256` ile aynı olmalı; sonra
   imza gömülü açık anahtarla `backend/app/guncelleme_imza.py` içindeki `dogrula(...)` ile aynı
   biçimde doğrulanır. İkisinden biri tutmazsa dosya silinir, kurulmaz, kullanıcıya
   "Güncelleme doğrulanamadı" denir.
4. Sürüm, çalışan sürümden **büyük** değilse kurulmaz (eski, açıklı bir sürüme düşürme engeli).
5. Sunucunun kendi kontrolüne güvenilmez; istemcinin doğrulaması her zaman yapılır.

## 8. Kurulum sonrası kontrol (atlama)

1. **Yeniden başlatma:** Bilgisayarı yeniden başlat, **oturum açmadan** 1–2 dakika bekle,
   tabletten sayfayı aç. Açılıyorsa otomatik başlatma çalışıyor.
2. **Yedek:** Görev Zamanlayıcı → "SoyluUretim Gece Yedegi" → sağ tık → Çalıştır.
   `C:\SoyluUretim\yedek` içinde `.bak` dosyası ve `yedek.log`'da "Yedek alındı ve doğrulandı" satırı olmalı.
   "Son çalışma sonucu" `0x0` olmalı (`0x1` = hata; sebebi `yedek.log`'da).
3. **Elektrik (mümkünse):** UPS'in fişini çek; bilgisayar çalışmaya devam etmeli.

## 9. Yedekten geri yükleme

Sadece gerektiğinde (disk bozuldu, yanlışlıkla toplu silme vb.):

1. API'yi durdur: Görev Zamanlayıcı → "SoyluUretim API" → sağ tık → **Devre dışı bırak**,
   sonra bilgisayarı yeniden başlat.
2. SSMS'te (dosya adını kendi yedeğinle değiştir):
   ```sql
   USE master;
   RESTORE DATABASE SoyluUretim
     FROM DISK = N'C:\SoyluUretim\yedek\SoyluUretim_2026-12-16_0230.bak'
     WITH REPLACE;
   ```
3. Görevi yeniden **Etkinleştir**, sağ tık → Çalıştır.

Yedek alınan andan sonraki kayıtlar geri gelmez (en fazla 1 günlük kayıp).

## 10. Düzenli bakım

- Haftada bir: `yedek\yedek.log`'da her gece "doğrulandı" satırı var mı?
- Ayda bir: kopya klasöründe (`D:\SoyluYedek`) yeni dosyalar oluşuyor mu?
- Yeni API sürümü: `C:\SoyluUretim\backend` içindeki dosyaları yenileriyle değiştir
  (`ayarlar.ini`, `gizli_anahtar.txt`, `.venv`'e dokunma). `requirements.txt` değiştiyse
  `.venv\Scripts\python -m pip install -r requirements.txt`, sonra bilgisayarı yeniden başlat.
  Veritabanı değişikliği varsa (`db\migrations\`) API açılırken kendisi uygular.
  Önemli bir güncellemeden önce yedek görevini elle bir kez çalıştır.
- API belgesi sayfası (`/docs`) üretimde kapalıdır. Geliştirme için açmak gerekirse
  `ayarlar.ini` `[sunucu]` bölümüne `belgeler = acik` yaz; iş bitince sil.
- HTTPS sertifikası 5 yıl geçerlidir (bitiş tarihi: `sunucu.cer`'e çift tıkla). Bitmeden bölüm 7a'yı
  `--yenile` ile tekrarla.
