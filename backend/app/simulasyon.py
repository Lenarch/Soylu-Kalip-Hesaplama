"""İş aktarma simülasyonu ve onaylı "uygula" adımı.

Eski kapasite uygulamasındaki simülasyonun (capacity_engine.simulate_plan) mantığı korunur:
  - Bir makinedeki bir işin (parça referansı) payı, o işin TANIMLI alternatif preslerinden birine aktarılır.
    Alternatif = parçanın kalıbının bağlı olduğu diğer presler (TblKalipPres). CNC parçalarının alternatifi yoktur.
  - Pay oran olarak tutulur (0–1); arayüz saat / % / adet ile girer. Bir işin payları toplamı %100'ü geçemez.
  - Aktarılan pay hedefte O PRESİN süresiyle hesaplanır: adet × kalıbın hedef presteki parça süresi. Hedefte süre
    girilmemişse (ve adedi yazılmamış işlerde) kaynaktaki saat aynen taşınır; bu aktarım "sure_girilmemis" ile işaretlenir.
  - İş bölünürse (bir kısmı kaynakta kalır ya da birden çok hedefe gider) her ek makinede, işin olduğu
    her hafta için bir setup daha sayılır: fabrikanın toplam saati bu kadar artar (uyarı).
    ŞİMDİLİK KAPALI (SETUP_ETKIN = False): setup kavramı yeniden tanımlanacak. Kapalıyken setup_dk yok
    sayılır, hesap yalnız üretim süresiyle yapılır; setup alanları cevapta 0 olarak kalır (veri yapısı aynı).
    Geri açmak için SETUP_ETKIN = True yeterli (masaüstünde de uygulama.js içindeki SETUP_ETKIN).
  - Sonuç: her makine için önce / sonra saat ve doluluk, aylık ve haftalık; yeni taşan haftalar.
Yük, Makine iş yükü ekranıyla aynı veridir (seçili ayın kapanmış iş kayıtları).

Uygula (ayrı ve onaylı): simülasyon hiçbir şey yazmaz. uygula_onizleme gerçek değişiklikleri ve bir iz
(özet) döndürür; uygula ancak onay=True ve aynı iz ile çağrılırsa tek işlemde yazar:
  - Kalıbın kaynak presteki işinin TAMAMI aktarıldıysa: kalıp–kaynak pres bağlantısı (TblKalipPres) silinir.
    Kalıp artık sadece hedef(ler)de basılır; işçi sayfası da kaynak preste bu parçaları göstermez.
  - Kısmi aktarım: kalıp iki prese de zaten bağlı, atama değişmez; plan işlem kaydına yazılır.
  - Her uygulama TblIslemKaydi'na yazılır (silinen bağlantılar ve planın tamamı).
"""
import hashlib
import json

from . import islem_kaydi
from .db import Islem
from .hatalar import VeriHatasi
from .kayit_servisi import makine_kilitle
from .makine_is_yuku import makine_is_yuku, parca_sureleri

EN_COK_AKTARIM = 200
SETUP_ETKIN = False   # setup süresi şimdilik hesaba girmez (yukarıdaki nota bakın)


def _alternatifler(db: Islem, idler: list[int] | None = None) -> tuple[dict, dict]:
    """parça kodu → kalıbın bağlı olduğu preslerin kodları; parça kodu → kalıp (id, referans). idler: yalnız bu parçalar."""
    sec, param = ("", []) if idler is None else (f" AND p.id IN ({db.id_listesi()})", [json.dumps(idler)])
    satirlar = db.sorgu(
        "SELECT p.kod, k.id AS kalip_id, k.referans_id, m.makine_kodu FROM TblParca p "
        "JOIN TblKalip k ON k.id = p.kalip_id JOIN TblKalipPres kp ON kp.kalip_id = k.id "
        f"JOIN TblMakine m ON m.id = kp.pres_id WHERE m.makine_turu = 'PRES'{sec}", param)
    presler: dict[str, list[str]] = {}
    kalip: dict[str, dict] = {}
    for s in satirlar:
        presler.setdefault(s["kod"], []).append(s["makine_kodu"])
        kalip[s["kod"]] = {"id": s["kalip_id"], "referans": s["referans_id"]}
    return {k: sorted(v) for k, v in presler.items()}, kalip


