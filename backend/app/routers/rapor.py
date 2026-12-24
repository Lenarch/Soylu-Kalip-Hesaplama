"""Raporlar. Tarihler 'YYYY-MM-DD'; bas ve bit dahil."""
import datetime as dt

import re

from fastapi import APIRouter, Body, Depends, Query
from fastapi.responses import JSONResponse

from ..db import Islem, DB
from ..durus import DURUS_SUTUNLARI, KAYNAKLAR, sebepler as sebep_listesi
from ..guvenlik import AMIR_MUDUR
from ..hatalar import VeriHatasi, tarih_param
from ..tablolar import arama_anahtari, siralama_anahtari
from .. import makine_is_yuku as mi
from .. import simulasyon as sim

r = APIRouter(prefix="/rapor", tags=["Raporlar"], dependencies=[Depends(AMIR_MUDUR)])

# BIGINT: SQL Server'da INT toplamı 2,1 milyarı aşınca bütün rapor hata veriyordu (tek bir yazım hatası yeter).
_TOPLAMLAR = ", ".join(f"COALESCE(SUM(CAST({s} AS BIGINT)), 0) AS {s}" for s in DURUS_SUTUNLARI)


@r.get("/durus")
def durus(bas: str, bit: str, db: Islem = DB):
    """Her duruş sebebinin toplam dakikası: makine bazında, genel, ve kaynağa göre (işçi / kalıp / makine)."""
    bas, bit = tarih_param(bas, "Başlangıç tarihi") or "", tarih_param(bit, "Bitiş tarihi") or ""
    satirlar = db.sorgu(
        f"SELECT makine_kodu, COUNT(*) AS kayit, COALESCE(SUM(CAST(adet AS BIGINT)), 0) AS adet, {_TOPLAMLAR}, "
        "COALESCE(SUM(CAST(ek_durus AS BIGINT)), 0) AS toplam_durus FROM TblIsciVardiyaKayit "
        "WHERE vardiya_tarih BETWEEN ? AND ? GROUP BY makine_kodu", [bas, bit])
    for x in satirlar:      # toplam_durus sütunu da bu toplamdır; hızlı indekse (cs_kayit) hesaplanan sütun konamıyor
        x["toplam_durus"] += sum(x[s] for s in DURUS_SUTUNLARI)
    satirlar.sort(key=lambda x: -x["toplam_durus"])
    makine = {x["makine_kodu"].lower(): x for x in satirlar}
    liste = sebep_listesi(db)
    for s in liste:
        for x in satirlar:
            x.setdefault(s["ad"], 0)
    for d in db.sorgu("SELECT k.makine_kodu, d.sebep_id, SUM(CAST(d.dakika AS BIGINT)) AS dakika FROM TblKayitDurus d "
                      "JOIN TblIsciVardiyaKayit k ON k.id = d.kayit_id WHERE k.vardiya_tarih BETWEEN ? AND ? "
                      "GROUP BY k.makine_kodu, d.sebep_id", [bas, bit]):
        if d["makine_kodu"].lower() in makine:      # iki sorgu arasında kaydedilen ilk iş
            makine[d["makine_kodu"].lower()][f"s{d['sebep_id']}"] = d["dakika"]
    sonuc = [{"ad": s["ad"], "etiket": s["etiket"], "kaynak": s["kaynak"], "dakika": sum(x[s["ad"]] for x in satirlar)} for s in liste]
    kaynaklar = [{"kaynak": k, "etiket": e, "dakika": sum(x["dakika"] for x in sonuc if x["kaynak"] == k)}
                 for k, e in [*KAYNAKLAR.items(), (None, "Diğer (kaynağı belirsiz)")]]
    return {"makineler": satirlar, "sebepler": sorted(sonuc, key=lambda x: -x["dakika"]), "kaynaklar": kaynaklar}


