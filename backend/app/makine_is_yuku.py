"""Makine iş yükü: her makinenin bastığı parça referansları, ay ay ve hafta hafta.

Eski kapasite uygulamasındaki "Makine Yükü" tablosunun düzenini izler (satır: makine × iş/referans,
sütun: haftalar ve ay, sonda toplam / kapasite / doluluk). Veri kaynağı yeni sistemdir:
  - Parça referansları: preste kalıbı o prese bağlı parçalar (TblKalipPres), CNC'de o CNC'ye bağlı parçalar.
  - Adet: kapanmış iş kayıtları (TblIsciVardiyaKayit).
  - Saat = adet × parça süresi. Süre preste kalıp + pres çiftinde (TblKalipPres.parca_saniye), CNC'de parçada
    (TblParca.parca_saniye). Süre girilmemişse ve adedi yazılmamış işlerde saat = kapanış − giriş (gerçek süre).
  - Sipariş: o ayın haftalarına düşen siparişler (parçanın toplam siparişi; parça birden çok preste basılabilir).
  - Kapasite: TblMakine.kapasite = HAFTALIK saat (eski uygulamadaki gibi); ay kapasitesi = haftalık × hafta sayısı.
Haftalar ISO haftasıdır; bir hafta perşembesinin düştüğü aya sayılır (eski uygulamadaki hafta→ay kuralı).
"""
import datetime as dt
import json

from .db import Islem
from .hatalar import VeriHatasi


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


def _is_toplamlari(db: Islem, bas: str, bit: str) -> list[dict]:
    """Kapanmış işlerin makine × parça × hafta toplamı (adet, saniye; adetsiz: parça sayısı yazılmamış işlerin saniyesi)
    ve parçanın o makineye bağlı olup olmadığı ile oradaki süresi. Toplamayı veritabanı yapar: yüz binlerce
    kaydı tek tek Python'a taşımak bu raporun en uzun adımıydı. hafta: aralığın kaçıncı haftası (0'dan)."""
    if db.lehce == "sqlite":
        hafta = "CAST(julianday(k.vardiya_tarih) - julianday(?) AS INTEGER) / 7"
        saniye = "MAX(CAST(strftime('%s', k.kapanis_zamani) AS INTEGER) - CAST(strftime('%s', k.giris_zamani) AS INTEGER), 0)"
    else:
        hafta = "DATEDIFF(DAY, CAST(? AS DATE), k.vardiya_tarih) / 7"
        # _BIG: SSMS'ten yazılmış saçma bir tarih raporu düşürmesin. Süre satırda BİR kez hesaplanır (tekrarı sorguyu ikiye katlıyordu)
        saniye = "CASE WHEN k.kapanis_zamani > k.giris_zamani THEN DATEDIFF_BIG(SECOND, k.giris_zamani, k.kapanis_zamani) ELSE 0 END"
    return db.sorgu(
        # Kodlar tanımdaki yazımıyla alınır (kayıtta "mk 100" yazsa da "Mk 100" tablosuna düşsün)
        "SELECT m.makine_kodu, p.id AS parca_id, p.kod AS parca_kodu, p.ad AS parca_adi, t.hafta, t.adet, t.saniye, t.adetsiz, "
        "CASE WHEN kp.id IS NOT NULL OR p.cnc_id = m.id THEN 1 ELSE 0 END AS bagli, "
        "CASE WHEN p.cnc_id = m.id THEN p.parca_saniye ELSE kp.parca_saniye END AS sure FROM ("
        "SELECT x.makine_kodu, x.parca_kodu, x.hafta, SUM(CAST(x.adet AS BIGINT)) AS adet, "
        "SUM(x.saniye) AS saniye, SUM(CASE WHEN x.adet IS NULL OR x.adet = 0 THEN x.saniye ELSE 0 END) AS adetsiz FROM ("
        f"SELECT k.makine_kodu, k.parca_kodu, k.adet, {hafta} AS hafta, {saniye} AS saniye FROM TblIsciVardiyaKayit k "
        "WHERE k.kapanis_zamani IS NOT NULL AND k.vardiya_tarih BETWEEN ? AND ? "
        # Otomatik kapanan iş, amir bilgilerini girene kadar yüke sayılmaz (24 saatlik yapay süre olurdu)
        "AND NOT (k.otomatik_kapandi = 1 AND k.parca_kodu IS NULL)) x "
        "GROUP BY x.makine_kodu, x.parca_kodu, x.hafta) t "
        "JOIN TblMakine m ON m.makine_kodu = t.makine_kodu LEFT JOIN TblParca p ON p.kod = t.parca_kodu "
        "LEFT JOIN TblKalipPres kp ON kp.kalip_id = p.kalip_id AND kp.pres_id = m.id", [bas, bas, bit])


