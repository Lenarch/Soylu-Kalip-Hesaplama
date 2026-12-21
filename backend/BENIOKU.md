# Soylu Kalıp üretim API'si

Ana bilgisayarda çalışır. Hem amir/müdür masaüstü uygulamasına veri verir
hem de işçilerin vardiya sonu kayıt sayfasını sunar.

## İlk kurulum (ana bilgisayar)

Sunucu bilgisayarına gerçek kurulum (SQL Server Express, açılışta otomatik başlatma,
fabrika ağından erişim, gece yedeği): **`deploy/SUNUCU_KURULUMU.md`**. Aşağısı kısa özet.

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
4. `ayarlar.ini.ornek` dosyasını `ayarlar.ini` olarak kopyala, gerekirse
   bağlantı satırını düzenle.
5. İlk müdür hesabını oluştur: `python kullanici_ekle.py`
6. Çalıştır:
   ```
   uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```
   - İşçi sayfası: `http://<ana-bilgisayar-ip>:8000/`
   - API belgesi (denemek için): `http://localhost:8000/docs`. Üretimde kapalıdır; açmak için
     `ayarlar.ini` `[sunucu]` bölümüne `belgeler = acik` yaz (demo.py kendiliğinden açar).
   - HTTPS: `deploy/SUNUCU_KURULUMU.md` bölüm 7a.

Açılışta otomatik başlatma ve gece yedeği: `deploy/gorevleri_kur.ps1` (bkz. `deploy/SUNUCU_KURULUMU.md`).

## Yeni tablo ya da sütun eklemek

- Veritabanı: `db/migrations/` içine `003_aciklama.sql` gibi bir sonraki
  numarayla dosya koy. API açılırken kendisi uygular, bir kez.
- Tanım tablosuysa (makine, kalıp gibi): `app/tablolar.py` içine bir `Tanim`
  ekle. Listeleme, ekleme, düzeltme, silme uç noktaları ve masaüstü formu
  kendiliğinden oluşur.
- Yeni duruş sebebi: migration ile sütunu ve `toplam_durus` formülünü
  güncelle, sonra `app/durus.py` listesine bir satır ekle. İşçi formu ve
  raporlar kendiliğinden günceller.

## Testler

```
pip install pytest httpx playwright
python -m playwright install chromium
python -m pytest
```
- `test_api.py`, `test_kurallar.py`: uç noktalar ve iş kuralları (geçici SQLite veritabanıyla).
- `test_birim.py`: SQL Server hata metinlerinin çevirisi, SQL Server ekleme yolu (sahte bağlantıyla),
  migration ayrıştırma, şifre/token, alan doğrulama.
- `test_kurulum.py`: kurulum SQL'i schema.sql ile aynı mı, GO kuralları, PowerShell betikleri, yedek temizleme.
- `test_tarayici.py`: işçi sayfası gerçek tarayıcıda (toplam duruş, parça süzme, Enter, çift tıklama,
  sayfa boyutu). Playwright yoksa atlanır.
- SQL Server'daki kısıt ve trigger'lar `db/kontrol.sql` ile denenir.
