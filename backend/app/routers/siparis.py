"""Sipariş tekrarla: mevcut bir siparişi aynı müşteriyle, yeni teslim tarihiyle yeniden açar.

Bir sipariş = aynı sipariş no ve müşteriyi taşıyan satırlar (her satır bir parça + adet; TblSiparis).
POST /siparis/tekrarla  {kaynak_idler, siparis_no, teslim_tarihi, satirlar: [{parca_id, miktar}]}
  - Müşteri kaynaktan alınır, değiştirilemez. Parça / adet kullanıcının onayladığı hâliyle yazılır
    (arayüz kaynak satırları hazır getirir; kullanıcı değiştirebilir, satır ekleyip çıkarabilir).
  - Teslim tarihi zorunlu, bugünden önce olamaz. Sipariş tarihi bugündür.
  - Yeni sipariş no zorunlu ve kullanılmamış olmalı (yoksa satırlar başka bir siparişe karışır).
  - Hepsi tek işlemde yazılır; her satır işlem kaydına EKLE olarak geçer (kaynak sipariş bilgisiyle).
"""
import datetime as dt
import json
import re

from fastapi import APIRouter, Body, Depends, Query

from .. import islem_kaydi
from ..db import Islem, DB
from ..guvenlik import AMIR_MUDUR, rol
from ..hatalar import VeriHatasi, sql_uzunluk
from ..tablolar import TANIMLAR, arama_anahtari, gizli_temizle

r = APIRouter(prefix="/siparis", tags=["Siparişler"])
stok_r = APIRouter(prefix="/stok", tags=["Stok"], dependencies=[Depends(AMIR_MUDUR)])
YAZAR = rol(*TANIMLAR["siparis"].yazabilen)
EN_COK_SATIR = 50
EN_COK_MIKTAR = 10_000_000


def _tamsayi(v, etiket: str) -> int:
    if isinstance(v, bool) or not isinstance(v, (int, str)):
        raise VeriHatasi(f"{etiket} tam sayı olmalı.")
    try:
        return int(str(v).strip())
    except ValueError:
        raise VeriHatasi(f"{etiket} tam sayı olmalı.") from None


def _eslesen_idler(db: Islem, tablo: str, sutunlar: str, aranan: str) -> str:
    """Adı/kodu arananı içeren kayıtların id'leri (JSON). Türkçe harf duyarsız karşılaştırma Python'da yapılır."""
    return json.dumps([x["id"] for x in db.sorgu(f"SELECT id, {sutunlar} FROM {tablo}")
                       if any(aranan in arama_anahtari(v) for a, v in x.items() if a != "id")])


_HARFLER = {"a": "aAâÂ", "c": "cCçÇ", "g": "gGğĞ", "i": "iIıİîÎ", "o": "oOöÖ", "s": "sSşŞ", "u": "uUüÜûÛ"}


def _benzer(db: Islem, metin: str) -> tuple[str, str]:
    """siparis_no içinde geçen metin (büyük/küçük harf duyarsız); %, _ ve [ düz karakter sayılır.
    SQL Server'da ikili karşılaştırma + harf kümesi kullanılır ("sp" → [sSşŞ][pP]): dil kurallı karşılaştırma
    bir milyon siparişte aramayı 5 saniyeye çıkarıyordu."""
    if db.lehce == "sqlite":
        kacis = re.sub(r"([%_\[~])", r"~\1", metin)
        return "s.siparis_no LIKE ? ESCAPE '~'", f"%{kacis}%"
    parcalar = []
    for c in metin:
        kucuk = arama_anahtari(c)
        if c in "%_[~":
            parcalar.append("~" + c)
        elif len(kucuk) == 1 and kucuk.isalpha():
            parcalar.append(f"[{_HARFLER.get(kucuk, kucuk + kucuk.upper())}]")
        else:
            parcalar.append(c)
    return "s.siparis_no COLLATE Latin1_General_BIN2 LIKE ? ESCAPE '~'", f"%{''.join(parcalar)}%"