def _dogrula(aktarimlar: list[dict], makine: dict, alternatif: dict, kalip: dict | None = None) -> dict:
    """Aktarımları denetler; (kaynak, parça) → [aktarım] döndürür.
    Kural: iş yalnızca kalıbının TANIMLI olduğu bir prese aktarılır (TblKalipPres). CNC'ye pres işi gidemez;
    CNC işinin (kalıbı yok) alternatifi yoktur."""
    kalip = kalip or {}
    if len(aktarimlar) > EN_COK_AKTARIM:
        raise VeriHatasi(f"Senaryoda en çok {EN_COK_AKTARIM} aktarım olabilir.")
    gruplar: dict[tuple, list] = {}
    for a in aktarimlar:
        kaynak, parca, hedef = a.get("kaynak"), a.get("parca"), a.get("hedef")
        if not all(isinstance(x, str) for x in (kaynak, parca, hedef)):
            raise VeriHatasi("Aktarımda kaynak makine, iş ve hedef makine yazı olmalı.")
        try:
            oran = float(a.get("oran"))
        except (TypeError, ValueError):
            raise VeriHatasi("Aktarım payı sayı olmalı.")
        if kaynak not in makine:
            raise VeriHatasi(f"Makine bulunamadı: {kaynak}")
        if parca not in makine[kaynak]["parca"]:
            raise VeriHatasi(f"{parca} işi {kaynak} makinesinde yok.")
        if hedef == kaynak:
            raise VeriHatasi("Hedef makine kaynakla aynı olamaz.")
        if hedef not in alternatif.get(parca, []):
            hedef_m = makine.get(hedef, {}).get("m", {})
            if parca not in kalip:
                raise VeriHatasi(f"{parca} bir CNC işi (kalıbı yok); başka makineye aktarılamaz.")
            if hedef_m.get("makine_turu") == "CNC":
                raise VeriHatasi(f"{hedef} bir CNC makinesi; {parca} pres işi CNC'ye aktarılamaz.")
            tanimli = [m for m in alternatif.get(parca, []) if m != kaynak]
            raise VeriHatasi(f"{parca} parçasının kalıbı ({kalip[parca]['referans']}) {hedef} presine tanımlı değil. "
                             + (f"Aktarılabilecek presler: {', '.join(tanimli)}." if tanimli
                                else "Bu kalıp başka hiçbir prese tanımlı değil."))
        if not 0 < oran <= 1 + 1e-9:
            raise VeriHatasi("Aktarım payı %0'dan büyük, en çok %100 olmalı.")
        gruplar.setdefault((kaynak, parca), []).append({"kaynak": kaynak, "parca": parca, "hedef": hedef,
                                                        "oran": min(oran, 1.0)})
    for (kaynak, parca), ts in gruplar.items():
        toplam = sum(t["oran"] for t in ts)
        if toplam > 1 + 1e-6:
            raise VeriHatasi(f"{kaynak} / {parca}: aynı işten %{toplam * 100:.0f} aktarılmak isteniyor (en çok %100).")
    return gruplar


def _yuzde(saat: float, kapasite) -> float | None:
    return round(saat / kapasite * 100, 1) if kapasite else None


