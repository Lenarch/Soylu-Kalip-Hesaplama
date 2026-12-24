# Soylu Üretim Takip

Kalıp atölyesi için üretim takip sistemi: işçi sayfası (tablet), amir / müdür masaüstü uygulaması ve bunların
arkasındaki sunucu. Makine iş yükü, pres hızına göre süre hesabı, simülasyon, siparişler, duruş sebepleri ve raporlar.

- `backend/` – sunucu (FastAPI) ve işçi sayfası
- `masaustu/` – masaüstü uygulaması (pywebview)
- `db/` – SQL Server şeması, kurulum betiği, örnek veri

## Denemek

```
cd backend
pip install -r requirements.txt
python demo.py
```

Örnek veriyle açılır (`mudur` / `demo123`), gerçek veritabanına dokunmaz. Masaüstü: `masaustu/BENIOKU.md`.

## Önemli

Bu depodaki sürüm **geliştirme ve deneme içindir**. Bağlantı şifrelenmez; sunucu bu yüzden varsayılan olarak yalnız
kendi bilgisayarından erişilebilir (`127.0.0.1`). Fabrika ağında kullanılan kurulumun ağ güvenliği katmanı bu depoda yoktur.
Örnek verideki kişi ve firma adları uydurmadır.
