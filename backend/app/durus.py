"""Duruş sebepleri.

Liste veritabanındadır (TblDurusSebebi); vardiya amiri ve müdür "Duruş sebepleri" ekranından düzenler. İlk 13 sebebin
dakikası iş kaydının kendi sütununda (aşağıdaki liste), sonradan eklenenlerinki TblKayitDurus'ta durur. İkisi de iş
kaydında aynı biçimde görünür: anahtar, ilk 13'te sütun adı ("pres_arizasi"), eklenenlerde "s<id>" ("s14").
"""
from .db import Islem

TEMEL_SEBEPLER: list[tuple[str, str, str | None]] = [      # (sütun, ad, kaynak): kurulumdaki ilk hal
    ("vardiya_basi_olcum", "Vardiya başı ölçüm", "ISCI"),
    ("ara_olcum", "Ara ölçüm", "ISCI"),
    ("kalipci_mudahelesi", "Kalıpçı müdahalesi", "KALIP"),
    ("transfer_kol_ayari", "Transfer kol ayarı", "MAKINE"),
    ("cift_basma_onleme", "Çift basma önleme", "MAKINE"),
    ("kalip_temizlik", "Kalıp temizlik", "KALIP"),
    ("pres_arizasi", "Pres arızası", "MAKINE"),
    ("destacker_ayari", "Destacker ayarı", "MAKINE"),
    ("kalip_degisimi", "Kalıp değişimi", "KALIP"),
    ("parca_kasasi_bekleme", "Parça kasası bekleme", "ISCI"),
    ("hurda_kasasi_bekleme", "Hurda kasası bekleme", "ISCI"),
    ("yanlis_basma_olcusel_ayar", "Yanlış basma / ölçüsel ayar", "ISCI"),
    ("diger_durus", "Diğer", None),
]

DURUS_SUTUNLARI = [s for s, _, _ in TEMEL_SEBEPLER]
KAYNAKLAR = {"ISCI": "İşçi kaynaklı", "KALIP": "Kalıp kaynaklı", "MAKINE": "Makine kaynaklı"}

DIGER = "diger_durus"           # listede olmayan olay: sebebi diger_aciklama'ya yazılır; her zaman görünür, değiştirilemez
DIGER_ACIKLAMA = "diger_aciklama"
DURUS_SINIRI_DK = 660  # tek bir duruş en fazla 11 saat


def sebepler(db: Islem) -> list[dict]:
    """Kaldırılmış olanlar dahil bütün sebepler: önce ilk liste, sonra eklenenler, en sonda "Diğer"."""
    return [{"id": r["id"], "ad": r["sutun"] or f"s{r['id']}", "etiket": r["ad"], "kaynak": r["kaynak"],
             "makine_id": r["makine_id"], "makine": r["makine"], "kalip_id": r["kalip_id"], "kalip": r["kalip"],
             "aktif": bool(r["aktif"]), "sabit": r["sutun"] == DIGER}
            for r in db.sorgu(
                "SELECT s.id, s.ad, s.kaynak, s.makine_id, m.makine_kodu AS makine, s.kalip_id, k.referans_id AS kalip, s.aktif, s.sutun "
                "FROM TblDurusSebebi s LEFT JOIN TblMakine m ON m.id = s.makine_id LEFT JOIN TblKalip k ON k.id = s.kalip_id "
                f"ORDER BY CASE WHEN s.sutun = '{DIGER}' THEN 2 WHEN s.sutun IS NOT NULL THEN 0 ELSE 1 END, s.id")]


def makinede(db: Islem, makine_kodu: str, yalniz_takili: bool) -> list[dict]:
    """Bütün sebepler; "uygun": bu makinede seçilebilir (açık, ve genel ya da bu makineye / kalıba bağlı).
    yalniz_takili: işçi yalnız ŞU AN takılı kalıbın sebeplerini görür; amir eski işi düzeltirken bu prese
    tanımlı kalıpların hepsini (o günkü kalıp sökülmüş olabilir)."""
    m = db.tek("SELECT id FROM TblMakine WHERE makine_kodu = ?", [makine_kodu])
    mid = m["id"] if m else None
    tablo = "TblKalipTakili" if yalniz_takili else "TblKalipPres"
    kaliplar = {r["kalip_id"] for r in db.sorgu(f"SELECT kalip_id FROM {tablo} WHERE pres_id = ?", [mid])}
    return [{**s, "uygun": s["aktif"] and s["makine_id"] in (None, mid) and (s["kalip_id"] is None or s["kalip_id"] in kaliplar)}
            for s in sebepler(db)]