@r.get("/durus-kaynak")
def durus_kaynak(bas: str, bit: str, db: Islem = DB):
    """Raporlar ekranı: duruş dakikalarının kaynağa (İşçi / Kalıp / Makine; kaynağı belirsiz ayrı) göre toplamı, her kaynağın
    sebepleri (büyükten küçüğe, sıfırlar hariç) ve makine × kaynak kırılımı. Hesap /rapor/durus ile aynıdır; yüzde verilmez."""
    b, e = tarih_param(bas, "Başlangıç tarihi"), tarih_param(bit, "Bitiş tarihi")
    if not b or not e:
        raise VeriHatasi("Başlangıç ve bitiş tarihi gerekli.")
    if b > e:
        raise VeriHatasi("Başlangıç tarihi bitişten sonra olamaz.")
    d = durus(b, e, db)
    kaynagi = {s["ad"]: s["kaynak"] or "YOK" for s in d["sebepler"]}
    kaynaklar = [{"kaynak": k["kaynak"] or "YOK", "etiket": k["etiket"], "dakika": int(k["dakika"]),
                  "sebepler": [{"ad": s["ad"], "etiket": s["etiket"], "dakika": int(s["dakika"])} for s in d["sebepler"]
                               if (s["kaynak"] or "YOK") == (k["kaynak"] or "YOK") and s["dakika"]]}
                 for k in d["kaynaklar"]]
    makineler = []
    for m in d["makineler"]:
        toplam: dict[str, int] = {k["kaynak"]: 0 for k in kaynaklar}
        for ad, k in kaynagi.items():
            toplam[k] += int(m.get(ad, 0) or 0)
        makineler.append({"makine_kodu": m["makine_kodu"], "kayit": int(m["kayit"]), "toplam": int(m["toplam_durus"]), "kaynaklar": toplam})
    return {"bas": b, "bit": e, "toplam_dakika": sum(k["dakika"] for k in kaynaklar), "kayit": sum(m["kayit"] for m in makineler),
            "kaynaklar": kaynaklar, "makineler": makineler}


@r.get("/uretim")
def uretim(bas: str, bit: str, db: Islem = DB):
    bas, bit = tarih_param(bas, "Başlangıç tarihi") or "", tarih_param(bit, "Bitiş tarihi") or ""
    return db.sorgu(
        "SELECT k.makine_kodu, k.parca_kodu, p.ad AS parca_ad, COUNT(*) AS kayit, "
        "COALESCE(SUM(CAST(k.adet AS BIGINT)), 0) AS adet, COALESCE(SUM(CAST(k.toplam_durus AS BIGINT)), 0) AS toplam_durus "
        "FROM TblIsciVardiyaKayit k LEFT JOIN TblParca p ON p.kod = k.parca_kodu "
        "WHERE k.vardiya_tarih BETWEEN ? AND ? GROUP BY k.makine_kodu, k.parca_kodu, p.ad "
        "ORDER BY k.makine_kodu, adet DESC", [bas, bit])


@r.get("/isci")
def isci(bas: str, bit: str, db: Islem = DB):
    bas, bit = tarih_param(bas, "Başlangıç tarihi") or "", tarih_param(bit, "Bitiş tarihi") or ""
    return db.sorgu(
        "SELECT k.sicil_no, i.ad, COUNT(*) AS vardiya, COALESCE(SUM(CAST(k.adet AS BIGINT)), 0) AS adet, "
        "COALESCE(SUM(CAST(k.toplam_durus AS BIGINT)), 0) AS toplam_durus "
        "FROM TblIsciVardiyaKayit k JOIN TblIsci i ON i.SicilNo = k.sicil_no "
        "WHERE k.vardiya_tarih BETWEEN ? AND ? GROUP BY k.sicil_no, i.ad ORDER BY adet DESC", [bas, bit])


EN_COK_AY = 12


def _ay(deger: str, ad: str) -> tuple[int, int]:
    m = re.fullmatch(r"(\d{4})-(\d{2})", str(deger or "").strip())
    if not m or not 1 <= int(m.group(2)) <= 12 or not 2000 <= int(m.group(1)) <= 2100:
        raise VeriHatasi(f"{ad} YYYY-AA biçiminde olmalı (ör. 2026-12).")
    return int(m.group(1)), int(m.group(2))