def simule(db: Islem, ay: str, aktarimlar: list[dict], setup_dk: float = 0, en_cok: int | None = None, tum: str | None = None) -> dict:
    """en_cok: ekrana makine başına en çok bu kadar iş (en çok saat tutanlar + senaryodakiler) döner; tum: bütün işleri dönecek
    makine. Hesap ve toplamlar değişmez."""
    try:
        setup_dk = float(setup_dk)
    except (TypeError, ValueError):
        raise VeriHatasi("Setup süresi sayı olmalı.")
    if not 0 <= setup_dk <= 24 * 60:
        raise VeriHatasi("Setup süresi 0–1440 dakika arasında olmalı.")
    if not SETUP_ETKIN:
        setup_dk = 0.0                     # setup kapalı: yalnız üretim süresi
    setup_saat = setup_dk / 60
    # Yuvarlama yalnız cevapta. Senaryodaki işler satır sınırına takılsa da gelir.
    senaryoda = {(a["kaynak"], a["parca"]) for a in aktarimlar if isinstance(a.get("kaynak"), str) and isinstance(a.get("parca"), str)}
    yuk = makine_is_yuku(db, ay, yuvarla=False, musterili=False, en_cok=en_cok, mutlaka=senaryoda)
    if en_cok is not None and any(m["makine_kodu"] == tum and len(m["parcalar"]) < m["parca_sayisi"] for m in yuk["makineler"]):
        tam = makine_is_yuku(db, ay, yuvarla=False, musterili=False, makine=tum)["makineler"][0]
        yuk["makineler"] = [tam if m["makine_kodu"] == tum else m for m in yuk["makineler"]]
    haftalar = [h["hafta"] for h in yuk["haftalar"]]
    idler = None if en_cok is None else sorted({p["id"] for m in yuk["makineler"] for p in m["parcalar"] if p["id"] is not None})
    alternatif, kalip_bilgi = _alternatifler(db, idler)
    makine = {m["makine_kodu"]: {"m": m, "parca": {p["kod"]: p for p in m["parcalar"]}} for m in yuk["makineler"]}
    gruplar = _dogrula(aktarimlar, makine, alternatif, kalip_bilgi)
    sureler = parca_sureleri(db, idler)

    def hedefte(p: dict, hedef: str, h: str) -> float:
        """Bu haftanın işinin tamamı hedef preste kaç saat sürer."""
        hucre, sure = p["haftalar"][h], sureler.get((hedef, p["kod"]))
        return hucre["saat"] if sure is None else hucre["adet"] * sure / 3600 + hucre.get("adetsiz", 0.0)

    once = {k: {h: v["m"]["toplam"]["haftalar"][h]["saat"] for h in haftalar} for k, v in makine.items()}
    sonra = {k: dict(v) for k, v in once.items()}
    ek_setup = {k: 0.0 for k in makine}
    detay, tasinan_toplam = [], 0.0
    for (kaynak, parca), ts in gruplar.items():
        p = makine[kaynak]["parca"][parca]
        kalan_var = sum(t["oran"] for t in ts) < 1 - 1e-9
        is_haftalari = [h for h in haftalar if p["haftalar"][h]["saat"] > 0]
        for i, t in enumerate(ts):
            tasinan = hedef_saat = 0.0
            for h in haftalar:
                s = p["haftalar"][h]["saat"] * t["oran"]
                sonra[kaynak][h] -= s
                g = hedefte(p, t["hedef"], h) * t["oran"]
                sonra[t["hedef"]][h] += g
                tasinan += s
                hedef_saat += g
            tasinan_toplam += tasinan
            # İş tamamen gidiyorsa ilk hedef kaynağın setup'ını devralır (saat zaten içinde); diğerleri ek setup.
            setup_var = kalan_var or i > 0
            st = setup_saat * len(is_haftalari) if setup_var else 0.0
            if setup_var:
                for h in is_haftalari:
                    sonra[t["hedef"]][h] += setup_saat
                ek_setup[t["hedef"]] += st
            detay.append({**t, "ad": p["ad"], "saat": round(tasinan, 2), "hedef_saat": round(hedef_saat, 2),
                          "hedef_saniye": sureler.get((t["hedef"], parca)),
                          "sure_girilmemis": [mk for mk in (kaynak, t["hedef"]) if (mk, parca) not in sureler], "adet": round(p["adet"] * t["oran"]),
                          "setup_saat": round(st, 2), "is_saat": round(p["saat"], 2), "is_adet": p["adet"]})

    sonuc = []
    for k, v in makine.items():
        m = v["m"]
        kap, ay_kap = m["haftalik_kapasite"], m["aylik_kapasite"]
        o_top, s_top = sum(once[k].values()), sum(sonra[k].values())
        yeni_tasan = [h for h in haftalar if kap and sonra[k][h] > kap + 1e-9 and once[k][h] <= kap + 1e-9]
        sonuc.append({
            "makine_kodu": k, "makine_turu": m["makine_turu"],
            "haftalik_kapasite": kap, "aylik_kapasite": ay_kap, "parca_sayisi": m["parca_sayisi"],
            "parcalar": [{"kod": p["kod"], "ad": p["ad"], "saat": round(p["saat"], 2), "adet": p["adet"], "siparis": p["siparis"],
                          "parca_saniye": p["parca_saniye"],
                          # tamamı o prese gitse hafta hafta kaç saat (ekrandaki canlı ön izleme için)
                          "hedefte": {x: {"saniye": sureler.get((x, p["kod"])), "haftalar": {h: round(hedefte(p, x, h), 2) for h in haftalar}}
                                      for x in alternatif.get(p["kod"], []) if x != k},
                          "haftalar": {h: round(p["haftalar"][h]["saat"], 2) for h in haftalar},
                          "alternatifler": [x for x in alternatif.get(p["kod"], []) if x != k]}
                         for p in m["parcalar"]],
            "once": {"haftalar": {h: {"saat": round(once[k][h], 2), "doluluk": _yuzde(once[k][h], kap)} for h in haftalar},
                     "saat": round(o_top, 2), "doluluk": _yuzde(o_top, ay_kap)},
            "sonra": {"haftalar": {h: {"saat": round(sonra[k][h], 2), "doluluk": _yuzde(sonra[k][h], kap)} for h in haftalar},
                      "saat": round(s_top, 2), "doluluk": _yuzde(s_top, ay_kap)},
            "fark": round(s_top - o_top, 2), "ek_setup": round(ek_setup[k], 2), "yeni_tasan": yeni_tasan,
        })
    return {
        "ay": ay, "bas": yuk["bas"], "bit": yuk["bit"], "haftalar": yuk["haftalar"], "setup_dk": setup_dk,
        "setup_etkin": SETUP_ETKIN,
        "makineler": sonuc, "aktarimlar": detay,
        "ozet": {"aktarim": len(detay), "tasinan_saat": round(tasinan_toplam, 2),
                 "ek_setup_saat": round(sum(ek_setup.values()), 2),
                 "yeni_tasan": {m["makine_kodu"]: m["yeni_tasan"] for m in sonuc if m["yeni_tasan"]}},
    }


