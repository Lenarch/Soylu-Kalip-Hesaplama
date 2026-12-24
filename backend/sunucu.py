"""Sunucuyu başlatır. Adres ve port ayarlar.ini'den okunur; varsayılan yalnız bu bilgisayardır (127.0.0.1)."""
import uvicorn

from app import config


class _Sunucu(uvicorn.Server):
    def handle_exit(self, sig, frame) -> None:
        config.KAPANIYOR = True       # yeni iş bildirimi bekleyen ekranlar kapanışı 20 saniye tutmasın
        super().handle_exit(sig, frame)


def hazirla(**ek) -> uvicorn.Server:
    return _Sunucu(uvicorn.Config("app.main:app", **{"host": config.ADRES, "port": config.PORT, **ek}))


if __name__ == "__main__":
    hazirla().run()