@r.get("/isci-aylik")
def isci_aylik(bas_ay: str, bit_ay: str, ara: str = Query("", max_length=100), db: Islem = DB):
    """İşçi bazında aylık üretim: her ay o ay KAPATILAN işlerdeki toplam parça sayısı (adet sütunu).
    Ortalama = seçilen aralıktaki toplam ÷ ay sayısı (üretimsiz aylar 0 sayılır). En çok 12 ay.
    Satırlar: aktif işçilerin hepsi + aralıkta üretimi olan pasif işçiler. Sıralama: ortalama, büyükten küçüğe."""
    (y1, a1), (y2, a2) = _ay(bas_ay, "Başlangıç ayı"), _ay(bit_ay, "Bitiş ayı")
    adet = (y2 * 12 + a2) - (y1 * 12 + a1) + 1
    if adet < 1:
        raise VeriHatasi("Başlangıç ayı bitiş ayından sonra olamaz.")
    if adet > EN_COK_AY:
        raise VeriHatasi(f"En çok {EN_COK_AY} ay seçilebilir.")
    aylar = [f"{(y1 * 12 + a1 - 1 + i) // 12:04d}-{(y1 * 12 + a1 - 1 + i) % 12 + 1:02d}" for i in range(adet)]
    sonraki = y2 * 12 + a2      # bitiş ayından sonraki ayın başı
    bit = f"{sonraki // 12:04d}-{sonraki % 12 + 1:02d}-01"
    ay_ifade = "substr(k.kapanis_zamani, 1, 7)" if db.lehce == "sqlite" else "CONVERT(CHAR(7), k.kapanis_zamani, 126)"
    uretim = db.sorgu(
        f"SELECT k.sicil_no, {ay_ifade} AS ay, COALESCE(SUM(CAST(k.adet AS BIGINT)), 0) AS parca FROM TblIsciVardiyaKayit k "
        f"WHERE k.kapanis_zamani >= ? AND k.kapanis_zamani < ? GROUP BY k.sicil_no, {ay_ifade}",
        [f"{aylar[0]}-01", bit])
    isciler = {i["SicilNo"]: i for i in db.sorgu("SELECT SicilNo, ad, aktif FROM TblIsci")}
    satirlar: dict[str, dict] = {}
    for sicil, i in isciler.items():
        if i["aktif"]:
            satirlar[sicil] = {"sicil_no": sicil, "ad": i["ad"], "aktif": True, "aylar": {}}
    for u in uretim:
        i = isciler.get(u["sicil_no"], {"ad": u["sicil_no"], "aktif": 0})
        sat = satirlar.setdefault(u["sicil_no"], {"sicil_no": u["sicil_no"], "ad": i["ad"], "aktif": bool(i["aktif"]), "aylar": {}})
        sat["aylar"][str(u["ay"])] = int(u["parca"] or 0)
    aranan = arama_anahtari(ara)
    sonuc = []
    for sat in satirlar.values():
        if aranan and aranan not in arama_anahtari(sat["ad"]) and aranan not in sat["sicil_no"]:
            continue
        sat["aylar"] = {a: sat["aylar"].get(a, 0) for a in aylar}
        sat["toplam"] = sum(sat["aylar"].values())
        sat["ortalama"] = round(sat["toplam"] / adet, 1)
        sonuc.append(sat)
    sonuc.sort(key=lambda x: (-x["ortalama"], siralama_anahtari(x["ad"])))
    return {"aylar": aylar, "satirlar": sonuc}


@r.get("/bakim")
def bakim(gun: int = 7, db: Islem = DB):
    """Bakımı geçmiş ya da önümüzdeki `gun` gün içinde gelen makineler."""
    bugun = dt.date.today()
    sonuc = []
    for m in db.sorgu("SELECT id, makine_kodu, makine_turu, son_bakim_tarihi, bakim_periyodu_gun "
                      "FROM TblMakine WHERE son_bakim_tarihi IS NOT NULL AND bakim_periyodu_gun IS NOT NULL"):
        try:
            sonraki = dt.date.fromisoformat(str(m["son_bakim_tarihi"])[:10]) + dt.timedelta(days=m["bakim_periyodu_gun"])
        except (ValueError, OverflowError, TypeError):
            continue   # bozuk eski veri (ör. 99999999 gün) tüm raporu, dolayısıyla Bugün ekranını düşürmesin
        kalan = (sonraki - bugun).days
        if kalan <= gun:
            sonuc.append({**m, "sonraki_bakim": sonraki.isoformat(), "kalan_gun": kalan})
    return sorted(sonuc, key=lambda x: x["kalan_gun"])


