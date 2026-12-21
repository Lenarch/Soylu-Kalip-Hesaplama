"""Sunucuyla (Python API) konuşan küçük HTTP istemcisi. Ek paket gerektirmez.

Her istek {"durum": <HTTP kodu>, "veri": <JSON>} döndürür. Sunucuya ulaşılamazsa
durum 0 olur ve veri {"hata": "..."} içerir; arayüz bunu kullanıcıya gösterir.
"""
import json
import urllib.error
import urllib.parse
import urllib.request


def adres_duzelt(sunucu: str) -> str:
    """'192.168.1.50:8000' -> 'http://192.168.1.50:8000'"""
    sunucu = (sunucu or "").strip().rstrip("/")
    if sunucu and not sunucu.startswith(("http://", "https://")):
        sunucu = "http://" + sunucu
    return sunucu


class Istemci:
    def __init__(self, sunucu: str, zaman_asimi: float = 15):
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
        if self.token:
            basliklar["Authorization"] = f"Bearer {self.token}"
        istek = urllib.request.Request(url, data=veri, headers=basliklar, method=yontem.upper())
        try:
            with urllib.request.urlopen(istek, timeout=self.zaman_asimi) as yanit:
                return {"durum": yanit.status, "veri": _json(yanit.read())}
        except urllib.error.HTTPError as e:
            icerik = _json(e.read())
            if not isinstance(icerik, dict) or "hata" not in icerik:
                icerik = {"hata": f"Sunucu hatası ({e.code})."}
            return {"durum": e.code, "veri": icerik}
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            sebep = getattr(e, "reason", e)
            return {"durum": 0, "veri": {"hata": f"Sunucuya bağlanılamadı ({self.sunucu}). {sebep}"}}

    def giris(self, kullanici_adi: str, sifre: str) -> dict:
        self.token = None
        y = self.istek("POST", "/oturum/giris", {"kullanici_adi": kullanici_adi, "sifre": sifre})
        if y["durum"] == 200:
            self.token = y["veri"]["token"]
            y["veri"] = {k: v for k, v in y["veri"].items() if k != "token"}  # token arayüze gitmez
        return y


def _json(ham: bytes):
    if not ham:
        return None
    try:
        return json.loads(ham.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
