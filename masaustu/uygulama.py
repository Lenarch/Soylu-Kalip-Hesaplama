"""Soylu Üretim – amir ve müdür masaüstü uygulaması.

Çalıştırma:  python uygulama.py
Ekranlar arayuz/ klasöründeki HTML/JS dosyalarıdır; pencereyi pywebview açar
(Windows'ta Edge WebView2 ile). Arayüz sunucuya doğrudan değil, aşağıdaki
Kopru üzerinden bağlanır: giriş anahtarı (token) Python tarafında kalır.
"""
import json
import os
import sys
from pathlib import Path

from istemci import Istemci, adres_duzelt

SURUM = "0.1.0"
VARSAYILAN_SUNUCU = "http://localhost:8000"
AYAR_DOSYASI = Path(os.environ.get("APPDATA", Path.home())) / "SoyluUretim" / "masaustu.json"


def arayuz_yolu() -> Path:
    kok = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))  # exe içinde _MEIPASS
    return kok / "arayuz" / "index.html"


def ayar_oku(dosya: Path = AYAR_DOSYASI) -> dict:
    try:
        return json.loads(dosya.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def ayar_yaz(ayar: dict, dosya: Path = AYAR_DOSYASI) -> None:
    dosya.parent.mkdir(parents=True, exist_ok=True)
    dosya.write_text(json.dumps(ayar, ensure_ascii=False, indent=2), encoding="utf-8")


class Kopru:
    """Arayüzün (JavaScript) çağırdığı işlemler. Sadece bu yöntemler dışarı açılır."""

    def __init__(self, ayar_dosyasi: Path = AYAR_DOSYASI):
        self._ayar_dosyasi = ayar_dosyasi
        self._istemci: Istemci | None = None

    def baslangic(self) -> dict:
        a = ayar_oku(self._ayar_dosyasi)
        return {"surum": SURUM, "sunucu": a.get("sunucu", VARSAYILAN_SUNUCU),
                "kullanici_adi": a.get("kullanici_adi", "")}

    def giris(self, sunucu: str, kullanici_adi: str, sifre: str) -> dict:
        sunucu = adres_duzelt(sunucu)
        if not sunucu:
            return {"durum": 400, "veri": {"hata": "Sunucu adresini yaz."}}
        istemci = Istemci(sunucu)
        y = istemci.giris(kullanici_adi, sifre)
        if y["durum"] == 200:
            self._istemci = istemci
            ayar_yaz({"sunucu": sunucu, "kullanici_adi": kullanici_adi.strip()}, self._ayar_dosyasi)
        return y

    def istek(self, yontem: str, yol: str, govde=None, parametre=None) -> dict:
        if not self._istemci:
            return {"durum": 401, "veri": {"hata": "Oturum kapalı. Yeniden giriş yap."}}
        if not isinstance(yol, str) or not yol.startswith("/") or "//" in yol:
            return {"durum": 400, "veri": {"hata": "Geçersiz adres."}}
        return self._istemci.istek(yontem, yol, govde, parametre)

    def cikis(self) -> bool:
        self._istemci = None
        return True


def main() -> None:
    import webview  # pywebview; testler bu modülü onsuz da içe aktarabilsin

    webview.create_window("Soylu Üretim Takip", str(arayuz_yolu()), js_api=Kopru(),
                          width=1280, height=820, min_size=(1000, 640))
    webview.start()


if __name__ == "__main__":
    main()