@r.get("/liste")
def liste(ara: str = Query("", max_length=100), once: int | None = Query(None, ge=1),
          adet: int = Query(50, ge=1, le=200), _: dict = Depends(AMIR_MUDUR), db: Islem = DB):
    """Siparişler, en yeni girilen önce, parti parti (kaydırdıkça: once = önceki cevabın `sonraki` değeri).
    Arama: sipariş no, müşteri ya da parça (kod/ad). Bir siparişin bütün satırları birlikte gelir; sipariş
    iki partiye bölünmez (sıradaki yeri, eşleşen satırlarının en büyük id'sidir)."""
    aranan = arama_anahtari(ara)
    liste_sql = db.id_listesi()
    if aranan:
        no_sql, no_p = _benzer(db, gizli_temizle(ara))
        musteri = _eslesen_idler(db, "TblMusteri", "ad", aranan)
        parca = _eslesen_idler(db, "TblParca", "kod, ad", aranan)
        # Eşleşen müşteri / parça yoksa koşulu hiç yazılmaz (boş listeyi her satırda denemek aramayı yavaşlatır).
        uyar = [(no_sql, [no_p])]
        if musteri != "[]":
            alt, alt_p = db.gecici_idler("ara_musteri", musteri)
            uyar.append((f"s.musteri_id IN ({alt})", alt_p))
        if parca != "[]":
            alt, alt_p = db.gecici_idler("ara_parca", parca)
            uyar.append((f"s.parca_id IN ({alt})", alt_p))
        sonraki_uyar = f" AND ({' OR '.join(k.replace('s.parca_id', 'x.parca_id') for k, _p in uyar)})"
        sonraki_p = [x for _k, v in uyar for x in v]
    else:
        uyar, sonraki_uyar, sonraki_p = [(None, [])], "", []
    # Her eşleşme türü ayrı aranır (kendi indeksiyle) ve birleştirilir; tek sorguda OR bir milyon satırı taratıyordu.
    sira = db.sinir("ORDER BY s.id DESC", adet + 1)
    dallar, p = [], []
    for k, v in uyar:
        kosul = [k] if k else []
        p += v
        if once:
            kosul.append("s.id < ?")
            p.append(once)
        kosul.append("NOT EXISTS (SELECT 1 FROM TblSiparis x WHERE x.siparis_no = s.siparis_no "
                     f"AND x.musteri_id = s.musteri_id AND x.id > s.id{sonraki_uyar})")
        p += sonraki_p
        dallar.append(f"SELECT * FROM (SELECT s.id, s.siparis_no, s.musteri_id FROM TblSiparis s "
                      f"WHERE {' AND '.join(kosul)} {sira}) d{len(dallar)}")
    baslar = db.sorgu(f"SELECT s.id, s.siparis_no, s.musteri_id FROM ({' UNION '.join(dallar)}) s {sira}"
                      + (" OPTION (RECOMPILE)" if db.lehce == "mssql" else ""), p)
    devami, baslar = len(baslar) > adet, baslar[:adet]
    if not baslar:
        return {"siparisler": [], "sonraki": None, "devami": False}
    idler = json.dumps([b["id"] for b in baslar])
    satirlar = db.sorgu(
        "SELECT t.*, m.ad AS musteri, p.kod AS parca_id_ad FROM ("
        "SELECT s.id, s.siparis_no, s.musteri_id, s.parca_id, s.miktar, s.siparis_tarihi, s.teslim_tarihi FROM TblSiparis b "
        "JOIN TblSiparis s ON s.siparis_no = b.siparis_no AND s.musteri_id = b.musteri_id "
        f"WHERE b.id IN ({liste_sql}) UNION "
        "SELECT s.id, s.siparis_no, s.musteri_id, s.parca_id, s.miktar, s.siparis_tarihi, s.teslim_tarihi FROM TblSiparis s "
        f"WHERE s.id IN ({liste_sql})) t "
        "JOIN TblMusteri m ON m.id = t.musteri_id JOIN TblParca p ON p.id = t.parca_id ORDER BY t.id", [idler, idler])
    anahtar = lambda s: f"{s['siparis_no']}|{s['musteri_id']}" if s["siparis_no"] else f"id:{s['id']}"  # noqa: E731
    gruplar = {anahtar(b): None for b in baslar}
    for s in satirlar:
        g = gruplar.get(anahtar(s))
        if g is None:
            g = gruplar[anahtar(s)] = {"anahtar": anahtar(s), "no": s["siparis_no"], "musteri_id": s["musteri_id"],
                                       "musteri": s["musteri"], "siparis_tarihi": s["siparis_tarihi"],
                                       "teslim_tarihi": s["teslim_tarihi"], "satirlar": []}
        g["satirlar"].append({a: s[a] for a in ("id", "parca_id", "parca_id_ad", "miktar")})
    return {"siparisler": list(gruplar.values()), "sonraki": baslar[-1]["id"], "devami": devami}