# ---------------------------------------------------------------- uygula

def _plan(db: Islem, ay: str, aktarimlar: list[dict], setup_dk: float) -> dict:
    """Onay ekranında gösterilecek gerçek değişiklikler. Hiçbir şey yazmaz."""
    sim = simule(db, ay, aktarimlar, setup_dk)
    if not sim["aktarimlar"]:
        raise VeriHatasi("Senaryoda aktarım yok.")
    _, kalip = _alternatifler(db)
    mid = {m["makine_kodu"]: m["id"] for m in db.sorgu("SELECT id, makine_kodu FROM TblMakine")}
    oranlar: dict[tuple, float] = {}
    hedefler: dict[tuple, set] = {}
    for d in sim["aktarimlar"]:
        oranlar[(d["kaynak"], d["parca"])] = oranlar.get((d["kaynak"], d["parca"]), 0) + d["oran"]
        hedefler.setdefault((d["kaynak"], d["parca"]), set()).add(d["hedef"])
    yuk_parca = {(m["makine_kodu"], p["kod"]): p["saat"] for m in sim["makineler"] for p in m["parcalar"]}

    silinecek, engel, kismi = {}, [], []
    for (kaynak, parca), oran in oranlar.items():
        if oran < 1 - 1e-6:
            kismi.append({"kaynak": kaynak, "parca": parca, "oran": round(oran, 4),
                          "hedefler": sorted(hedefler[(kaynak, parca)])})
            continue
        k = kalip[parca]
        s = silinecek.setdefault((kaynak, k["id"]), {"kalip": k["referans"], "pres_id": mid[kaynak],
                                                      "parcalar": [], "hedefler": set()})
        s["parcalar"].append(parca)
        s["hedefler"] |= hedefler[(kaynak, parca)]

    degisiklikler = []
    for (kaynak, kid), s in sorted(silinecek.items(), key=lambda x: (x[0][0], x[1]["kalip"])):
        ayni_kalip = [r["kod"] for r in db.sorgu("SELECT kod FROM TblParca WHERE kalip_id = ? ORDER BY kod", [kid])]
        # Aynı kalıpla basılan, bu ay kaynakta yükü olup tamamı aktarılmayan parça varsa bağlantı silinemez.
        eksik = [p for p in ayni_kalip if p not in s["parcalar"] and yuk_parca.get((kaynak, p), 0) > 0]
        acik = db.tek("SELECT COUNT(*) AS n FROM TblIsciVardiyaKayit WHERE makine_kodu = ? AND kapanis_zamani IS NULL "
                      "AND (parca_kodu IS NULL OR parca_kodu IN (SELECT kod FROM TblParca WHERE kalip_id = ?))",
                      [kaynak, kid])["n"]
        kp = db.tek("SELECT id FROM TblKalipPres WHERE kalip_id = ? AND pres_id = ?", [kid, s["pres_id"]])
        takili = db.tek("SELECT kalip_id FROM TblKalipTakili WHERE kalip_id = ? AND pres_id = ?", [kid, s["pres_id"]])
        kayit = {"kaynak": kaynak, "kalip": s["kalip"], "kalip_id": kid, "hedefler": sorted(s["hedefler"]),
                 "parcalar": ayni_kalip, "kalip_pres_id": kp["id"] if kp else None, "takili": bool(takili)}
        if eksik:
            engel.append({**kayit, "sebep": f"Aynı kalıpla basılan {', '.join(eksik)} de {kaynak} makinesinde yük "
                                            "taşıyor ama tamamı aktarılmamış; bağlantı silinirse o parçalar da gider."})
        elif acik:
            engel.append({**kayit, "sebep": f"{kaynak} makinesinde açık iş var. Önce iş kapatılmalı."})
        elif not kp:
            engel.append({**kayit, "sebep": "Bağlantı zaten yok (başka biri değiştirmiş olabilir)."})
        else:
            degisiklikler.append(kayit)
    iz_metni = json.dumps({"ay": ay, "setup_dk": sim["setup_dk"], "aktarimlar": sim["aktarimlar"],
                           "degisiklikler": degisiklikler, "engel": engel},
                          sort_keys=True, ensure_ascii=False, default=str)
    return {"degisiklikler": degisiklikler, "kismi": kismi, "engel": engel, "ozet": sim["ozet"],
            "aktarimlar": sim["aktarimlar"], "iz": hashlib.sha256(iz_metni.encode()).hexdigest()}


