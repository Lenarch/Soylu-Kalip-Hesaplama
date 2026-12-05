"""
Kapasite uygulamasının SQLite veritabanı.

Tablolar
--------
aktarimlar   : İşlem kaydı. Her Excel yüklemesi (dosya + ay) bir satır. Geri alınabilir.
siparisler   : Ürün + firma bazında haftalık sipariş adetleri (yıl + hafta + ay ile)
backlog      : Ürün + firma bazında, AY AY backlog ve stok adetleri
operasyonlar : Ürünün operasyonları, presi, alternatifleri, parça başı saniye
urunler      : (İsteğe bağlı) ürün açıklaması

Kural (her yıl + ay için):
  - 'yerine' yükleme: o ayın önceki yüklemelerinin yerine geçer (aynı dosyanın güncel hali).
  - 'ekle' yükleme  : o ayın üstüne eklenir (ör. başka müşterinin dosyası).
  Geçerli = en son aktif 'yerine' yükleme + ondan sonraki aktif 'ekle' yüklemeleri.
  Aynı ürün + firma + hafta birden fazla geçerli yüklemede varsa en yenisi alınır.
Eski yüklemeler silinmez; geri alınan yükleme hesaptan çıkar, öncekiler tekrar geçerli olur.
aktarim_id'si boş (NULL) satırlar elle girilmiş kabul edilir ve her zaman geçerlidir.
"""
import os
import re
import sqlite3
from datetime import datetime

SCHEMA_VERSION = 5   # v4: operasyonlar.setup_dk | v5: presler, pres_cesitleri, operasyon_presleri, ayarlar

SCHEMA = """
CREATE TABLE IF NOT EXISTS aktarimlar (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    tarih         TEXT NOT NULL,                 -- yükleme zamanı
    dosya_adi     TEXT NOT NULL,
    sayfa         TEXT,
    yil           INTEGER NOT NULL,
    ay            TEXT NOT NULL,                 -- AĞUSTOS, EYLÜL ...
    ay_no         INTEGER NOT NULL,              -- 1..12 (sıralama için)
    haftalar      TEXT,                          -- "34,35"
    siparis_satir INTEGER NOT NULL DEFAULT 0,
    backlog_satir INTEGER NOT NULL DEFAULT 0,
    durum         TEXT NOT NULL DEFAULT 'aktif'  -- aktif / geri alındı
        CHECK (durum IN ('aktif', 'geri alındı')),
    geri_alma_tarihi TEXT,
    mod           TEXT NOT NULL DEFAULT 'yerine' -- yerine: aynı ayın öncekilerin yerine geçer
        CHECK (mod IN ('yerine', 'ekle')),       -- ekle  : aynı ayın üstüne eklenir (başka müşteri dosyası)
    kullanici     TEXT,                          -- yükleyen: Windows kullanıcısı @ bilgisayar
    geri_alan     TEXT                           -- geri alan kullanıcı
);

CREATE TABLE IF NOT EXISTS siparisler (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    aktarim_id  INTEGER REFERENCES aktarimlar(id),   -- boşsa elle girilmiş
    urun_kodu   TEXT    NOT NULL,
    firma       TEXT    NOT NULL DEFAULT '',
    yil         INTEGER NOT NULL,                  -- AYIN yılı (ARALIK 2026 -> 2026)
    hafta       INTEGER NOT NULL CHECK (hafta BETWEEN 1 AND 53),
    hafta_yili  INTEGER,                           -- HAFTANIN yılı (2026 ARALIK içindeki W1 -> 2027)
    ay          TEXT    NOT NULL,
    adet        REAL    NOT NULL DEFAULT 0 CHECK (adet >= 0),
    UNIQUE (aktarim_id, urun_kodu, firma, yil, hafta)
);
CREATE INDEX IF NOT EXISTS ix_siparisler_aktarim ON siparisler(aktarim_id);
CREATE INDEX IF NOT EXISTS ix_siparisler_urun ON siparisler(urun_kodu);
CREATE INDEX IF NOT EXISTS ix_siparisler_anahtar ON siparisler(urun_kodu, firma, yil, hafta);

CREATE TABLE IF NOT EXISTS backlog (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    aktarim_id    INTEGER REFERENCES aktarimlar(id),
    urun_kodu     TEXT NOT NULL,
    firma         TEXT NOT NULL DEFAULT '',
    yil           INTEGER NOT NULL,
    ay            TEXT NOT NULL,
    backlog_adet  REAL NOT NULL DEFAULT 0,
    stok_adet     REAL NOT NULL DEFAULT 0,
    UNIQUE (aktarim_id, urun_kodu, firma, yil, ay)
);
CREATE INDEX IF NOT EXISTS ix_backlog_aktarim ON backlog(aktarim_id);
CREATE INDEX IF NOT EXISTS ix_backlog_anahtar ON backlog(urun_kodu, firma, yil, ay);

CREATE TABLE IF NOT EXISTS urunler (
    urun_kodu   TEXT PRIMARY KEY,
    musteri     TEXT,                              -- MÜŞTERİ (v5'te operasyonlardan buraya taşındı)
    aciklama    TEXT
);

"""

# v5: presler, pres çeşitleri ve operasyon–pres bağlantıları ayrı tablolar.
# Tek tek komut listesi: taşıma tek işlem (BEGIN … COMMIT) içinde çalışsın diye executescript kullanılmaz.
SCHEMA_V5 = [
    """CREATE TABLE IF NOT EXISTS pres_cesitleri (
        id   INTEGER PRIMARY KEY AUTOINCREMENT,
        ad   TEXT NOT NULL UNIQUE                   -- Hızlı Pres, Krank, CNC, Ç.ALMA+RAYBA …
    )""",
    """CREATE TABLE IF NOT EXISTS presler (
        kod           TEXT PRIMARY KEY,             -- MK066
        tonaj         REAL CHECK (tonaj IS NULL OR tonaj >= 0),
        cesit_id      INTEGER REFERENCES pres_cesitleri(id) ON DELETE SET NULL,
        vardiya       REAL,                         -- günde vardiya   (boş = varsayılan)
        vardiya_saat  REAL,                         -- vardiya süresi  (boş = varsayılan)
        gun           REAL                          -- haftada gün     (boş = varsayılan)
    )""",
    """CREATE TABLE IF NOT EXISTS pres_hafta_gun (
        pres_kod  TEXT NOT NULL REFERENCES presler(kod) ON UPDATE CASCADE ON DELETE CASCADE,
        hafta_id  TEXT NOT NULL,                    -- "2026-W42"
        gun       REAL NOT NULL CHECK (gun >= 0),
        PRIMARY KEY (pres_kod, hafta_id)
    )""",
    """CREATE TABLE IF NOT EXISTS ayarlar (
        anahtar  TEXT PRIMARY KEY,
        deger    TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS operasyonlar (
        id                   INTEGER PRIMARY KEY AUTOINCREMENT,
        urun_kodu            TEXT NOT NULL REFERENCES urunler(urun_kodu) ON UPDATE CASCADE,
        operasyon_stok_kodu  TEXT,
        op_tonaj             REAL,                  -- BASILDIĞI PRES TONAJI'nın sayı kısmı (250 TON -> 250)
        islem_turu_id        INTEGER REFERENCES pres_cesitleri(id) ON DELETE SET NULL,  -- CNC, KRANK …
        uretim_saniye        REAL NOT NULL CHECK (uretim_saniye >= 0),
        setup_dk             REAL NOT NULL DEFAULT 0 CHECK (setup_dk >= 0)
    )""",
    "CREATE INDEX IF NOT EXISTS ix_operasyonlar_urun ON operasyonlar(urun_kodu)",
    # rol 'ana': üretim presi (birden çoksa AYNI ANDA çalışırlar, süre 1/n bölünür); 'alternatif': sırayla
    """CREATE TABLE IF NOT EXISTS operasyon_presleri (
        operasyon_id  INTEGER NOT NULL REFERENCES operasyonlar(id) ON DELETE CASCADE,
        pres_kod      TEXT NOT NULL REFERENCES presler(kod) ON UPDATE CASCADE,
        rol           TEXT NOT NULL CHECK (rol IN ('ana', 'alternatif')),
        sira          INTEGER NOT NULL,
        PRIMARY KEY (operasyon_id, rol, sira)
    )""",
    "CREATE INDEX IF NOT EXISTS ix_operasyon_presleri_pres ON operasyon_presleri(pres_kod)",
]

