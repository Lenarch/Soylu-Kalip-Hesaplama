"""Makine iş yükü: her makinenin bastığı parça referansları, ay ay ve hafta hafta.

Eski kapasite uygulamasındaki "Makine Yükü" tablosunun düzenini izler (satır: makine × iş/referans,
sütun: haftalar ve ay, sonda toplam / kapasite / doluluk). Veri kaynağı yeni sistemdir:
  - Parça referansları: preste kalıbı o prese bağlı parçalar (TblKalipPres), CNC'de o CNC'ye bağlı parçalar.
  - Adet ve saat: kapanmış iş kayıtları (TblIsciVardiyaKayit). Saat = kapanış − giriş.
  - Sipariş: o ayın haftalarına düşen siparişler (parçanın toplam siparişi; parça birden çok preste basılabilir).
  - Kapasite: TblMakine.kapasite = HAFTALIK saat (eski uygulamadaki gibi); ay kapasitesi = haftalık × hafta sayısı.
Haftalar ISO haftasıdır; bir hafta perşembesinin düştüğü aya sayılır (eski uygulamadaki hafta→ay kuralı).
"""
import datetime as dt

from .db import Islem


def ay_haftalari(ay: str) -> list[dict]:
    """'2026-12' → o aya sayılan ISO haftaları: [{"hafta": "H49", "yil":2026, "no":49, "bas":..., "bit":...}]"""
    yil, a = (int(x) for x in ay.split("-"))
    gun = dt.date(yil, a, 1)
    gun -= dt.timedelta(days=gun.weekday())          # ilk günün pazartesisi
    sonuc = []
    while True:
        persembe = gun + dt.timedelta(days=3)
        if (persembe.year, persembe.month) > (yil, a):
            break
        if (persembe.year, persembe.month) == (yil, a):
            iy, ino, _ = persembe.isocalendar()
            sonuc.append({"hafta": f"H{ino}", "yil": iy, "no": ino, "ay": ay, "bas": gun.isoformat(),
                          "bit": (gun + dt.timedelta(days=6)).isoformat()})
        gun += dt.timedelta(days=7)
    return sonuc


def _saat(giris: str, kapanis: str) -> float:
    fark = dt.datetime.fromisoformat(str(kapanis)) - dt.datetime.fromisoformat(str(giris))
    return max(fark.total_seconds(), 0) / 3600


EN_COK_AY = 6   # aralıkta en çok bu kadar ay: hafta adları (H1..H53) aralık içinde tekrarlanmaz


def aralik_aylari(bas_ay: str, bit_ay: str | None = None) -> list[str]:
    bit_ay = bit_ay or bas_ay
    if bit_ay < bas_ay:
        bas_ay, bit_ay = bit_ay, bas_ay
    aylar_ = [bas_ay]
    while aylar_[-1] < bit_ay:
        aylar_.append(_ay_kaydir(aylar_[-1], 1))
        if len(aylar_) > EN_COK_AY:
            raise ValueError(f"Aralık en çok {EN_COK_AY} ay olabilir.")
    return aylar_


