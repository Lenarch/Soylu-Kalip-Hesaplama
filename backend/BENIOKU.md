# Soylu Kalıp üretim API'si

Ana bilgisayarda çalışır. Hem amir/müdür masaüstü uygulamasına veri verir
hem de işçilerin vardiya sonu kayıt sayfasını sunar.

## İlk kurulum (ana bilgisayar)

1. SSMS ile `db/kurulum_sqlexpress.sql` çalıştır (veritabanını açar, şemayı kurar,
   eski kurulumu günceller). Deneme veritabanında ayrıca `db/seed.sql` ve
   `db/kontrol.sql`: `kontrol.sql`'de her satır "REDDEDİLDİ" olmalı.
2. Microsoft "ODBC Driver 18 for SQL Server" kurulu olmalı.
3. Python 3.11+ kur, sonra bu klasörde:
   ```
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
4. `ayarlar.ini.ornek` dosyasını `ayarlar.ini` olarak kopyala. Ayar yoksa sunucu bu bilgisayardaki
   `soylu_test` deneme veritabanına bağlanır; gerçek kurulumda `DATABASE=SoyluUretim` yaz.
   Deneme veritabanını SSMS olmadan kurmak için: `python veritabani_kur.py --ornek`
5. İlk müdür hesabını oluştur: `python kullanici_ekle.py`
6. Çalıştır: `python sunucu.py`
   - İşçi sayfası: `http://127.0.0.1:8000/`
   - API belgesi (`/docs`) kapalıdır; açmak için `ayarlar.ini` `[sunucu]` bölümüne `belgeler = acik` yaz.
   - Sunucu varsayılan olarak yalnız bu bilgisayardan erişilebilir. `adres` ayarıyla ağa açılabilir, ama bağlantı
     şifrelenmez: şifreler ağda açık gider. Ağa açmadan önce önüne HTTPS sağlayan bir katman koy.

## Yeni tablo ya da sütun eklemek

- Veritabanı: `db/migrations/` içine `003_aciklama.sql` gibi bir sonraki
  numarayla dosya koy. API açılırken kendisi uygular, bir kez.
- Tanım tablosuysa (makine, kalıp gibi): `app/tablolar.py` içine bir `Tanim`
  ekle. Listeleme, ekleme, düzeltme, silme uç noktaları ve masaüstü formu
  kendiliğinden oluşur.
- Yeni duruş sebebi: kod gerekmez. Vardiya amiri ya da müdür masaüstündeki
  "Duruş sebepleri" ekranından ekler; kaynağını (işçi, kalıp, makine) ve
  istenirse makineyi / kalıbı seçer. İşçi formu ve rapor kendiliğinden günceller.

## Testler

```
pip install pytest httpx playwright
python -m playwright install chromium
python -m pytest
```
- Testler varsayılan olarak geçici SQLite dosyasıyla çalışır. SQL Server Express'e karşı:
  `set SOYLU_TEST_DB=soylu_test` yazıp aynı komutu çalıştır. **O veritabanındaki her şey silinir**; bu yüzden
  adı `soylu_test` ile başlamayan veritabanı kabul edilmez.
- `test_api.py`, `test_kurallar.py`, `test_kararlar.py`: uç noktalar ve iş kuralları.
- `test_birim.py`: SQL Server hata metinlerinin çevirisi, SQL Server ekleme yolu (sahte bağlantıyla),
  migration ayrıştırma, şifre/token, alan doğrulama.
- `test_kurulum.py`: kurulum SQL'i schema.sql ile aynı mı, GO kuralları.
- `test_tarayici.py`: işçi sayfası gerçek tarayıcıda (toplam duruş, parça süzme, Enter, çift tıklama,
  sayfa boyutu). Playwright yoksa atlanır.
- SQL Server'daki kısıt ve trigger'lar `db/kontrol.sql` ile denenir.
