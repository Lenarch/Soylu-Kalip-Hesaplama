"""Aynı dosyaları değiştiren iki programı sıraya sokar."""
import os
import time
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def dosya_kilidi(yol: Path, ne: str, bekle_sn: float = 10):
    """Kilidi işletim sistemi tutar; program yarıda kapanırsa kendiliğinden kalkar (dosyanın kendisi boş kalır)."""
    with open(yol, "a+b") as f:
        if os.name == "nt":
            import msvcrt

            def kilitle(tur):
                f.seek(0)
                msvcrt.locking(f.fileno(), tur, 1)
            al, birak = (lambda: kilitle(msvcrt.LK_NBLCK)), (lambda: kilitle(msvcrt.LK_UNLCK))
        else:
            import fcntl
            al, birak = (lambda: fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)), (lambda: fcntl.flock(f, fcntl.LOCK_UN))
        bitis = time.monotonic() + bekle_sn
        while True:
            try:
                al()
                break
            except OSError:
                if time.monotonic() > bitis:
                    raise ValueError(f"{ne} şu an başka bir pencerede değiştiriliyor. Biraz sonra yeniden dene.") from None
                time.sleep(0.05)
        try:
            yield
        finally:
            birak()