@r.get("/yeni-no")
def yeni_no(eski: str = Query("", max_length=30), _: dict = Depends(AMIR_MUDUR), db: Islem = DB):
    """Tekrarlanan sipariş için kullanılmamış numara önerisi: PO-5501 → PO-5501-T1, -T2 …"""
    kok = re.sub(r"-T\d+$", "", eski.strip()) or f"SP-{dt.date.today():%Y%m%d}"
    for n in range(1, 1000):
        aday = f"{kok[:30 - len(f'-T{n}')]}-T{n}"
        if not db.tek("SELECT id FROM TblSiparis WHERE siparis_no = ?", [aday]):
            return {"no": aday}
    return {"no": ""}


@stok_r.get("")
def stok(ara: str = Query("", max_length=100), sonra: str = Query("", max_length=100),
         adet: int = Query(50, ge=1, le=200), db: Islem = DB):
    """Parça parça üretilen − sipariş edilen, koda göre sıralı, parti parti (sonra = son gelen kod).
    Sevkiyat ve sayım bilgisi henüz tutulmadığı için bu, depodaki sayılmış stok değildir."""
    kosul, p = ["p.kod > ?"], [sonra]
    aranan = arama_anahtari(ara)
    if aranan:
        kosul.append(f"p.id IN ({db.id_listesi()})")
        p.append(_eslesen_idler(db, "TblParca", "kod, ad", aranan))
    satirlar = db.sorgu(
        "SELECT p.id, p.kod, p.ad, "
        "COALESCE((SELECT SUM(CAST(k.adet AS BIGINT)) FROM TblIsciVardiyaKayit k WHERE k.parca_kodu = p.kod "
        "AND k.kapanis_zamani IS NOT NULL), 0) AS uretilen, "
        "COALESCE((SELECT SUM(CAST(s.miktar AS BIGINT)) FROM TblSiparis s WHERE s.parca_id = p.id), 0) AS siparis "
        f"FROM TblParca p WHERE {' AND '.join(kosul)} " + db.sinir("ORDER BY p.kod", adet + 1), p)
    return {"satirlar": [{**s, "fark": s["uretilen"] - s["siparis"]} for s in satirlar[:adet]], "devami": len(satirlar) > adet}


