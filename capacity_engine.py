import pandas as pd
import numpy as np
import re
import sqlite3
import os
from typing import List, Optional, Dict, Tuple


def normalize_code(value) -> str:
    """Ürün kodunu tek tip metne çevirir: 12345.0 -> '12345', NaN -> '', '1011240t' -> '1011240T'.
    Büyük harfe çevrilir; böylece büyük/küçük harf farkı eşleşmeyi bozmaz."""
    if pd.isna(value):
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    s = str(value).strip()
    if re.fullmatch(r"\d+\.0+", s):
        s = s.split(".")[0]
    s = s.upper()
    if s in ("NAN", "NONE"):
        return ""
    return s


def normalize_machine(value) -> str:
    """[DÜZELTME 6] Makine adını tek tip yapar: ' mk 5 ' -> 'MK5'. Hem dosyadaki sütunlar hem de parametre için kullanılır."""
    if pd.isna(value):
        return ""
    s = str(value).strip().upper().replace("MK ", "MK")
    if s in ("NAN", "NONE"):
        return ""
    return s


class CapacityPlan:
    """Makine kapasitesi: günde kaç vardiya × vardiya kaç saat × haftada kaç gün.
    default : {"vardiya": 3, "saat": 7, "gun": 5}
    machines: {"MK066": {"vardiya": 2}, ...}        (eksik alan -> varsayılan)
    week_days: {"MK066": {"2026-W42": 6}, ...}      (o hafta farklı gün sayısı, ör. hafta sonu mesaisi / tatil)"""

    def __init__(self, default: dict, machines: Optional[dict] = None, week_days: Optional[dict] = None):
        self.default = default
        self.machines = machines or {}
        self.week_days = week_days or {}

    def _get(self, m, key) -> float:
        v = self.machines.get(m, {}).get(key)
        return float(self.default[key] if v is None else v)

    def shifts(self, m) -> float:
        return self._get(m, "vardiya")

    def shift_hours(self, m) -> float:
        return self._get(m, "saat")

    def daily(self, m) -> float:
        return self.shifts(m) * self.shift_hours(m)

    def days(self, m, week_id=None) -> float:
        v = self.week_days.get(m, {}).get(week_id) if week_id else None
        return float(self._get(m, "gun") if v is None else v)

    def weekly(self, m, week_id=None) -> float:
        """Haftalık kapasite (saat). week_id verilmezse standart hafta (varsayılan gün sayısı)."""
        return self.daily(m) * self.days(m, week_id)

    def key(self) -> str:
        """Ayarların özeti (değişti mi kontrolü için)."""
        import json
        return json.dumps([self.default, self.machines, self.week_days], sort_keys=True)


