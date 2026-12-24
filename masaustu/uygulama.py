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

SURUM = "0.3.0"
# localhost değil: Windows önce ::1 adresini dener, sunucu orada dinlemediği için her istek 2 saniye beklerdi
VARSAYILAN_SUNUCU = "http://127.0.0.1:8000"
# SOYLU_MASAUSTU_AYAR: tek tıkla demo (backend/demo_paket.py) masaüstünü kendi ayar dosyasıyla açar; gerçek ayara dokunulmaz.
AYAR_DOSYASI = Path(os.environ.get("SOYLU_MASAUSTU_AYAR") or Path(os.environ.get("APPDATA", Path.home())) / "SoyluUretim" / "masaustu.json")


def arayuz_yolu() -> Path:
    kok = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))  # exe içinde _MEIPASS
    return kok / "arayuz" / "index.html"


def ayar_oku(dosya: Path = AYAR_DOSYASI) -> dict:
    try:
        ayar = json.loads(dosya.read_text(encoding="utf-8-sig"))     # -sig: Not Defteri'yle kaydedilmiş olabilir
    except (OSError, ValueError):
        return {}
    return {a: d for a, d in ayar.items() if isinstance(d, str)} if isinstance(ayar, dict) else {}


def ayar_yaz(ayar: dict, dosya: Path = AYAR_DOSYASI) -> None:
    dosya.parent.mkdir(parents=True, exist_ok=True)
    gecici = dosya.with_suffix(".yeni")      # yazarken kesilirse eski dosya durur
    with open(gecici, "w", encoding="utf-8") as f:
        f.write(json.dumps(ayar, ensure_ascii=False, indent=2))
        f.flush()
        os.fsync(f.fileno())
    os.replace(gecici, dosya)


class Kopru:
    """Arayüzün (JavaScript) çağırdığı işlemler. Sadece bu yöntemler dışarı açılır."""

    def __init__(self, ayar_dosyasi: Path = AYAR_DOSYASI):
        self._ayar_dosyasi = ayar_dosyasi
        self._istemci: Istemci | None = None

    def baslangic(self) -> dict:
        a = ayar_oku(self._ayar_dosyasi)
        return {"surum": SURUM, "sunucu": adres_duzelt(a.get("sunucu") or VARSAYILAN_SUNUCU),
                "kullanici_adi": a.get("kullanici_adi", "")}

    def giris(self, sunucu: str, kullanici_adi: str, sifre: str) -> dict:
        sunucu = adres_duzelt(sunucu)
        if not sunucu:
            return {"durum": 400, "veri": {"hata": "Sunucu adresini yaz."}}
        istemci = Istemci(sunucu)
        y = istemci.giris(kullanici_adi, sifre)
        if y["durum"] == 200:
            self._istemci = istemci
            try:
                ayar_yaz({"sunucu": sunucu, "kullanici_adi": kullanici_adi.strip()}, self._ayar_dosyasi)
            except OSError:
                pass        # dosya kilitli ya da disk dolu: adres bu kez hatırlanmaz, giriş yine yapılır
        return y

    def istek(self, yontem: str, yol: str, govde=None, parametre=None) -> dict:
        if not self._istemci:
            return {"durum": 401, "veri": {"hata": "Oturum kapalı. Yeniden giriş yap."}}
        if not isinstance(yol, str) or not yol.startswith("/") or "//" in yol:
            return {"durum": 400, "veri": {"hata": "Geçersiz adres."}}
        return self._istemci.istek(yontem, yol, govde, parametre)

    def bekleyen_izle(self, bilinen: int) -> dict:
        """Onay bekleyen iş sayısı `bilinen`den farklı olunca (en geç 20 saniyede) sunucudan cevap döner.
        pywebview her çağrıyı ayrı iş parçacığında çalıştırır; beklerken ekran donmaz."""
        return self.istek("GET", "/kayitlar/bekleyen-izle", parametre={"bilinen": int(bilinen), "sure": 20})

    def cikis(self) -> bool:
        istemci, self._istemci = self._istemci, None
        if istemci:
            istemci.cikis()
        return True


def main() -> None:
    import webview  # pywebview; testler bu modülü onsuz da içe aktarabilsin

    webview.create_window("Soylu Üretim Takip", str(arayuz_yolu()), js_api=Kopru(),
                          width=1280, height=820, min_size=(1000, 640))
    webview.start()


if __name__ == "__main__":
    main()