@r.post("/tekrarla", status_code=201)
def tekrarla(v: dict = Body(...), k: dict = Depends(YAZAR), db: Islem = DB):
    idler = v.get("kaynak_idler")
    if not isinstance(idler, list) or not idler or len(idler) > EN_COK_SATIR:
        raise VeriHatasi("Tekrarlanacak siparişi seç.")
    idler = sorted({_tamsayi(i, "Sipariş satırı") for i in idler})
    kaynak = db.sorgu(f"SELECT id, siparis_no, musteri_id FROM TblSiparis WHERE id IN ({', '.join('?' for _ in idler)})", idler)
    if len(kaynak) != len(idler):
        raise VeriHatasi("Tekrarlanacak sipariş bulunamadı.", 404)
    musteriler = {s["musteri_id"] for s in kaynak}
    if len(musteriler) != 1:
        raise VeriHatasi("Seçilen satırlar aynı müşterinin olmalı.")
    musteri_id = musteriler.pop()

    tarih = v.get("teslim_tarihi")
    if not tarih:
        raise VeriHatasi("Teslim tarihi zorunlu.")
    try:
        teslim = dt.date.fromisoformat(str(tarih))
    except ValueError:
        raise VeriHatasi("Teslim tarihi geçersiz (YYYY-AA-GG).") from None
    bugun = dt.date.today()
    if teslim < bugun:
        raise VeriHatasi("Teslim tarihi bugünden önce olamaz.")

    no = gizli_temizle(v.get("siparis_no") or "")
    if not no:
        raise VeriHatasi("Yeni sipariş no zorunlu.")
    if sql_uzunluk(no) > 30:
        raise VeriHatasi("Sipariş no en çok 30 karakter olabilir.")
    # Aynı numarayla aynı anda iki tekrar gelirse ikisi de "kullanılmamış" görmesin: ikincisi ilkinin bitmesini bekler.
    db.sira("siparis_no")
    if db.tek("SELECT id FROM TblSiparis WHERE siparis_no = ?", [no]):
        raise VeriHatasi(f"{no} numaralı sipariş zaten var. Başka bir numara yaz.", 409)

    satirlar = v.get("satirlar")
    if not isinstance(satirlar, list) or not satirlar:
        raise VeriHatasi("En az bir parça satırı olmalı.")
    if len(satirlar) > EN_COK_SATIR:
        raise VeriHatasi(f"En çok {EN_COK_SATIR} satır olabilir.")
    temiz, gorulen = [], set()
    for i, s in enumerate(satirlar, 1):
        if not isinstance(s, dict):
            raise VeriHatasi(f"{i}. satır geçersiz.")
        parca_id = _tamsayi(s.get("parca_id"), f"{i}. satırın parçası")
        miktar = _tamsayi(s.get("miktar"), f"{i}. satırın adedi")
        if not 0 < miktar <= EN_COK_MIKTAR:
            raise VeriHatasi(f"{i}. satırın adedi 1 ile 10.000.000 arasında olmalı.")
        parca = db.tek("SELECT id, kod FROM TblParca WHERE id = ?", [parca_id])
        if not parca:
            raise VeriHatasi(f"{i}. satırın parçası bulunamadı.")
        if parca_id in gorulen:
            raise VeriHatasi(f"{parca['kod']} iki satırda var; adetleri tek satırda topla.")
        gorulen.add(parca_id)
        temiz.append({"siparis_no": no, "musteri_id": musteri_id, "parca_id": parca_id, "miktar": miktar,
                      "siparis_tarihi": bugun.isoformat(), "teslim_tarihi": teslim.isoformat()})

    kaynak_no = kaynak[0]["siparis_no"]
    yeni_idler = []
    for satir in temiz:
        yeni_id = db.ekle("TblSiparis", satir)
        islem_kaydi.yaz(db, "TblSiparis", yeni_id, "EKLE",
                        yeni={**satir, "tekrar_kaynagi": {"siparis_no": kaynak_no, "idler": idler}}, kullanici_id=k["id"])
        yeni_idler.append(yeni_id)
    return db.sorgu(
        "SELECT s.id, s.siparis_no, s.musteri_id, s.parca_id, s.miktar, s.siparis_tarihi, s.teslim_tarihi, "
        "m.ad AS musteri_id_ad, p.kod AS parca_id_ad FROM TblSiparis s "
        "JOIN TblMusteri m ON m.id = s.musteri_id JOIN TblParca p ON p.id = s.parca_id "
        f"WHERE s.id IN ({', '.join('?' for _ in yeni_idler)}) ORDER BY s.id", yeni_idler)