# Eski programın gördüğü düz operasyon listesi (uyum katmanı): yeni tabloları eski sütun adlarıyla gösterir.
# Aynı anda çalışan ana presler "MK171 + MK172" diye birleştirilir.
MULTI_PRESS_SEP = " + "
SCHEMA_V5_VIEWS = f"""
DROP VIEW IF EXISTS operasyonlar_duz;
CREATE VIEW operasyonlar_duz AS
SELECT o.id, u.musteri, o.urun_kodu, o.operasyon_stok_kodu,
       CASE WHEN o.op_tonaj IS NOT NULL THEN printf('%g', o.op_tonaj) || ' TON' ELSE k.ad END AS pres_tonaji,
       COALESCE((SELECT GROUP_CONCAT(pres_kod, '{MULTI_PRESS_SEP}') FROM
                   (SELECT pres_kod FROM operasyon_presleri WHERE operasyon_id = o.id AND rol = 'ana' ORDER BY sira)),
                '') AS uretim_presi,
       (SELECT pres_kod FROM operasyon_presleri WHERE operasyon_id = o.id AND rol = 'alternatif' AND sira = 1) AS alternatif_1,
       (SELECT pres_kod FROM operasyon_presleri WHERE operasyon_id = o.id AND rol = 'alternatif' AND sira = 2) AS alternatif_2,
       (SELECT pres_kod FROM operasyon_presleri WHERE operasyon_id = o.id AND rol = 'alternatif' AND sira = 3) AS alternatif_3,
       (SELECT pres_kod FROM operasyon_presleri WHERE operasyon_id = o.id AND rol = 'alternatif' AND sira = 4) AS alternatif_4,
       o.uretim_saniye, o.setup_dk, o.op_tonaj, k.ad AS islem_turu
FROM operasyonlar o
LEFT JOIN urunler u ON u.urun_kodu = o.urun_kodu
LEFT JOIN pres_cesitleri k ON k.id = o.islem_turu_id;
"""

# Görünümler her açılışta yeniden kurulur (veri tutmazlar).
SCHEMA_VIEWS = """
DROP VIEW IF EXISTS gecerli_backlog;
DROP VIEW IF EXISTS gecerli_siparisler;
DROP VIEW IF EXISTS gecerli_aktarimlar;

-- Hesapta kullanılan yüklemeler (her yıl + ay için):
--   en son aktif 'yerine' yükleme + ondan SONRA gelen aktif 'ekle' yüklemeleri
CREATE VIEW gecerli_aktarimlar AS
SELECT a.* FROM aktarimlar a
WHERE a.durum = 'aktif'
  AND a.id >= COALESCE((SELECT MAX(b.id) FROM aktarimlar b
                        WHERE b.durum = 'aktif' AND b.yil = a.yil AND b.ay = a.ay
                          AND b.mod = 'yerine'), 0);

-- Aynı ürün + firma + hafta birden fazla geçerli yüklemede varsa EN YENİSİ alınır (çift sayım olmaz)
CREATE VIEW gecerli_siparisler AS
SELECT s.* FROM siparisler s
WHERE s.aktarim_id IS NULL
   OR s.aktarim_id = (SELECT MAX(s2.aktarim_id) FROM siparisler s2
                      WHERE s2.aktarim_id IN (SELECT id FROM gecerli_aktarimlar)
                        AND s2.urun_kodu = s.urun_kodu AND s2.firma = s.firma
                        AND s2.yil = s.yil AND s2.hafta = s.hafta);

CREATE VIEW gecerli_backlog AS
SELECT k.* FROM backlog k
WHERE k.aktarim_id IS NULL
   OR k.aktarim_id = (SELECT MAX(k2.aktarim_id) FROM backlog k2
                      WHERE k2.aktarim_id IN (SELECT id FROM gecerli_aktarimlar)
                        AND k2.urun_kodu = k.urun_kodu AND k2.firma = k.firma
                        AND k2.yil = k.yil AND k2.ay = k.ay);
"""


def current_user() -> str:
    """İşlem kaydı için: Windows kullanıcı adı @ bilgisayar adı (ör. MONSTER@MONSTERPC)."""
    import getpass
    import socket
    try:
        user = getpass.getuser()
    except Exception:
        user = os.environ.get("USERNAME") or os.environ.get("USER") or "?"
    try:
        host = socket.gethostname()
    except Exception:
        host = os.environ.get("COMPUTERNAME") or "?"
    return f"{user}@{host}"


def normalize_firma(value) -> str:
    """Firma adını tek tip yapar: Türkçe büyük harf + tek boşluk. 'Valeo  bursa ' -> 'VALEO BURSA'."""
    if value is None:
        return ""
    s = str(value)
    if s.strip().lower() in ("nan", "none"):
        return ""
    s = " ".join(s.split())
    return s.replace("i", "İ").replace("ı", "I").upper()


def _normalize_firms_in_db(con):
    """Eski kayıtlarda farklı yazılmış firma adlarını tek tipe çevirir (aynı yüklemede çakışırsa adetleri birleştirir)."""
    for table, key_cols, sum_cols in (("siparisler", ("aktarim_id", "urun_kodu", "yil", "hafta"), ("adet",)),
                                      ("backlog", ("aktarim_id", "urun_kodu", "yil", "ay"), ("backlog_adet", "stok_adet"))):
        rows = con.execute(f"SELECT id, firma FROM {table}").fetchall()
        bad = [(rid, f, normalize_firma(f)) for rid, f in rows if (f or "") != normalize_firma(f)]
        for rid, old, new in bad:
            try:
                con.execute(f"UPDATE {table} SET firma=? WHERE id=?", (new, rid))
            except sqlite3.IntegrityError:
                # aynı yüklemede normalize hali zaten var -> adetleri ona ekle, bu satırı kaldır
                r = con.execute(f"SELECT {', '.join(key_cols)}, {', '.join(sum_cols)} FROM {table} WHERE id=?",
                                (rid,)).fetchone()
                keys, vals = r[:len(key_cols)], r[len(key_cols):]
                where = " AND ".join(f"{c} IS ?" for c in key_cols) + " AND firma=?"
                sets = ", ".join(f"{c} = {c} + ?" for c in sum_cols)
                con.execute(f"UPDATE {table} SET {sets} WHERE {where}", (*vals, *keys, new))
                con.execute(f"DELETE FROM {table} WHERE id=?", (rid,))