def uygula_onizleme(db: Islem, ay: str, aktarimlar: list[dict], setup_dk: float) -> dict:
    return _plan(db, ay, aktarimlar, setup_dk)


def uygula(db: Islem, ay: str, aktarimlar: list[dict], setup_dk: float, iz: str, onay: bool,
           kullanici_id: int) -> dict:
    if onay is not True:
        raise VeriHatasi("Uygulamak için açık onay gerekir.")
    # Denetim ile yazma arasına kimse girmesin: kalıp takma ve ikinci "uygula" sırada bekler; kaynak makinelerin
    # satırı, işe başlarken alınan kilitle aynıdır (denetimden sonra başlayan işin altından kalıp çekilmesin).
    db.sira("kalip_takili")
    for kod in sorted({str(a.get("kaynak") or "")[:50] for a in aktarimlar}):
        makine_kilitle(db, kod)
    plan = _plan(db, ay, aktarimlar, setup_dk)
    if plan["iz"] != iz:
        raise VeriHatasi("Onayladığın plandan sonra veriler değişti. Onay ekranını yeniden aç ve kontrol et.", 409)
    if plan["engel"]:
        raise VeriHatasi("Uygulanamayan aktarımlar var; onay ekranındaki uyarıları giderin.", 409)
    for d in plan["degisiklikler"]:
        eski = db.tek("SELECT id, kalip_id, pres_id, parca_saniye FROM TblKalipPres WHERE id = ?", [d["kalip_pres_id"]])
        if eski and d["takili"]:   # kalıp kaynakta takılıydı: önce sökülür (takılıyken tanım silinemez)
            db.calistir("DELETE FROM TblKalipTakili WHERE kalip_id = ? AND pres_id = ?", [eski["kalip_id"], eski["pres_id"]])
        if not eski or not db.calistir("DELETE FROM TblKalipPres WHERE id = ?", [d["kalip_pres_id"]]):
            raise VeriHatasi("Onayladığın plandan sonra veriler değişti. Onay ekranını yeniden aç ve kontrol et.", 409)
        islem_kaydi.yaz(db, "TblKalipPres", d["kalip_pres_id"], "SIL",
                        eski={**eski, "kalip": d["kalip"], "pres": d["kaynak"], "sebep": "simülasyon uygulandı",
                              "takili_dustu": d["takili"],
                              "hedefler": d["hedefler"]}, kullanici_id=kullanici_id)
    islem_kaydi.yaz(db, "Simulasyon", 0, "ONAYLA",
                    yeni={"ay": ay, "setup_dk": float(setup_dk) if SETUP_ETKIN else 0.0,
                          "aktarimlar": plan["aktarimlar"],
                          "silinen_baglantilar": [{k: d[k] for k in ("kaynak", "kalip", "hedefler")}
                                                  for d in plan["degisiklikler"]],
                          "kismi": plan["kismi"], "ozet": plan["ozet"]}, kullanici_id=kullanici_id)
    return {"tamam": True, "silinen_baglanti": len(plan["degisiklikler"]), "kismi": len(plan["kismi"])}