@r.get("/makine-is-yuku/aylar")
def makine_is_yuku_aylar(db: Islem = DB):
    return mi.aylar(db)


def _ay_kontrol(ay) -> str:
    if not isinstance(ay, str) or not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", ay) or not 2000 <= int(ay[:4]) <= 2100:
        raise VeriHatasi("Ay YYYY-AA biçiminde olmalı (ör. 2026-12).")
    return ay


@r.get("/makine-is-yuku")
def makine_is_yuku(ay: str = Query(..., description="YYYY-AA, ör. 2026-12"),
                   bitis: str | None = Query(None, description="Aralığın son ayı (YYYY-AA); en çok 6 ay"),
                   yalniz_isli: bool = Query(False, description="Yalnız bu dönemde işi olan parçalar"),
                   makine: str | None = Query(None, description="Yalnız bu makine"),
                   ozet: bool = Query(False, description="Yalnız makine toplamları (grafikler)"),
                   musterili: bool = Query(True, description="Müşteriler de gelsin (grafikteki müşteri filtresi)"),
                   musteri: int | None = Query(None, ge=1, le=2_147_483_647, description="Yalnız bu müşterinin sipariş ettiği parçalar (ozet ile)"),
                   en_cok: int | None = Query(None, ge=1, le=100_000, description="Makine başına en çok satır; toplamlar değişmez"),
                   db: Islem = DB):
    """Her makine için bastığı parça referansları; ayın (ya da ay aralığının) haftalarına göre adet, saat, doluluk."""
    try:
        if musteri is not None and not ozet:
            raise VeriHatasi("Müşteri filtresi yalnız özet (ozet=true) ile kullanılır.")
        # Cevap zaten sade JSON: FastAPI'nin tek tek dönüştürmesi büyük cevapta süreyi ikiye katlıyordu
        return JSONResponse(mi.makine_is_yuku(db, _ay_kontrol(ay), _ay_kontrol(bitis) if bitis else None, yalniz_isli, makine,
                                              musterili=musterili, ozet=ozet, en_cok=en_cok, musteri=musteri))
    except ValueError as e:
        raise VeriHatasi(str(e))


def _senaryo(v: dict) -> tuple:
    aktarimlar = v.get("aktarimlar") or []
    if not isinstance(aktarimlar, list) or not all(isinstance(a, dict) for a in aktarimlar):
        raise VeriHatasi("Aktarımlar liste olmalı.")
    return _ay_kontrol(v.get("ay")), aktarimlar, v.get("setup_dk", 0)


@r.post("/simulasyon")
def simulasyon(v: dict = Body(...), db: Islem = DB):
    """İş aktarma senaryosu: önce / sonra makine yükleri. Hiçbir şey yazmaz."""
    en_cok, tum = v.get("en_cok"), v.get("tum")
    if en_cok is not None and (type(en_cok) is not int or en_cok < 1):
        raise VeriHatasi("En çok satır sayısı 1 ya da daha büyük olmalı.")
    return JSONResponse(sim.simule(db, *_senaryo(v), en_cok=en_cok, tum=tum if isinstance(tum, str) else None))


@r.post("/simulasyon/uygula/onizleme")
def simulasyon_uygula_onizleme(v: dict = Body(...), db: Islem = DB):
    """Onay ekranı: uygulanırsa veritabanında ne değişecek. Hiçbir şey yazmaz."""
    return sim.uygula_onizleme(db, *_senaryo(v))


@r.post("/simulasyon/uygula")
def simulasyon_uygula(v: dict = Body(...), k: dict = Depends(AMIR_MUDUR), db: Islem = DB):
    """Onaylanan senaryoyu gerçek pres atamalarına işler (onay=true ve önizlemedeki iz şart)."""
    return sim.uygula(db, *_senaryo(v), iz=str(v.get("iz") or ""), onay=v.get("onay") is True, kullanici_id=k["id"])