def parca_sureleri(db: Islem, idler: list[int] | None = None) -> dict[tuple[str, str], float]:
    """(makine kodu, parça kodu) → o makinede bir parça kaç saniye. Yalnız girilmiş olanlar. idler: yalnız bu parçalar."""
    sec, p = ("", []) if idler is None else (f" AND p.id IN ({db.id_listesi()})", [json.dumps(idler)])
    return {(r["makine_kodu"], r["kod"]): r["saniye"] for r in db.sorgu(
        "SELECT m.makine_kodu, p.kod, kp.parca_saniye AS saniye FROM TblKalipPres kp JOIN TblMakine m ON m.id = kp.pres_id "
        f"JOIN TblParca p ON p.kalip_id = kp.kalip_id WHERE kp.parca_saniye IS NOT NULL{sec} "
        "UNION ALL SELECT m.makine_kodu, p.kod, p.parca_saniye FROM TblParca p JOIN TblMakine m ON m.id = p.cnc_id "
        f"WHERE p.parca_saniye IS NOT NULL{sec}", [*p, *p])}


# Makine × ona bağlı parça: preste kalıbı o prese bağlı olanlar, CNC'de o CNC'ye bağlı olanlar
_BAGLI = ("SELECT kp.pres_id AS makine_id, p.id, p.kod, p.ad, kp.parca_saniye AS sure FROM TblParca p "
          "JOIN TblKalipPres kp ON kp.kalip_id = p.kalip_id "
          "UNION ALL SELECT p.cnc_id AS makine_id, p.id, p.kod, p.ad, p.parca_saniye AS sure FROM TblParca p WHERE p.cnc_id IS NOT NULL")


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


