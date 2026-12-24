import json

from .db import Islem


def yaz(db: Islem, tablo: str, kayit_id: int, islem: str, eski: dict | None = None,
        yeni: dict | None = None, kullanici_id: int | None = None, sicil_no: str | None = None) -> None:
    db.ekle("TblIslemKaydi", {
        "kullanici_id": kullanici_id,
        "sicil_no": sicil_no,
        "tablo": tablo,
        "kayit_id": kayit_id,
        "islem": islem,
        "eski_deger": json.dumps(eski, ensure_ascii=False, default=str) if eski is not None else None,
        "yeni_deger": json.dumps(yeni, ensure_ascii=False, default=str) if yeni is not None else None,
    })


def _ayni(a, b) -> bool:
    """SQL Server 0/1 sütununu False/True, ondalıklı sayıyı 100.0 döndürür; formdan 0/1 ve 100 gelir. Bunlar aynıdır."""
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    return str(a) == str(b)


def fark(eski: dict, yeni: dict) -> tuple[dict, dict]:
    """Sadece değişen alanları döndürür."""
    degisen = [k for k in yeni if not _ayni(eski.get(k), yeni[k])]
    return {k: eski.get(k) for k in degisen}, {k: yeni[k] for k in degisen}
