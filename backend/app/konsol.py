"""Komut satırı araçlarının ekran çıktısı."""
import sys


def hazirla() -> None:
    """Çıktı dosyaya yönlendirilince Windows eski kodlamayı kullanır; orada olmayan bir harf aracı yarıda kesmesin."""
    for akis in (sys.stdout, sys.stderr):
        if hasattr(akis, "reconfigure"):
            akis.reconfigure(errors="replace")
