# Soylu Üretim Takip – amir ve müdür masaüstü uygulaması

Fabrikadaki sunucuya (Python API) bağlanır; veritabanına doğrudan bağlanmaz.
Ekranlar tasarım önizlemesine göre yapılır (amir ve müdür ekranları önizlemesi).

## Çalıştırma (geliştirme)

```
pip install -r requirements.txt
python uygulama.py
```

Denemek için önce `backend\demo_baslat.bat` ile demo sunucusunu aç; giriş ekranında
sunucu `localhost:8000`, kullanıcı `amir` ya da `mudur`, şifre `demo123`.

Sunucu adresi ve son kullanıcı adı `%APPDATA%\SoyluUretim\masaustu.json` dosyasında
hatırlanır. Şifre saklanmaz. Giriş anahtarı (token) sadece Python tarafında tutulur.

## Yapı

- `uygulama.py` – pencereyi açar (pywebview, Windows'ta Edge WebView2). `Kopru` sınıfı arayüzün
  çağırdığı işlemleri sunar: `baslangic`, `giris`, `istek`, `cikis`.
- `istemci.py` – sunucuyla konuşan HTTP istemcisi (ek paket gerektirmez).
- `arayuz/` – ekranlar (HTML, CSS, JS). Yetkiler sunucudan gelir: bir tanımı kimin
  değiştirebileceği `/meta`'daki `yazabilen` alanından okunur.

## Ekranlar

Sol menü her ekranda sabit durur; sayfa aşağı kaydırılsa da görünür. Ekran değişince sayfa baştan açılır.

| Ekran | Durum |
|---|---|
| Giriş | hazır |
| Bugün (açık işler, unutulan iş uyarısı, çalışan usta 2'den azsa uyarı, son kapananlar, boştaki makineler, onay bekleyenler, bakım) | hazır, 60 sn'de bir yenilenir |
| Makine tanımları (ekle, düzenle, sil, birden fazla işçi ayarı, arama) | hazır |
| İş kayıtları (durum süzgeci, tarih aralığı, arama, ayrıntı + değişiklik geçmişi, düzeltme, unutulan işi kapatma; amir ve müdür tek tek ya da toplu onaylar) | hazır |
| Makine iş yükü (her makine için ayrı tablo: bastığı parça referansları; ay seçimi, Haftalık / Aylık görünüm, haftalık ve aylık doluluk, makineye atlama). Kaynak: kapanmış iş kayıtları; saat = kapanış − giriş; makinenin kapasitesi haftalık saat; hafta, perşembesinin düştüğü aya sayılır | hazır |
| Makineler (atama), Kalıp, Parça, Çalışanlar, Siparişler ve stok, Raporlar | sırada |

## Testler

```
pip install pytest playwright uvicorn fastapi jinja2 python-multipart
python -m pytest tests
```

Testler gerçek API'yi geçici bir SQLite veritabanıyla açar; ekranları Chromium'da,
pywebview köprüsünü taklit ederek dener.

## Otomatik güncelleme (henüz yazılmadı)

Güncelleyici yazılırken zorunlu kural: paket, **uygulamanın içine gömülü açık anahtarla** imzası
doğrulanmadan ve SHA-256 özeti tutmadan **kurulmaz**; sürüm çalışandan büyük olmalı.
Ayrıntı ve imzalama aracı: `deploy/SUNUCU_KURULUMU.md` bölüm 7b, `backend/guncelleme_imzala.py`,
doğrulama biçimi `backend/app/guncelleme_imza.py`.