def hafta_yili(yil: int, ay_no: int, hafta: int) -> int:
    """Haftanın ait olduğu yıl. Aralık'taki W1, W2 ... bir sonraki yılın; Ocak'taki W52, W53 bir önceki yılın haftasıdır."""
    if ay_no == 12 and hafta < 10:
        return yil + 1
    if ay_no == 1 and hafta > 40:
        return yil - 1
    return yil


HAFTA_YILI_SQL = ("CASE WHEN ay='ARALIK' AND hafta<10 THEN yil+1 "
                  "WHEN ay='OCAK' AND hafta>40 THEN yil-1 ELSE yil END")


def connect(path: str) -> sqlite3.Connection:
    # timeout: dosya kısa süre kilitliyse (ör. OneDrive senkronu) hemen hata vermek yerine 15 sn bekle
    con = sqlite3.connect(path, timeout=15)
    con.execute("PRAGMA foreign_keys = ON")
    return con


def _columns(con, table):
    return [r[1] for r in con.execute(f"PRAGMA table_info({table})")]


def _migrate(con):
    """İlk sürümün (yıl/ay/işlem kaydı olmayan) BOŞ tablolarını yeni yapıya çevirir."""
    old = []
    if "siparisler" in _tables(con) and "aktarim_id" not in _columns(con, "siparisler"):
        old.append("siparisler")
    if "backlog" in _tables(con) and "aktarim_id" not in _columns(con, "backlog"):
        old.append("backlog")
    for t in old:
        n = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        if n:
            raise RuntimeError(f"'{t}' tablosu eski yapıda ve içinde {n} kayıt var. "
                               "Önce bu kayıtları yedekleyin; otomatik dönüştürme yapılmadı.")
        con.execute(f"DROP TABLE {t}")


def _tables(con):
    return {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}


class MigrationRequired(RuntimeError):
    """Veritabanı eski yapıda (v4 ve öncesi) ve içinde operasyon var: taşıma sihirbazıyla v5'e geçilmeli."""


def _is_old_ops(con) -> bool:
    """operasyonlar tablosu eski (düz) yapıda mı? (uretim_presi / alternatif_1..4 sütunlu)"""
    return "operasyonlar" in _tables(con) and "uretim_presi" in _columns(con, "operasyonlar")


def _upgrade_base(con):
    """Siparişler / backlog / aktarımlar / ürünler tablolarını kurar ve eski sürümlerin eksik sütunlarını ekler
    (veriye dokunmaz). Operasyonlar eski (düz) yapıdaysa satır sayısını, değilse None döner."""
    _migrate(con)
    con.executescript(SCHEMA)
    if "musteri" not in _columns(con, "urunler"):        # v5: müşteri ürüne taşındı
        con.execute("ALTER TABLE urunler ADD COLUMN musteri TEXT")
    old_rows = None
    if _is_old_ops(con):                                   # v4 ve öncesi: düz operasyon tablosu
        if "musteri" not in _columns(con, "operasyonlar"):
            con.execute("ALTER TABLE operasyonlar ADD COLUMN musteri TEXT")
        if "setup_dk" not in _columns(con, "operasyonlar"):   # v4: setup süresi (eski satırlar 0)
            con.execute("ALTER TABLE operasyonlar ADD COLUMN setup_dk REAL NOT NULL DEFAULT 0")
        old_rows = con.execute("SELECT COUNT(*) FROM operasyonlar").fetchone()[0]
    # önceki sürümde 'hafta_yili' yoktu: sütunu ekle ve var olan satırlar için hesapla
    if "hafta_yili" not in _columns(con, "siparisler"):
        con.execute("ALTER TABLE siparisler ADD COLUMN hafta_yili INTEGER")
    con.execute(f"UPDATE siparisler SET hafta_yili = {HAFTA_YILI_SQL} WHERE hafta_yili IS NULL")
    # önceki sürümde 'mod' yoktu: eski yüklemeler 'yerine' sayılır
    if "mod" not in _columns(con, "aktarimlar"):
        con.execute("ALTER TABLE aktarimlar ADD COLUMN mod TEXT NOT NULL DEFAULT 'yerine'")
    for col in ("kullanici", "geri_alan"):     # önceki sürümde kim yaptı bilgisi yoktu
        if col not in _columns(con, "aktarimlar"):
            con.execute(f"ALTER TABLE aktarimlar ADD COLUMN {col} TEXT")
    con.commit()
    return old_rows


