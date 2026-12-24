"""Sunucuyla (Python API) konuşan küçük HTTP istemcisi. Ek paket gerektirmez.

Her istek {"durum": <HTTP kodu>, "veri": <JSON>} döndürür. Sunucuya ulaşılamazsa
durum 0 olur ve veri {"hata": "..."} içerir; arayüz bunu kullanıcıya gösterir.
"""
import http.client
import json
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request


def adres_duzelt(sunucu: str) -> str:
    """'192.168.1.50:8000' -> 'http://192.168.1.50:8000'. Yazılan https:// adresi olduğu gibi kalır."""
    sunucu = (sunucu or "").strip().rstrip("/")
    sema, ayrac, ad = sunucu.partition("://")
    if not ayrac:
        sema, ad = "http", sunucu
    ad = re.split(r"[/\\?#]", ad, maxsplit=1)[0]       # tarayıcıdan kopyalanan "…:8765/form" da geçerli
    if not ad or sema.lower() not in ("http", "https"):
        return sunucu
    return f"{sema.lower()}://{ad}"


class _YonlendirmeYok(urllib.request.HTTPRedirectHandler):
    """Sunucumuz hiç yönlendirme yapmaz; izlenseydi giriş anahtarı başka bir adrese gidebilirdi."""
    def redirect_request(self, *a, **k):
        return None




class Istemci:
    def __init__(self, sunucu: str, zaman_asimi: float = 30):
        self._acici = urllib.request.build_opener(_YonlendirmeYok())
        self.sunucu = adres_duzelt(sunucu)
        self.zaman_asimi = zaman_asimi
        self.token: str | None = None

    def istek(self, yontem: str, yol: str, govde=None, parametre: dict | None = None) -> dict:
        url = self.sunucu + yol
        if parametre:
            temiz = {k: v for k, v in parametre.items() if v not in (None, "")}
            if temiz:
                url += ("&" if "?" in url else "?") + urllib.parse.urlencode(temiz)
        basliklar = {"Accept": "application/json"}
        veri = None
        if govde is not None:
            veri = json.dumps(govde).encode("utf-8")
            basliklar["Content-Type"] = "application/json"
        try:
            if self.token:
                basliklar["Authorization"] = f"Bearer {self.token}"
            istek = urllib.request.Request(url, data=veri, headers=basliklar, method=yontem.upper())
            with self._acici.open(istek, timeout=self.zaman_asimi) as yanit:
                ham = yanit.read()
                if yanit.status != 204 and not _json_mu(ham):   # ağ geçidi sayfası, yanlış adres…
                    return _ulasilamadi(f"Bu adresteki sunucu beklenmeyen bir cevap verdi ({self.sunucu}). "
                                        "Sunucu adresini kontrol et.")
                return {"durum": yanit.status, "veri": _json(ham), **_saat(yanit.headers)}
        except urllib.error.HTTPError as e:
            try:
                icerik = _json(e.read())
            except (OSError, http.client.HTTPException):
                icerik = None
            if not isinstance(icerik, dict) or "hata" not in icerik:
                icerik = {"hata": f"Sunucu hatası ({e.code})."}
            return {"durum": e.code, "veri": icerik, **_saat(e.headers)}
        except urllib.error.URLError as e:      # istek hiç gönderilemedi
            if isinstance(e.reason, ssl.SSLError):
                return _ulasilamadi(f"Sunucuyla güvenli bağlantı kurulamadı ({self.sunucu}). Sunucu HTTPS ile çalışmıyor olabilir.")
            return _ulasilamadi(f"Sunucuya bağlanılamadı ({self.sunucu}). {e.reason}")
        except (OSError, http.client.IncompleteRead, http.client.BadStatusLine) as e:
            # İstek gitti, cevap gelmedi ya da yarıda kesildi: kayıt yapılmış olabilir.
            uyari = "" if yontem.upper() == "GET" else \
                " İşlem yapılmış olabilir; yeniden denemeden önce listeyi yenileyip kontrol et."
            return _ulasilamadi(f"Sunucudan cevap alınamadı ({self.sunucu}).{uyari}")
        except (ValueError, http.client.HTTPException):
            return _ulasilamadi(f"Sunucu adresi geçersiz ({self.sunucu}). Örnek: 192.168.1.50:8000")

    def giris(self, kullanici_adi: str, sifre: str) -> dict:
        self.token = None
        y = self.istek("POST", "/oturum/giris", {"kullanici_adi": kullanici_adi, "sifre": sifre})
        if y["durum"] == 200 and not (isinstance(y["veri"], dict) and y["veri"].get("token")):
            return _ulasilamadi(f"Bu adresteki sunucu beklenmeyen bir cevap verdi ({self.sunucu}). Sunucu adresini kontrol et.")
        if y["durum"] == 200:
            self.token = y["veri"]["token"]
            y["veri"] = {k: v for k, v in y["veri"].items() if k != "token"}  # token arayüze gitmez
        return y

    def cikis(self) -> None:
        """Giriş anahtarını sunucuda da iptal eder. Sunucuya ulaşılamazsa en geç 12 saatte kendiliğinden biter."""
        if self.token:
            self.zaman_asimi = 3
            self.istek("POST", "/oturum/cikis")
            self.token = None


def _saat(basliklar) -> dict:
    """Sunucunun saati: arayüz bu bilgisayarın saatine güvenmez. Eski sunucu göndermez."""
    saat = basliklar.get("X-Sunucu-Saati") if basliklar else None
    return {"saat": saat} if saat else {}


def _ulasilamadi(mesaj: str) -> dict:
    return {"durum": 0, "veri": {"hata": mesaj}}


def _json_mu(ham: bytes) -> bool:
    try:
        json.loads(ham.decode("utf-8"))
        return True
    except ValueError:
        return False


def _json(ham: bytes):
    if not ham:
        return None
    try:
        return json.loads(ham.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