def makine_is_yuku(db: Islem, ay: str, bitis: str | None = None) -> dict:
    """ay (ve bitis verilirse ay..bitis aralığı, en çok 6 ay): aralıktaki tüm haftalar art arda.
    Kapasite: haftalık kapasite × aralıktaki hafta sayısı."""
    aylar_ = aralik_aylari(ay, bitis)
    ay = aylar_[0]
    haftalar = [hf for a in aylar_ for hf in ay_haftalari(a)]
    bas, bit = haftalar[0]["bas"], haftalar[-1]["bit"]
    hafta_bul = {}
    for hf in haftalar:
        d = dt.date.fromisoformat(hf["bas"])
        for i in range(7):
            hafta_bul[(d + dt.timedelta(days=i)).isoformat()] = hf["hafta"]

    makineler = db.sorgu("SELECT id, makine_kodu, makine_turu, kapasite FROM TblMakine ORDER BY makine_kodu")
    bagli = db.sorgu(
        "SELECT kp.pres_id AS makine_id, p.kod, p.ad FROM TblParca p JOIN TblKalipPres kp ON kp.kalip_id = p.kalip_id "
        "UNION SELECT p.cnc_id AS makine_id, p.kod, p.ad FROM TblParca p WHERE p.cnc_id IS NOT NULL")
    parca_adi = {r["kod"]: r["ad"] for r in db.sorgu("SELECT kod, ad FROM TblParca")}
    kayitlar = db.sorgu(
        "SELECT makine_kodu, parca_kodu, vardiya_tarih, giris_zamani, kapanis_zamani, adet "
        "FROM TblIsciVardiyaKayit WHERE kapanis_zamani IS NOT NULL AND vardiya_tarih BETWEEN ? AND ?", [bas, bit])
    siparis = {r["kod"]: r["miktar"] for r in db.sorgu(
        "SELECT p.kod, SUM(s.miktar) AS miktar FROM TblSiparis s JOIN TblParca p ON p.id = s.parca_id "
        "WHERE s.siparis_tarihi BETWEEN ? AND ? GROUP BY p.kod", [bas, bit])}
    # Müşteri filtresi (eski uygulamadaki Grafik filtresi): iş kaydında müşteri yok; parçayı sipariş eden
    # müşteriler (tüm siparişlerden) parçaya bağlanır. Birden çok müşterinin parçası her birinde tam sayılır.
    parca_musteri: dict[str, list[int]] = {}
    for r in db.sorgu("SELECT DISTINCT p.kod, s.musteri_id FROM TblSiparis s JOIN TblParca p ON p.id = s.parca_id "
                      "ORDER BY p.kod, s.musteri_id"):
        parca_musteri.setdefault(r["kod"], []).append(r["musteri_id"])
    musteriler = db.sorgu("SELECT id, ad FROM TblMusteri WHERE id IN (SELECT musteri_id FROM TblSiparis) ORDER BY ad")

    def bos_satir(kod: str, ad: str | None) -> dict:
        return {"kod": kod, "ad": ad, "haftalar": {hf["hafta"]: {"adet": 0, "saat": 0.0} for hf in haftalar},
                "adet": 0, "saat": 0.0, "siparis": siparis.get(kod, 0), "musteriler": parca_musteri.get(kod, [])}

    tablo: dict[str, dict[str, dict]] = {m["makine_kodu"]: {} for m in makineler}
    kod_bul = {m["id"]: m["makine_kodu"] for m in makineler}
    for b in bagli:
        if b["makine_id"] in kod_bul:
            tablo[kod_bul[b["makine_id"]]].setdefault(b["kod"], bos_satir(b["kod"], b["ad"]))
    for k in kayitlar:
        satirlar = tablo.get(k["makine_kodu"])
        hf = hafta_bul.get(str(k["vardiya_tarih"])[:10])
        if satirlar is None or hf is None:
            continue
        kod = k["parca_kodu"] or "(parçasız)"
        s = satirlar.setdefault(kod, bos_satir(kod, parca_adi.get(kod)))
        adet, saat = int(k["adet"] or 0), _saat(k["giris_zamani"], k["kapanis_zamani"])
        s["haftalar"][hf]["adet"] += adet
        s["haftalar"][hf]["saat"] += saat
        s["adet"] += adet
        s["saat"] += saat

    sonuc = []
    for m in makineler:
        satirlar = sorted(tablo[m["makine_kodu"]].values(), key=lambda s: (-s["saat"], s["kod"]))
        for s in satirlar:
            s["saat"] = round(s["saat"], 2)
            for v in s["haftalar"].values():
                v["saat"] = round(v["saat"], 2)
        h_toplam = {hf["hafta"]: {"adet": sum(s["haftalar"][hf["hafta"]]["adet"] for s in satirlar),
                                  "saat": round(sum(s["haftalar"][hf["hafta"]]["saat"] for s in satirlar), 2)}
                    for hf in haftalar}
        kapasite = m["kapasite"]
        toplam_saat = round(sum(s["saat"] for s in satirlar), 2)
        ay_kapasite = kapasite * len(haftalar) if kapasite else None
        for v in h_toplam.values():
            v["doluluk"] = round(v["saat"] / kapasite * 100, 1) if kapasite else None
        sonuc.append({
            "makine_kodu": m["makine_kodu"], "makine_turu": m["makine_turu"],
            "haftalik_kapasite": kapasite, "aylik_kapasite": ay_kapasite,
            "parcalar": satirlar,
            "toplam": {"haftalar": h_toplam, "adet": sum(s["adet"] for s in satirlar), "saat": toplam_saat,
                       "doluluk": round(toplam_saat / ay_kapasite * 100, 1) if ay_kapasite else None},
        })
    return {"ay": ay, "bitis": aylar_[-1], "aylar": aylar_, "bas": bas, "bit": bit, "haftalar": haftalar,
            "makineler": sonuc, "musteriler": musteriler}


def _ay_kaydir(ay: str, n: int) -> str:
    y, a = (int(x) for x in ay.split("-"))
    t = y * 12 + (a - 1) + n
    return f"{t // 12:04d}-{t % 12 + 1:02d}"


def aylar(db: Islem, bugun: dt.date | None = None) -> list[str]:
    """Seçilebilecek aylar, yeniden eskiye: ilk kayıttan (en az 12 ay öncesinden) 2 ay sonrasına
    (ileri tarihli siparişler için) ya da son kayda kadar. En fazla 10 yıl."""
    bu_ay = (bugun or dt.date.today()).isoformat()[:7]
    r = db.tek("SELECT MIN(vardiya_tarih) AS ilk, MAX(vardiya_tarih) AS son FROM TblIsciVardiyaKayit") or {}
    ilk = min(str(r.get("ilk") or bu_ay)[:7], _ay_kaydir(bu_ay, -11))
    son = max(str(r.get("son") or bu_ay)[:7], _ay_kaydir(bu_ay, 2))
    ilk = max(ilk, _ay_kaydir(son, -119))
    liste, ay = [], ilk
    while ay <= son:
        liste.append(ay)
        ay = _ay_kaydir(ay, 1)
    return liste[::-1]