def makine_is_yuku(db: Islem, ay: str, bitis: str | None = None, yalniz_isli: bool = False,
                   makine: str | None = None, yuvarla: bool = True, musterili: bool = True, ozet: bool = False,
                   en_cok: int | None = None, musteri: int | None = None, mutlaka: set[tuple[str, str]] = frozenset()) -> dict:
    """ay (ve bitis verilirse ay..bitis aralığı, en çok 6 ay): aralıktaki tüm haftalar art arda.
    Kapasite: haftalık kapasite × aralıktaki hafta sayısı.
    yalniz_isli: yalnız bu dönemde kapanmış işi olan parçalar döner; makinenin bütün parça sayısı "parca_sayisi",
    işi olanların sayısı "isli_parca".
    makine: yalnız o makine (ekranda "bütün parçaları göster").
    en_cok: makine başına en çok bu kadar satır (en çok saat tutanlar) döner; toplamlar yine bütün işlerdendir.
    mutlaka: en_cok'a takılsa da dönecek (makine, parça) çiftleri.
    ozet: yalnız makine toplamları (grafikler); parça satırları ve siparişler hiç okunmaz.
    musteri: yalnız o müşterinin sipariş ettiği parçaların toplamı (grafikteki müşteri filtresi).
    musterili=False: müşteriler okunmaz (bütün siparişleri taramak uzun sürer).
    yuvarla=False: saatler tam değeriyle döner (simülasyon bunlarla hesap yapar), her haftada "adetsiz" saat ve satırda "id" de bulunur."""
    def saat(ys: int) -> float:        # ys: saniyenin yüzde biri (süre 12,25 sn olabilir; toplamlar tam sayıyla kaymaz)
        return round(ys / 360_000, 2) if yuvarla else ys / 360_000
    aylar_ = aralik_aylari(ay, bitis)
    ay = aylar_[0]
    haftalar = [hf for a in aylar_ for hf in ay_haftalari(a)]
    bas, bit = haftalar[0]["bas"], haftalar[-1]["bit"]
    makineler = db.sorgu("SELECT id, makine_kodu, makine_turu, kapasite FROM TblMakine ORDER BY makine_kodu")
    if makine is not None:
        makineler = [m for m in makineler if m["makine_kodu"] == makine]
        if not makineler:
            raise VeriHatasi(f"Makine bulunamadı: {makine}")

    # makine → parça → {"id", "ad", "sure", "adet", "ys", "gercek", "h": {hafta sırası: [adet, ys, adetsiz saniye]}}; ys: saniyenin yüzde biri
    tablo: dict[str, dict[str, dict]] = {m["makine_kodu"]: {} for m in makineler}
    bagsiz: dict[str, set[str]] = {kod: set() for kod in tablo}        # işi olan ama o makineye bağlı olmayan parçalar
    isler = _is_toplamlari(db, bas, bit)
    if musteri is not None:
        onun = {r["parca_id"] for r in db.sorgu("SELECT DISTINCT parca_id FROM TblSiparis WHERE musteri_id = ?", [musteri])}
        isler = [t for t in isler if t["parca_id"] in onun]
    for t in isler:
        satirlar = tablo.get(t["makine_kodu"])
        if satirlar is None:
            continue
        kod = t["parca_kodu"] or "(parçasız)"
        s = satirlar.get(kod)
        if s is None:
            s = satirlar[kod] = {"id": t["parca_id"], "ad": t["parca_adi"], "sure": t["sure"], "adet": 0, "ys": 0, "gercek": 0, "h": {}}
            if not t["bagli"]:
                bagsiz[t["makine_kodu"]].add(kod)
        adet, saniye, adetsiz = int(t["adet"] or 0), int(t["saniye"]), int(t["adetsiz"])
        ys = saniye * 100 if s["sure"] is None else adet * round(s["sure"] * 100) + adetsiz * 100
        h = s["h"].setdefault(int(t["hafta"]), [0, 0, 0])
        h[0] += adet
        h[1] += ys
        h[2] += adetsiz
        s["adet"] += adet
        s["ys"] += ys
        s["gercek"] += saniye * 100
    isli = {mk: len(s) for mk, s in tablo.items()}

    parca_sayisi: dict[int, int] = {}
    if not ozet:
        parca_sayisi = {r["makine_id"]: r["n"] for r in db.sorgu(f"SELECT x.makine_id, COUNT(*) AS n FROM ({_BAGLI}) x GROUP BY x.makine_id")}
        # İşi olmayan parçalar yalnız gösterilecek makineler için okunur (satır sınırı işi olanlarla dolduysa gerekmez)
        eksik = {m["id"]: m["makine_kodu"] for m in makineler
                 if not yalniz_isli and (en_cok is None or isli[m["makine_kodu"]] < en_cok or any(k == m["makine_kodu"] for k, _ in mutlaka))}
        if eksik:
            for b in db.sorgu(f"SELECT x.makine_id, x.id, x.kod, x.ad, x.sure FROM ({_BAGLI}) x WHERE x.makine_id IN ({db.id_listesi()})",
                              [json.dumps(list(eksik))]):
                tablo[eksik[b["makine_id"]]].setdefault(
                    b["kod"], {"id": b["id"], "ad": b["ad"], "sure": b["sure"], "adet": 0, "ys": 0, "gercek": 0, "h": {}})
    siparis = {} if ozet else {r["kod"]: r["miktar"] for r in db.sorgu(
        "SELECT p.kod, SUM(CAST(s.miktar AS BIGINT)) AS miktar FROM TblSiparis s JOIN TblParca p ON p.id = s.parca_id "
        "WHERE s.siparis_tarihi BETWEEN ? AND ? GROUP BY p.kod", [bas, bit])}
    # Parçayı sipariş eden müşteriler (tüm siparişlerden): iş kaydında müşteri yok. Birden çok müşterinin parçası her birinde
    # tam sayılır. Önce sayılarla (id) tekilleştirilir: bir milyon siparişte parça koduyla DISTINCT 2 saniye sürüyordu.
    parca_musteri: dict[str, list[int]] = {}
    for r in db.sorgu("SELECT p.kod, x.musteri_id FROM (SELECT DISTINCT parca_id, musteri_id FROM TblSiparis) x "
                      "JOIN TblParca p ON p.id = x.parca_id ORDER BY p.kod, x.musteri_id") if musterili and not ozet else []:
        parca_musteri.setdefault(r["kod"], []).append(r["musteri_id"])
    musteriler = [] if not musterili else db.sorgu("SELECT id, ad FROM TblMusteri WHERE id IN (SELECT musteri_id FROM TblSiparis) ORDER BY ad")

    def satir(kod: str, s: dict) -> dict:
        haftalik = {}
        for i, hf in enumerate(haftalar):
            v = s["h"].get(i)
            hucre = haftalik[hf["hafta"]] = {"adet": v[0], "saat": saat(v[1])} if v else {"adet": 0, "saat": 0.0}
            if v and not yuvarla:
                hucre["adetsiz"] = v[2] / 3600
        r = {"kod": kod, "ad": s["ad"], "haftalar": haftalik, "adet": s["adet"], "saat": saat(s["ys"]), "gercek_saat": saat(s["gercek"]),
             "siparis": siparis.get(kod, 0), "musteriler": parca_musteri.get(kod, []), "parca_saniye": s["sure"]}
        if not yuvarla:
            r["id"] = s["id"]
        return r

    sonuc = []
    for m in makineler:
        mk, kapasite = m["makine_kodu"], m["kapasite"]
        hepsi = tablo[mk]
        # Toplamlar yuvarlanmamış süreden alınır: yuvarlanmış satırlar toplansaydı çok parçalı makinede fark büyürdü
        ay_kapasite = kapasite * len(haftalar) if kapasite else None
        h_adet, h_ys = [0] * len(haftalar), [0] * len(haftalar)
        for s in hepsi.values():
            for i, v in s["h"].items():
                h_adet[i] += v[0]
                h_ys[i] += v[1]
        toplam_ys = sum(h_ys)
        secilen = [] if ozet else sorted(hepsi, key=lambda kod: (-hepsi[kod]["ys"], kod))
        if en_cok is not None:
            secilen = secilen[:en_cok] + [kod for kod in secilen[en_cok:] if (mk, kod) in mutlaka]
        sonuc.append({
            "makine_kodu": mk, "makine_turu": m["makine_turu"],
            "haftalik_kapasite": kapasite, "aylik_kapasite": ay_kapasite,
            "parcalar": [satir(kod, hepsi[kod]) for kod in secilen],
            "parca_sayisi": None if ozet else parca_sayisi.get(m["id"], 0) + len(bagsiz[mk]), "isli_parca": isli[mk],
            "suresiz_parca": sum(1 for s in hepsi.values() if s["sure"] is None and s["gercek"]),   # saati gerçek süreden
            "toplam": {"haftalar": {hf["hafta"]: {"adet": h_adet[i], "saat": saat(h_ys[i]),
                                                  "doluluk": round(h_ys[i] / 360_000 / kapasite * 100, 1) if kapasite else None}
                                    for i, hf in enumerate(haftalar)},
                       "adet": sum(h_adet), "saat": saat(toplam_ys),
                       "doluluk": round(toplam_ys / 360_000 / ay_kapasite * 100, 1) if ay_kapasite else None},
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