class CapacityEngine:
    def __init__(self, plan_file: str, op_file: str):
        self.plan_file = plan_file
        self.op_file = op_file
        self.df_plan = None
        self.df_op = None
        self.week_month_map: Dict[str, str] = {}
        self.available_months: List[str] = []
        self.week_columns: List[str] = []
        self.backlog_columns: List[str] = []
        self.unmapped_df = None
        self.merged_df = None
        self.ref_col: str = "REFERANS"
        self.warnings: List[str] = []
        self.backlog_month_map: Dict[str, List[str]] = {}
        self.extra_qty_columns: List[str] = []
        self.backlog_used_month: Optional[str] = None
        self.week_ids: Dict[str, str] = {}   # hafta sütunu -> kalıcı kimlik ("2026-W42")
        self.press_info: Dict[str, dict] = {}  # pres kodu -> {"tonaj": 250.0 | None, "cesit": "KRANK"}

    def load_data(self, plan_sheet: str = "Diğer müşteriler DAHİL", op_sheet: str = "Uyum Operasyon Bazlı Saniyeler"):
        """Excel dosyalarını okur, aylar ve haftaları dinamik haritalandırır."""
        # 1. Plan Dosyasını Oku (3. satır Aylar, 4. satır Sütunlar)
        raw_plan = pd.read_excel(self.plan_file, sheet_name=plan_sheet, header=None)

        month_row = raw_plan.iloc[2].ffill()  # Sağ hücrelere doğru ayı yay
        header_row = raw_plan.iloc[3]

        self.df_plan = raw_plan.iloc[4:].copy()
        # Aynı başlık birden fazla kez geçebilir (ör. her ayın altında "TOPLAM"):
        # tekrar edenlere .1, .2 eki verip sütun adlarını benzersiz yap
        names, seen = [], {}
        for i, col in enumerate(header_row):
            base = str(col).strip() if pd.notna(col) and str(col).strip() else f"COL_{i}"
            n = seen.get(base, 0)
            seen[base] = n + 1
            names.append(base if n == 0 else f"{base}.{n}")
        self.df_plan.columns = names

        # Referans sütununu bul
        ref_col = next((c for c in self.df_plan.columns if "REFERANS" in c.upper() or "ÜRÜN" in c.upper()), "REFERANS")
        self.ref_col = ref_col
        # [DÜZELTME 1] Kodları tek tip metne çevir
        self.df_plan[ref_col] = self.df_plan[ref_col].apply(normalize_code)

        # [DÜZELTME 5] Boş referanslı satırları ve TOPLAM satırlarını at
        ref_upper = self.df_plan[ref_col].str.upper()
        self.df_plan = self.df_plan[
            (self.df_plan[ref_col] != "") & (~ref_upper.str.contains("TOPLAM", na=False))
        ].copy()

        # Hafta (W...) ve Backlog sütunlarını keşfet
        self.week_columns = [c for c in self.df_plan.columns if re.match(r"^W\d+", c, re.IGNORECASE)]
        self.backlog_columns = [c for c in self.df_plan.columns if "BACKLOG" in c.upper()]

        # Hafta -> Ay Haritası
        self.week_month_map = {}
        for idx, col_str in enumerate(self.df_plan.columns):
            if col_str in self.week_columns:
                ay = str(month_row[idx]).strip() if pd.notna(month_row[idx]) else "BİLİNMEYEN"
                self.week_month_map[col_str] = ay

        self.available_months = list(dict.fromkeys(self.week_month_map.values()))

        # Sayısal değerleri temizle
        for col in (self.week_columns + self.backlog_columns):
            self.df_plan[col] = pd.to_numeric(self.df_plan[col], errors="coerce").fillna(0)

        # 2. Operasyon Dosyasını Oku
        self.df_op = pd.read_excel(self.op_file, sheet_name=op_sheet)
        return self._finalize()

    # ------------------------------------------------------------------
    # Veritabanından okuma (SQLite)
    # ------------------------------------------------------------------
    def load_from_db(self, db_path: str):
        """SQLite veritabanından okur; Excel'deki ile aynı tablo yapısını kurar.
        Sadece geçerli yüklemeler okunur (her yıl + ay için en son, geri alınmamış yükleme)."""
        from veritabani import connect, create_empty_db, hafta_yili, normalize_firma
        if not os.path.exists(db_path):
            raise FileNotFoundError(f"Veritabanı bulunamadı: {db_path}")
        create_empty_db(db_path)   # eksik tablo/görünüm varsa ekler, veriye dokunmaz
        con = connect(db_path)
        try:
            # v5: presler ayrı tabloda; düz görünüm eski sütun adlarını verir (uretim_presi, alternatif_1..4)
            ops = pd.read_sql_query("SELECT * FROM operasyonlar_duz ORDER BY id", con)
            presses = pd.read_sql_query("SELECT p.kod, p.tonaj, k.ad AS cesit FROM presler p "
                                        "LEFT JOIN pres_cesitleri k ON k.id = p.cesit_id", con)
            orders = pd.read_sql_query("SELECT urun_kodu, firma, yil, hafta, hafta_yili, ay, adet FROM gecerli_siparisler", con)
            backlog = pd.read_sql_query(
                "SELECT urun_kodu, firma, yil, ay, backlog_adet, stok_adet FROM gecerli_backlog", con)
        finally:
            con.close()

        self.warnings = []
        self.ref_col = "REFERANS"
        AYLAR = ["OCAK", "ŞUBAT", "MART", "NİSAN", "MAYIS", "HAZİRAN",
                 "TEMMUZ", "AĞUSTOS", "EYLÜL", "EKİM", "KASIM", "ARALIK"]
        ay_no = lambda a: AYLAR.index(a) + 1 if a in AYLAR else 99
        label = lambda ay, yil: f"{ay} {yil}"

        # --- Siparişler: uzun tablo -> haftalık geniş tablo ---
        orders["urun_kodu"] = orders["urun_kodu"].apply(normalize_code)
        orders["firma"] = orders["firma"].apply(normalize_firma)
        orders = orders[orders["urun_kodu"] != ""].copy()
        for c in ("yil", "hafta"):
            orders[c] = pd.to_numeric(orders[c], errors="coerce")
        bad = orders["yil"].isna() | orders["hafta"].isna()
        if bad.any():
            self.warnings.append(f"{int(bad.sum())} sipariş satırında yıl/hafta boş veya hatalı, atlandı.")
            orders = orders[~bad]
        orders["yil"] = orders["yil"].astype(int)
        orders["hafta"] = orders["hafta"].astype(int)
        orders["ay"] = orders["ay"].fillna("").astype(str).str.strip().str.upper()
        orders["adet"] = pd.to_numeric(orders["adet"], errors="coerce").fillna(0)

        # Haftanın yılı (ayın yılından farklı olabilir: 2026 ARALIK içindeki W1 -> 2027'nin haftası)
        hy = pd.to_numeric(orders["hafta_yili"], errors="coerce")
        orders["hafta_yili"] = [int(v) if pd.notna(v) else hafta_yili(y, ay_no(a), h)
                                for v, y, a, h in zip(hy, orders["yil"], orders["ay"], orders["hafta"])]

        # Hafta kimliği = (haftanın yılı, hafta). Birden fazla yıl varsa sütun adına yıl eklenir.
        multi_year = orders["hafta_yili"].nunique() > 1
        orders["hafta_kol"] = [f"W{h}/{y}" if multi_year else f"W{h}"
                               for h, y in zip(orders["hafta"], orders["hafta_yili"])]

        # Her hafta tek bir aya (ay + ayın yılı) ait olmalı
        week_month, week_key = {}, {}
        for (wy, h, kol), grp in orders.groupby(["hafta_yili", "hafta", "hafta_kol"], sort=True):
            grp = grp[grp["ay"] != ""]
            if grp.empty:
                y, ay = wy, "BİLİNMEYEN"
                self.warnings.append(f"W{h} ({wy}) haftasının ayı yazılmamış.")
            else:
                pairs = grp.groupby(["yil", "ay"]).size().sort_values(ascending=False)
                y, ay = pairs.index[0]
                if len(pairs) > 1:
                    self.warnings.append(f"W{h} ({wy} yılının haftası) birden fazla aya yazılmış "
                                         f"({', '.join(f'{a} {yy}' for yy, a in pairs.index)}); "
                                         f"'{ay} {y}' kabul edildi.")
            week_month[kol] = (int(y), ay)
            week_key[kol] = (int(wy), int(h))
        # ayları takvim sırasına, ay içinde haftaları sırasına göre diz
        week_cols = sorted(week_month, key=lambda k: (week_month[k][0], ay_no(week_month[k][1]), week_key[k]))
        self.week_month_map = {k: label(week_month[k][1], week_month[k][0]) for k in week_cols}
        self.week_ids = {k: f"{week_key[k][0]}-W{week_key[k][1]:02d}" for k in week_cols}
        months_sorted = sorted({week_month[k] for k in week_cols}, key=lambda t: (t[0], ay_no(t[1])))
        self.available_months = [label(a, y) for y, a in months_sorted]

        wide = (orders.pivot_table(index="urun_kodu", columns="hafta_kol", values="adet",
                                   aggfunc="sum", fill_value=0)
                .reindex(columns=week_cols, fill_value=0))

        # --- Backlog: ay ay ayrı sütunlar ("Backlog@EYLÜL 2026") ---
        backlog["urun_kodu"] = backlog["urun_kodu"].apply(normalize_code)
        backlog["firma"] = backlog["firma"].apply(normalize_firma)
        backlog = backlog[backlog["urun_kodu"] != ""].copy()
        for c in ("backlog_adet", "stok_adet"):
            backlog[c] = pd.to_numeric(backlog[c], errors="coerce").fillna(0)
        backlog["lbl"] = [label(str(a).strip().upper(), int(y)) for a, y in zip(backlog["ay"], backlog["yil"])]
        backlog["guncel"] = backlog["backlog_adet"] - backlog["stok_adet"]
        self.backlog_month_map = {}
        bl_parts = []
        bl_labels = sorted(backlog["lbl"].unique(),
                           key=lambda l: (int(l.split()[-1]), ay_no(" ".join(l.split()[:-1]))))
        for lbl in bl_labels:
            g = backlog[backlog["lbl"] == lbl].groupby("urun_kodu")[["backlog_adet", "guncel"]].sum()
            g.columns = [f"Backlog@{lbl}", f"Güncel Backlog@{lbl}"]
            bl_parts.append(g)
            self.backlog_month_map[lbl] = list(g.columns)

        plan = wide
        for g in bl_parts:
            plan = plan.join(g, how="outer")
        plan = plan.fillna(0)
        plan.index.name = self.ref_col
        plan = plan.reset_index()
        # gösterim için standart sütunlar: en son ayın backlog'u (hesapta seçilen aya göre değişir)
        if bl_labels:
            plan["Backlog"] = plan[f"Backlog@{bl_labels[-1]}"]
            plan["Güncel Backlog"] = plan[f"Güncel Backlog@{bl_labels[-1]}"]
        else:
            plan["Backlog"] = 0.0
            plan["Güncel Backlog"] = 0.0

        # --- Firma bilgisi: ürünü isteyen firmalar ---
        firms = pd.concat([orders[["urun_kodu", "firma"]], backlog[["urun_kodu", "firma"]]], ignore_index=True)
        firms["firma"] = firms["firma"].fillna("").astype(str).str.strip()
        firms = firms[firms["firma"] != ""]
        firm = firms.groupby("urun_kodu")["firma"].agg(lambda x: ", ".join(sorted(set(x))))
        plan.insert(1, "FİRMA", plan[self.ref_col].map(firm).fillna(""))

        self.df_plan = plan
        self.week_columns = week_cols
        self.backlog_columns = ["Backlog", "Güncel Backlog"]
        self.extra_qty_columns = [c for cols in self.backlog_month_map.values() for c in cols]

        # --- Operasyonlar: Excel'deki sütun adlarına çevir ---
        self.df_op = ops.rename(columns={
            "urun_kodu": "BİTMİŞ ÜRÜN KODU", "operasyon_stok_kodu": "OPERASYON STOK KODU",
            "pres_tonaji": "BASILDIĞI PRES TONAJI", "uretim_presi": "Üretim presi",
            "alternatif_1": "alternatif 1", "alternatif_2": "alternatif 2",
            "alternatif_3": "alternatif 3", "alternatif_4": "alternatif 4",
            "uretim_saniye": "ÜRETİM SANİYE", "setup_dk": "SETUP DK",
            "op_tonaj": "OP TONAJ", "islem_turu": "İŞLEM TÜRÜ", "musteri": "MÜŞTERİ"})
        # pres kartları (v5): tonaj / çeşit – filtreler ve işi olmayan presler için
        # (çeşidi boş pres: veritabanından NULL -> pandas'ta NaN gelir; boş yazıya çevrilir)
        self.press_info = {r.kod: {"tonaj": None if pd.isna(r.tonaj) else float(r.tonaj),
                                   "cesit": "" if pd.isna(r.cesit) else str(r.cesit)}
                           for r in presses.itertuples()}
        if not len(self.df_op):
            self.warnings.append("operasyonlar tablosu boş – siparişler saate çevrilemez (makine yükü 0 görünür).")
        if not week_cols:
            self.warnings.append("Veritabanında geçerli sipariş yok – önce 'Excel'den Aktar' ile plan yükleyin.")
        return self._finalize()

    # ------------------------------------------------------------------
    # Excel ve veritabanı için ortak son adım
    # ------------------------------------------------------------------
    def _finalize(self):
        ref_col = self.ref_col
        if not hasattr(self, "warnings"):
            self.warnings = []

        # Sütunları standartlaştır
        # [DÜZELTME 1] Operasyon tarafındaki kodları da aynı şekilde normalize et
        self.df_op["BİTMİŞ ÜRÜN KODU"] = self.df_op["BİTMİŞ ÜRÜN KODU"].apply(normalize_code)
        self.df_op["ÜRETİM SANİYE"] = pd.to_numeric(self.df_op["ÜRETİM SANİYE"], errors="coerce").fillna(0)
        # Setup süresi (dakika): siparişi olan her hafta 1 kez. Sütun yoksa (eski veri / Excel yolu) 0.
        if "SETUP DK" not in self.df_op.columns:
            self.df_op["SETUP DK"] = 0.0
        self.df_op["SETUP DK"] = pd.to_numeric(self.df_op["SETUP DK"], errors="coerce").fillna(0).clip(lower=0)

        # Makine isimlerini düzelt
        for m_col in ["Üretim presi", "alternatif 1", "alternatif 2", "alternatif 3", "alternatif 4"]:
            if m_col in self.df_op.columns:
                self.df_op[m_col] = self.df_op[m_col].apply(normalize_machine)

        # 3. Eşleşmeyenleri Tespit Et (Madde 3)
        plan_refs = set(self.df_plan[ref_col].unique())
        op_refs = set(self.df_op["BİTMİŞ ÜRÜN KODU"].unique())
        unmapped_refs = plan_refs - op_refs

        self.unmapped_df = self.df_plan[self.df_plan[ref_col].isin(unmapped_refs)].copy()

        # v5: tonaj / işlem türü / müşteri / sıra (Excel yolunda yoksa 'BASILDIĞI PRES TONAJI'ndan türetilir)
        self._add_op_info()

        # 4. Ana Eşleştirme (Merge)
        self.merged_df = pd.merge(
            self.df_plan,
            self.df_op[[
                "BİTMİŞ ÜRÜN KODU", "OPERASYON STOK KODU", "BASILDIĞI PRES TONAJI",
                "Üretim presi", "alternatif 1", "alternatif 2", "alternatif 3", "alternatif 4", "ÜRETİM SANİYE",
                "SETUP DK", "OP TONAJ", "İŞLEM TÜRÜ", "MÜŞTERİ", "OP SIRA"
            ]],
            left_on=ref_col,
            right_on="BİTMİŞ ÜRÜN KODU",
            how="inner"
        )
        self.merged_df = self._split_shared_presses(self.merged_df)
        self._add_filter_keys(self.merged_df)
        return self

    # ------------------------------------------------------------------
    # v5: aynı anda çalışan presler, pres / operasyon bilgisi ve filtreler
    # ------------------------------------------------------------------
    SHARED_SEP = "+"           # "MK171 + MK172" = iş iki preste AYNI ANDA çalışır
    NONE_KEY = "—"             # filtrede "bilgi yok" seçeneği
    # filtre adı -> satırdaki anahtar sütunu (hepsi yazı: "250", "KRANK", "10", "VALEO BURSA" ya da "—")
    FILTER_COLS = {"op_tonaj": "F_OP_TONAJ", "islem_turu": "F_ISLEM", "sira": "F_SIRA", "musteri": "F_MUSTERI",
                   "pres_tonaj": "F_PRES_TONAJ", "pres_cesit": "F_PRES_CESIT"}
    # operasyon filtreleri yükü daraltır; pres filtreleri (tonaj, çeşit) sadece gösterilen presleri
    OP_FILTERS = ("op_tonaj", "islem_turu", "sira", "musteri")
    PRESS_FILTERS = ("pres_tonaj", "pres_cesit")

    def _add_op_info(self):
        from veritabani import parse_tonaj
        op = self.df_op
        if "OP TONAJ" not in op.columns or "İŞLEM TÜRÜ" not in op.columns:   # Excel yolu / eski veri
            parsed = op["BASILDIĞI PRES TONAJI"].map(parse_tonaj) if "BASILDIĞI PRES TONAJI" in op.columns \
                else pd.Series([(None, None)] * len(op), index=op.index)
            op["OP TONAJ"] = [t for t, _ in parsed]
            op["İŞLEM TÜRÜ"] = [k or "" for _, k in parsed]
        if "BASILDIĞI PRES TONAJI" not in op.columns:
            op["BASILDIĞI PRES TONAJI"] = ""
        if "MÜŞTERİ" not in op.columns:
            op["MÜŞTERİ"] = ""
        op["OP TONAJ"] = pd.to_numeric(op["OP TONAJ"], errors="coerce")
        op["İŞLEM TÜRÜ"] = op["İŞLEM TÜRÜ"].fillna("").astype(str).str.strip()
        op["MÜŞTERİ"] = op["MÜŞTERİ"].fillna("").astype(str).str.strip()
        code = op["OPERASYON STOK KODU"].fillna("").astype(str)
        op["OP SIRA"] = code.str.extract(r"-(\d+)\s*$", expand=False).fillna("")   # 1018131-20 -> "20"

    def _split_shared_presses(self, df: pd.DataFrame) -> pd.DataFrame:
        """'MK171 + MK172' (aynı anda çalışan presler) satırını n satıra böler: adetler 1/n, her satır bir preste.
        Setup her preste ayrı sayılır (iki makine de ayarlanır). 'AYNI ANDA' sütunu = n."""
        df = df.copy()
        df["AYNI ANDA"] = 1
        parts = df["Üretim presi"].fillna("").astype(str).str.split(r"\s*\+\s*", regex=True)
        n = parts.map(lambda p: len([x for x in p if x]))
        multi = n > 1
        if not multi.any():
            return df
        qty = [q for q in dict.fromkeys(self.week_columns + list(self.backlog_columns)
                                         + list(getattr(self, "extra_qty_columns", []))) if q in df.columns]
        rows = []
        for i in df.index[multi]:
            presses = [x for x in parts[i] if x]
            for p in presses:
                r = df.loc[i].copy()
                for q in qty:
                    r[q] = float(r[q]) / len(presses)
                r["Üretim presi"] = p
                r["AYNI ANDA"] = len(presses)
                rows.append(r)
        return pd.concat([df[~multi], pd.DataFrame(rows)], ignore_index=True)

    def _add_filter_keys(self, df: pd.DataFrame):
        """Filtre seçeneklerinin anahtarları (yazı). Pres tonajı / çeşidi pres kartından gelir."""
        none = self.NONE_KEY
        num = lambda v: none if v is None or pd.isna(v) else (f"{float(v):g}")
        info = getattr(self, "press_info", {}) or {}
        df["PRES TONAJ"] = df["Üretim presi"].map(lambda m: (info.get(m) or {}).get("tonaj"))
        df["PRES ÇEŞİDİ"] = df["Üretim presi"].map(lambda m: (info.get(m) or {}).get("cesit") or "")
        df["F_OP_TONAJ"] = df["OP TONAJ"].map(num)
        df["F_ISLEM"] = df["İŞLEM TÜRÜ"].replace("", none)
        df["F_SIRA"] = df["OP SIRA"].replace("", none)
        df["F_MUSTERI"] = df["MÜŞTERİ"].replace("", none)
        df["F_PRES_TONAJ"] = df["PRES TONAJ"].map(num)
        df["F_PRES_CESIT"] = df["PRES ÇEŞİDİ"].replace("", none)

    def press_filter_keys(self, machine: str) -> dict:
        """Bir presin (işi olmasa da) pres filtresi anahtarları: {"pres_tonaj": "250", "pres_cesit": "KRANK"}."""
        i = (getattr(self, "press_info", {}) or {}).get(machine) or {}
        t = i.get("tonaj")
        return {"pres_tonaj": self.NONE_KEY if t is None else f"{float(t):g}",
                "pres_cesit": i.get("cesit") or self.NONE_KEY}

    def filter_options(self) -> Dict[str, List[str]]:
        """Filtre seçenekleri (veride geçen değerler, sıralı). Sayılar sayı sırasıyla, '—' en sonda."""
        def order(vals):
            vals = set(vals)
            nums = sorted((v for v in vals if v != self.NONE_KEY and re.fullmatch(r"\d+(\.\d+)?", v)), key=float)
            txt = sorted(v for v in vals if v != self.NONE_KEY and v not in nums)
            return nums + txt + ([self.NONE_KEY] if self.NONE_KEY in vals else [])
        df = self.merged_df if self.merged_df is not None else pd.DataFrame()
        out = {k: order(df[c]) if c in df.columns else [] for k, c in self.FILTER_COLS.items()
               if k in self.OP_FILTERS}
        presses = set(self.all_machines()) if self.merged_df is not None else set()
        keys = [self.press_filter_keys(m) for m in presses]
        for k in self.PRESS_FILTERS:
            out[k] = order(x[k] for x in keys)
        return out

    @staticmethod
    def _fold(s) -> str:
        s = str(s).replace("i", "İ").replace("ı", "I").upper()
        for a, b in zip("ÇĞİÖŞÜ", "CGIOSU"):
            s = s.replace(a, b)
        return s

    def filter_rows(self, df: pd.DataFrame, op_filter: Optional[dict]) -> pd.DataFrame:
        """Operasyon filtresi: sadece seçilen işlem türü / op. tonajı / sıra / müşteri / ürün satırları kalır.
        op_filter: {"islem_turu": {"KRANK"}, "op_tonaj": {"250"}, "sira": {"10"}, "musteri": {...}, "urun": "1018"}"""
        if not op_filter:
            return df
        mask = pd.Series(True, index=df.index)
        for key in self.OP_FILTERS:
            vals = op_filter.get(key)
            if vals:
                mask &= df[self.FILTER_COLS[key]].isin(set(vals))
        text = str(op_filter.get("urun") or "").strip()
        if text:
            q = self._fold(text)
            hay = (df[self.ref_col].astype(str) + " " + df["OPERASYON STOK KODU"].fillna("").astype(str)).map(self._fold)
            mask &= hay.str.contains(q, regex=False)
        return df[mask]

    def calculate_workload(self, selected_months: Optional[List[str]] = None,
                           op_filter: Optional[dict] = None) -> pd.DataFrame:
        """
        Madde 1: İstenirse belirli aylar, seçilmezse tüm aylar için hesaplama yapar.
        op_filter: sadece seçilen operasyonların yükü sayılır (bkz. filter_rows); kapasite değişmez.
        """
        df, group_cols = self._row_hours(selected_months)
        df = self.filter_rows(df, op_filter)
        # Makine Bazında Özet
        summary = df.groupby("Üretim presi")[group_cols].sum().reset_index()
        summary = summary.sort_values(by="TOPLAM_SAAT", ascending=False).reset_index(drop=True)
        return summary

    def _row_hours(self, selected_months: Optional[List[str]] = None):
        """Her iş (ürün × operasyon) satırı için saatleri hesaplar. (satır tablosu, özet sütunları) döner."""
        df = self.merged_df.copy()

        # Hangi haftalar hesaba katılacak?
        if selected_months:
            active_weeks = [w for w, m in self.week_month_map.items() if m in selected_months]
            active_months = selected_months
        else:
            active_weeks = self.week_columns
            active_months = self.available_months

        # Veritabanında backlog ay ay saklanır: seçili dönemin İLK ayının backlog'u alınır
        bmap = getattr(self, "backlog_month_map", {}) or {}
        chosen = None
        if bmap:
            chosen = next((m for m in active_months if m in bmap), None)
            if chosen is None:   # seçili ayların hiçbirinde backlog yoksa, öncesindeki en yakın ay
                order = self.available_months
                first = min((order.index(m) for m in active_months if m in order), default=None)
                before = [m for m in bmap if m in order and first is not None and order.index(m) <= first]
                chosen = before[-1] if before else None
            self.backlog_used_month = chosen
            for b in self.backlog_columns:
                df[b] = df[f"{b}@{chosen}"] if chosen else 0.0

        # Fazla stok (stok > backlog): Güncel Backlog 0 sayılır, artan stok AYNI ürünün siparişlerinden
        # tarih sırasıyla düşülür (backlog'un ait olduğu ayın ilk haftasından itibaren, seçili olmasa bile).
        df["STOK_MAHSUP_ADET"] = 0.0
        if "Güncel Backlog" in df.columns:
            remaining = (-df["Güncel Backlog"]).clip(lower=0)
            df["Güncel Backlog"] = df["Güncel Backlog"].clip(lower=0)
            order = self.available_months
            if chosen in order:
                start = order.index(chosen)
                weeks_from = [w for w in self.week_columns
                              if self.week_month_map.get(w) in order and order.index(self.week_month_map[w]) >= start]
            else:
                weeks_from = list(self.week_columns)
            for w in weeks_from:
                if not (remaining > 0).any():
                    break
                take = np.minimum(df[w], remaining)
                df[w] = df[w] - take
                remaining = remaining - take
                if w in active_weeks:
                    df["STOK_MAHSUP_ADET"] += take

        # Saatleri hesapla: (Adet * Saniye) / 3600  +  setup (o hafta adedi varsa 1 kez, dakika / 60)
        setup_h = (df["SETUP DK"] if "SETUP DK" in df.columns else pd.Series(0.0, index=df.index)) / 60.0
        new = {}
        for w in active_weeks:
            new[f"{w}_Setup"] = setup_h.where(df[w] > 1e-9, 0.0)
            new[f"{w}_Saat"] = (df[w] * df["ÜRETİM SANİYE"]) / 3600.0 + new[f"{w}_Setup"]
        new["SETUP_SAAT"] = (pd.concat([new[f"{w}_Setup"] for w in active_weeks], axis=1).sum(axis=1)
                             if active_weeks else pd.Series(0.0, index=df.index))
        new["SETUP_SAYISI"] = (pd.concat([(df[w] > 1e-9) for w in active_weeks], axis=1).sum(axis=1)
                               if active_weeks else pd.Series(0, index=df.index))
        df = pd.concat([df.drop(columns=[c for c in new if c in df.columns]), pd.DataFrame(new, index=df.index)], axis=1)
        for b in self.backlog_columns:
            df[f"{b}_Saat"] = (df[b] * df["ÜRETİM SANİYE"]) / 3600.0
        df["STOKTAN_KARSILANAN_SAAT"] = df["STOK_MAHSUP_ADET"] * df["ÜRETİM SANİYE"] / 3600.0

        # Aylık Toplamlar
        ay_saat_cols = []
        for ay in active_months:
            m_weeks = [f"{w}_Saat" for w, m in self.week_month_map.items() if m == ay and w in active_weeks]
            if m_weeks:
                col_name = f"{ay}_Saat"
                df[col_name] = df[m_weeks].sum(axis=1)
                ay_saat_cols.append(col_name)

        # Genel Toplam
        all_week_saat = [f"{w}_Saat" for w in active_weeks]
        df["TOPLAM_SAAT"] = df[all_week_saat].sum(axis=1)            # üretim + setup
        df["URETIM_SAAT"] = df["TOPLAM_SAAT"] - df["SETUP_SAAT"]      # sadece adet × saniye
        df["TOPLAM_ADET"] = df[list(active_weeks)].sum(axis=1) if active_weeks else 0.0

        group_cols = (ay_saat_cols + all_week_saat + [f"{b}_Saat" for b in self.backlog_columns]
                      + ["STOKTAN_KARSILANAN_SAAT", "SETUP_SAAT", "TOPLAM_SAAT"])
        return df, group_cols

    # ------------------------------------------------------------------
    # Serbest (iş bazında) simülasyon
    # ------------------------------------------------------------------
    ALT_COLS = ["alternatif 1", "alternatif 2", "alternatif 3", "alternatif 4"]

    def job_list(self, machine: str, selected_months: Optional[List[str]] = None,
                 op_filter: Optional[dict] = None) -> pd.DataFrame:
        """Bir makinenin işleri (seçili aylardaki adet / saat, stok düşülmüş) ve tanımlı alternatifleri.
        'SATIR' sütunu simulate_plan'e verilecek iş numarasıdır. op_filter: sadece filtreye uyan işler."""
        machine = normalize_machine(machine)
        df, _ = self._row_hours(selected_months)
        df["SATIR"] = df.index
        df = self.filter_rows(df, op_filter)
        jobs = df[df["Üretim presi"] == machine]
        cols = ["SATIR", "Üretim presi", self.ref_col, "OPERASYON STOK KODU", "FİRMA", "İŞLEM TÜRÜ", "OP SIRA",
                "AYNI ANDA", "ÜRETİM SANİYE", "SETUP DK", "TOPLAM_ADET",
                "URETIM_SAAT", "SETUP_SAAT", "SETUP_SAYISI", "TOPLAM_SAAT"]
        cols = [c for c in cols if c in jobs.columns] + [c for c in self.ALT_COLS if c in jobs.columns]
        out = jobs[cols].copy()
        for c in self.ALT_COLS:
            if c in out.columns:
                out[c] = out[c].fillna("").astype(str)
        return out.sort_values("TOPLAM_SAAT", ascending=False).reset_index(drop=True)

    @classmethod
    def job_targets(cls, job_row) -> List[str]:
        """İşin tanımlı alternatif presleri (sırayla, tekrarsız, ana pres hariç)."""
        main = job_row.get("Üretim presi", None)
        out = []
        for c in cls.ALT_COLS:
            v = job_row.get(c, "")
            if isinstance(v, str) and v and v not in out and v != main:
                out.append(v)
        return out

    def simulate_plan(self, transfers: List[dict], selected_months: Optional[List[str]] = None,
                      op_filter: Optional[dict] = None) -> pd.DataFrame:
        """Birden çok aktarımı birlikte uygular.
        transfers: [{"row": SATIR, "target": "MK178", "ratio": 0.5}, ...]  (ratio 0–1, işin payı)
        Aktarılan pay hedef makinede aynı saniyeyle hesaplanır. Aynı işin payları toplamı 1'i geçemez."""
        df = self.merged_df.copy()
        qty_cols = self.week_columns + self.backlog_columns + list(getattr(self, "extra_qty_columns", []))
        qty_cols = [q for q in dict.fromkeys(qty_cols) if q in df.columns]
        df[qty_cols] = df[qty_cols].astype(float)

        by_row: Dict[int, List[dict]] = {}
        for t in transfers:
            by_row.setdefault(int(t["row"]), []).append(t)

        extra = []
        for row, ts in by_row.items():
            if row not in df.index:
                raise ValueError(f"İş bulunamadı (satır {row}). Veriler yeniden yüklendiyse senaryoyu yeniden kurun.")
            total = sum(float(t["ratio"]) for t in ts)
            if total > 1 + 1e-9:
                raise ValueError(f"{df.at[row, self.ref_col]}: aynı işten %{total * 100:.0f} aktarılmak isteniyor (en çok %100).")
            base = df.loc[row].copy()
            for t in ts:
                part = base.copy()
                for q in qty_cols:
                    part[q] = base[q] * float(t["ratio"])
                part["Üretim presi"] = normalize_machine(t["target"])
                extra.append(part)
            for q in qty_cols:
                df.at[row, q] = base[q] * (1.0 - total)
        if extra:
            df = pd.concat([df, pd.DataFrame(extra)], ignore_index=True)

        engine_sim = CapacityEngine("", "")
        engine_sim.merged_df = df
        engine_sim.week_columns = self.week_columns
        engine_sim.backlog_columns = self.backlog_columns
        engine_sim.week_month_map = self.week_month_map
        engine_sim.available_months = self.available_months
        engine_sim.backlog_month_map = getattr(self, "backlog_month_map", {})
        engine_sim.extra_qty_columns = getattr(self, "extra_qty_columns", [])
        engine_sim.ref_col = self.ref_col
        return engine_sim.calculate_workload(selected_months=selected_months, op_filter=op_filter)

    def simulate_transfer(
        self,
        overloaded_machine: str,
        transfer_pct: float = 30.0,
        target_alt_col: str = "alternatif 1",
        selected_months: Optional[List[str]] = None
    ) -> pd.DataFrame:
        """
        Madde 2: Darboğazdaki makineden alternatif makineye iş aktarma simülasyonu.
        """
        df = self.merged_df.copy()
        ratio = transfer_pct / 100.0

        # [DÜZELTME 6] Parametre olarak gelen makine adını da aynı kuralla normalize et ("mk 5" -> "MK5")
        overloaded_machine = normalize_machine(overloaded_machine)

        # Seçilen makinenin işleri
        mask = (df["Üretim presi"] == overloaded_machine) & (df[target_alt_col] != "") & (df[target_alt_col].notna())

        # İki kopya oluştur: Kalan iş ana makinede, aktarılan iş alternatif makinede
        df_normal = df[~mask].copy()

        df_stay = df[mask].copy()
        df_transfer = df[mask].copy()

        # Adetleri bölüştür
        qty_cols = self.week_columns + self.backlog_columns + list(getattr(self, "extra_qty_columns", []))
        for q in qty_cols:
            df_stay[q] = df_stay[q] * (1.0 - ratio)
            df_transfer[q] = df_transfer[q] * ratio

        # Aktarılanların makinesini alternatif makine yap
        df_transfer["Üretim presi"] = df_transfer[target_alt_col]

        # Tekrar birleştir
        df_sim = pd.concat([df_normal, df_stay, df_transfer], ignore_index=True)

        # Simülasyonu hesapla
        engine_sim = CapacityEngine("", "")
        engine_sim.merged_df = df_sim
        engine_sim.week_columns = self.week_columns
        engine_sim.backlog_columns = self.backlog_columns
        engine_sim.week_month_map = self.week_month_map
        engine_sim.available_months = self.available_months
        engine_sim.backlog_month_map = getattr(self, "backlog_month_map", {})
        engine_sim.extra_qty_columns = getattr(self, "extra_qty_columns", [])

        return engine_sim.calculate_workload(selected_months=selected_months)

    # ------------------------------------------------------------------
    # Uygulama için yardımcılar
    # ------------------------------------------------------------------
    def machines(self) -> List[str]:
        """Planla eşleşen işlerdeki ana üretim preslerinin listesi."""
        if self.merged_df is None:
            return []
        return sorted(m for m in self.merged_df["Üretim presi"].unique() if m)

    def all_machines(self) -> List[str]:
        """Ana presler + alternatif olarak geçen tüm presler + pres kartı olan presler (kapasite girişi için)."""
        if self.merged_df is None:
            return []
        cols = [c for c in ["Üretim presi", "alternatif 1", "alternatif 2", "alternatif 3", "alternatif 4"]
                if c in self.merged_df.columns]
        vals = set(pd.unique(self.merged_df[cols].values.ravel())) | set(getattr(self, "press_info", {}) or {})
        return sorted(v for v in vals if isinstance(v, str) and v)

    @staticmethod
    def apply_capacity(summary: pd.DataFrame, months: List[str], plan: "CapacityPlan",
                       week_month_map: Dict[str, str], week_ids: Optional[Dict[str, str]] = None) -> pd.DataFrame:
        """Özet tabloya kapasite ve doluluk ekler.
        Hafta kapasitesi = günlük kapasite (vardiya × saat) × o haftanın gün sayısı (makineye / haftaya göre).
        Ay kapasitesi = o ayın planda bulunan haftalarının kapasiteleri toplamı.
        HAFTALIK_KAPASİTE = standart hafta (varsayılan gün sayısıyla), bilgi için."""
        df = summary.copy()
        week_ids = week_ids or {}
        machines = df["Üretim presi"]
        df["GÜNLÜK_KAPASİTE"] = machines.map(plan.daily).astype(float)
        df["HAFTALIK_KAPASİTE"] = machines.map(plan.weekly).astype(float)
        weeks = [w for w, m in week_month_map.items() if m in months and f"{w}_Saat" in df.columns]
        for w in weeks:
            wid = week_ids.get(w, w)
            df[f"{w}_Kapasite"] = machines.map(lambda m: plan.weekly(m, wid)).astype(float)
            df[f"{w}_Doluluk_%"] = df[f"{w}_Saat"] / df[f"{w}_Kapasite"].replace(0, np.nan) * 100
        for m in months:
            if f"{m}_Saat" not in df.columns:
                continue
            m_weeks = [w for w in weeks if week_month_map[w] == m]
            df[f"{m}_Hafta"] = len(m_weeks)
            df[f"{m}_Kapasite"] = df[[f"{w}_Kapasite" for w in m_weeks]].sum(axis=1) if m_weeks else 0.0
            df[f"{m}_Doluluk_%"] = df[f"{m}_Saat"] / df[f"{m}_Kapasite"].replace(0, np.nan) * 100
        df["HAFTA_SAYISI"] = len(weeks)
        df["TOPLAM_KAPASİTE"] = df[[f"{w}_Kapasite" for w in weeks]].sum(axis=1) if weeks else 0.0
        df["DOLULUK_%"] = df["TOPLAM_SAAT"] / df["TOPLAM_KAPASİTE"].replace(0, np.nan) * 100
        return df

    def export_to_excel(self, output_file: str, selected_months: Optional[List[str]] = None,
                        plan: Optional["CapacityPlan"] = None,
                        extra_sheets: Optional[Dict[str, pd.DataFrame]] = None):
        """Sonuçları, Eşleşmeyenleri ve Detayları çok sayfalı Excel'e basar."""
        summary = self.calculate_workload(selected_months)
        if plan is not None:
            months = selected_months or self.available_months
            summary = self.apply_capacity(summary, months, plan, self.week_month_map, self.week_ids)

        with pd.ExcelWriter(output_file, engine="openpyxl") as writer:
            summary.round(2).to_excel(writer, sheet_name="Makine_Yük_Özeti", index=False)
            for name, sheet_df in (extra_sheets or {}).items():
                sheet_df.round(2).to_excel(writer, sheet_name=name[:31], index=False)
            if self.unmapped_df is not None:
                self.unmapped_df.to_excel(writer, sheet_name="Eşleşmeyen_Parçalar", index=False)
            self.merged_df.round(2).to_excel(writer, sheet_name="Tüm_Operasyon_Detayları", index=False)
        return output_file