def create_empty_db(path: str) -> str:
    """Tabloları oluşturur / eksikleri ekler (var olan veriye dokunmaz).
    Eski yapıdaki BOŞ operasyonlar tablosu sessizce v5'e çevrilir; içinde veri varsa MigrationRequired
    fırlatılır (pres adları için kullanıcıya sorulması gerekir – bkz. migration_problems / migrate_v5)."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    con = connect(path)
    try:
        old_rows = _upgrade_base(con)
        con.executescript(SCHEMA_VIEWS)
        _normalize_firms_in_db(con)
        if old_rows is None:                                   # v5 yapısı (yeni ya da taşınmış)
            for stmt in SCHEMA_V5:
                con.execute(stmt)
            con.executescript(SCHEMA_V5_VIEWS)
            con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        con.commit()
    finally:
        con.close()
    if old_rows == 0:            # eski yapı ama operasyon yok: sorulacak bir şey yok, doğrudan taşı
        migrate_v5(path, {}, backup=False)
    elif old_rows:
        raise MigrationRequired(
            f"Veritabanı eski yapıda ({old_rows} operasyon). Yeni sürüme geçmek için taşıma gerekiyor.")
    return path


# ----------------------------------------------------------------------
# v4 -> v5 taşıması (presler ayrı tablo). Pres adları sorunluysa kullanıcıya sorulur.
# ----------------------------------------------------------------------
VALID_PRESS = re.compile(r"^MK\d{3}$")          # beklenen pres adı düzeni: MK + 3 rakam
TONAJ_RE = re.compile(r"^\s*(\d+(?:[.,]\d+)?)\s*(?:TON)?\s*$", re.IGNORECASE)


def parse_tonaj(text):
    """'250 TON' -> (250.0, None);  'CNC' / 'HIZLI PRES' -> (None, 'CNC');  boş -> (None, None)."""
    if text is None:
        return None, None
    s = str(text).strip()
    if not s or s.upper() in ("NAN", "NONE"):
        return None, None
    m = TONAJ_RE.match(s)
    if m:
        return float(m.group(1).replace(",", ".")), None
    return None, normalize_firma(s)       # Türkçe büyük harf (çeşit listesiyle aynı yazım)


def split_press_cell(text) -> list:
    """Bir hücredeki pres adları: 'MK084 MK085' -> ['MK084', 'MK085'];  'MK171 + MK172' -> iki pres."""
    s = str(text or "").strip()
    if MULTI_PRESS_SEP.strip() in s:
        return [t.strip() for t in s.split(MULTI_PRESS_SEP.strip()) if t.strip()]
    tokens = re.findall(r"[A-ZÇĞİÖŞÜ]+\d+", s.upper())
    return tokens if len(tokens) >= 2 else ([s] if s else [])


def needs_migration(path: str) -> bool:
    """Veritabanı eski yapıda VE içinde operasyon var mı? (taşıma sihirbazı gerekir)"""
    if not path or not os.path.exists(path):
        return False
    con = sqlite3.connect(path, timeout=15)
    try:
        return _is_old_ops(con) and con.execute("SELECT COUNT(*) FROM operasyonlar").fetchone()[0] > 0
    finally:
        con.close()


def _old_operations(con):
    cols = _columns(con, "operasyonlar")
    want = ["id", "musteri", "urun_kodu", "operasyon_stok_kodu", "pres_tonaji", "uretim_presi",
            "alternatif_1", "alternatif_2", "alternatif_3", "alternatif_4", "uretim_saniye", "setup_dk"]
    sel = ", ".join(c if c in cols else f"NULL AS {c}" for c in want)
    return [dict(zip(want, r)) for r in con.execute(f"SELECT {sel} FROM operasyonlar ORDER BY id")]


def migration_problems(path: str) -> list:
    """Taşımadan önce kullanıcıya sorulacak pres adları.
    Her biri: {ad, tur: 'bos' | 'tek' | 'iki', ana: satır sayısı, alternatif: satır sayısı, oneri: [..]}"""
    con = sqlite3.connect(path, timeout=15)
    try:
        rows = _old_operations(con)
    finally:
        con.close()
    return _name_problems(rows, known=())


def press_name_problems(df, known) -> list:
    """Excel'den Al için: operasyon listesindeki düzensiz pres adları (taşıma sihirbazıyla aynı biçim).
    known: veritabanında zaten olan pres kodları (bunlar düzensiz yazılmış olsa da sorulmaz).
    Boş üretim presi sorulmaz (o satırlar zaten kırmızı işaretlenir)."""
    probs = _name_problems(df.to_dict("records"), known=known)
    return [p for p in probs if p["tur"] != "bos"]


def apply_press_decisions(df, decisions):
    """Sihirbaz seçimlerini düz operasyon listesine uygular (Excel'den Al): adlar eşlenir, 'aynı anda' presler
    'MK171 + MK172' olur, 'ilki ana' seçilince diğeri alternatiflere eklenir."""
    df = df.copy()
    alt_cols = ["alternatif_1", "alternatif_2", "alternatif_3", "alternatif_4"]
    for i, r in df.iterrows():
        ana, extra = _resolve(r["uretim_presi"], decisions, "ana")
        alts = []
        for c in alt_cols:
            alts += _resolve(r[c], decisions, "alternatif")[1]
        seen = set()
        alts = [a for a in alts + extra if not (a in seen or seen.add(a))]
        df.at[i, "uretim_presi"] = MULTI_PRESS_SEP.join(ana)
        for j, c in enumerate(alt_cols):
            df.at[i, c] = alts[j] if j < len(alts) else ""
    return df


def _name_problems(rows, known=()) -> list:
    import difflib
    known = set(known)
    ana, alt = {}, {}
    for r in rows:
        v = str(r["uretim_presi"] or "").strip()
        ana[v] = ana.get(v, 0) + 1
        for c in ("alternatif_1", "alternatif_2", "alternatif_3", "alternatif_4"):
            a = str(r[c] or "").strip()
            if a:
                alt[a] = alt.get(a, 0) + 1
    names = set(ana) | set(alt)
    valid = sorted({n for n in names if VALID_PRESS.match(n)} | {k for k in known if VALID_PRESS.match(k)})
    out = []
    for n in sorted(names, key=lambda x: (x != "", x)):
        if n and (VALID_PRESS.match(n) or n in known or MULTI_PRESS_SEP.strip() in n):
            continue
        tokens = split_press_cell(n)
        tur = "bos" if not n else ("iki" if len(tokens) >= 2 else "tek")
        oneri = tokens if tur == "iki" else difflib.get_close_matches(n, valid, n=3, cutoff=0.6) if n else []
        out.append({"ad": n, "tur": tur, "ana": ana.get(n, 0), "alternatif": alt.get(n, 0), "oneri": oneri,
                    "gecerli": valid})
    return out


def _resolve(value, decisions, rol):
    """Eski hücre değeri -> (ana presler, alternatif presler), kullanıcının sihirbazdaki seçimine göre.
    Seçim tipleri: aynen | esle (hedef) | yazim (hedef) | bolunur (aynı anda) | ana_alt."""
    v = str(value or "").strip()
    if not v:
        return [], []
    d = decisions.get(v) or {"tip": "aynen"}
    tip = d.get("tip", "aynen")
    if tip in ("esle", "yazim") and d.get("hedef"):
        presses = [d["hedef"]]
    elif tip in ("bolunur", "ana_alt"):
        presses = split_press_cell(v)
    else:
        presses = [v]
    if rol == "alternatif":
        return [], presses
    if tip == "ana_alt":
        return presses[:1], presses[1:]
    return presses, []


def migrate_v5(path: str, decisions: dict, cap: dict = None, backup: bool = True) -> dict:
    """Eski düz operasyon tablosunu v5 yapısına taşır. Tek işlem: hata olursa hiçbir şey değişmez.
    decisions: {eski ad: {"tip": ..., "hedef": ...}}  (migration_problems'taki adlar için)
    cap: {"default": {vardiya, saat, gun}, "machines": {pres: {..}}, "week_days": {pres: {hafta_id: gun}}}
    backup: True ise önce aynı klasöre 'kapasite_yedek_v4_YYYYMMDD_HHMM.db' kopyası alınır."""
    import shutil
    info = {"yedek": None}
    if backup:
        stamp = datetime.now().strftime("%Y%m%d_%H%M")
        base = os.path.splitext(os.path.abspath(path))[0]
        info["yedek"] = f"{base}_yedek_v4_{stamp}.db"
        shutil.copy2(path, info["yedek"])
    con = connect(path)
    _upgrade_base(con)                  # eski sürümlerin eksik sütunları (ör. urunler.musteri) önce eklenir
    con.isolation_level = None          # BEGIN / COMMIT elle: tablo silme + kurma tek işlem olsun
    try:
        con.execute("BEGIN")
        rows = _old_operations(con) if _is_old_ops(con) else []
        con.execute("DROP INDEX IF EXISTS ix_operasyonlar_urun")
        if "operasyonlar" in _tables(con) and _is_old_ops(con):
            con.execute("DROP TABLE operasyonlar")
        for stmt in SCHEMA_V5:
            con.execute(stmt)
        # pres çeşitleri (eski tonaj sütunundaki yazılar: CNC, KRANK, HIZLI PRES …)
        kind_id = {}

        def kind(name):
            if name not in kind_id:
                con.execute("INSERT OR IGNORE INTO pres_cesitleri(ad) VALUES (?)", (name,))
                kind_id[name] = con.execute("SELECT id FROM pres_cesitleri WHERE ad=?", (name,)).fetchone()[0]
            return kind_id[name]

        def press(code):
            con.execute("INSERT OR IGNORE INTO presler(kod) VALUES (?)", (code,))
            return code
        # ürünler: operasyonlardaki + siparişlerdeki + backlogdaki tüm kodlar; müşteri operasyonlardan
        codes = {r["urun_kodu"] for r in rows if r["urun_kodu"]}
        for t in ("siparisler", "backlog"):
            codes |= {c for (c,) in con.execute(f"SELECT DISTINCT urun_kodu FROM {t}")}
        con.executemany("INSERT OR IGNORE INTO urunler(urun_kodu) VALUES (?)", [(c,) for c in sorted(codes)])
        for r in rows:
            if r["musteri"] and str(r["musteri"]).strip():
                con.execute("UPDATE urunler SET musteri=? WHERE urun_kodu=? AND (musteri IS NULL OR musteri='')",
                            (str(r["musteri"]).strip(), r["urun_kodu"]))
        n_ops = n_links = 0
        for r in rows:
            ton, knd = parse_tonaj(r["pres_tonaji"])
            con.execute("INSERT INTO operasyonlar(id, urun_kodu, operasyon_stok_kodu, op_tonaj, islem_turu_id, "
                        "uretim_saniye, setup_dk) VALUES (?,?,?,?,?,?,?)",
                        (r["id"], r["urun_kodu"], r["operasyon_stok_kodu"] or None, ton, kind(knd) if knd else None,
                         float(r["uretim_saniye"] or 0), float(r["setup_dk"] or 0)))
            ana, extra = _resolve(r["uretim_presi"], decisions, "ana")
            alts = []
            for c in ("alternatif_1", "alternatif_2", "alternatif_3", "alternatif_4"):
                alts += _resolve(r[c], decisions, "alternatif")[1]
            alts += extra
            seen = set()
            alts = [a for a in alts if not (a in seen or seen.add(a))]
            for rol, presses in (("ana", ana), ("alternatif", alts)):
                for i, p in enumerate(presses, start=1):
                    con.execute("INSERT INTO operasyon_presleri(operasyon_id, pres_kod, rol, sira) VALUES (?,?,?,?)",
                                (r["id"], press(p), rol, i))
                    n_links += 1
            n_ops += 1
        # kapasite ayarları (bilgisayardaki ayar dosyasından, bir kez)
        if cap:
            for key, field in (("vardiya", "vardiya"), ("saat", "vardiya_saat"), ("gun", "gun")):
                if (cap.get("default") or {}).get(key) is not None:
                    con.execute("INSERT OR REPLACE INTO ayarlar(anahtar, deger) VALUES (?,?)",
                                (f"varsayilan_{field}", str(float(cap["default"][key]))))
            rename = lambda m: (_resolve(m, decisions, "ana")[0] or [m])[0]
            for m, vals in (cap.get("machines") or {}).items():
                if not str(m).strip():
                    continue
                code = press(rename(m))
                for key, field in (("vardiya", "vardiya"), ("saat", "vardiya_saat"), ("gun", "gun")):
                    if vals.get(key) is not None:
                        con.execute(f"UPDATE presler SET {field}=? WHERE kod=?", (float(vals[key]), code))
            for m, weeks in (cap.get("week_days") or {}).items():
                if not str(m).strip():
                    continue
                code = press(rename(m))
                for wid, g in weeks.items():
                    con.execute("INSERT OR REPLACE INTO pres_hafta_gun(pres_kod, hafta_id, gun) VALUES (?,?,?)",
                                (code, wid, float(g)))
        con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        con.execute("COMMIT")
        info.update(operasyon=n_ops, baglanti=n_links,
                    pres=con.execute("SELECT COUNT(*) FROM presler").fetchone()[0],
                    cesit=con.execute("SELECT COUNT(*) FROM pres_cesitleri").fetchone()[0])
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()
    create_empty_db(path)        # görünümleri (operasyonlar_duz vb.) kur
    return info


def check_db(path: str):
    """Dosya geçerli bir SQLite veritabanı mı? Sorun varsa açıklama döner, yoksa None.
    (Dosya yoksa None döner – o durum ayrıca ele alınır.)"""
    if not os.path.exists(path):
        return None
    if os.path.isdir(path):
        return "Seçilen yol bir klasör, veritabanı dosyası değil."
    try:
        size = os.path.getsize(path)
        if size:
            with open(path, "rb") as f:
                head = f.read(16)
            if head != b"SQLite format 3\x00":
                return ("Bu dosya geçerli bir veritabanı değil (SQLite dosyası değil). Yanlış dosya seçilmiş "
                        "veya dosya bozulmuş olabilir. Yedekten geri yükleyin ya da doğru .db dosyasını seçin.")
        con = sqlite3.connect(path, timeout=15)
        try:
            con.execute("SELECT count(*) FROM sqlite_master").fetchone()
        finally:
            con.close()
    except sqlite3.DatabaseError as e:
        return f"Veritabanı açılamadı ({e}). Dosya bozulmuş olabilir; yedekten geri yükleyin."
    except OSError as e:
        return f"Dosya okunamadı: {e}"
    return None


def is_network_path(path: str) -> bool:
    """Veritabanı ağ klasöründe mi? (\\\\sunucu\\paylaşım veya ağ sürücüsü)"""
    raw = str(path).strip()
    if raw.startswith("\\\\") or raw.startswith("//"):     # \\sunucu\paylaşım (UNC) – yazıldığı haliyle kontrol
        return True
    p = os.path.abspath(path)
    if p.startswith("\\\\") or p.startswith("//"):
        return True
    if os.name == "nt":
        try:
            import ctypes
            root = os.path.splitdrive(p)[0] + "\\"
            return ctypes.windll.kernel32.GetDriveTypeW(root) == 4   # DRIVE_REMOTE
        except Exception:
            return False
    return False


# --- Aynı veritabanını kimler açmış? (yanında küçük bir işaret dosyası) ---
SESSION_MAX_AGE_H = 12


def _sessions_file(path: str) -> str:
    return os.path.abspath(path) + ".kullanimda"


def _read_sessions(path: str) -> list:
    import json
    try:
        with open(_sessions_file(path), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _write_sessions(path: str, sessions: list):
    import json
    f = _sessions_file(path)
    try:
        if sessions:
            with open(f, "w", encoding="utf-8") as fh:
                json.dump(sessions, fh, ensure_ascii=False)
        elif os.path.exists(f):
            os.remove(f)
    except Exception:
        pass   # işaret dosyası yazılamazsa uygulama yine çalışır


def _fresh(sessions: list) -> list:
    now = datetime.now()
    out = []
    for s in sessions:
        try:
            if (now - datetime.fromisoformat(s["zaman"])).total_seconds() < SESSION_MAX_AGE_H * 3600:
                out.append(s)
        except Exception:
            pass
    return out


def _me() -> dict:
    return {"kullanici": current_user(), "pid": os.getpid()}


def other_sessions(path: str) -> list:
    """Bu veritabanını şu an açık tutan DİĞER oturumlar (12 saatten eskiler sayılmaz)."""
    me = _me()
    return [s for s in _fresh(_read_sessions(path))
            if not (s.get("kullanici") == me["kullanici"] and s.get("pid") == me["pid"])]


def register_session(path: str):
    me = _me()
    sessions = [s for s in _fresh(_read_sessions(path))
                if not (s.get("kullanici") == me["kullanici"] and s.get("pid") == me["pid"])]
    sessions.append({**me, "zaman": datetime.now().isoformat(timespec="seconds")})
    _write_sessions(path, sessions)


def unregister_session(path: str):
    me = _me()
    _write_sessions(path, [s for s in _fresh(_read_sessions(path))
                           if not (s.get("kullanici") == me["kullanici"] and s.get("pid") == me["pid"])])


def is_synced_folder(path: str) -> bool:
    """Veritabanı OneDrive / Dropbox / Google Drive gibi senkron klasöründe mi?"""
    p = os.path.abspath(path).replace("\\", "/").lower()
    return any(k in p for k in ("/onedrive", "/dropbox", "/google drive", "/googledrive", "/icloud"))


def ensure_schema(path: str):
    if os.path.exists(path):
        create_empty_db(path)


def table_counts(path: str) -> dict:
    con = connect(path)
    try:
        out = {}
        for t in ("siparisler", "backlog", "operasyonlar", "aktarimlar"):
            try:
                out[t] = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            except sqlite3.Error:
                out[t] = None
        return out
    finally:
        con.close()


# ----------------------------------------------------------------------
# İşlem kaydı (yükleme geçmişi)
# ----------------------------------------------------------------------
# ----------------------------------------------------------------------
# Operasyonlar (REFERANS PRES karşılığı) – uygulamadaki düzenleme ekranı için
# ----------------------------------------------------------------------
OP_COLUMNS = ["musteri", "urun_kodu", "operasyon_stok_kodu", "pres_tonaji", "uretim_presi",
              "alternatif_1", "alternatif_2", "alternatif_3", "alternatif_4", "uretim_saniye", "setup_dk"]
OP_NUMERIC = ("uretim_saniye", "setup_dk")
# v5: 'BASILDIĞI PRES TONAJI' ikiye ayrıldı. Düzenleme ekranı bu iki sütunu kullanır; boşsa (ör. Excel'den yeni
# gelen satır) kaydederken pres_tonaji yazısından ayrılır ('250 TON' -> tonaj, 'CNC' -> işlem türü).
OP_EXTRA = ["op_tonaj", "islem_turu"]


def load_operations(path: str):
    import pandas as pd
    create_empty_db(path)
    con = connect(path)
    try:
        # v5: düz görünüm (presler / çeşitler / ürünler ayrı tablolarda; eski sütun adlarıyla birleştirilir)
        df = pd.read_sql_query(f"SELECT {', '.join(OP_COLUMNS + OP_EXTRA)} FROM operasyonlar_duz ORDER BY id", con)
    finally:
        con.close()
    for c in OP_COLUMNS:
        if c not in OP_NUMERIC:
            df[c] = df[c].fillna("").astype(str).str.strip()
    for c in OP_NUMERIC:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0.0)
    df["op_tonaj"] = pd.to_numeric(df["op_tonaj"], errors="coerce")
    df["islem_turu"] = df["islem_turu"].fillna("").astype(str)
    return df


def save_operations(path: str, df) -> int:
    """Operasyon listesini (düz, REFERANS PRES düzeninde) veritabanına yazar; eski listenin YERİNE geçer.
    v5: satırlar ürün / operasyon / pres bağlantılarına dağıtılır. Listede olmayan presler ve işlem türleri
    kendiliğinden eklenir; presler ve ürünler silinmez. 'uretim_presi' içinde 'MK171 + MK172' = aynı anda
    çalışan presler. Tek işlem: hata olursa eski hali kalır."""
    create_empty_db(path)
    import pandas as pd
    df = df.copy()
    if "setup_dk" not in df.columns:   # eski taslak / eski kod: setup yok
        df["setup_dk"] = 0.0
    rows = []
    cols = OP_COLUMNS + [c for c in OP_EXTRA if c in df.columns]
    for r in df[cols].to_dict("records"):
        d = dict(r)
        for c in OP_NUMERIC:   # boş / sayı olmayan -> 0
            v = pd.to_numeric(d[c], errors="coerce")
            d[c] = float(v) if pd.notna(v) and v > 0 else 0.0
        for c in OP_COLUMNS:
            if c not in OP_NUMERIC:
                d[c] = "" if d[c] is None or (isinstance(d[c], float) and pd.isna(d[c])) else str(d[c]).strip()
        # tonaj / işlem türü: düzenleme ekranında ayrı girildiyse onlar, yoksa 'BASILDIĞI PRES TONAJI' yazısından
        ton = pd.to_numeric(d.get("op_tonaj"), errors="coerce")
        knd = d.get("islem_turu")
        knd = "" if knd is None or (isinstance(knd, float) and pd.isna(knd)) else str(knd).strip()
        if pd.notna(ton) or knd:
            d["_ton"], d["_kind"] = (float(ton) if pd.notna(ton) else None), (normalize_firma(knd) or None)
        else:
            d["_ton"], d["_kind"] = parse_tonaj(d["pres_tonaji"])
        rows.append(d)
    con = connect(path)
    con.isolation_level = None
    try:
        con.execute("BEGIN")
        con.execute("DELETE FROM operasyon_presleri")
        con.execute("DELETE FROM operasyonlar")
        kinds = {}
        for d in rows:
            con.execute("INSERT OR IGNORE INTO urunler(urun_kodu) VALUES (?)", (d["urun_kodu"],))
            if d["musteri"]:
                con.execute("UPDATE urunler SET musteri=? WHERE urun_kodu=?", (d["musteri"], d["urun_kodu"]))
            ton, knd = d["_ton"], d["_kind"]
            kid = None
            if knd:
                if knd not in kinds:
                    con.execute("INSERT OR IGNORE INTO pres_cesitleri(ad) VALUES (?)", (knd,))
                    kinds[knd] = con.execute("SELECT id FROM pres_cesitleri WHERE ad=?", (knd,)).fetchone()[0]
                kid = kinds[knd]
            cur = con.execute("INSERT INTO operasyonlar(urun_kodu, operasyon_stok_kodu, op_tonaj, islem_turu_id, "
                              "uretim_saniye, setup_dk) VALUES (?,?,?,?,?,?)",
                              (d["urun_kodu"], d["operasyon_stok_kodu"] or None, ton, kid,
                               d["uretim_saniye"], d["setup_dk"]))
            oid = cur.lastrowid
            ana = [t.strip() for t in d["uretim_presi"].split(MULTI_PRESS_SEP.strip()) if t.strip()]
            alts = [d[c] for c in ("alternatif_1", "alternatif_2", "alternatif_3", "alternatif_4") if d[c]]
            for rol, presses in (("ana", ana), ("alternatif", alts)):
                for i, p in enumerate(presses, start=1):
                    con.execute("INSERT OR IGNORE INTO presler(kod) VALUES (?)", (p,))
                    con.execute("INSERT INTO operasyon_presleri(operasyon_id, pres_kod, rol, sira) VALUES (?,?,?,?)",
                                (oid, p, rol, i))
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()
    return len(rows)


# ----------------------------------------------------------------------
# Siparişler penceresi: hesaptaki siparişleri görme ve elle düzenleme
# ----------------------------------------------------------------------
AY_ADLARI = ["OCAK", "ŞUBAT", "MART", "NİSAN", "MAYIS", "HAZİRAN",
             "TEMMUZ", "AĞUSTOS", "EYLÜL", "EKİM", "KASIM", "ARALIK"]
MANUAL_FILE = "Elle düzenleme"


def load_valid_orders(path: str):
    """Hesapta kullanılan siparişler (adet > 0), kaynağıyla birlikte."""
    import pandas as pd
    create_empty_db(path)
    con = connect(path)
    try:
        df = pd.read_sql_query("""
            SELECT s.urun_kodu, s.firma, s.yil, s.ay, s.hafta, s.hafta_yili, s.adet, s.aktarim_id,
                   COALESCE(a.dosya_adi, 'elle girilmiş') AS kaynak, COALESCE(a.tarih, '') AS tarih
            FROM gecerli_siparisler s LEFT JOIN aktarimlar a ON a.id = s.aktarim_id
            WHERE s.adet > 0""", con)
    finally:
        con.close()
    df["firma"] = df["firma"].fillna("")
    return df


def save_manual_orders(path: str, changes, aciklama: str = "") -> list:
    """Elle yapılan sipariş değişikliklerini yazar. changes: [{urun_kodu, firma, yil, ay, hafta, adet}, ...]
    adet = 0 -> sipariş silinir (hesaptan çıkar). Her yıl + ay için bir 'Elle düzenleme' yüklemesi (mod='ekle')
    oluşturulur; Aktarımlar sekmesinden geri alınabilir. Tek işlem: hata olursa hiçbiri yazılmaz."""
    from collections import defaultdict
    create_empty_db(path)
    groups = defaultdict(list)
    for c in changes:
        groups[(int(c["yil"]), c["ay"])].append(c)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ids = []
    con = connect(path)
    try:
        with con:
            for (yil, ay), rows in sorted(groups.items(), key=lambda kv: (kv[0][0], AY_ADLARI.index(kv[0][1]))):
                ay_no = AY_ADLARI.index(ay) + 1
                cur = con.execute(
                    "INSERT INTO aktarimlar(tarih, dosya_adi, sayfa, yil, ay, ay_no, haftalar, siparis_satir, "
                    "backlog_satir, mod, kullanici) VALUES (?,?,?,?,?,?,?,?,0,'ekle',?)",
                    (now, MANUAL_FILE, aciklama or None, yil, ay, ay_no,
                     ",".join(str(h) for h in sorted({int(r["hafta"]) for r in rows})),
                     sum(1 for r in rows if float(r["adet"]) > 0), current_user()))
                aid = cur.lastrowid
                con.executemany(
                    "INSERT INTO siparisler(aktarim_id, urun_kodu, firma, yil, hafta, hafta_yili, ay, adet) "
                    "VALUES (?,?,?,?,?,?,?,?)",
                    [(aid, r["urun_kodu"], normalize_firma(r.get("firma")), yil, int(r["hafta"]),
                      hafta_yili(yil, ay_no, int(r["hafta"])), ay, float(r["adet"])) for r in rows])
                ids.append(aid)
    finally:
        con.close()
    return ids


def list_imports(path: str):
    """Tüm yüklemeler, en yeni en üstte. 'gecerli' = hesapta kullanılıyor mu."""
    con = connect(path)
    try:
        rows = con.execute("""
            SELECT a.id, a.tarih, a.dosya_adi, a.sayfa, a.yil, a.ay, a.haftalar,
                   a.siparis_satir, a.backlog_satir, a.durum, a.mod, a.kullanici, a.geri_alan, a.geri_alma_tarihi,
                   CASE WHEN g.id IS NULL THEN 0 ELSE 1 END AS gecerli
            FROM aktarimlar a LEFT JOIN gecerli_aktarimlar g ON g.id = a.id
            ORDER BY a.id DESC""").fetchall()
        cols = ["id", "tarih", "dosya_adi", "sayfa", "yil", "ay", "haftalar",
                "siparis_satir", "backlog_satir", "durum", "mod", "kullanici", "geri_alan", "geri_alma_tarihi",
                "gecerli"]
        return [dict(zip(cols, r)) for r in rows]
    finally:
        con.close()


def undo_import(path: str, aktarim_id: int):
    """Yüklemeyi geri alır (veri silinmez, yükleme 'geri alındı' olur; varsa bir önceki yükleme geçerli olur)."""
    con = connect(path)
    try:
        cur = con.execute("UPDATE aktarimlar SET durum='geri alındı', geri_alma_tarihi=?, geri_alan=? "
                          "WHERE id=? AND durum='aktif'",
                          (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), current_user(), aktarim_id))
        con.commit()
        return cur.rowcount == 1
    finally:
        con.close()


# ----------------------------------------------------------------------
# Presler, pres çeşitleri ve kapasite (v5)
# ----------------------------------------------------------------------
CAP_DEFAULTS = {"vardiya": 3.0, "saat": 7.0, "gun": 5.0}       # 3 vardiya × 7 saat × 5 gün = 105 sa/hafta
CAP_DB_FIELDS = (("vardiya", "vardiya"), ("saat", "vardiya_saat"), ("gun", "gun"))   # programdaki ad -> sütun


class PressError(ValueError):
    """Pres / çeşit işlemi yapılamadı (kullanıcıya gösterilecek açıklama)."""


def load_kinds(path: str) -> list:
    """Pres çeşitleri / işlem türleri: [(id, ad), ...] ada göre sıralı."""
    create_empty_db(path)
    con = connect(path)
    try:
        return con.execute("SELECT id, ad FROM pres_cesitleri ORDER BY ad").fetchall()
    finally:
        con.close()


def save_kind(path: str, name: str, kind_id: int = None) -> int:
    """Çeşit ekler (kind_id yok) veya yeniden adlandırır. Aynı ad varsa PressError."""
    name = normalize_firma(name)          # Türkçe büyük harf + tek boşluk: 'mekanik' -> 'MEKANİK'
    if not name:
        raise PressError("Çeşit adı boş olamaz.")
    con = connect(path)
    try:
        hit = con.execute("SELECT id FROM pres_cesitleri WHERE ad=?", (name,)).fetchone()
        if hit and hit[0] != kind_id:
            raise PressError(f"'{name}' zaten listede var.")
        with con:
            if kind_id is None:
                return con.execute("INSERT INTO pres_cesitleri(ad) VALUES (?)", (name,)).lastrowid
            con.execute("UPDATE pres_cesitleri SET ad=? WHERE id=?", (name, kind_id))
            return kind_id
    finally:
        con.close()


def delete_kind(path: str, kind_id: int) -> int:
    """Çeşidi siler; bu çeşitteki preslerin / operasyonların çeşidi boşalır. Etkilenen kayıt sayısını döner."""
    con = connect(path)
    try:
        n = (con.execute("SELECT COUNT(*) FROM presler WHERE cesit_id=?", (kind_id,)).fetchone()[0]
             + con.execute("SELECT COUNT(*) FROM operasyonlar WHERE islem_turu_id=?", (kind_id,)).fetchone()[0])
        with con:
            con.execute("DELETE FROM pres_cesitleri WHERE id=?", (kind_id,))
        return n
    finally:
        con.close()


def kind_usage(path: str, kind_id: int) -> tuple:
    """(bu çeşitteki pres sayısı, bu işlem türündeki operasyon sayısı)"""
    con = connect(path)
    try:
        return (con.execute("SELECT COUNT(*) FROM presler WHERE cesit_id=?", (kind_id,)).fetchone()[0],
                con.execute("SELECT COUNT(*) FROM operasyonlar WHERE islem_turu_id=?", (kind_id,)).fetchone()[0])
    finally:
        con.close()


def load_presses(path: str):
    """Pres kartları + kaç operasyonda kullanıldığı (ana / alternatif)."""
    import pandas as pd
    create_empty_db(path)
    con = connect(path)
    try:
        df = pd.read_sql_query("""
            SELECT p.kod, p.tonaj, k.ad AS cesit, p.vardiya, p.vardiya_saat, p.gun,
                   (SELECT COUNT(DISTINCT operasyon_id) FROM operasyon_presleri WHERE pres_kod=p.kod AND rol='ana') AS ana_op,
                   (SELECT COUNT(DISTINCT operasyon_id) FROM operasyon_presleri WHERE pres_kod=p.kod AND rol='alternatif') AS alt_op
            FROM presler p LEFT JOIN pres_cesitleri k ON k.id = p.cesit_id
            ORDER BY p.kod""", con)
    finally:
        con.close()
    df["cesit"] = df["cesit"].fillna("")
    return df


def save_press(path: str, rec: dict, old_code: str = None) -> str:
    """Pres kartını kaydeder. rec: {kod, tonaj, cesit (ad veya ''), vardiya, vardiya_saat, gun} (boş = None).
    old_code verilip kod değiştiyse yeniden adlandırılır: operasyonlar ve hafta ayarları kendiliğinden yeni koda geçer.
    Yeni kod başka bir preste varsa PressError (birleştirme ayrı işlem)."""
    code = str(rec.get("kod") or "").strip()
    if not code:
        raise PressError("Pres kodu boş olamaz.")
    create_empty_db(path)
    con = connect(path)
    try:
        exists = con.execute("SELECT 1 FROM presler WHERE kod=?", (code,)).fetchone()
        if exists and code != old_code:
            raise PressError(f"'{code}' adında bir pres zaten var. İki presi tek pres yapmak için 'Birleştir'i kullanın.")
        kind = (rec.get("cesit") or "").strip()
        with con:
            kid = None
            if kind:
                con.execute("INSERT OR IGNORE INTO pres_cesitleri(ad) VALUES (?)", (kind,))
                kid = con.execute("SELECT id FROM pres_cesitleri WHERE ad=?", (kind,)).fetchone()[0]
            if old_code and old_code != code:
                con.execute("UPDATE presler SET kod=? WHERE kod=?", (code, old_code))   # ON UPDATE CASCADE
            con.execute("INSERT INTO presler(kod) VALUES (?) ON CONFLICT(kod) DO NOTHING", (code,))
            con.execute("UPDATE presler SET tonaj=?, cesit_id=?, vardiya=?, vardiya_saat=?, gun=? WHERE kod=?",
                        (rec.get("tonaj"), kid, rec.get("vardiya"), rec.get("vardiya_saat"), rec.get("gun"), code))
        return code
    finally:
        con.close()


def delete_press(path: str, code: str):
    """Presi siler. Bir operasyonda (ana ya da alternatif) kullanılıyorsa PressError: önce birleştirilmeli."""
    con = connect(path)
    try:
        n = con.execute("SELECT COUNT(*) FROM operasyon_presleri WHERE pres_kod=?", (code,)).fetchone()[0]
        if n:
            raise PressError(f"{code} {n} operasyonda kullanılıyor; silinemez. Başka bir prese 'Birleştir' ya da "
                             "Operasyonlar'dan değiştirin.")
        with con:
            con.execute("DELETE FROM presler WHERE kod=?", (code,))      # hafta ayarları da silinir (CASCADE)
    finally:
        con.close()


def merge_presses(path: str, source: str, target: str) -> int:
    """source presin bütün operasyon bağlantılarını target'a taşır ve source'u siler (ör. MK0170 -> MK170).
    Hafta gün ayarları target'ta yoksa taşınır. Taşınan bağlantı sayısını döner."""
    if source == target:
        raise PressError("Aynı pres seçildi.")
    con = connect(path)
    try:
        if not con.execute("SELECT 1 FROM presler WHERE kod=?", (target,)).fetchone():
            raise PressError(f"{target} bulunamadı.")
        with con:
            n = con.execute("UPDATE operasyon_presleri SET pres_kod=? WHERE pres_kod=?", (target, source)).rowcount
            con.execute("INSERT OR IGNORE INTO pres_hafta_gun(pres_kod, hafta_id, gun) "
                        "SELECT ?, hafta_id, gun FROM pres_hafta_gun WHERE pres_kod=?", (target, source))
            con.execute("DELETE FROM presler WHERE kod=?", (source,))
        return n
    finally:
        con.close()


def load_capacity(path: str) -> dict:
    """Kapasite ayarları (CapacityPlan için): {"default": {vardiya, saat, gun}, "machines": {pres: {..}},
    "week_days": {pres: {"2026-W42": 6}}}. Boş alanlar varsayılanı kullanır."""
    create_empty_db(path)
    con = connect(path)
    try:
        stored = dict(con.execute("SELECT anahtar, deger FROM ayarlar").fetchall())
        default = {}
        for key, col in CAP_DB_FIELDS:
            try:
                default[key] = float(stored[f"varsayilan_{col}"])
            except (KeyError, TypeError, ValueError):
                default[key] = CAP_DEFAULTS[key]
        machines = {}
        for row in con.execute("SELECT kod, vardiya, vardiya_saat, gun FROM presler"):
            vals = {key: row[i + 1] for i, (key, _) in enumerate(CAP_DB_FIELDS) if row[i + 1] is not None}
            if vals:
                machines[row[0]] = vals
        week_days = {}
        for code, wid, g in con.execute("SELECT pres_kod, hafta_id, gun FROM pres_hafta_gun"):
            week_days.setdefault(code, {})[wid] = g
        return {"default": default, "machines": machines, "week_days": week_days}
    finally:
        con.close()


def save_capacity(path: str, cap: dict):
    """Kapasite ayarlarını yazar (Kapasite sekmesi). Listede olmayan pres kodları için pres kartı açılır.
    machines'te olmayan preslerin kapasite alanları boşaltılır (= varsayılan). Tek işlem."""
    create_empty_db(path)
    con = connect(path)
    try:
        with con:
            for key, col in CAP_DB_FIELDS:
                con.execute("INSERT OR REPLACE INTO ayarlar(anahtar, deger) VALUES (?,?)",
                            (f"varsayilan_{col}", str(float(cap["default"][key]))))
            con.execute("UPDATE presler SET vardiya=NULL, vardiya_saat=NULL, gun=NULL")
            for code, vals in (cap.get("machines") or {}).items():
                if not str(code).strip():
                    continue
                con.execute("INSERT OR IGNORE INTO presler(kod) VALUES (?)", (code,))
                for key, col in CAP_DB_FIELDS:
                    if vals.get(key) is not None:
                        con.execute(f"UPDATE presler SET {col}=? WHERE kod=?", (float(vals[key]), code))
            con.execute("DELETE FROM pres_hafta_gun")
            for code, weeks in (cap.get("week_days") or {}).items():
                if not str(code).strip():
                    continue
                con.execute("INSERT OR IGNORE INTO presler(kod) VALUES (?)", (code,))
                con.executemany("INSERT INTO pres_hafta_gun(pres_kod, hafta_id, gun) VALUES (?,?,?)",
                                [(code, wid, float(g)) for wid, g in weeks.items()])
    finally:
        con.close()


if __name__ == "__main__":
    import sys
    p = sys.argv[1] if len(sys.argv) > 1 else "kapasite.db"
    create_empty_db(p)
    print("Oluşturuldu:", os.path.abspath(p), table_counts(p))
