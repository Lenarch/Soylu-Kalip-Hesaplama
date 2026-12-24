/* Soylu Üretim Takip – amir ve müdür ekranları.
   Sunucuya Python köprüsü (window.pywebview.api) üzerinden bağlanır.
   Veriler ekrana hep textContent ile yazılır (innerHTML kullanılmaz). */
"use strict";

// Açık iş onaylanamaz; onay bekleyen sayılarına sadece kapanmış işler girer.
// Arama için Türkçe harfleri sadeleştirir: "ISMAIL", "İsmail", "ismail" ve "Şahin"/"sahin" birbirini bulur.
// (Türkçe küçültmede I → ı olduğu için büyük harfle yazılmış ASCII adlar küçük "i" ile bulunamıyordu.)
const TR_SADE = { ı: "i", ş: "s", ğ: "g", ü: "u", ö: "o", ç: "c", â: "a", î: "i", û: "u" };
const aramaMetni = (m) => String(m || "").toLocaleLowerCase("tr").normalize("NFD").replace(/[\u0300-\u036f]/g, "")
  .replace(/[ışğüöçâîû]/g, (c) => TR_SADE[c]).replace(/[\s\-_.]/g, "");
const EN_AZ_USTA = 2;          // her vardiyada en az bu kadar usta çalışmalı (sadece uyarı)
const UZUN_SAAT = 11;          // bu kadar saattir açık iş "unutulmuş olabilir" uyarısı verir
let saatZamanlayici = null;     // başlıktaki tarih/saat (tüm ekranlarda)
const YENILEME_SN = 60;        // Bugün ekranı bu aralıkla yenilenir
const HATA_TEKRAR_SN = 5;      // Bugün ekranı yüklenemezse bu kadar sonra yeniden denenir

const durum = { kullanici: null, meta: null, ekran: "bugun", git: null, surum: "", zamanlayici: null, rozet: { bekleyen: 0, uzun: 0 } };
const DURUM_TEMEL = new Set(Object.keys(durum));
// Ekranların sakladığı her şey (arama, seçim, yarım senaryo): sonraki kullanıcıya kalmasın
const ekranDurumunuSil = () => Object.keys(durum).filter((k) => !DURUM_TEMEL.has(k)).forEach((k) => delete durum[k]);

const EKRANLAR = [
  ["bugun", "Bugün", ekranBugun],
  ["kayitlar", "İş kayıtları", ekranKayitlar],
  ["isyuku", "Makine iş yükü", ekranMakineIsYuku],
  ["simulasyon", "Simülasyon", ekranSimulasyon],
  ["isciuretim", "İşçi üretimi", ekranIsciUretim],
  ["atama", "Makineler", ekranAtama],
  ["tanim", "Makine tanımları", ekranMakineTanim],
  ["durus", "Duruş sebepleri", ekranDurusSebepleri],
  ["kalip", "Kalıp tanımları", ekranKalipTanim],
  ["parca", "Parça tanımları", ekranParcaTanim],
  ["calisan", "Çalışanlar", ekranCalisanlar],
  ["musteri", "Müşteriler", ekranMusteriler],
  ["siparis", "Siparişler ve stok", ekranSiparisler],
  ["raporlar", "Raporlar", ekranRaporlar],
];

/* ---------- yardımcılar ---------- */
function h(etiket, nit, ...cocuklar) {
  const e = document.createElement(etiket);
  for (const [k, v] of Object.entries(nit || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "class") e.className = v;
    else if (k === "value") e.value = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const c of cocuklar.flat(Infinity)) {     // iç içe listeler de açılır (haftalık tabloda hücre yerine "[object …]" yazıyordu)
    if (c === null || c === undefined || c === false) continue;
    e.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return e;
}
// replaceChildren/append null'ı ekrana "null" diye yazar; boş parçalar burada ayıklanır.
const yerlestir = (kok, ...c) => kok.replaceChildren(...c.flat().filter((x) => x !== null && x !== undefined && x !== false));
const $ = (s) => document.querySelector(s);
// Şu an, SUNUCUNUN saatine göre. Bu bilgisayarın saati ya da saat dilimi yanlış olabilir; argümansız new Date() kullanma.
let saatFarki = 0;
const sunucuSaati = () => new Date(Date.now() + saatFarki);
function saatAyarla(saat) {
  const fark = new Date(saat) - Date.now();
  if (Math.abs(fark - saatFarki) > 5000) saatFarki = fark;     // ağ gecikmesi yüzünden sürekli oynamasın
}
const sayiYaz = (n) => Number(n || 0).toLocaleString("tr-TR");
// Yalnız tarih ("2026-12-20") evrensel saatle okunur; saat dilimi geride olan bilgisayarda bir gün erken görünürdü.
const tarihOku = (s) => (s ? new Date(String(s).replace(" ", "T") + (String(s).length === 10 ? "T00:00" : "")) : null);
const ikiHane = (n) => String(n).padStart(2, "0");
const saatYaz = (d) => (d ? `${ikiHane(d.getHours())}:${ikiHane(d.getMinutes())}` : "–");
function gunSaatYaz(d) {
  if (!d) return "–";
  const bugun = sunucuSaati();
  const ayni = d.toDateString() === bugun.toDateString();
  return ayni ? saatYaz(d) : `${d.toLocaleDateString("tr-TR", { day: "numeric", month: "short" })} ${saatYaz(d)}`;
}
function sureYaz(dk) {
  dk = Math.max(0, Math.round(dk));
  const s = Math.floor(dk / 60), d = dk % 60;
  return s ? `${s} sa ${d} dk` : `${d} dk`;
}
const dakikaFark = (a, b) => (b - a) / 60000;
function bugunMetni() {
  const d = sunucuSaati();
  return `${d.toLocaleDateString("tr-TR", { day: "numeric", month: "long", year: "numeric", weekday: "long" })} · saat ${saatYaz(d)}`;
}
const yazabilir = (tanim) => {
  const t = durum.meta && durum.meta.tanimlar.find((x) => x.ad === tanim);
  return !!(t && durum.kullanici && (t.yazabilen || ["AMIR", "MUDUR"]).includes(durum.kullanici.rol));
};
// Silme ayrı yetki olabilir (makine: yalnız müdür). Eski sunucu "silebilen" göndermezse yazma yetkisi geçerli.
const silebilir = (tanim) => {
  const t = durum.meta && durum.meta.tanimlar.find((x) => x.ad === tanim);
  return !!(t && durum.kullanici && (t.silebilen || t.yazabilen || ["AMIR", "MUDUR"]).includes(durum.kullanici.rol));
};
// Çift tıklamanın ikinci tıkı, tablo yenilenince yukarı gelen başka satırın düğmesine inmesin (görülmeden onay/silme).
let basilan = null, fareBasili = false;
document.addEventListener("pointerdown", () => { fareBasili = true; }, true);
for (const olay of ["pointerup", "pointercancel"]) document.addEventListener(olay, () => { fareBasili = false; }, true);
document.addEventListener("click", (e) => {
  const dugme = e.target.closest && e.target.closest("tbody button");
  if (e.detail > 1 && dugme && dugme !== basilan) { e.preventDefault(); e.stopPropagation(); return; }
  basilan = dugme;
  tiklananYer = $("main") ? $("main").scrollTop : 0;
}, true);

// Uzun listede alttaki satırdan açılan panel ekranın dışında kalmasın; kapanınca listede kalınan yere dönülsün.
let tiklananYer = 0;
function paneliGoster(kok) {
  const panel = kok.querySelector("aside.panel"), govde = $("main");
  if (panel && kok.panelOncesi === undefined) {
    kok.panelOncesi = tiklananYer;
    const p = panel.getBoundingClientRect(), g = govde.getBoundingClientRect();
    if (p.top < g.top || p.top > g.bottom - 80) panel.scrollIntoView({ block: "start" });
  } else if (!panel && kok.panelOncesi !== undefined) {
    govde.scrollTop = kok.panelOncesi;
    kok.panelOncesi = undefined;
  }
}

// Bildirimler alt alta dizilir; süre yazının uzunluğuna göre (100 harf ≈ 8 saniye).
function bildir(metin) {
  let kutu = $("#bildirimler");
  if (!kutu) document.body.append(kutu = h("div", { id: "bildirimler" }));
  const b = h("div", { class: "bildirim", role: "status" }, metin);
  kutu.append(b);
  setTimeout(() => b.remove(), Math.max(3000, 2000 + String(metin).length * 60));
}

/* ---------- sunucu ---------- */
const kopru = () => window.pywebview && window.pywebview.api;

async function api(yontem, yol, govde = null, parametre = null) {
  const y = await kopru().istek(yontem, yol, govde, parametre);
  if (y.saat) saatAyarla(y.saat);
  if (y.durum === 401 && durum.kullanici) {
    durum.kullanici = null;
    ekranDurumunuSil();
    girisEkrani("Oturumun kapandı. Yeniden giriş yap.");
    throw new Error("Oturum kapalı.");
  }
  if (y.durum < 200 || y.durum >= 300)
    throw Object.assign(new Error((y.veri && y.veri.hata) || `Sunucu hatası (${y.durum}).`), { durum: y.durum });
  return y.veri;
}

/* ---------- onay bekleyen yeni iş: anında haber ----------
   Sunucu, sayı değişince cevap verir (köprü: bekleyen_izle). Bağlantı koparsa ya da köprü eskiyse
   dakikada bir yapılan yedek kontrol devreye girer. Çıkışta ikisi de durur. */
let izlemeNo = 0, yedekKontrol = null;
const bekleMs = (ms) => new Promise((r) => setTimeout(r, ms));
function izlemeyiDurdur() { izlemeNo++; clearInterval(yedekKontrol); yedekKontrol = null; }
function yeniIsHaberi(sayi, fark) {
  bildir(`Onay bekleyen ${fark > 1 ? `${sayiYaz(fark)} yeni kayıt` : "yeni kayıt"} var (toplam ${sayiYaz(sayi)}).`);
  if (durum.ekran === "bugun" && durum.ekranYenile) durum.ekranYenile();
}
async function bekleyenIzle() {
  izlemeyiDurdur();
  const no = izlemeNo, k = kopru();
  yedekKontrol = setInterval(async () => {
    const eski = durum.rozet.bekleyen;
    await rozetYenile();
    if (no === izlemeNo && durum.rozet.bekleyen > eski) yeniIsHaberi(durum.rozet.bekleyen, durum.rozet.bekleyen - eski);
  }, YENILEME_SN * 1000);
  if (!k || !k.bekleyen_izle) return;
  let bilinen = -1;
  while (no === izlemeNo) {
    const bas = Date.now();
    let y = null;
    try { y = await k.bekleyen_izle(bilinen); } catch (e) { /* aşağıda beklenir */ }
    if (no !== izlemeNo || (y && y.durum === 401)) return;
    if (!y || y.durum !== 200) { await bekleMs(YENILEME_SN * 1000); continue; }
    const sayi = y.veri.sayi;
    if (sayi === bilinen) { if (Date.now() - bas < 1000) await bekleMs(5000); continue; }
    durum.rozet.bekleyen = sayi;
    menuRozetleri();
    if (bilinen >= 0 && sayi > bilinen) yeniIsHaberi(sayi, sayi - bilinen);
    bilinen = sayi;
  }
}

/* ---------- giriş ---------- */
// Ekranların çalışması için gereken en eski sunucu. Yeni bir uca ya da parametreye bağlanan ekran eklenince artır.
const EN_ESKI_SUNUCU = "1.3.0";   // 1.3.0: kalıp + pres parça süresi
function surumKucuk(a, b) {
  const [x, y] = [a, b].map((s) => String(s).split(".").map(Number));
  for (let i = 0; i < 4; i++) if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) < (y[i] || 0);
  return false;
}

async function girisEkrani(mesaj, bilgi) {
  durdurZamanlayici();
  izlemeyiDurdur();
  // Açık pencere (sipariş tekrarla, simülasyon onayı…) giriş ekranının üstünde kalmasın: oturum düşünce kapanır.
  document.querySelectorAll(".perde").forEach((p) => p.remove());
  const b = await kopru().baslangic();
  durum.surum = b.surum;
  const hataKutu = h("div", { class: "hata-kutu", role: "alert", hidden: !mesaj }, mesaj || "");
  const bilgiKutu = h("div", { class: "bilgi-kutu", role: "status", hidden: !bilgi }, bilgi || "");
  const sunucu = h("input", { class: "inp", id: "g_sunucu", value: b.sunucu, autocomplete: "off" });
  const kad = h("input", { class: "inp", id: "g_kullanici", value: b.kullanici_adi, autocomplete: "username" });
  const sifre = h("input", { class: "inp", id: "g_sifre", type: "password", autocomplete: "current-password" });
  const dugme = h("button", { class: "dugme ana", type: "submit" }, "Giriş yap");
  const form = h("form", {
    onsubmit: async (ev) => {
      ev.preventDefault();
      hataKutu.hidden = true;
      bilgiKutu.hidden = true;
      dugme.disabled = true;
      dugme.textContent = "Yükleniyor…";
      try {
        const y = await kopru().giris(sunucu.value, kad.value, sifre.value);
        if (y.durum !== 200) throw new Error((y.veri && y.veri.hata) || "Giriş yapılamadı.");
        durum.kullanici = y.veri;
        durum.meta = await api("GET", "/meta");
        const sunucuSurumu = durum.meta.api_surumu;
        if (sunucuSurumu && surumKucuk(sunucuSurumu, EN_ESKI_SUNUCU)) {
          durum.kullanici = durum.meta = null;
          await kopru().cikis();
          throw new Error(`Sunucu bu programdan eski (sunucu sürümü ${sunucuSurumu}, en az ${EN_ESKI_SUNUCU} gerekli). ` +
            "Bilgi işlem sorumlusu önce sunucuyu güncellemeli.");
        }
        durum.ekran = "bugun";
        anaEkran();
        bekleyenIzle();
      } catch (e) {
        hataKutu.textContent = e.message;
        hataKutu.hidden = false;
        dugme.disabled = false;
        dugme.textContent = "Giriş yap";
      }
    },
  },
    h("div", { class: "marka" }, "SOYLU KALIP"),
    h("h1", null, "Üretim Takip"),
    bilgiKutu,
    hataKutu,
    h("label", { class: "alan" }, "Kullanıcı adı", kad),
    h("label", { class: "alan" }, "Şifre", sifre),
    h("label", { class: "alan" }, "Sunucu adresi", sunucu,
      h("span", { class: "not" }, "Fabrikadaki sunucu bilgisayarı, ör. 192.168.1.50:8000")),
    dugme,
    h("div", { class: "not" }, `Sürüm ${durum.surum}`),
  );
  $("#uygulama").replaceChildren(h("div", { class: "giris" }, form));
  (kad.value ? sifre : kad).focus();
}

/* ---------- iskelet ---------- */
function anaEkran() {
  const k = durum.kullanici;
  const menu = h("nav", { class: "menu", "aria-label": "Ana menü" },
    h("div", { class: "marka" }, h("small", null, "SOYLU KALIP"), h("b", null, "Üretim Takip")),
    EKRANLAR.map(([ad, etiket, fn]) => {
      const rozet = ad === "bugun" ? durum.rozet.uzun : ad === "kayitlar" ? durum.rozet.bekleyen : 0;
      return h("button", {
        type: "button", "data-ekran": ad, class: fn ? null : "yakinda",
        "aria-current": durum.ekran === ad ? "page" : null,
        title: fn ? null : "Bu ekran sıradaki parçada gelecek.",
        onclick: () => { durum.ekran = ad; anaEkran(); },
      }, h("span", null, etiket), rozet ? h("span", { class: ad === "bugun" ? "rozet kirmizi" : "rozet" }, rozet) : null);
    }),
    h("div", { class: "alt" },
      h("div", { class: "menu-kisi" }, h("b", null, k.ad_soyad), h("span", null, rolAdi(k.rol))),
      h("button", { class: "menu-cikis", type: "button", "data-cikis": "menu", onclick: cikis }, "Çıkış yap"),
      h("div", null, `Sürüm ${durum.surum}`)),
  );
  const [, baslik, fn] = EKRANLAR.find((e) => e[0] === durum.ekran);
  const icerik = h("div", { class: "icerik", id: "icerik" });
  const ust = h("header", { class: "ust" },
    h("div", null, h("h1", null, baslik), h("div", { class: "tarih", id: "saat" }, bugunMetni())),
    h("div", { class: "kisi" },
      h("div", null, h("div", { style: "font-weight:600" }, k.ad_soyad),
        h("div", { class: "not" }, rolAdi(k.rol))),
      h("button", { class: "dugme kucuk cikis-dugme", type: "button", "data-cikis": "ust",
        title: "Oturumu kapat ve giriş ekranına dön", onclick: cikis }, "Çıkış yap")),
  );
  $("#uygulama").replaceChildren(h("div", { class: "iskelet" }, menu, h("main", null, ust, icerik)));
  durdurZamanlayici();
  // Başlıktaki saat her ekranda ilerlesin (ekran zamanlayıcısından ayrı; uygulama günlerce açık kalabilir).
  if (!saatZamanlayici) saatZamanlayici = setInterval(() => { const s = $("#saat"); if (s) s.textContent = bugunMetni(); }, 30 * 1000);
  window.scrollTo(0, 0);          // içerik kendi alanında kayar; yeni ekran baştan açılır (main yeni)
  if (fn) fn(icerik);
  else icerik.append(h("div", { class: "yer-tutucu" }, `${baslik} ekranı sıradaki parçada gelecek.`));
}

function durdurZamanlayici() {
  if (durum.zamanlayici) clearInterval(durum.zamanlayici);
  durum.zamanlayici = null;
  durum.ekranYenile = null;
}

const rolAdi = (rol) => (rol === "MUDUR" ? "Üretim müdürü" : "Vardiya amiri");

// Çıkış: köprüdeki giriş anahtarı silinir, bu kullanıcıya ait ekran durumu (simülasyon senaryosu dahil)
// temizlenir, giriş ekranı açılır. Sonraki girişte her şey baştan yüklenir.
async function cikis() {
  durdurZamanlayici();
  const ad = durum.kullanici ? durum.kullanici.ad_soyad : "";
  try { await kopru().cikis(); } catch (e) { /* köprü cevap vermese de oturum burada kapanır */ }
  Object.assign(durum, { kullanici: null, meta: null, ekran: "bugun", git: null, rozet: { bekleyen: 0, uzun: 0 } });
  ekranDurumunuSil();
  girisEkrani(null, `${ad ? ad + " için oturum" : "Oturum"} kapatıldı. Tekrar girmek için şifreni yaz.`);
}

function kart(baslik, aciklama, ...govde) {
  return h("section", { class: "kart" },
    h("div", { class: "baslik" }, h("h2", null, baslik), aciklama ? h("div", { class: "not" }, aciklama) : null),
    ...govde);
}

function tablo(basliklar, satirlar, bosMetin) {
  if (!satirlar.length) return h("div", { class: "bos" }, bosMetin);
  return h("div", { class: "tablo-kap" }, h("table", { class: "t" },
    h("thead", null, h("tr", null, basliklar.map((b) =>
      h("th", { scope: "col", class: b.endsWith("#") ? "sayi-h" : null }, b.replace(/#$/, ""))))),
    h("tbody", null, satirlar)));
}

const ONAY_ETIKET = { BEKLIYOR: ["Bekliyor", "bekliyor"], ONAYLANDI: ["Onaylandı", "onaylandi"], DUZELTILDI: ["Düzeltildi", "duzeltildi"] };
const onayRozet = (d) => h("span", { class: `etiket-rozet ${(ONAY_ETIKET[d] || ["", ""])[1]}` }, (ONAY_ETIKET[d] || [d])[0]);

const KAYIT_SINIRI = 2000;   // İş kayıtları ekranı en çok bu kadar kaydı (en yeniler) yükler

/* ---------- Bugün ---------- */
function ekranBugun(kok) {
  kok.append(h("p", { class: "not" }, "Yükleniyor…"));
  let tekrar = null;
  const yukle = async () => {
    clearTimeout(tekrar);
    try {
      // "Son 24 saatte üretilen" toplamını sunucu hesaplar (kayıtlar indirilmez). "Son kapanan işler" en yeni 500'den.
      const [kayitlar, son24, acikIsler, bekleyen, bekleyenSayi, bakim, makineler, yuk, yetkisiz, otomatik] = await Promise.all([
        api("GET", "/kayitlar", null, { adet: 500 }),
        api("GET", "/kayitlar/son-kapanan"),
        api("GET", "/kayitlar", null, { acik: true, adet: 1000 }),
        api("GET", "/kayitlar", null, { onay_bekleyen: true, eski_once: true, adet: 8 }),
        api("GET", "/kayitlar/bekleyen-sayisi").then((x) => x.sayi),
        api("GET", "/rapor/bakim", null, { gun: 7 }),
        api("GET", "/tanimlar/makine"),
        bugunYuku().catch(() => null),   // grafik gelmezse ekranın geri kalanı yine açılır
        api("GET", "/atama/yetkisiz"),
        api("GET", "/kayitlar", null, { bilgi_bekleyen: true, eski_once: true, adet: 50 }),
      ]);
      // Basılı düğme bırakılmadan çizilirse tıklama kaybolur (bırakma hiç gelmezse en çok 2 saniye beklenir)
      for (let i = 0; fareBasili && i < 40; i++) await bekleMs(50);
      if (durum.ekran !== "bugun") return;
      const ayni = (ad) => [...kok.querySelectorAll("button")].filter((b) => b.innerText === ad);
      const odak = kok.contains(document.activeElement) ? document.activeElement : null, ad = odak && odak.innerText;
      const onceki = odak ? ayni(ad) : [], sira = onceki.indexOf(odak);
      bugunCiz(kok, kayitlar, acikIsler, bekleyen, bakim, makineler, yuk, bekleyenSayi, son24, yetkisiz, otomatik);
      if (sira >= 0 && ayni(ad).length === onceki.length) ayni(ad)[sira].focus({ preventScroll: true });
      const s = $("#saat");
      if (s) s.textContent = bugunMetni();
    } catch (e) {
      kok.replaceChildren(h("div", { class: "hata-kutu", role: "alert" }, e.message));
      clearTimeout(tekrar);
      tekrar = setTimeout(() => { if (durum.ekran === "bugun" && kok.isConnected) yukle(); }, HATA_TEKRAR_SN * 1000);
    }
  };
  yukle();
  durum.ekranYenile = yukle;
  durum.zamanlayici = setInterval(yukle, YENILEME_SN * 1000);
}

// Bugün ekranındaki küçük makine iş yükü grafiği: içinde bulunulan hafta (ISO). 5 dakikada bir yenilenir.
async function bugunYuku() {
  const c = durum.bugunYuk;
  if (c && Date.now() - c.zaman < 5 * 60 * 1000) return c;
  const bugun = sunucuSaati().toLocaleDateString("sv"), ay = bugun.slice(0, 7);
  const kaydir = (n) => { const [y, a] = ay.split("-").map(Number), t = y * 12 + a - 1 + n;
    return `${Math.floor(t / 12)}-${String((t % 12) + 1).padStart(2, "0")}`; };
  for (const a of [ay, kaydir(1), kaydir(-1)]) {   // hafta, perşembesinin düştüğü aya sayılır
    const v = await api("GET", "/rapor/makine-is-yuku", null, { ay: a, yalniz_isli: true, ozet: true, musterili: false });
    const hf = v.haftalar.find((x) => x.bas <= bugun && bugun <= x.bit);
    if (!hf) continue;
    const satirlar = v.makineler.map((m) => { const saat = (m.toplam.haftalar[hf.hafta] || { saat: 0 }).saat, kap = m.haftalik_kapasite || null;
      return yukSatiri(m, saat, kap); })
      .sort((x, y) => y.saat - x.saat || (x.kod < y.kod ? -1 : 1));
    durum.bugunYuk = { zaman: Date.now(), ay: a, hafta: hf, satirlar };
    return durum.bugunYuk;
  }
  return null;
}

function bugunYukKarti(yuk) {
  if (!yuk) return null;
  const ac = () => {
    durum.isYuku = { ay: null, ayAdedi: 3, aylar: [], veri: null, sadeceUst: false, ...(durum.isYuku || {}),
      ay: yuk.ay, gorunum: "GRAFIK", grafikDonem: `H:${yuk.hafta.hafta}` };
    durum.ekran = "isyuku";
    anaEkran();
  };
  return h("section", { class: "kart bugun-yuk" },
    h("div", { class: "baslik makine-baslik" },
      h("h2", null, "Bu hafta makine yükü"),
      h("button", { type: "button", class: "dugme kucuk", "data-grafige-git": "", onclick: ac }, "Grafikte aç")),
    h("div", { class: "not bugun-yuk-not" }, `${yuk.hafta.hafta} · ${haftaAraligi(yuk.hafta)} · kapanmış işlere göre; hafta sürüyor.`),
    yuk.satirlar.length ? sutunGrafigi(yuk.satirlar, true) : h("div", { class: "bos" }, "Makine yok."));
}

// "Burak'ın", "Mehmet Demir'in", "Ayşe'nin": ad + tamlayan eki (ünlü uyumuna göre)
function tamlayan(ad) {
  const unlu = { a: "ın", ı: "ın", â: "ın", e: "in", i: "in", î: "in", o: "un", u: "un", û: "un", ö: "ün", ü: "ün" };
  const harfler = [...ad.trim().toLocaleLowerCase("tr")].filter((c) => /\p{L}/u.test(c));
  const son = [...harfler].reverse().find((c) => unlu[c]) || "e";
  return `${ad.trim()}'${unlu[harfler[harfler.length - 1]] ? "n" : ""}${unlu[son]}`;
}

// Pres yetkisi silinmiş işçinin bugün ve sonrasında duran atamaları (atama silinmez, uyarı verilir)
function yetkisizUyarilari(atamalar) {
  const isciler = new Map();
  for (const a of atamalar) (isciler.get(a.isci_id) || isciler.set(a.isci_id, []).get(a.isci_id)).push(a);
  return [...isciler.values()].map((l) => h("div", { class: "uyari-serit yetkisiz-uyari", role: "alert" },
    h("div", { style: "flex:1" }, h("strong", null, `${tamlayan(l[0].isci_ad)} şu atamaları duruyor: `),
      l.slice(0, 5).map((a) => `${gunYaz(a.tarih)} ${a.baslangic}–${a.bitis} ${a.makine_kodu}`).join(", "),
      l.length > 5 ? ` ve ${l.length - 5} atama daha` : "", ". Bu preste yetkisi yok; iş başlatamaz.")));
}

function bugunCiz(kok, kayitlar, acikIsler, bekleyen, bakim, makineler, yuk, bekleyenSayi, son24,
  yetkisiz = [], otomatik = []) {
  const simdi = sunucuSaati();
  const acik = acikIsler
    .map((x) => ({ ...x, dk: dakikaFark(tarihOku(x.giris_zamani), simdi) }))
    .sort((a, b) => b.dk - a.dk);
  const uzun = acik.filter((x) => x.dk >= UZUN_SAAT * 60);
  const kapali = kayitlar.filter((x) => x.kapanis_zamani)
    .sort((a, b) => tarihOku(b.kapanis_zamani) - tarihOku(a.kapanis_zamani));
  const acikMakine = new Set(acik.map((x) => x.makine_kodu));
  const bostakiler = makineler.filter((m) => !acikMakine.has(m.makine_kodu));
  const makineAyar = Object.fromEntries(makineler.map((m) => [m.makine_kodu, m]));
  // Şu an çalışan usta: işe başlamış (açık işi olan) ve "usta" işaretli işçiler.
  // Kimse çalışmıyorken (fabrika boşken) uyarı çıkmaz; sadece uyarıdır, işi engellemez.
  const ustalar = [...new Map(acik.filter((x) => x.isci_usta).map((x) => [x.sicil_no, x.isci_ad])).values()];
  const ustaAz = acik.length > 0 && ustalar.length < EN_AZ_USTA;

  const rozetDegisti = durum.rozet.uzun !== uzun.length || durum.rozet.bekleyen !== bekleyenSayi;
  durum.rozet = { uzun: uzun.length, bekleyen: bekleyenSayi };
  if (rozetDegisti) menuRozetleri();

  const sayilar = [
    ["Şu an açık iş", acik.length, uzun.length ? `${uzun.length} tanesi ${UZUN_SAAT} saati geçti` : "Hepsi normal sürede"],
    ["Onay bekleyen kayıt", sayiYaz(bekleyenSayi), "Onayın bekleniyor"],
    ["Son 24 saatte üretilen", sayiYaz(son24.adet), `${sayiYaz(son24.kayit)} iş kapandı`],
    ["Bakımı yaklaşan", `${bakim.length} makine`, "7 gün içinde ya da gecikmiş"],
  ];

  yerlestir(kok,
    ...uzun.map((x) => h("div", { class: "uyari-serit", role: "alert" },
      h("div", { style: "flex:1" }, h("strong", null, `${x.isci_ad} (${x.sicil_no}) – ${x.makine_kodu}: `),
        `${sureYaz(x.dk)} süredir açık. İşi kapatmayı unutmuş olabilir.`),
      h("button", { type: "button", class: "dugme tehlike", onclick: () => isiKapatGit(x.id) }, "İşi kapat"))),
    otomatik.length ? h("div", { class: "uyari-serit otomatik-uyari", role: "alert" },
      h("div", { style: "flex:1" }, h("strong", null, `${otomatik.length} iş 24 saat sonra otomatik kapandı. `),
        `Parça sayısını ve duruşu sen gir: ${otomatik.slice(0, 3).map((x) => `${x.isci_ad} – ${x.makine_kodu}`).join(", ")}${otomatik.length > 3 ? " …" : "."}`),
      h("button", { type: "button", class: "dugme tehlike", onclick: () => isiKapatGit(otomatik[0].id, "duzelt") }, "Bilgileri gir")) : null,
    ...yetkisizUyarilari(yetkisiz),
    ustaAz ? h("div", { class: "uyari-serit usta-uyari", role: "alert" },
      h("div", { style: "flex:1" }, h("strong", null, `Şu an çalışan usta: ${ustalar.length}. `),
        `Her vardiyada en az ${EN_AZ_USTA} usta olmalı.`,
        ustalar.length ? ` Çalışan: ${ustalar.join(", ")}.` : "")) : null,
    h("div", { class: "sayilar" }, sayilar.map(([e, d, a]) =>
      h("div", { class: "sayi" }, h("div", { class: "etiket" }, e), h("div", { class: "deger" }, d), h("div", { class: "aciklama" }, a)))),
    h("div", { class: "sira" },
      h("div", { class: "genis" },
        kart("Şu an açık işler", "İşçi işi başlatınca burada görünür, kapatınca İş kayıtları'na geçer.",
          tablo(["İşçi", "Makine", "Başladı", "Geçen süre", ""], acik.map((x) => {
            const coklu = makineAyar[x.makine_kodu] && !makineAyar[x.makine_kodu].tek_acik_is;
            return h("tr", { class: x.dk >= UZUN_SAAT * 60 ? "uyari" : null },
              h("td", null, x.isci_ad, h("div", { class: "alt-yazi" }, x.isci_usta ? `${x.sicil_no} · usta` : x.sicil_no)),
              h("td", null, x.makine_kodu, coklu ? h("div", { class: "alt-yazi" }, "çoklu işçi açık") : null),
              h("td", null, gunSaatYaz(tarihOku(x.giris_zamani))),
              h("td", { class: x.dk >= UZUN_SAAT * 60 ? "gecikti" : null }, sureYaz(x.dk)),
              h("td", null, h("button", { type: "button", class: "dugme kucuk", onclick: () => isiKapatGit(x.id) }, "İşi kapat")));
          }), "Şu an açık iş yok.")),
        kart("Son kapanan işler", null,
          tablo(["İşçi", "Makine", "Giriş – kapanış", "Süre", "Parça sayısı#", "Durum"], kapali.slice(0, 10).map((x) => {
            const g = tarihOku(x.giris_zamani), c = tarihOku(x.kapanis_zamani);
            return h("tr", null,
              h("td", null, x.isci_ad, h("div", { class: "alt-yazi" }, x.sicil_no)),
              h("td", null, x.makine_kodu, h("div", { class: "alt-yazi" }, x.parca_kodu || "")),
              h("td", null, `${gunSaatYaz(g)} – ${gunSaatYaz(c)}`),
              h("td", null, sureYaz(dakikaFark(g, c))),
              h("td", { class: "sayi-h" }, sayiYaz(x.adet)),
              h("td", null, onayRozet(x.onay_durumu)));
          }), "Henüz kapanan iş yok."))),
      h("div", { class: "dar" },
        bugunYukKarti(yuk),
        kart("Boştaki makineler", `${bostakiler.length} / ${makineler.length} makinede açık iş yok.`,
          tablo(["Makine", "Tür"], bostakiler.map((m) => h("tr", null,
            h("td", null, m.makine_kodu),
            h("td", null, turRozet(m.makine_turu)))), "Bütün makinelerde iş var.")),
        kart("Onay bekleyen kayıtlar", bekleyenSayi > 8 ? `En eski 8 tanesi; toplam ${sayiYaz(bekleyenSayi)}.` : null,
          tablo(["İşçi", "Makine", "Tarih", "Parça sayısı#"], bekleyen.slice(0, 8).map((x) => h("tr", null,
            h("td", null, x.isci_ad, h("div", { class: "alt-yazi" }, x.sicil_no)),
            h("td", null, x.makine_kodu),
            h("td", null, gunSaatYaz(tarihOku(x.kapanis_zamani || x.giris_zamani))),
            h("td", { class: "sayi-h" }, sayiYaz(x.adet)))), "Onay bekleyen kayıt yok.")),
        kart("Bakımı yaklaşan makineler", null,
          tablo(["Makine", "Bakım tarihi", "Kalan"], bakim.map((b) => h("tr", null,
            h("td", null, b.makine_kodu),
            h("td", null, tarihOku(b.sonraki_bakim).toLocaleDateString("tr-TR")),
            h("td", { class: b.kalan_gun < 0 ? "gecikti" : "yakin" },
              b.kalan_gun < 0 ? `${-b.kalan_gun} gün gecikti` : b.kalan_gun === 0 ? "bugün" : `${b.kalan_gun} gün`))),
            "7 gün içinde bakımı gelen makine yok.")))),
  );
}

/* Menüdeki sayılar (unutulan iş, onay bekleyen): her ekranda sunucudan güncellenir. */
async function rozetYenile() {
  try {
    const [acik, bekleyen] = await Promise.all([
      api("GET", "/kayitlar", null, { acik: true, adet: 1000 }),
      api("GET", "/kayitlar/bekleyen-sayisi").then((x) => x.sayi)]);   // 5000 kaydı indirip saymak yerine
    const simdi = sunucuSaati();
    durum.rozet = { uzun: acik.filter((x) => dakikaFark(tarihOku(x.giris_zamani), simdi) >= UZUN_SAAT * 60).length, bekleyen };
    menuRozetleri();
  } catch { /* sayılar bir sonraki yenilemede gelir */ }
}

function menuRozetleri() {
  for (const [ad, sinif, sayi] of [["bugun", "rozet kirmizi", durum.rozet.uzun], ["kayitlar", "rozet", durum.rozet.bekleyen]]) {
    const b = document.querySelector(`nav.menu button[data-ekran="${ad}"]`);
    if (!b) continue;
    const eski = b.querySelector(".rozet");
    if (eski) eski.remove();
    if (sayi) b.append(h("span", { class: sinif }, sayi));
  }
}

const turRozet = (t) => h("span", { class: `etiket-rozet ${t === "CNC" ? "cnc" : "pres"}` }, t === "CNC" ? "CNC" : "Pres");

/* ---------- İş kayıtları ---------- */
const DURUM_FILTRE = [["TUMU", "Tümü"], ["ACIK", "Açık"], ["BEKLIYOR", "Bekliyor"], ["DUZELTILDI", "Düzeltildi"], ["ONAYLANDI", "Onaylandı"]];
const GUN_SECENEK = [["7", "Son 7 gün"], ["30", "Son 30 gün"], ["90", "Son 90 gün"], ["", "Hepsi"]];
const ALAN_ETIKET = { giris_zamani: "Giriş", kapanis_zamani: "Kapanış", makine_kodu: "Makine", parca_kodu: "Parça",
  adet: "Parça sayısı", diger_aciklama: "Diğer duruşun sebebi", onay_durumu: "Durum", otomatik_kapandi: "Otomatik kapandı", vardiya_tarih: "Tarih", sicil_no: "Sicil no" };
const kayitDurum = (x) => (x.kapanis_zamani ? x.onay_durumu : "ACIK");
const yerelZaman = (s) => (s ? String(s).replace(" ", "T").slice(0, 16) : "");   // datetime-local değeri
const bilgiBekler = (x) => !!(x.otomatik_kapandi && x.kapanis_zamani && !x.parca_kodu);   // otomatik kapandı, amir henüz doldurmadı
const isOnaylar = () => ["AMIR", "MUDUR"].includes(durum.kullanici.rol);   // amir de müdür de onaylar (Fabrikanın kararı)

function isiKapatGit(kayitId, panel = "kapat") {
  durum.git = { kayit: kayitId, panel };
  durum.ekran = "kayitlar";
  anaEkran();
}

function ekranKayitlar(kok) {
  const git = durum.git || {};
  durum.git = null;
  const d = { liste: [], filtre: git.panel === "kapat" ? "ACIK" : "TUMU", gun: git.kayit ? "" : "30", ara: "",
    secili: git.kayit || null, panel: git.panel || null, gecmis: [], parcalar: [] };
  let sebepler = durum.meta.durus_sebepleri;      // kayıt seçilince o makine için tazelenir (amir listeyi değiştirmiş olabilir)
  const etiket = (a) => ALAN_ETIKET[a] || (sebepler.find((s) => s.ad === a) || {}).etiket || a;

  let yukleNo = 0;      // yavaş sunucuda geç gelen eski cevap, sonra seçilen aralığın listesini ezmesin
  const yukle = async () => {
    const no = ++yukleNo;
    try {
      const p = { adet: KAYIT_SINIRI };
      if (d.gun) { const b = sunucuSaati(); b.setDate(b.getDate() - Number(d.gun)); p.bas = b.toLocaleDateString("sv"); }
      const [liste] = await Promise.all([api("GET", "/kayitlar", null, p), rozetYenile()]);
      if (no !== yukleNo) return;
      d.liste = liste;
      if (d.secili && !d.liste.some((x) => x.id === d.secili)) {
        try { d.liste.unshift(await api("GET", `/kayitlar/${d.secili}`)); } catch { d.secili = null; d.panel = null; }
      }
      if (d.secili) await seciliYukle();
      if (no !== yukleNo) return;
      ciz();
    } catch (e) { if (no === yukleNo) kok.replaceChildren(h("div", { class: "hata-kutu", role: "alert" }, e.message)); }
  };

  const seciliYukle = async () => {
    const id = d.secili;
    const x = d.liste.find((k) => k.id === id);
    const [gecmis, parcalar, liste] = await Promise.all([
      api("GET", `/kayitlar/${id}/gecmis`),
      api("GET", "/kayitlar/uygun-parcalar", null, { makine_kodu: x.makine_kodu }),
      api("GET", "/durus-sebepleri", null, { makine_kodu: x.makine_kodu })]);
    if (d.secili !== id) return;      // bu arada başka kayıt seçildi
    d.gecmis = gecmis; d.parcalar = parcalar; sebepler = liste;
  };

  const sec = async (id, panel = null) => {
    d.secili = id; d.panel = panel; d.hata = "";
    try { await seciliYukle(); } catch (e) { bildir(e.message); }
    ciz();
  };

  const onayla = async (idler) => {
    d.onayUyari = "";
    // Ekranda görülen halin izi de gider: kayıt bu arada değiştiyse sunucu onaylamaz
    const izler = Object.fromEntries(d.liste.filter((x) => x.iz && idler.includes(x.id)).map((x) => [x.id, x.iz]));
    try {
      if (idler.length === 1) await api("POST", `/kayitlar/${idler[0]}/onayla`, { iz: izler[idler[0]] || null });
      else await api("POST", "/kayitlar/onayla", { idler, izler });
      bildir(idler.length === 1 ? "Kayıt onaylandı." : `${idler.length} kayıt onaylandı.`);
      await yukle();
    } catch (e) {
      if (e.durum !== 409) { bildir(e.message); return; }
      d.onayUyari = e.message;
      await yukle();
    }
  };

  const ciz = () => {
    const ara = aramaMetni(d.ara);
    const uyan = (x) => !ara || aramaMetni(`${x.isci_ad}${x.sicil_no}${x.makine_kodu}${x.parca_kodu || ""}`).includes(ara);
    const aranan = d.liste.filter(uyan);
    const sayi = (f) => aranan.filter((x) => f === "TUMU" || kayitDurum(x) === f).length;
    const satirlar = aranan.filter((x) => d.filtre === "TUMU" || kayitDurum(x) === d.filtre);
    const bekleyen = aranan.filter((x) => x.kapanis_zamani && x.onay_durumu !== "ONAYLANDI" && !bilgiBekler(x));
    const simdi = sunucuSaati();
    const dar = !!d.secili;   // panel açıkken ayrıntıdaki sütunlar tabloda gizlenir

    // Her tuşta 2000 satırı yeniden çizmemek için kısa bekleme (yazarken takılmasın)
    const araKutu = h("input", { class: "inp ara", type: "search", maxlength: "100", placeholder: "İşçi, sicil, makine, parça", value: d.ara,
      "aria-label": "Kayıt ara", oninput: (e) => { d.ara = e.target.value; clearTimeout(d.araZaman);
        d.araZaman = setTimeout(() => { ciz(); const y = kok.querySelector(".ara"); y.focus(); y.setSelectionRange(y.value.length, y.value.length); }, 180); } });
    const gun = h("select", { class: "inp", "aria-label": "Tarih aralığı", style: "width:140px",
      onchange: (e) => { d.gun = e.target.value; yukle(); } }, GUN_SECENEK.map(([v, t]) => h("option", { value: v }, t)));
    gun.value = d.gun;

    yerlestir(kok,
      h("div", { class: "arac-cubugu" },
        h("div", { role: "group", "aria-label": "Durum", style: "display:flex;gap:8px;flex-wrap:wrap" },
          DURUM_FILTRE.map(([f, t]) => h("button", { type: "button", class: "sekme", "aria-pressed": String(d.filtre === f), "data-filtre": f,
            onclick: () => { d.filtre = f; ciz(); } }, `${t} (${sayi(f)})`))),
        h("div", { style: "flex:1 1 10px" }),
        gun, araKutu,
        isOnaylar() && bekleyen.length ? h("button", { type: "button", class: "dugme yesil",
          onclick: () => onayla(bekleyen.map((x) => x.id)) }, `Bekleyenlerin hepsini onayla (${bekleyen.length})`) : null),
      d.onayUyari ? h("div", { class: "uyari-serit onay-uyari", role: "alert" }, d.onayUyari) : null,
      // Sınıra ulaşıldıysa söyle: listede görünmeyen daha eski kayıtlar var (sessizce kesilmesin)
      d.liste.length >= KAYIT_SINIRI ? h("div", { class: "uyari-serit kayit-siniri", role: "status" },
        `Bu aralıkta ${sayiYaz(KAYIT_SINIRI)}'den çok kayıt var; yalnız en yeni ${sayiYaz(KAYIT_SINIRI)} tanesi gösteriliyor. `,
        "Sayılar, arama ve \"hepsini onayla\" bu kayıtlar içindir. Daha eski kayıtlar bu listede görünmez.") : null,
      h("div", { class: "sira" },
        h("section", { class: "kart", style: "flex:999 1 560px;min-width:0" },
          tablo(["İşçi", "Makine", "Giriş – kapanış", "Süre", ...(dar ? [] : ["Parça"]), "Parça sayısı#", ...(dar ? [] : ["Duruş dk#"]), "Durum", ""], satirlar.map((x) => {
            const g = tarihOku(x.giris_zamani), c = tarihOku(x.kapanis_zamani);
            const acik = !c;
            return h("tr", { class: d.secili === x.id ? "secili" : acik && dakikaFark(g, simdi) >= UZUN_SAAT * 60 ? "uyari" : null, "data-id": x.id },
              h("td", null, h("button", { type: "button", class: "baglanti", title: "Ayrıntıyı aç", onclick: () => sec(x.id) }, x.isci_ad),
                h("div", { class: "alt-yazi" }, x.sicil_no)),
              h("td", { style: "white-space:nowrap" }, x.makine_kodu),
              h("td", { style: "white-space:nowrap" }, `${gunSaatYaz(g)} – ${acik ? "…" : gunSaatYaz(c)}`),
              h("td", { style: "white-space:nowrap" }, sureYaz(dakikaFark(g, c || simdi)), acik ? h("div", { class: "alt-yazi" }, "sürüyor") : null),
              dar ? null : h("td", { style: "white-space:nowrap" }, x.parca_kodu || "–"),
              h("td", { class: "sayi-h" }, acik ? "–" : sayiYaz(x.adet)),
              dar ? null : h("td", { class: "sayi-h" }, acik ? "–" : sayiYaz(x.toplam_durus)),
              h("td", null, acik ? h("span", { class: "etiket-rozet acik" }, "Açık") : onayRozet(x.onay_durumu),
                x.otomatik_kapandi ? h("div", { class: "alt-yazi" }, "otomatik kapandı") : null),
              h("td", null, h("div", { style: "display:flex;gap:6px;white-space:nowrap" },
                acik ? h("button", { type: "button", class: "dugme kucuk ana", onclick: () => sec(x.id, "kapat") }, "İşi kapat")
                  : bilgiBekler(x) ? h("button", { type: "button", class: "dugme kucuk ana", onclick: () => sec(x.id, "duzelt") }, "Bilgileri gir")
                  : isOnaylar() && x.onay_durumu !== "ONAYLANDI"
                    ? h("button", { type: "button", class: "dugme kucuk yesil dolu", onclick: () => onayla([x.id]) }, "Onayla") : null)));
          }), d.liste.length ? "Bu filtrede kayıt yok." : "Bu tarih aralığında kayıt yok.")),
        d.secili ? detayPaneli() : null));
    const odak = kok.querySelector("aside [data-odak]");
    if (odak && d.odak) { odak.focus(); d.odak = false; }
    paneliGoster(kok);
  };

  const bilgi = (e, v) => h("div", null, h("div", { class: "not" }, e), v);

  const detayPaneli = () => {
    const x = d.liste.find((k) => k.id === d.secili);
    if (!x) return null;
    const g = tarihOku(x.giris_zamani), c = tarihOku(x.kapanis_zamani);
    const kapat = () => { d.secili = null; d.panel = null; ciz(); };
    const ust = h("div", { class: "panel-ust" }, h("h2", null, d.panel === "kapat" ? `İşi kapat – #${x.id}` : d.panel === "duzelt" ? `Düzelt – #${x.id}` : `İş #${x.id}`),
      h("button", { type: "button", class: "dugme kucuk", "aria-label": "Paneli kapat", onclick: kapat }, "✕"));
    const ozet = h("div", { class: "iki" },
      bilgi("İşçi", `${x.isci_ad} (${x.sicil_no})`), bilgi("Makine", x.makine_kodu),
      bilgi("Giriş", gunSaatYaz(g)), bilgi("Kapanış", c ? gunSaatYaz(c) : "Açık"),
      bilgi("Süre", sureYaz(dakikaFark(g, c || sunucuSaati())) + (c ? "" : " (sürüyor)")), bilgi("Parça", x.parca_kodu || "–"));
    let govde;
    if (d.panel === "kapat" || d.panel === "duzelt") govde = formu(x);
    else if (!c) {
      govde = h("div", { style: "display:flex;flex-direction:column;gap:8px" },
        h("div", { class: "bilgi-kutu" }, "Bu iş hâlâ açık. İşçi kapatmayı unuttuysa parça sayısını ve duruşları buradan girip kapatabilirsin."),
        h("button", { type: "button", class: "dugme ana", style: "align-self:flex-start", onclick: () => { d.panel = "kapat"; d.hata = ""; ciz(); } }, "İşi kapat"));
    } else {
      const dolu = sebepler.filter((s) => x[s.ad]);
      govde = h("div", { style: "display:flex;flex-direction:column;gap:6px" },
        x.otomatik_kapandi ? h("div", { class: "bilgi-kutu" }, bilgiBekler(x)
          ? "Bu iş 24 saat açık kaldığı için otomatik kapandı. Parçayı, parça sayısını ve duruşu gir; sonra onaylanabilir."
          : "Bu iş 24 saat açık kaldığı için otomatik kapanmıştı; bilgileri amir girdi.") : null,
        h("div", { class: "satir-ara" }, h("span", null, "Parça sayısı"), h("strong", null, sayiYaz(x.adet))),
        h("div", { style: "font-weight:600;margin-top:4px" }, "Duruşlar (dk)"),
        dolu.length ? dolu.map((s) => h("div", { class: "satir-ara kesik" }, h("span", null, s.etiket + (s.ad === "diger_durus" && x.diger_aciklama ? ` (${x.diger_aciklama})` : "")), h("span", null, x[s.ad])))
          : h("div", { class: "not" }, "Duruş girilmemiş."),
        h("div", { class: "satir-ara", style: "font-weight:700" }, h("span", null, "Toplam duruş"), h("span", null, `${x.toplam_durus} dk`)),
        x.onaylayan ? h("div", { class: "not" }, `Onaylayan: ${x.onaylayan}`) : null,
        h("div", { class: "dugmeler" },
          h("button", { type: "button", class: "dugme", onclick: () => { d.panel = "duzelt"; d.hata = ""; ciz(); } }, "Düzelt"),
          isOnaylar() && x.onay_durumu !== "ONAYLANDI" && !bilgiBekler(x) ? h("button", { type: "button", class: "dugme yesil dolu", onclick: () => onayla([x.id]) }, "Onayla") : null));
    }
    return h("aside", { class: "panel", "aria-label": "Kayıt ayrıntısı" }, ust, ozet, govde,
      d.panel ? null : gecmisBlok());
  };

  const gecmisBlok = () => h("div", { style: "border-top:1px solid var(--cizgi-acik);padding-top:10px;display:flex;flex-direction:column;gap:6px" },
    h("div", { style: "font-weight:600" }, "Değişiklik geçmişi"),
    d.gecmis.length ? d.gecmis.map((k) => {
      const kim = k.kullanici || (k.sicil_no ? `İşçi (${k.sicil_no})` : "Sunucu");
      const eski = k.eski_deger ? JSON.parse(k.eski_deger) : {}, yeni = k.yeni_deger ? JSON.parse(k.yeni_deger) : {};
      const deger = (a, v) => (a === "onay_durumu" && ONAY_ETIKET[v] ? ONAY_ETIKET[v][0] : v ?? "–");
      const ne = k.islem === "EKLE" ? "İşe başladı."
        : k.islem === "ONAYLA" ? "Onayladı."
        : yeni.otomatik_kapandi ? "24 saat açık kaldığı için otomatik kapandı."
        : Object.keys(yeni).map((a) => `${etiket(a)}: ${deger(a, eski[a])} → ${deger(a, yeni[a])}`).join(" · ") || "Değişiklik";
      return h("div", { style: "font-size:12px" }, h("span", { class: "not" }, `${gunSaatYaz(tarihOku(k.zaman))} · ${kim}`), h("div", null, ne));
    }) : h("div", { class: "not" }, "Kayıt yok."));

  const formu = (x) => {
    const kapatma = d.panel === "kapat";
    const sayiGirdi = (ad, deger) => h("input", { class: "inp sag", type: "number", min: 0, name: ad, value: deger ?? 0, style: "width:96px;height:30px", oninput: toplamYaz });
    const giris = h("input", { class: "inp", type: "datetime-local", name: "giris_zamani", value: yerelZaman(x.giris_zamani) });
    const kapanis = h("input", { class: "inp", type: "datetime-local", name: "kapanis_zamani",
      value: kapatma ? yerelZaman(sunucuSaati().toLocaleString("sv")) : yerelZaman(x.kapanis_zamani) });
    const parca = h("select", { class: "inp", name: "parca_kodu", "data-odak": "" },
      h("option", { value: "" }, "Parça seç"),
      d.parcalar.map((p) => h("option", { value: p.kod }, p.ad ? `${p.kod} – ${p.ad}` : p.kod)));
    parca.value = x.parca_kodu || "";
    const adet = sayiGirdi("adet", kapatma ? 0 : x.adet);
    // Bu makinede seçilebilen sebepler; kayıtta dakikası olan sebep sonradan kaldırılmış olsa da görünür
    const formSebep = sebepler.filter((s) => s.uygun || x[s.ad]);
    const durusGirdi = Object.fromEntries(formSebep.map((s) => [s.ad, sayiGirdi(s.ad, kapatma ? 0 : x[s.ad])]));
    const aciklama = h("input", { class: "inp", name: "diger_aciklama", maxlength: 200, value: x.diger_aciklama || "", placeholder: "Diğer duruşun sebebi", "aria-label": "Diğer duruşun sebebi" });
    const toplam = h("span", null, "0 dk");
    function toplamYaz() { if (toplam) toplam.textContent = `${formSebep.reduce((t, s) => t + (Number(durusGirdi[s.ad].value) || 0), 0)} dk`; }
    toplamYaz();
    const hataKutu = h("div", { class: "hata-kutu", role: "alert", hidden: !d.hata }, d.hata);
    const kaydet = h("button", { type: "submit", class: "dugme ana" }, kapatma ? "İşi kapat" : "Kaydet");
    const satir = (e, girdi) => h("label", { class: "satir-ara" }, h("span", null, e), girdi);

    const form = h("form", {
      style: "display:flex;flex-direction:column;gap:6px",
      onsubmit: async (ev) => {
        ev.preventDefault();
        const yeni = {
          kapanis_zamani: kapanis.value || null, parca_kodu: parca.value || null, adet: Number(adet.value) || 0,
          diger_aciklama: aciklama.value.trim() || null,
          ...Object.fromEntries(formSebep.map((s) => [s.ad, Number(durusGirdi[s.ad].value) || 0])),
        };
        if (!kapatma) yeni.giris_zamani = giris.value || null;
        const hata = !yeni.parca_kodu ? "Parça seç."
          : !yeni.kapanis_zamani ? "Kapanış saatini gir."
          : yeni.diger_durus && !yeni.diger_aciklama ? "Diğer duruş için sebep yaz."
          : !yeni.diger_durus && yeni.diger_aciklama ? "Diğer duruş için dakika gir." : "";
        if (hata) { hataKutu.textContent = hata; hataKutu.hidden = false; return; }
        // Sadece değişen alanlar gönderilir (geçmişte de sadece onlar görünür).
        const fark = Object.fromEntries(Object.entries(yeni).filter(([a, v]) => {
          const eski = a.endsWith("_zamani") ? yerelZaman(x[a]) : x[a] ?? (durusGirdi[a] ? 0 : null);
          const yv = a.endsWith("_zamani") ? yerelZaman(v) : v;
          return String(eski ?? "") !== String(yv ?? "");
        }));
        if (!Object.keys(fark).length) { d.panel = null; ciz(); return; }
        kaydet.disabled = true;
        try {
          await api("PUT", `/kayitlar/${x.id}`, fark);
          bildir(kapatma ? `${x.isci_ad} adına iş kapatıldı.` : "Kayıt düzeltildi.");
          d.panel = null;
          if (kapatma && d.filtre === "ACIK") d.filtre = "TUMU";   // kapanan iş listede görünsün
          await yukle();
        } catch (e) { hataKutu.textContent = e.message; hataKutu.hidden = false; kaydet.disabled = false; }
      },
    },
      kapatma ? h("div", { class: "bilgi-kutu" }, "İşçi kapatmayı unuttuysa: kapanış saatini, parçayı, adedi ve duruşları gir.") : null,
      !kapatma && x.onay_durumu === "ONAYLANDI" ? h("div", { class: "mor-kutu" }, "Bu kayıt onaylı. Düzeltirsen tekrar onaya düşer.") : null,
      h("div", { class: "iki" },
        kapatma ? null : h("label", { class: "alan" }, "Giriş saati", giris),
        h("label", { class: "alan", style: kapatma ? "grid-column:1 / -1" : null }, "Kapanış saati", kapanis)),
      h("label", { class: "alan" }, "Parça", parca,
        d.parcalar.length ? null : h("span", { class: "not" }, "Bu makineye bağlı parça tanımlı değil.")),
      satir("Parça sayısı", adet),
      h("div", { style: "font-weight:600;margin-top:4px" }, "Duruşlar (dk)"),
      formSebep.map((s) => satir(s.etiket + (s.kalip ? ` (${s.kalip})` : ""), durusGirdi[s.ad])),
      aciklama,
      h("div", { class: "satir-ara", style: "font-weight:700" }, h("span", null, "Toplam duruş"), toplam),
      hataKutu,
      h("div", { class: "dugmeler" }, kaydet,
        h("button", { type: "button", class: "dugme", onclick: () => { d.panel = null; d.hata = ""; ciz(); } }, "Vazgeç")));
    d.odak = true;
    return form;
  };

  kok.append(h("p", { class: "not" }, "Yükleniyor…"));
  yukle();
}

/* ---------- Makine iş yükü ----------
   Eski kapasite uygulamasındaki "Makine Yükü" düzeni: her makine için ayrı tablo, satırlarda
   makinenin bastığı parça referansları; Haftalık görünümde ayın haftaları, Aylık görünümde ayın
   toplamı (sipariş, adet, saat, pay). Altta toplam, kapasite ve doluluk. */
const ayAdi = (ay) => { const [y, a] = ay.split("-").map(Number);
  return new Date(y, a - 1, 1).toLocaleDateString("tr-TR", { month: "long", year: "numeric" }); };
const saatMetni = (s) => Number(s || 0).toLocaleString("tr-TR", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
// Bir parçanın o makinede kaç saniyede çıktığı (preste kalıp + pres çiftine, CNC'de parçaya girilir)
const saniyeYaz = (sn) => Number(sn).toLocaleString("tr-TR", { maximumFractionDigits: 2 });
const sureOku = (metin) => { const s = String(metin).trim().replace(",", "."); return s === "" ? null : /^\d+(\.\d+)?$/.test(s) && Number(s) > 0 ? Number(s) : NaN; };
const sureNotu = (sn) => (sn ? h("div", { class: "alt-yazi" }, `${saniyeYaz(sn)} sn/parça`)
  : h("div", { class: "alt-yazi sure-yok", title: "Bu makinede parça süresi girilmemiş; saat iş kayıtlarındaki gerçek süreden alındı" }, "Hız girilmemiş"));
const sureGirdisi = (deger, etiket) => h("input", { class: "inp", inputmode: "decimal", maxlength: 9, autocomplete: "off", "aria-label": etiket,
  value: deger ? String(deger).replace(".", ",") : "", placeholder: "Ör. 12,5" });
const kisaTarih = (s) => new Date(s + "T00:00").toLocaleDateString("tr-TR", { day: "numeric", month: "short" });
// Hafta sütunu: "H49" ve altında takvim aralığı "30 Kas–6 Ara" (aynı aydaysa "7–13 Ara").
function haftaAraligi(hf) {
  const b = new Date(hf.bas + "T00:00"), e = new Date(hf.bit + "T00:00");
  const ay = (d) => d.toLocaleDateString("tr-TR", { month: "short" });
  return b.getMonth() === e.getMonth() ? `${b.getDate()}–${e.getDate()} ${ay(e)}` : `${b.getDate()} ${ay(b)}–${e.getDate()} ${ay(e)}`;
}
const haftaUzun = (hf) => `${hf.no}. hafta (ISO): ${new Date(hf.bas + "T00:00").toLocaleDateString("tr-TR")} – ${new Date(hf.bit + "T00:00").toLocaleDateString("tr-TR")}`;
const haftaBaslik = (hf) => h("span", { class: "hafta-baslik" }, h("b", null, hf.hafta), h("span", { class: "alt-yazi" }, haftaAraligi(hf)));
function dolulukHucre(yuzde) {
  if (yuzde === null || yuzde === undefined) return h("span", { class: "alt-yazi", title: "Makinede kapasite girilmemiş" }, "–");
  const sinif = yuzde > 100 ? "dol dol-asim" : yuzde > 85 ? "dol dol-yakin" : "dol";   // grafikle aynı eşik: %85 ve altı yeşil
  return h("span", { class: sinif }, `%${yuzde.toLocaleString("tr-TR", { maximumFractionDigits: 1 })}`);
}

/* Makine iş yükü grafiği: eski kapasite uygulamasındaki "Grafik" sekmesi (Makine iş yükü ve Bugün ekranında). */
const UYARI_SINIRI = 85, ASIM_SINIRI = 100;
const durumu = (p) => (p === null ? { ad: "Kapasite girilmemiş", sinif: "yok" }
  : p > ASIM_SINIRI ? { ad: "Kapasite üstü (darboğaz)", sinif: "asim" }
  : p > UYARI_SINIRI ? { ad: `%${UYARI_SINIRI} üstü, %${ASIM_SINIRI} ve altı`, sinif: "uyari" } : { ad: `%${UYARI_SINIRI} ve altı`, sinif: "iyi" });
// Grafik satırı. Yüzde, tablodaki gibi bir basamağa yuvarlanır; yoksa "%85" yazan sütun tabloda yeşil, grafikte turuncu olur.
const yukSatiri = (m, saat, kap) => ({ kod: m.makine_kodu, tur: m.makine_turu, saat, kap, yuzde: kap ? Math.round((saat / kap) * 1000) / 10 : null });
const yuzdeYaz = (p) => `%${p.toLocaleString("tr-TR", { maximumFractionDigits: 1 })}`;

const SVG = "http://www.w3.org/2000/svg";
const svgOge = (ad, nit, ...c) => { const e = document.createElementNS(SVG, ad);
  for (const [k, x] of Object.entries(nit || {})) if (x !== null && x !== undefined) e.setAttribute(k, x);
  for (const x of c.flat()) if (x !== null && x !== undefined) e.append(x); return e; };

// satirlar: [{kod, tur, saat, kap, yuzde}]; kucuk: Bugün ekranındaki küçük hâli
const sutunGrafigi = (satirlar, kucuk = false) => {
  const G = Math.max(kucuk ? 300 : 520, satirlar.length * (kucuk ? 70 : 90)), Y = kucuk ? 210 : 320, sol = 52, sag = 12, ust = 26, alt = 40;
  const enCok = Math.max(4, ...satirlar.map((x) => Math.max(x.saat, x.kap || 0))) * 1.08;   // en az 4 sa: eksen adımı ≥ 1 sa
  const adim = (() => { const ham = enCok / 5, k = 10 ** Math.floor(Math.log10(ham)); return [1, 2, 2.5, 5, 10].map((x) => x * k).find((x) => x >= ham); })();
  const yy = (x) => ust + (Y - ust - alt) * (1 - x / enCok);
  const slot = (G - sol - sag) / satirlar.length, bw = Math.min(56, slot * 0.62);
  const izgara = [];
  for (let t = 0; t <= enCok; t += adim) izgara.push(svgOge("g", null,
    svgOge("line", { x1: sol, x2: G - sag, y1: yy(t), y2: yy(t), class: t ? "g-izgara" : "g-taban" }),
    svgOge("text", { x: sol - 6, y: yy(t) + 4, "text-anchor": "end", class: "g-eksen" }, sayiYaz(Math.round(t)))));
  const ipucu = h("div", { class: "grafik-ipucu", role: "tooltip", hidden: true });
  const goster = (x, e) => {
    const du = durumu(x.yuzde);
    yerlestir(ipucu, h("b", null, x.kod), ` · ${x.tur}`,
      h("div", null, `Yük: ${saatMetni(x.saat)} sa`), h("div", null, `Kapasite: ${x.kap ? saatMetni(x.kap) + " sa" : "girilmemiş"}`),
      x.yuzde !== null ? h("div", null, `Doluluk: ${yuzdeYaz(x.yuzde)} · ${du.ad}`) : null);
    ipucu.hidden = false;
    const kutu = kap.getBoundingClientRect();
    ipucu.style.left = `${Math.max(0, Math.min(e.clientX - kutu.left + 12, kutu.width - 220))}px`;
    ipucu.style.top = `${e.clientY - kutu.top + 12}px`;
  };
  const sutunlar = satirlar.map((x, i) => {
    const cx = sol + slot * (i + 0.5), x0 = cx - bw / 2, y0 = yy(x.saat), taban = yy(0), r = Math.min(4, (taban - y0) / 2);
    const du = durumu(x.yuzde);
    const yol = taban - y0 < 0.5 ? null
      : `M${x0},${taban} V${y0 + r} Q${x0},${y0} ${x0 + r},${y0} H${x0 + bw - r} Q${x0 + bw},${y0} ${x0 + bw},${y0 + r} V${taban} Z`;
    const ustY = Math.min(y0, x.kap ? yy(x.kap) : y0);
    return svgOge("g", { class: "g-sutun", "data-makine": x.kod, "data-durum": du.sinif, tabindex: 0,
      "aria-label": `${x.kod}: ${saatMetni(x.saat)} saat, kapasite ${x.kap ? saatMetni(x.kap) + " saat" : "girilmemiş"}${x.yuzde !== null ? ", doluluk " + yuzdeYaz(x.yuzde) : ""}` },
      svgOge("rect", { x: cx - slot / 2, y: ust - 10, width: slot, height: Y - ust - alt + 10, class: "g-vurgu" }),
      yol ? svgOge("path", { d: yol, class: `g-cubuk ${du.sinif}` }) : null,
      x.kap ? svgOge("line", { x1: cx - bw / 2 - 6, x2: cx + bw / 2 + 6, y1: yy(x.kap), y2: yy(x.kap), class: "g-kap" }) : null,
      x.yuzde !== null ? svgOge("text", { x: cx, y: ustY - 6, "text-anchor": "middle", class: "g-deger" }, yuzdeYaz(x.yuzde)) : null,
      svgOge("text", { x: cx, y: Y - alt + 18, "text-anchor": "middle", class: "g-etiket" }, x.kod));
  });
  const svg = svgOge("svg", { viewBox: `0 0 ${G} ${Y}`, class: "grafik-svg", role: "img",
    "aria-label": `Makine yükü sütun grafiği: ${satirlar.map((x) => `${x.kod} ${saatMetni(x.saat)} saat${x.yuzde !== null ? " " + yuzdeYaz(x.yuzde) : ""}`).join(", ")}` },
    svgOge("text", { x: 8, y: 14, class: "g-eksen" }, "Saat"), izgara, sutunlar);
  svg.style.minWidth = `${Math.min(G, satirlar.length * 70 + 80)}px`;
  const kap = h("div", { class: "grafik-kap" }, svg, ipucu);
  svg.querySelectorAll(".g-sutun").forEach((g, i) => {
    g.addEventListener("mousemove", (e) => goster(satirlar[i], e));
    g.addEventListener("mouseleave", () => { ipucu.hidden = true; });
    g.addEventListener("focus", () => { const b = g.getBoundingClientRect(); goster(satirlar[i], { clientX: b.left + b.width / 2, clientY: b.top + 40 }); });
    g.addEventListener("blur", () => { ipucu.hidden = true; });
  });
  return kap;
};

const EN_COK_SATIR = 100;   // makine başına ilk gelen parça (en çok saat tutanlar); kalanı düğmeyle açılır, toplamlar hepsinindir
const EN_COK_AY = 6;   // sunucudaki sınır (makine_is_yuku.EN_COK_AY): hafta adları aralıkta tekrarlanmasın

function ekranMakineIsYuku(kok) {
  // Haftalık ve Grafik görünümü bir ay aralığını gösterir (bitiş = seçili ay, varsayılan 3 ay); Aylık görünüm tek ay.
  const d = durum.isYuku || (durum.isYuku = { ay: null, gorunum: "HAFTALIK", ayAdedi: 3, aylar: [], veri: null,
    grafikDonem: "TOPLAM", sadeceUst: false, grafikMusteri: "" });
  const eskiAy = ayDegistiyse(d);
  if (eskiAy) { d.aylar = []; if (d.ay === eskiAy) d.ay = null; }
  const aralikli = () => d.gorunum !== "AYLIK";
  const ayKaydir = (ay, n) => { const [y, a] = ay.split("-").map(Number); const t = y * 12 + a - 1 + n;
    return `${Math.floor(t / 12)}-${String((t % 12) + 1).padStart(2, "0")}`; };
  const basAy = () => (aralikli() ? ayKaydir(d.ay, -(d.ayAdedi - 1)) : d.ay);
  const aralikAdi = (v) => {
    if (v.aylar.length < 2) return ayAdi(v.ay);
    const ilk = v.aylar[0], son = v.bitis;
    const yalin = (ay) => new Date(+ay.slice(0, 4), +ay.slice(5) - 1, 1).toLocaleDateString("tr-TR", { month: "long" });
    return `${ilk.slice(0, 4) === son.slice(0, 4) ? yalin(ilk) : ayAdi(ilk)} – ${ayAdi(son)}`;
  };

  const yukle = async () => {
    const no = d.istekNo = (d.istekNo || 0) + 1;      // d ekran kapanınca da yaşar: geç gelen eski cevap yenisini ezmesin
    kok.replaceChildren(h("p", { class: "not" }, "Yükleniyor…"));
    try {
      if (!d.aylar.length) d.aylar = await api("GET", "/rapor/makine-is-yuku/aylar");
      if (no !== d.istekNo) return;
      if (!d.ay || !d.aylar.includes(d.ay)) d.ay = sunucuSaati().toLocaleDateString("sv").slice(0, 7);
      if (!d.aylar.includes(d.ay)) d.aylar.unshift(d.ay);
      const p = { ...donem(), yalniz_isli: true };
      // Grafik yalnız makine toplamlarını ister; müşteri seçiliyse toplamı sunucu o müşterinin parçalarından hesaplar
      const [veri, musteriVeri] = await Promise.all(d.gorunum === "GRAFIK"
        ? [api("GET", "/rapor/makine-is-yuku", null, { ...p, ozet: true }), d.grafikMusteri ? musteriYuku(d.grafikMusteri) : null]
        : [api("GET", "/rapor/makine-is-yuku", null, { ...p, musterili: false, en_cok: EN_COK_SATIR }), null]);
      if (no !== d.istekNo) return;
      d.veri = veri; d.musteriVeri = musteriVeri;
      ciz();
    } catch (e) { if (no === d.istekNo) kok.replaceChildren(h("div", { class: "hata-kutu", role: "alert" }, e.message)); }
  };
  const ayaGit = (ay) => { d.ay = ay; yukle(); };
  const donem = () => { const bas = basAy(); return bas === d.ay ? { ay: d.ay } : { ay: bas, bitis: d.ay }; };
  const musteriYuku = (id) => api("GET", "/rapor/makine-is-yuku", null, { ...donem(), yalniz_isli: true, ozet: true, musterili: false, musteri: id });
  // Tabloda yalnız bu dönemde işi olan parçalar durur; düğme o makinenin bütün parçalarını getirir / geri gizler.
  // kip: ILK (en çok saat tutan 100), ISLI (işi olanların hepsi), HEPSI
  const parcalariDegistir = async (m, kip, dugme) => {
    const v = d.veri;
    dugme.disabled = true;
    try {
      const y = await api("GET", "/rapor/makine-is-yuku", null, { ...donem(), makine: m.makine_kodu, musterili: false,
        ...(kip === "HEPSI" ? {} : { yalniz_isli: true }), ...(kip === "ILK" ? { en_cok: EN_COK_SATIR } : {}) });
      if (d.veri !== v || !kok.isConnected) return;      // bu sırada başka dönem açıldı
      const yeni = y.makineler[0];
      v.makineler = v.makineler.map((x) => (x.makine_kodu === yeni.makine_kodu ? yeni : x));
      const kart = document.getElementById(makineId(m)), taze = makineKarti(yeni, v.haftalar);
      kart.replaceWith(taze);
      taze.querySelector("[data-parcalar]")?.focus();
    } catch (e) { dugme.disabled = false; bildir(e.message); }
  };

  const ciz = () => {
    const v = d.veri, i = d.aylar.indexOf(d.ay);
    // Haftalık / Grafik: kullanıcı başlangıç ve bitiş ayını kendisi seçer (en çok EN_COK_AY ay; sunucudaki sınır).
    // Aylık: tek ay. Oklar seçimi (aralığı) bir ay kaydırır.
    const fark = (x, y) => { const [y1, a1] = x.split("-").map(Number), [y2, a2] = y.split("-").map(Number); return (y2 * 12 + a2) - (y1 * 12 + a1); };
    const aralikKur = (bas, bit) => {
      if (bas > bit) { if (bas !== basAy()) bit = bas; else bas = bit; }
      if (fark(bas, bit) >= EN_COK_AY) { if (bas !== basAy()) bit = ayKaydir(bas, EN_COK_AY - 1); else bas = ayKaydir(bit, -(EN_COK_AY - 1)); }
      d.ay = bit; d.ayAdedi = fark(bas, bit) + 1; yukle();
    };
    const aySecimi = (etiket, deger, degis) => h("select", { class: "inp ay-secim", "aria-label": etiket, style: "width:170px",
      onchange: (e) => degis(e.target.value) },
      (d.aylar.includes(deger) ? d.aylar : [...d.aylar, deger].sort().reverse())
        .map((a) => h("option", { value: a, selected: a === deger ? true : null }, ayAdi(a))));
    const ok = (yon) => h("button", { class: "dugme kucuk", type: "button", "aria-label": yon < 0 ? "Önceki ay" : "Sonraki ay",
      disabled: (yon < 0 ? i >= d.aylar.length - 1 : i <= 0) ? true : null, onclick: () => ayaGit(d.aylar[i - yon]) }, yon < 0 ? "‹" : "›");
    const cubuk = h("div", { class: "arac-cubugu is-yuku-cubuk" },
      aralikli()
        ? h("div", { class: "aralik", role: "group", "aria-label": "Ay aralığı" }, ok(-1),
            h("span", { class: "etiketli" }, h("span", { class: "not" }, "Başlangıç"), aySecimi("Başlangıç ayı", basAy(), (a) => aralikKur(a, d.ay))),
            h("span", { class: "etiketli" }, h("span", { class: "not" }, "Bitiş"), aySecimi("Bitiş ayı", d.ay, (a) => aralikKur(basAy(), a))), ok(1),
            h("span", { class: "not aralik-ozet" }, `${d.ayAdedi} ay (en çok ${EN_COK_AY})`))
        : [ok(-1), aySecimi("Ay", d.ay, ayaGit), ok(1)],
      h("div", { role: "group", "aria-label": "Görünüm", class: "sekmeler" },
        [["HAFTALIK", "Haftalık"], ["AYLIK", "Aylık"], ["GRAFIK", "Grafik"]].map(([k, e]) =>
          h("button", { type: "button", class: "sekme", "data-gorunum": k, "aria-pressed": d.gorunum === k ? "true" : "false",
            onclick: () => { if (d.gorunum !== k) { d.gorunum = k; yukle(); } } }, e))),
      h("div", { class: "aciklama" },
        `${aralikAdi(v)}: ${v.haftalar.length} hafta (${kisaTarih(v.bas)} – ${kisaTarih(v.bit)}). ` +
        "Parça sayısı ve saat kapanmış iş kayıtlarından; saat = parça sayısı × parça süresi (süre girilmemişse kapanış − giriş)."),
    );
    const atla = v.makineler.length > 1 ? h("nav", { class: "makine-atla", "aria-label": "Makineye git" },
      v.makineler.map((m) => h("button", { type: "button", class: "sekme kucuk",
        onclick: async () => { if (d.gorunum === "GRAFIK") { d.gorunum = "HAFTALIK"; await yukle(); }
          document.getElementById(makineId(m))?.scrollIntoView({ behavior: "smooth", block: "start" }); } },
        m.makine_kodu, " ", dolulukHucre(m.toplam.doluluk)))) : null;
    const kartlar = d.gorunum === "GRAFIK" ? [grafikKarti()]
      : v.makineler.length
      ? v.makineler.map((m) => makineKarti(m, v.haftalar))
      : [h("div", { class: "bos" }, "Tanımlı makine yok. Makine tanımları ekranından ekleyin.")];
    kok.replaceChildren(h("div", { class: "yapiskan-ust" }, cubuk, atla), ...kartlar);
  };

  const makineId = (m) => "my-" + encodeURIComponent(m.makine_kodu);

  // ---- Grafik (eski kapasite uygulamasındaki "Grafik" sekmesi): makine başına yük saati sütunu,
  // rengi doluluğa göre (≤%85 / %85–100 / >%100 darboğaz), siyah çizgi kapasite, üstte doluluk %.
  // Dönem: aralık toplamı, tek ay ya da tek hafta. En yüklü makine solda.
  const grafikVerisi = () => {
    const v = d.veri;
    let haftalar = v.haftalar, ad = `${aralikAdi(v)} toplamı (${v.haftalar.length} hafta)`;
    const [tur, deger] = (d.grafikDonem || "TOPLAM").split(":");
    if (tur === "AY" && v.aylar.includes(deger)) { haftalar = v.haftalar.filter((hf) => hf.ay === deger); ad = `${ayAdi(deger)} (${haftalar.length} hafta)`; }
    else if (tur === "H" && v.haftalar.some((hf) => hf.hafta === deger)) { haftalar = v.haftalar.filter((hf) => hf.hafta === deger); ad = `${deger} · ${haftaAraligi(haftalar[0])}`; }
    else d.grafikDonem = "TOPLAM";
    // Müşteri seçiliyse yalnız o müşterinin sipariş ettiği parçaların saati (eski uygulamadaki müşteri filtresi)
    const musteri = d.musteriVeri && (v.musteriler || []).find((x) => String(x.id) === String(d.grafikMusteri || ""));
    if (!musteri) d.grafikMusteri = "";
    else ad += ` · ${musteri.ad}`;
    let satirlar = (musteri ? d.musteriVeri : v).makineler.map((m) => {
      const saat = haftalar.reduce((t, hf) => t + (m.toplam.haftalar[hf.hafta] ? m.toplam.haftalar[hf.hafta].saat : 0), 0);
      const kap = m.haftalik_kapasite ? m.haftalik_kapasite * haftalar.length : null;
      return yukSatiri(m, saat, kap);
    });
    if (d.sadeceUst) satirlar = satirlar.filter((s) => s.yuzde !== null && s.yuzde > UYARI_SINIRI);
    satirlar.sort((a, b) => b.saat - a.saat || (a.kod < b.kod ? -1 : 1));
    return { ad, satirlar, musteri };
  };

  const grafikKarti = () => {
    const v = d.veri, { ad, satirlar, musteri } = grafikVerisi();
    const musteriSecim = h("select", { class: "inp", "aria-label": "Müşteri", style: "width:auto;min-width:180px",
      onchange: async (e) => {
        const id = e.target.value, no = d.istekNo = (d.istekNo || 0) + 1;
        try {
          const y = id ? await musteriYuku(id) : null;
          if (no !== d.istekNo || !kok.isConnected) return;
          d.grafikMusteri = id; d.musteriVeri = y; ciz();
        } catch (x) { if (no === d.istekNo) { bildir(x.message); ciz(); } }
      } },
      h("option", { value: "" }, "Tüm müşteriler"),
      (v.musteriler || []).map((x) => h("option", { value: String(x.id) }, x.ad)));
    musteriSecim.value = d.grafikMusteri || "";
    const donem = h("select", { class: "inp", "aria-label": "Grafik dönemi", style: "width:auto;min-width:220px",
      onchange: (e) => { d.grafikDonem = e.target.value; ciz(); } },
      h("option", { value: "TOPLAM" }, `${aralikAdi(v)} toplamı`),
      v.aylar.length > 1 ? h("optgroup", { label: "Ay" }, v.aylar.map((a) => h("option", { value: `AY:${a}` }, ayAdi(a)))) : null,
      h("optgroup", { label: "Hafta" }, v.haftalar.map((hf) => h("option", { value: `H:${hf.hafta}` }, `${hf.hafta} · ${haftaAraligi(hf)}`))));
    donem.value = d.grafikDonem || "TOPLAM";
    const ust = h("label", { class: "grafik-secim" },
      h("input", { type: "checkbox", checked: d.sadeceUst ? true : null, onchange: (e) => { d.sadeceUst = e.target.checked; ciz(); } }),
      ` Sadece %${UYARI_SINIRI} üstü`);
    const aciklama = h("div", { class: "grafik-aciklama", "aria-label": "Açıklama" },
      [["iyi", `%${UYARI_SINIRI} ve altı`], ["uyari", `%${UYARI_SINIRI}–${ASIM_SINIRI}`], ["asim", `%${ASIM_SINIRI} üstü (darboğaz)`]]
        .map(([s, e]) => h("span", { class: "grafik-aciklama-oge" }, h("span", { class: `grafik-renk ${s}` }), e)),
      h("span", { class: "grafik-aciklama-oge" }, h("span", { class: "grafik-kap-isaret" }), "Kapasite"));
    return h("section", { class: "kart grafik-kart" },
      h("div", { class: "baslik makine-baslik" }, h("h2", null, `Makine iş yükü – ${ad}`),
        h("div", { class: "grafik-kontrol" }, h("span", { class: "etiketli" }, h("span", { class: "not" }, "Dönem"), donem),
          h("span", { class: "etiketli" }, h("span", { class: "not" }, "Müşteri"), musteriSecim), ust)),
      satirlar.length ? [aciklama, sutunGrafigi(satirlar)]
        : h("div", { class: "bos" }, d.sadeceUst ? `Bu dönemde %${UYARI_SINIRI} üstü dolu makine yok.` : "Gösterilecek makine yok."),
      musteri ? h("p", { class: "not grafik-not" }, `Yalnız ${musteri.ad} müşterisinin sipariş ettiği parçaların saati. `,
        "Başka müşterilerin de sipariş ettiği bir parçanın saati her müşteride tam sayılır; doluluk makinenin tüm kapasitesine göre.") : null,
      h("p", { class: "not grafik-not" }, "Sütun: makinenin bu dönemdeki çalışma saati (kapanmış iş kayıtları). Siyah çizgi: haftalık kapasite × hafta sayısı. ",
        "Sayısal ayrıntı için Haftalık ya da Aylık görünüme geç."));
  };



  const makineKarti = (m, haftalar) => {
    const kap = d.gorunum === "HAFTALIK"
      ? (m.haftalik_kapasite ? `Kapasite ${sayiYaz(m.haftalik_kapasite)} sa/hafta` : "Kapasite girilmemiş")
      : (m.aylik_kapasite ? `Aylık kapasite ${sayiYaz(m.aylik_kapasite)} sa (${haftalar.length} hafta × ${sayiYaz(m.haftalik_kapasite)})` : "Kapasite girilmemiş");
    const baslik = h("div", { class: "baslik makine-baslik" },
      h("h2", null, m.makine_kodu, " ", h("span", { class: `etiket-rozet ${m.makine_turu === "CNC" ? "cnc" : "pres"}` }, m.makine_turu)),
      h("div", { class: "not" }, `${sayiYaz(m.parca_sayisi)} parça referansı · ${kap} · ${d.veri.aylar.length > 1 ? "Aralık" : "Ay"} doluluğu `,
        dolulukHucre(m.toplam.doluluk)));
    const govde = m.parcalar.length
      ? (d.gorunum === "HAFTALIK" ? haftalikTablo(m, haftalar) : aylikTablo(m))
      : h("div", { class: "bos" }, m.parca_sayisi ? "Bu dönemde bu makinede kapanmış iş yok."
        : "Bu makineye bağlı parça yok ve bu dönemde kayıt girilmemiş.");
    const kalan = Math.max(0, m.isli_parca - m.parcalar.length);      // işi olup satır sınırı yüzünden gelmeyenler
    const gizli = m.parca_sayisi - m.parcalar.length - kalan, acik = !gizli && !kalan && m.parcalar.some((p) => !p.adet && !p.saat);
    const kisalt = !kalan && m.isli_parca > EN_COK_SATIR;
    const pd = (kip, metin) => h("button", { type: "button", class: "dugme kucuk", "data-parcalar": kip,
      onclick: (e) => parcalariDegistir(m, kip, e.currentTarget) }, metin);
    const dugme = kalan || gizli || acik || kisalt ? h("div", { class: "kart-alti" },
      kalan ? h("span", { class: "not" }, `En çok saat tutan ${sayiYaz(m.parcalar.length)} parça gösteriliyor; toplamlar ${sayiYaz(m.isli_parca)} parçanın hepsinden. `) : null,
      kalan ? pd("ISLI", `Kalan ${sayiYaz(kalan)} parçayı da göster`) : null,
      kisalt ? pd("ILK", `Yalnız ilk ${EN_COK_SATIR} parçayı göster`) : acik ? pd("ISLI", "Yalnız işi olan parçaları göster") : null,
      gizli ? pd("HEPSI", `Bu dönemde işi olmayan ${sayiYaz(gizli)} parçayı da göster`) : null) : null;
    return h("section", { class: "kart makine-kart", id: makineId(m), "data-makine": m.makine_kodu }, baslik,
      m.suresiz_parca ? h("div", { class: "sim-uyari sure-uyari" }, `⚠ ${sayiYaz(m.suresiz_parca)} parçanın bu makinedeki hızı girilmemiş; saatleri iş kayıtlarındaki gerçek süreden alındı. ` +
        (m.makine_turu === "CNC" ? "Parça tanımları ekranından girebilirsin." : "Kalıp tanımları ekranından girebilirsin.")) : null,
      govde, dugme);
  };

  const th = (metin, sag, title) => h("th", { scope: "col", class: sag ? "sayi-h" : null, title: title || null }, metin);
  const td = (icerik, sag) => h("td", { class: sag ? "sayi-h" : null }, icerik);
  const referans = (p) => [td([h("b", null, p.kod), p.parca_saniye || p.saat ? sureNotu(p.parca_saniye) : null]), td(p.ad || h("span", { class: "alt-yazi" }, "–"))];
  // Süre girilmişse saat hesaptan gelir; iş kayıtlarındaki gerçek süre üstüne gelince görünür
  const saatHucre = (p) => h("td", { class: "sayi-h", title: p.parca_saniye ? `İş kayıtlarındaki gerçek süre: ${saatMetni(p.gercek_saat)} saat` : null }, saatMetni(p.saat));

  const haftalikTablo = (m, haftalar) => h("div", { class: "tablo-kap" }, h("table", { class: "t is-yuku" },
    h("thead", null,
      // Birden çok ay: haftaların üstünde ay adları (her ayın haftaları art arda)
      d.veri.aylar.length > 1 ? h("tr", { class: "ay-satiri" }, h("th", { colspan: 2 }),
        d.veri.aylar.map((a) => h("th", { scope: "colgroup", colspan: haftalar.filter((hf) => hf.ay === a).length, class: "ay-grup" }, ayAdi(a))),
        h("th", { colspan: 2 })) : null,
      h("tr", null, th("Referans"), th("Parça adı"),
        haftalar.map((hf, i) => { const t = th(haftaBaslik(hf), true, haftaUzun(hf));
          if (i && hf.ay !== haftalar[i - 1].ay) t.classList.add("ay-basi"); return t; }),
        th("Toplam parça sayısı", true), th("Toplam saat", true))),
    h("tbody", null, m.parcalar.map((p) => h("tr", null, ...referans(p),
      haftalar.map((hf) => { const x = p.haftalar[hf.hafta];
        return td(x.adet || x.saat ? [h("div", null, sayiYaz(x.adet)), h("div", { class: "alt-yazi" }, `${saatMetni(x.saat)} sa`)]
          : h("span", { class: "alt-yazi" }, "–"), true); }),
      td(sayiYaz(p.adet), true), saatHucre(p)))),
    h("tfoot", null,
      h("tr", null, h("th", { scope: "row", colspan: 2 }, "Toplam saat"),
        haftalar.map((hf) => td(saatMetni(m.toplam.haftalar[hf.hafta].saat), true)),
        td(sayiYaz(m.toplam.adet), true), td(saatMetni(m.toplam.saat), true)),
      h("tr", null, h("th", { scope: "row", colspan: 2 }, "Doluluk (haftalık kapasiteye göre)"),
        haftalar.map((hf) => td(dolulukHucre(m.toplam.haftalar[hf.hafta].doluluk), true)),
        td("", true), td(dolulukHucre(m.toplam.doluluk), true)))));

  const aylikTablo = (m) => h("div", { class: "tablo-kap" }, h("table", { class: "t is-yuku" },
    h("thead", null, h("tr", null, th("Referans"), th("Parça adı"),
      th("Ay siparişi", true, "Parçanın bu aya düşen toplam siparişi (parça birden çok makinede basılabilir)"),
      th("Üretilen parça sayısı", true), th("Çalışma saati", true), th("Makinedeki payı", true))),
    h("tbody", null, m.parcalar.map((p) => h("tr", null, ...referans(p),
      td(p.siparis ? sayiYaz(p.siparis) : h("span", { class: "alt-yazi" }, "–"), true),
      td(sayiYaz(p.adet), true), saatHucre(p),
      td(m.toplam.saat ? `%${(p.saat / m.toplam.saat * 100).toLocaleString("tr-TR", { maximumFractionDigits: 1 })}` : "–", true)))),
    h("tfoot", null,
      h("tr", null, h("th", { scope: "row", colspan: 3 }, "Toplam"),
        td(sayiYaz(m.toplam.adet), true), td(saatMetni(m.toplam.saat), true), td("", true)),
      h("tr", null, h("th", { scope: "row", colspan: 3 }, "Aylık kapasite / doluluk"),
        td("", true), td(m.aylik_kapasite ? `${sayiYaz(m.aylik_kapasite)} sa` : "–", true), td(dolulukHucre(m.toplam.doluluk), true)))));

  yukle();
}

/* ---------- Simülasyon (iş aktarma) ----------
   Eski kapasite uygulamasındaki simülasyonun yeni arayüzü. Hesap sunucuda (POST /rapor/simulasyon):
   bir makinenin işini (parça referansı) tamamen ya da kısmen, işin TANIMLI alternatif presine aktar;
   önce / sonra makine yükleri yan yana. Senaryo sadece hesaptır; veritabanı ancak ayrı onay
   ekranındaki "Onayla ve uygula" ile değişir. */
const BIRIMLER = [["SAAT", "Saat"], ["YUZDE", "%"], ["ADET", "Parça"]];
// Setup süresi ŞİMDİLİK KAPALI (yeniden tanımlanacak): hesap yalnız üretim süresiyle; setup alanı, sütunu ve
// uyarıları gösterilmez. Geri açmak için true yap (sunucuda da backend/app/simulasyon.py SETUP_ETKIN).
const SETUP_ETKIN = false;
const yuzdeMetni = (x) => (x === null || x === undefined ? "–" : `%${Number(x).toLocaleString("tr-TR", { maximumFractionDigits: 1 })}`);

function ekranSimulasyon(kok) {
  const d = durum.sim || (durum.sim = { ay: null, aylar: [], setupDk: 60, aktarimlar: [], sonuc: null, kaynak: null,
    parca: null, hedef: null, birim: "YUZDE", miktar: "", gorunum: "AYLIK", sadeceDegisen: true });
  const eskiAy = ayDegistiyse(d);
  if (eskiAy) { d.aylar = []; if (d.ay === eskiAy && !d.aktarimlar.length) d.ay = null; }      // yarım senaryonun ayı değişmez
  let istekNo = 0;

  const makine = (kod) => d.sonuc && d.sonuc.makineler.find((m) => m.makine_kodu === kod);
  const isBul = (kaynak, parca) => { const m = makine(kaynak); return m && m.parcalar.find((p) => p.kod === parca); };
  const atanan = (kaynak, parca) => d.aktarimlar.filter((a) => a.kaynak === kaynak && a.parca === parca)
    .reduce((t, a) => t + a.oran, 0);
  const senaryoGovde = () => ({ ay: d.ay, setup_dk: SETUP_ETKIN ? Number(d.setupDk) || 0 : 0,
    aktarimlar: d.aktarimlar.map(({ kaynak, parca, hedef, oran }) => ({ kaynak, parca, hedef, oran })) });

  // Sunucuda yeniden hesapla. Arka arkaya gelen isteklerde sadece sonuncusu ekrana yazılır.
  const hesapla = async () => {
    const no = ++istekNo;
    try {
      const s = await api("POST", "/rapor/simulasyon", { ...senaryoGovde(), en_cok: EN_COK_SATIR, tum: d.tum || null });
      if (no !== istekNo || !kok.isConnected) return;
      d.sonuc = s;
      d.eskiSonuc = null;
      if (d.kaynak && !makine(d.kaynak)) d.kaynak = null;
      if (d.parca && !isBul(d.kaynak, d.parca)) { d.parca = null; d.hedef = null; }
      ciz();
    } catch (e) {
      if (no !== istekNo || !kok.isConnected) return;
      d.eskiSonuc = e.message;      // ekrandaki sayılar bu senaryonun değil: yenilenene kadar uyarı durur
      if (d.sonuc) ciz(); else kok.replaceChildren(h("div", { class: "hata-kutu", role: "alert" }, e.message));
    }
  };

  const yukle = async () => {
    kok.replaceChildren(h("p", { class: "not" }, "Yükleniyor…"));
    try {
      if (!d.aylar.length) d.aylar = await api("GET", "/rapor/makine-is-yuku/aylar");
      if (!d.ay) d.ay = sunucuSaati().toLocaleDateString("sv").slice(0, 7);
      if (!d.aylar.includes(d.ay)) d.aylar.unshift(d.ay);
      d.sonuc = null;
      await hesapla();
    } catch (e) { kok.replaceChildren(h("div", { class: "hata-kutu", role: "alert" }, e.message)); }
  };
  const ayaGit = (ay) => {
    if (d.aktarimlar.length && !confirm("Ay değişince senaryodaki aktarımlar silinir. Devam edilsin mi?")) { ciz(); return; }
    Object.assign(d, { ay, aktarimlar: [], kaynak: null, parca: null, hedef: null, miktar: "" });
    yukle();
  };

  /* --- seçimler --- */
  const tumunuAc = (kod, dugme) => { dugme.disabled = true; d.tum = kod; hesapla(); };
  const kaynakSec = (kod) => { Object.assign(d, { kaynak: kod, parca: null, hedef: null, miktar: "" }); ciz(); };
  const isSec = (parca, hedef = null) => {
    const p = isBul(d.kaynak, parca);
    Object.assign(d, { parca, hedef: hedef || (p.alternatifler.length === 1 ? p.alternatifler[0] : null), miktar: "" });
    ciz();
    setTimeout(() => document.querySelector("#sim-miktar")?.focus(), 0);
  };
  const hedefSec = (kod) => { d.hedef = kod; ciz(); setTimeout(() => document.querySelector("#sim-miktar")?.focus(), 0); };

  // Girilen miktar → işin payı (0–1). Geçersizse null.
  // Kaydırıcı ve "Kalanın tamamı" kesin payı verir; ekranda yuvarlanmış metin görünse de pay kaybolmaz.
  const kesinYaz = (p, oran) => { d.miktar = miktarMetni(p, oran); d.kesin = { metin: d.miktar, oran }; };
  const oranHesapla = (p) => {
    if (d.kesin && d.kesin.metin === d.miktar) return d.kesin.oran;
    let m = String(d.miktar).trim();
    // Ekrandaki yazım: 1.200 adet, 1.200,5 saat. Noktadan sonra tam üç rakam varsa nokta binlik ayırıcıdır.
    if (d.birim !== "YUZDE" && /^[1-9]\d{0,2}(\.\d{3})+(,\d+)?$/.test(m)) m = m.replace(/\./g, "");
    const x = Number(m.replace(",", "."));
    if (!m || !Number.isFinite(x)) return null;
    if (d.birim === "YUZDE") return x / 100;
    if (d.birim === "SAAT") return p.saat ? x / p.saat : null;
    return p.adet ? x / p.adet : null;
  };
  const oranMiktar = (p, oran) => (d.birim === "YUZDE" ? oran * 100 : d.birim === "SAAT" ? oran * p.saat : oran * p.adet);
  const miktarMetni = (p, oran) => {
    const k = d.birim === "ADET" ? 1 : 100;
    return String(Math.round(oranMiktar(p, oran) * k) / k).replace(".", ",");
  };

  // Aktarım eklenirse hedefin yükü ne olur (sunucuya gitmeden, canlı ön izleme; sunucu hesabıyla aynı kural).
  const hedefEtkisi = (p, hedef, oran) => {
    const m = makine(hedef);
    if (!m || !oran || oran <= 0) return null;
    const bolunur = atanan(d.kaynak, d.parca) + oran < 1 - 1e-9 || d.aktarimlar.some((a) => a.kaynak === d.kaynak && a.parca === d.parca);
    const setup = SETUP_ETKIN && bolunur ? (Number(d.setupDk) || 0) / 60 : 0;
    const haftalar = {};
    let toplam = m.sonra.saat;
    for (const hf of d.sonuc.haftalar) {
      const is = p.haftalar[hf.hafta] || 0;
      const ek = ((p.hedefte[hedef] || p).haftalar[hf.hafta] || 0) * oran + (is > 0 ? setup : 0);   // hedef presin kendi hızıyla
      haftalar[hf.hafta] = m.sonra.haftalar[hf.hafta].saat + ek;
      toplam += ek;
    }
    const kap = m.haftalik_kapasite;
    const tasan = kap ? d.sonuc.haftalar.filter((hf) => haftalar[hf.hafta] > kap + 1e-9 && m.sonra.haftalar[hf.hafta].saat <= kap + 1e-9)
      .map((hf) => hf.hafta) : [];
    const setupSayisi = SETUP_ETKIN && bolunur ? Object.values(p.haftalar).filter((s) => s > 0).length : 0;
    return { toplam, ek: toplam - m.sonra.saat, doluluk: m.aylik_kapasite ? (toplam / m.aylik_kapasite) * 100 : null, tasan, setupSayisi,
      setupSaat: setupSayisi * setup };
  };

  const ekle = () => {
    const p = isBul(d.kaynak, d.parca);
    if (!p || !d.hedef) return;
    let oran = oranHesapla(p);
    const kalan = Math.max(0, 1 - atanan(d.kaynak, d.parca));
    if (oran === null || oran <= 0) { bildir(`Geçerli bir miktar yazın (${BIRIMLER.find((b) => b[0] === d.birim)[1]}).`); return; }
    if (kalan <= 1e-9) { bildir("Bu işin tamamı zaten senaryoda aktarılmış."); return; }
    if (oran > kalan + 1e-9) oran = kalan;          // kalandan fazlası: kalanın tamamı
    const ayni = d.aktarimlar.find((a) => a.kaynak === d.kaynak && a.parca === d.parca && a.hedef === d.hedef);
    if (ayni) ayni.oran = Math.min(1, ayni.oran + oran);
    else d.aktarimlar.push({ kaynak: d.kaynak, parca: d.parca, ad: p.ad, hedef: d.hedef, oran });
    d.miktar = "";
    hesapla();
  };
  const sil = (i) => { d.aktarimlar.splice(i, 1); hesapla(); };
  const temizle = () => {
    if (d.aktarimlar.length && confirm(`Senaryodaki ${d.aktarimlar.length} aktarım silinsin mi?`)) { d.aktarimlar = []; hesapla(); }
  };

  /* --- çizim --- */
  // Yük çubuğu: kapasite varsa %150'ye kadar ölçekli, %100 çizgisi; yoksa en yüklü makineye göre.
  const enCokSaat = () => Math.max(1, ...d.sonuc.makineler.flatMap((m) => [m.once.saat, m.sonra.saat]));
  const cubuk = (m, taraf, etiket) => {
    const v = m[taraf];
    const oran = v.doluluk !== null ? Math.min(v.doluluk, 150) / 150 : v.saat / enCokSaat();
    const sinif = v.doluluk === null ? "" : v.doluluk > 100 ? " asim" : v.doluluk > 85 ? " yakin" : "";
    return h("div", { class: `yuk-satir ${taraf}` },
      h("span", { class: "yuk-etiket" }, etiket),
      h("span", { class: "yuk-cubuk" },
        h("span", { class: `yuk-dolu${sinif}`, style: `width:${(oran * 100).toFixed(1)}%` }),
        v.doluluk !== null ? h("span", { class: "yuk-kap", title: "Kapasite (%100)", style: `left:${(100 / 150 * 100).toFixed(1)}%` }) : null),
      h("span", { class: "yuk-deger" }, `${saatMetni(v.saat)} sa · `,
        v.doluluk === null ? h("span", { class: "alt-yazi" }, "kap. yok") : dolulukHucre(v.doluluk)));
  };

  const makineKarti = (m) => {
    const p = d.parca && isBul(d.kaynak, d.parca);
    const hedefOlur = !!p && p.alternatifler.includes(m.makine_kodu);
    const sinif = ["sim-makine",
      m.makine_kodu === d.kaynak ? "kaynak" : "",
      p && !hedefOlur && m.makine_kodu !== d.kaynak ? "soluk" : "",
      hedefOlur ? "hedef-olur" : "",
      m.makine_kodu === d.hedef ? "hedef" : ""].filter(Boolean).join(" ");
    return h("button", { type: "button", class: sinif, "data-makine": m.makine_kodu,
      "aria-pressed": m.makine_kodu === d.kaynak ? "true" : "false",
      title: hedefOlur ? "Hedef olarak seç (ya da işi buraya sürükle)"
        : p && m.makine_kodu !== d.kaynak ? `${p.kod} buraya aktarılamaz: ${m.makine_turu === "CNC" ? "CNC makinesi" : "kalıbı bu prese tanımlı değil"}. İşlerini görmek için seç.`
        : "İşlerini görmek için seç",
      onclick: () => (hedefOlur ? hedefSec(m.makine_kodu) : kaynakSec(m.makine_kodu)),
      ondragover: (e) => {
        if (e.currentTarget.classList.contains("hedef-olur")) { e.preventDefault(); e.currentTarget.classList.add("birak"); }
        else if (e.currentTarget.classList.contains("soluk")) e.currentTarget.classList.add("yasak");   // bırakılamaz (drop olmaz)
      },
      ondragleave: (e) => e.currentTarget.classList.remove("birak", "yasak"),
      ondrop: (e) => { e.preventDefault(); if (e.currentTarget.classList.contains("hedef-olur")) hedefSec(m.makine_kodu); } },
    h("div", { class: "sim-makine-yasak", "aria-hidden": "true" }, m.makine_turu === "CNC" ? "CNC – aktarılamaz" : "Kalıp tanımlı değil"),
    h("div", { class: "sim-makine-ust" },
      h("b", null, m.makine_kodu),
      h("span", { class: `etiket-rozet ${m.makine_turu === "CNC" ? "cnc" : "pres"}` }, m.makine_turu),
      hedefOlur ? h("span", { class: "etiket-rozet onaylandi" }, "alternatif") : null,
      m.makine_kodu === d.kaynak ? h("span", { class: "etiket-rozet acik" }, "kaynak") : null,
      m.fark ? h("span", { class: `fark ${m.fark > 0 ? "arti" : "eksi"}` }, `${m.fark > 0 ? "+" : ""}${saatMetni(m.fark)} sa`) : null),
    cubuk(m, "once", "Önce"), cubuk(m, "sonra", "Sonra"),
    m.yeni_tasan.length ? h("div", { class: "sim-uyari kirmizi" }, `⚠ Taşan hafta: ${m.yeni_tasan.join(", ")}`) : null);
  };

  const isTablosu = () => {
    const m = makine(d.kaynak);
    if (!m) return kart("İşler", null, h("div", { class: "bos" }, "Yukarıdan bir makine seçin; işleri burada listelenir."));
    const satirlar = m.parcalar.map((p) => {
      const ver = atanan(m.makine_kodu, p.kod);
      const aktarilabilir = p.alternatifler.length > 0 && p.saat > 0;
      return h("tr", { class: p.kod === d.parca ? "secili" : null, "data-parca": p.kod, draggable: aktarilabilir ? "true" : null,
        ondragstart: (e) => {
          e.dataTransfer.setData("text/plain", p.kod);
          d.parca = p.kod; d.hedef = null;
          document.querySelectorAll(".sim-makine").forEach((el) => {
            const ok = p.alternatifler.includes(el.dataset.makine);
            el.classList.toggle("hedef-olur", ok);
            el.classList.toggle("soluk", !ok && el.dataset.makine !== d.kaynak);
          });
        },
        ondragend: () => { document.querySelectorAll(".sim-makine.yasak").forEach((el) => el.classList.remove("yasak")); if (!d.hedef) ciz(); } },
      h("td", null, aktarilabilir ? h("span", { class: "tutamak", "aria-hidden": "true" }, "⠿ ") : null, h("b", null, p.kod)),
      h("td", null, p.ad || "–"),
      h("td", { class: "sayi-h" }, saatMetni(p.saat), p.saat ? sureNotu(p.parca_saniye) : null),
      h("td", { class: "sayi-h" }, sayiYaz(p.adet)),
      h("td", { class: "sayi-h" }, ver ? h("span", { class: "etiket-rozet onaylandi" }, yuzdeMetni(ver * 100)) : h("span", { class: "alt-yazi" }, "–")),
      h("td", null, p.alternatifler.length
        ? p.alternatifler.map((a) => h("button", { type: "button", class: "sekme kucuk", disabled: p.saat > 0 ? null : true,
          "data-aktar": a, title: `${p.kod} işini ${a} presine aktar`, onclick: () => isSec(p.kod, a) }, "→ ", a))
        : h("span", { class: "alt-yazi" }, m.makine_turu === "CNC" ? "CNC işi: aktarılamaz" : "Kalıbı başka prese tanımlı değil")));
    });
    return kart(`İşler – ${m.makine_kodu}`,
      "Bir işin “→ pres” düğmesine basın ya da satırı tutup alternatif makinenin kartına sürükleyin. Saat ve parça sayısı seçili ayın kapanmış kayıtlarından.",
      tablo(["Referans", "Parça adı", "Saat#", "Parça sayısı#", "Senaryoda#", "Aktar"], satirlar, "Bu makineye bağlı iş yok."),
      m.parca_sayisi > m.parcalar.length ? h("div", { class: "kart-alti" },
        h("span", { class: "not" }, `En çok saat tutan ${sayiYaz(m.parcalar.length)} iş gösteriliyor; makine toplamı hepsinden. `),
        h("button", { type: "button", class: "dugme kucuk", "data-tum-isler": "", onclick: (e) => tumunuAc(m.makine_kodu, e.currentTarget) },
          `${sayiYaz(m.parca_sayisi)} parçanın hepsini göster`)) : null);
  };

  const aktarimPaneli = () => {
    const p = d.parca && isBul(d.kaynak, d.parca);
    if (!p) return h("aside", { class: "panel sim-panel" }, h("h2", null, "Aktarım"),
      h("p", { class: "not" }, "Bir iş seçin. Hedef olarak sadece o işin kalıbının bağlı olduğu presler seçilebilir."));
    const kalan = Math.max(0, 1 - atanan(d.kaynak, d.parca));
    const ipucu = h("div", { class: "sim-ipucu", "aria-live": "polite" });
    const etki = h("div", { class: "sim-etki" });
    const ekleDugme = h("button", { type: "button", class: "dugme ana", onclick: ekle }, "Listeye ekle");
    const kaydirici = h("input", { type: "range", min: 0, max: 100, step: 1, "aria-label": "Aktarılacak pay (%)", class: "sim-kaydirici" });
    const girdi = h("input", { id: "sim-miktar", class: "inp sag", inputmode: "decimal", value: d.miktar, "aria-label": "Miktar",
      onkeydown: (e) => { if (e.key === "Enter" && !ekleDugme.disabled) ekle(); } });
    const guncelle = (kaydiricidan) => {
      const oran = oranHesapla(p);
      if (!kaydiricidan) kaydirici.value = oran ? Math.round(Math.min(oran, 1) * 100) : 0;
      const kotu = oran === null || oran <= 0 || oran > kalan + 1e-9;
      ipucu.replaceChildren(oran === null ? "Miktar yazın ya da kaydırın."
        : `= ${saatMetni(oran * p.saat)} saat = ${yuzdeMetni(oran * 100)} = ${sayiYaz(Math.round(oran * p.adet))} parça` +
          (oran > kalan + 1e-9 ? ` · ⚠ en çok ${yuzdeMetni(kalan * 100)} aktarılabilir` : oran <= 0 ? " · ⚠ 0'dan büyük olmalı" : ""));
      ipucu.classList.toggle("kotu", kotu && oran !== null);
      ekleDugme.disabled = kotu || !d.hedef;
      const m = d.hedef && makine(d.hedef);
      const e = !kotu && m ? hedefEtkisi(p, d.hedef, oran) : null;
      yerlestir(etki, ...(e ? [
        h("div", { class: "sim-etki-satir" }, h("b", null, d.hedef), ": ",
          m.sonra.doluluk === null ? `${saatMetni(m.sonra.saat)} sa` : yuzdeMetni(m.sonra.doluluk), " → ",
          m.sonra.doluluk === null ? `${saatMetni(e.toplam)} sa` : dolulukHucre(Math.round(e.doluluk * 10) / 10),
          " · ", h("b", null, d.kaynak), " ", saatMetni(m === makine(d.kaynak) ? 0 : -oran * p.saat), " sa"),
        h("div", { class: "sim-etki-satir" }, `${d.hedef} presinde bu iş `, h("b", null, `${saatMetni(e.ek)} sa`), " sürer",
          p.hedefte[d.hedef].saniye ? ` (${saniyeYaz(p.hedefte[d.hedef].saniye)} sn/parça)` : ""),
        p.hedefte[d.hedef].saniye ? null : h("div", { class: "sim-uyari" }, `⚠ ${d.hedef} için hız girilmemiş; ${d.kaynak} presindeki süre aynen alındı.`),
        p.hedefte[d.hedef].saniye && !p.parca_saniye ? h("div", { class: "sim-uyari" }, `⚠ ${d.kaynak} için hız girilmemiş; oradaki saat iş kayıtlarından.`) : null,
        e.setupSayisi ? h("div", { class: "sim-uyari" }, `İş bölünüyor: hedefte ${e.setupSayisi} × ${sayiYaz(d.setupDk)} dk = ${saatMetni(e.setupSaat)} sa ek setup`) : null,
        e.tasan.length ? h("div", { class: "sim-uyari kirmizi" }, `⚠ ${d.hedef} şu haftalarda kapasiteyi aşmaya başlar: ${e.tasan.join(", ")}`) : null,
      ] : [h("span", { class: "alt-yazi" }, d.hedef ? "" : "Hedef pres seçin.")]));
    };
    girdi.addEventListener("input", (e) => { d.miktar = e.target.value; guncelle(); });
    kaydirici.addEventListener("input", (e) => {
      kesinYaz(p, Number(e.target.value) / 100);
      girdi.value = d.miktar;
      guncelle(true);
    });
    const panel = h("aside", { class: "panel sim-panel" },
      h("div", { class: "panel-ust" }, h("h2", null, "Aktarım"),
        h("button", { type: "button", class: "dugme kucuk", onclick: () => { d.parca = null; d.hedef = null; ciz(); } }, "Kapat")),
      h("div", null, h("b", null, p.kod), " ", p.ad || "", h("div", { class: "not" },
        `${d.kaynak} · ${saatMetni(p.saat)} saat · ${sayiYaz(p.adet)} parça · aktarılabilir ${yuzdeMetni(kalan * 100)}`)),
      h("div", { class: "not" }, "Hedef pres (işin tanımlı alternatifleri)"),
      h("div", { class: "sim-hedefler", role: "group", "aria-label": "Hedef pres" }, p.alternatifler.map((a) => {
        const m = makine(a);
        return h("button", { type: "button", class: "sekme", "aria-pressed": d.hedef === a ? "true" : "false", "data-hedef": a,
          onclick: () => hedefSec(a) }, a, " ",
          m ? (m.sonra.doluluk === null ? h("span", { class: "alt-yazi" }, `${saatMetni(m.sonra.saat)} sa`) : dolulukHucre(m.sonra.doluluk)) : null);
      })),
      h("div", { class: "not" }, "Miktar"),
      h("div", { class: "sim-miktar" }, girdi,
        h("div", { class: "sekmeler", role: "group", "aria-label": "Birim" }, BIRIMLER.map(([k, e]) =>
          h("button", { type: "button", class: "sekme kucuk", "data-birim": k, "aria-pressed": d.birim === k ? "true" : "false",
            onclick: () => { const o = oranHesapla(p); d.birim = k; if (o !== null) kesinYaz(p, o); ciz(); } }, e)))),
      kaydirici,
      h("div", { class: "satir-ara" }, ipucu,
        h("button", { type: "button", class: "baglanti", disabled: kalan <= 1e-9 ? true : null,
          onclick: () => { kesinYaz(p, kalan); girdi.value = d.miktar; guncelle(); } }, "Kalanın tamamı")),
      etki, ekleDugme);
    guncelle();
    return panel;
  };

  const senaryoListesi = () => {
    const det = d.sonuc.aktarimlar;
    const bul = (a) => det.find((x) => x.kaynak === a.kaynak && x.parca === a.parca && x.hedef === a.hedef) || {};
    const satirlar = d.aktarimlar.map((a, i) => { const x = bul(a); return h("tr", { "data-aktarim": i },
      h("td", null, a.kaynak), h("td", null, "→ ", h("b", null, a.hedef)),
      h("td", null, h("b", null, a.parca), " ", h("span", { class: "alt-yazi" }, a.ad || "")),
      h("td", { class: "sayi-h" }, yuzdeMetni(a.oran * 100)),
      h("td", { class: "sayi-h" }, x.parca ? sayiYaz(x.adet) : "–"), h("td", { class: "sayi-h" }, x.parca ? saatMetni(x.saat) : "–"),   // – : henüz hesaplanmadı
      h("td", { class: "sayi-h" }, x.parca ? saatMetni(x.hedef_saat) : "–",
        x.parca && x.sure_girilmemis.length ? h("div", { class: "alt-yazi sure-yok" }, `Hız girilmemiş: ${x.sure_girilmemis.join(", ")}`) : null),
      SETUP_ETKIN ? h("td", { class: "sayi-h" }, x.setup_saat ? saatMetni(x.setup_saat) : "–") : null,
      h("td", null, h("button", { type: "button", class: "dugme kucuk", "aria-label": `${a.parca} aktarımını sil`, onclick: () => sil(i) }, "Sil"))); });
    if (satirlar.length) satirlar.push(h("tr", { class: "toplam" }, h("td", { colspan: 4 }, h("b", null, "Toplam")),
      h("td", { class: "sayi-h" }, sayiYaz(det.reduce((t, x) => t + x.adet, 0))),
      h("td", { class: "sayi-h" }, h("b", null, saatMetni(d.sonuc.ozet.tasinan_saat))),
      h("td", { class: "sayi-h" }, h("b", null, saatMetni(det.reduce((t, x) => t + x.hedef_saat, 0)))),
      SETUP_ETKIN ? h("td", { class: "sayi-h" }, saatMetni(d.sonuc.ozet.ek_setup_saat)) : null, h("td", null)));
    return kart(`Senaryo (${d.aktarimlar.length} aktarım)`, "Aynı iş + aynı hedef tek satırda toplanır." +
      (SETUP_ETKIN ? " Hedefte setup: iş bölündüğü için eklenen setup." : ""),
      tablo(["Kaynak", "Hedef", "İş", "Pay#", "Parça sayısı#", "Kaynakta saat#", "Hedefte saat#", ...(SETUP_ETKIN ? ["Hedefte setup (sa)#"] : []), ""], satirlar,
        "Henüz aktarım yok. Bir iş seçip “Listeye ekle”ye basın."));
  };

  const ozetSerit = () => {
    const o = d.sonuc.ozet;
    if (!o.aktarim) return null;
    const degisen = d.sonuc.makineler.filter((m) => m.fark);
    const tasan = Object.entries(o.yeni_tasan);
    return h("div", { class: `sim-ozet${tasan.length ? " uyarili" : ""}`, role: "status" },
      h("div", null, h("b", null, `${o.aktarim} aktarım, ${saatMetni(o.tasinan_saat)} saat taşındı.`), " ",
        degisen.map((m) => h("span", { class: "sim-ozet-makine" }, m.makine_kodu, ": ",
          m.once.doluluk === null ? `${saatMetni(m.once.saat)} → ${saatMetni(m.sonra.saat)} sa`
            : [yuzdeMetni(m.once.doluluk), " → ", dolulukHucre(m.sonra.doluluk)]))),
      SETUP_ETKIN && o.ek_setup_saat > 0 ? h("div", null, `+ Bölünen işler için ek setup: ${saatMetni(o.ek_setup_saat)} saat ` +
        "(işin bir kısmı kaldığı ya da birden çok makineye gittiği için her makinede ayrı setup var).") : null,
      tasan.length ? h("div", { class: "kirmizi-yazi" }, "⚠ Aktarımla haftalık kapasiteyi aşmaya başlayan: ",
        tasan.map(([k, hs]) => `${k}: ${hs.join(", ")}`).join("   ")) : null);
  };

  // Önce / sonra karşılaştırma: Aylık (ay toplamı) ve Haftalık tablo
  const sonucTablosu = () => {
    const hs = d.sonuc.haftalar;
    const liste = d.sonuc.makineler.filter((m) => !d.sadeceDegisen || m.fark).sort((a, b) => a.fark - b.fark);
    if (!liste.length) return h("div", { class: "bos" }, d.sadeceDegisen ? "Değişen makine yok. Senaryoya aktarım ekleyin." : "Makine yok.");
    const sag = (x) => h("td", { class: "sayi-h" }, x);
    const fark = (m) => sag(m.fark ? h("span", { class: `fark ${m.fark > 0 ? "arti" : "eksi"}` }, `${m.fark > 0 ? "+" : ""}${saatMetni(m.fark)}`) : "–");
    if (d.gorunum === "AYLIK") {
      return tablo(["Makine", "Önce (sa)#", "Sonra (sa)#", "Fark (sa)#", "Aylık kapasite (sa)#", "Önce %#", "Sonra %#"],
        liste.map((m) => h("tr", { "data-makine": m.makine_kodu }, h("td", null, h("b", null, m.makine_kodu)),
          sag(saatMetni(m.once.saat)), sag(saatMetni(m.sonra.saat)), fark(m), sag(m.aylik_kapasite ? sayiYaz(m.aylik_kapasite) : "–"),
          sag(dolulukHucre(m.once.doluluk)), sag(dolulukHucre(m.sonra.doluluk)))), "");
    }
    const ust = h("tr", null, h("th", { scope: "col", rowspan: 2 }, "Makine"), h("th", { scope: "col", rowspan: 2, class: "sayi-h" }, "Haftalık kap."),
      hs.map((hf) => h("th", { scope: "colgroup", colspan: 3, class: "hafta-grup", title: haftaUzun(hf) }, haftaBaslik(hf))),
      h("th", { scope: "col", rowspan: 2, class: "sayi-h" }, "Fark (sa)"));
    const alt = h("tr", null, hs.map(() => ["önce", "sonra", "sonra %"].map((x) => h("th", { scope: "col", class: "sayi-h alt-baslik" }, x))));
    const govde = liste.map((m) => h("tr", { "data-makine": m.makine_kodu }, h("td", null, h("b", null, m.makine_kodu)),
      sag(m.haftalik_kapasite ? sayiYaz(m.haftalik_kapasite) : "–"),
      hs.map((hf) => { const o = m.once.haftalar[hf.hafta], s = m.sonra.haftalar[hf.hafta];
        return [sag(saatMetni(o.saat)), sag(s.saat !== o.saat ? h("b", null, saatMetni(s.saat)) : saatMetni(s.saat)),
          sag(m.yeni_tasan.includes(hf.hafta) ? h("span", { class: "dol dol-asim", title: "Aktarımla taşan hafta" }, "⚠ ", yuzdeMetni(s.doluluk))
            : dolulukHucre(s.doluluk))]; }),
      fark(m)));
    return h("div", { class: "tablo-kap" }, h("table", { class: "t sim-tablo" }, h("thead", null, ust, alt), h("tbody", null, govde)));
  };

  const karsilastirma = () => h("section", { class: "kart sim-sonuc" },
    h("div", { class: "baslik makine-baslik" }, h("h2", null, "Önce / sonra"),
      h("div", { class: "arac-cubugu" },
        h("div", { role: "group", "aria-label": "Sonuç görünümü", class: "sekmeler" }, [["AYLIK", "Aylık"], ["HAFTALIK", "Haftalık"]].map(([k, e]) =>
          h("button", { type: "button", class: "sekme kucuk", "data-sonuc": k, "aria-pressed": d.gorunum === k ? "true" : "false",
            onclick: () => { d.gorunum = k; ciz(); } }, e))),
        h("button", { type: "button", class: "anahtar", role: "switch", "aria-checked": d.sadeceDegisen ? "true" : "false",
          onclick: () => { d.sadeceDegisen = !d.sadeceDegisen; ciz(); } }, h("span", { class: "yuva" }), "Sadece değişenler"))),
    sonucTablosu());

  const ciz = () => {
    if (!d.sonuc) return;
    const i = d.aylar.indexOf(d.ay);
    const cubugu = h("div", { class: "arac-cubugu" },
      h("button", { class: "dugme kucuk", type: "button", "aria-label": "Önceki ay", disabled: i >= d.aylar.length - 1 ? true : null, onclick: () => ayaGit(d.aylar[i + 1]) }, "‹"),
      h("select", { class: "inp", "aria-label": "Ay", style: "width:170px", onchange: (e) => ayaGit(e.target.value) },
        d.aylar.map((a) => h("option", { value: a, selected: a === d.ay ? true : null }, ayAdi(a)))),
      h("button", { class: "dugme kucuk", type: "button", "aria-label": "Sonraki ay", disabled: i <= 0 ? true : null, onclick: () => ayaGit(d.aylar[i - 1]) }, "›"),
      !SETUP_ETKIN ? null : h("label", { class: "sim-setup", title: "İş bölünürse her ek makinede, işin olduğu her hafta için bir setup sayılır." }, "Setup ",
        h("input", { class: "inp sag", type: "number", min: 0, max: 1440, step: 5, value: d.setupDk, "aria-label": "Setup süresi (dk)",
          onchange: (e) => { d.setupDk = Math.max(0, Math.min(1440, Number(e.target.value) || 0)); hesapla(); } }), " dk"),
      h("span", { class: "etiket-rozet bekliyor" }, "Simülasyon · onaylamadan hiçbir şey değişmez"),
      h("div", { class: "sag-dugmeler" },
        h("button", { type: "button", class: "dugme", disabled: d.aktarimlar.length ? null : true, onclick: temizle }, "Senaryoyu temizle"),
        h("button", { type: "button", class: "dugme ana", "data-uygula": "", disabled: d.aktarimlar.length ? null : true, onclick: uygulaEkrani }, "Uygula…")));
    yerlestir(kok,
      h("div", { class: "yapiskan-ust" }, cubugu, ozetSerit()),
      d.eskiSonuc ? h("div", { class: "uyari-serit", role: "alert" },
        h("div", { style: "flex:1" }, h("strong", null, "Sonuç güncel değil: "), `son değişiklik hesaplanamadı. ${d.eskiSonuc}`),
        h("button", { type: "button", class: "dugme tehlike", onclick: hesapla }, "Yeniden dene")) : null,
      h("p", { class: "not sim-yardim" }, d.parca ? `${d.parca} için hedef seçin: yalnız yeşil çerçeveli makineler (işin kalıbının tanımlı olduğu presler). CNC'ye ve kalıbın tanımlı olmadığı prese aktarılamaz.`
        : d.kaynak ? "Aşağıdaki listeden bir iş seçin ya da tutup bir makine kartına sürükleyin." : "Başlamak için işlerini aktarmak istediğiniz makineyi seçin."),
      h("div", { class: "sim-makineler", role: "group", "aria-label": "Makineler" }, d.sonuc.makineler.map(makineKarti)),
      h("div", { class: "sira" }, h("div", { class: "genis" }, isTablosu()), h("div", { class: "dar" }, aktarimPaneli())),
      senaryoListesi(), karsilastirma());
  };

  /* --- uygula: ayrı onay ekranı --- */
  let uygulaAciliyor = false;     // yavaş sunucuda ikinci tıklama üst üste iki onay penceresi açmasın
  const uygulaEkrani = async () => {
    if (uygulaAciliyor) return;
    uygulaAciliyor = true;
    let plan;
    try { plan = await api("POST", "/rapor/simulasyon/uygula/onizleme", senaryoGovde()); }
    catch (e) { bildir(e.message); return; }
    finally { uygulaAciliyor = false; }
    const onay = h("input", { type: "checkbox", id: "sim-onay" });
    const hata = h("div", { role: "alert" });
    const engelli = plan.engel.length > 0;
    const uygulaDugme = h("button", { type: "button", class: "dugme tehlike dolu", disabled: true }, "Onayla ve uygula");
    const esc = (e) => { if (e.key === "Escape") kapat(); };
    const kapat = () => { perde.remove(); document.removeEventListener("keydown", esc); };
    onay.addEventListener("change", () => { uygulaDugme.disabled = !onay.checked || engelli; });
    uygulaDugme.addEventListener("click", async () => {
      uygulaDugme.disabled = true;
      try {
        const r = await api("POST", "/rapor/simulasyon/uygula", { ...senaryoGovde(), iz: plan.iz, onay: true });
        kapat();
        bildir(`Uygulandı: ${r.silinen_baglanti} kalıp–pres bağlantısı kaldırıldı, ${r.kismi} kısmi aktarım plan olarak kaydedildi.`);
        Object.assign(d, { aktarimlar: [], parca: null, hedef: null, miktar: "" });
        hesapla();
      } catch (e) {
        hata.replaceChildren(h("div", { class: "hata-kutu" }, e.message));
        uygulaDugme.disabled = !onay.checked || engelli;
      }
    });
    const madde = (...c) => h("li", null, ...c);
    const perde = h("div", { class: "perde", onclick: (e) => { if (e.target === perde) kapat(); } },
      h("div", { class: "pencere", role: "dialog", "aria-modal": "true", "aria-labelledby": "sim-onay-baslik" },
        h("h2", { id: "sim-onay-baslik" }, "Senaryoyu gerçek plana uygula"),
        h("p", { class: "not" }, `${ayAdi(d.ay)} senaryosu: ${plan.ozet.aktarim} aktarım, ${saatMetni(plan.ozet.tasinan_saat)} saat. ` +
          "Onaylarsan aşağıdaki değişiklikler veritabanına yazılır ve işlem kaydına geçer."),
        h("h3", null, "Pres atamasında yapılacak değişiklikler"),
        plan.degisiklikler.length ? h("ul", { class: "sim-liste" }, plan.degisiklikler.map((x) => madde(
          h("b", null, x.kalip), " kalıbı ", h("b", null, x.kaynak), " presinden kaldırılacak; bundan sonra sadece ",
          h("b", null, x.hedefler.join(", ")), " presinde basılır. ",
          h("span", { class: "alt-yazi" }, `Bu kalıbın parçaları (${x.parcalar.join(", ")}) ${x.kaynak} için işçi ekranında artık seçilemez.`),
          x.takili ? h("div", { class: "alt-yazi" }, `${x.kalip} şu an ${x.kaynak} presinde takılı; takılı bilgisi de kaldırılır (kalıp sökülmüş sayılır).`) : null)))
          : h("p", { class: "not" }, "Yok. Tamamı aktarılan iş olmadığı için pres ataması değişmiyor."),
        plan.kismi.length ? [h("h3", null, "Atama değişmeyenler (kısmi aktarım)"),
          h("ul", { class: "sim-liste" }, plan.kismi.map((x) => madde(h("b", null, x.parca), ` ${x.kaynak} → ${x.hedefler.join(", ")}: ${yuzdeMetni(x.oran * 100)}. `,
            h("span", { class: "alt-yazi" }, "Kalıp iki prese de zaten bağlı; iş paylaşımı plan olarak işlem kaydına yazılır."))))] : null,
        engelli ? [h("h3", { class: "kirmizi-yazi" }, "Uygulanamayanlar"),
          h("ul", { class: "sim-liste" }, plan.engel.map((x) => madde(h("b", null, `${x.kalip} / ${x.kaynak}: `), x.sebep))),
          h("p", { class: "not" }, "Bu maddeler giderilmeden uygulama yapılamaz.")] : null,
        h("label", { class: "sim-onay" }, onay, " Değişiklikleri okudum; gerçek pres atamalarına işlenmesini onaylıyorum."),
        hata,
        h("div", { class: "dugmeler" }, h("button", { type: "button", class: "dugme", onclick: kapat }, "Vazgeç"), uygulaDugme)));
    document.body.append(perde);
    document.addEventListener("keydown", esc);
    onay.focus();
  };

  if (d.aylar.length && d.sonuc && d.sonuc.ay === d.ay) { ciz(); hesapla(); } else yukle();
}

/* ---------- Siparişler ve stok ----------
   Bir sipariş = aynı sipariş no ve müşteriyi taşıyan satırlar (her satır bir parça + adet).
   "Tekrarla": aynı müşteri, parçalar ve adetlerle yeni sipariş; yeni teslim tarihi zorunlu.
   Kaydetmeden önce onay penceresinde parça / adet değiştirilebilir, satır eklenip çıkarılabilir. */
const gunYaz = (s) => (s ? new Date(String(s).slice(0, 10) + "T00:00").toLocaleDateString("tr-TR") : "–");
const bugunIso = () => sunucuSaati().toLocaleDateString("sv");
// Program günlerce açık kalır: ekran son açıldığından beri ay değiştiyse eski ayı döndürür (varsayılan ay yenilensin)
function ayDegistiyse(d) {
  const eski = d.buAy;
  d.buAy = bugunIso().slice(0, 7);
  return eski && eski !== d.buAy ? eski : null;
}

/* ---------- işçi üretimi ---------- */
// İşçi bazında aylık üretim: satırlar işçiler, sütunlar aylar; hücre = o ay kapatılan işlerdeki toplam
// parça sayısı, en sağda aylık ortalama. Hesap ve arama sunucuda (/rapor/isci-aylik).
const ISCI_URETIM_EN_COK_AY = 12;
function ekranIsciUretim(kok) {
  const ayMetni = (d) => `${d.getFullYear()}-${ikiHane(d.getMonth() + 1)}`;
  const ayKaydir = (ay, n) => { const [y, a] = ay.split("-").map(Number); return ayMetni(new Date(y, a - 1 + n, 1)); };
  const ayFark = (x, y) => { const [y1, a1] = x.split("-").map(Number), [y2, a2] = y.split("-").map(Number); return (y2 * 12 + a2) - (y1 * 12 + a1); };
  const ayBaslik = (ay) => { const [y, a] = ay.split("-").map(Number); return new Date(y, a - 1, 1).toLocaleDateString("tr-TR", { month: "short", year: "numeric" }); };
  const buAy = ayMetni(sunucuSaati());
  const d = durum.isciUretim || (durum.isciUretim = { bit: buAy, bas: ayKaydir(buAy, -5), ara: "", artan: false });
  const eskiAy = ayDegistiyse(d);
  if (eskiAy && d.bit === eskiAy && d.bas === ayKaydir(eskiAy, -5)) Object.assign(d, { bit: buAy, bas: ayKaydir(buAy, -5) });
  let istekNo = 0, gecikme = null, veri = null;

  const uyari = h("div", { class: "not", role: "status" });
  const bas = h("input", { class: "inp", type: "month", id: "iu-bas", value: d.bas, max: buAy, "aria-label": "Başlangıç ayı", style: "width:170px",
    onchange: (e) => aralik(e.target.value, d.bit, "bas") });
  const bit = h("input", { class: "inp", type: "month", id: "iu-bit", value: d.bit, max: buAy, "aria-label": "Bitiş ayı", style: "width:170px",
    onchange: (e) => aralik(d.bas, e.target.value, "bit") });
  const ara = h("input", { class: "inp", type: "search", maxlength: "100", id: "iu-ara", value: d.ara, placeholder: "İşçi adı ya da sicil ara",
    "aria-label": "İşçi ara", autocomplete: "off", style: "max-width:260px",
    oninput: (e) => { d.ara = e.target.value; clearTimeout(gecikme); gecikme = setTimeout(yukle, 300); } });
  const govde = h("div", null, h("p", { class: "not" }, "Yükleniyor…"));

  // Aralık en çok 12 ay; başlangıç bitişten sonra olamaz (değiştirilmeyen uç kaydırılır).
  function aralik(b, s, degisen) {
    if (!b || !s) return;
    if (b > s) { if (degisen === "bas") s = b; else b = s; }
    if (ayFark(b, s) >= ISCI_URETIM_EN_COK_AY) {
      if (degisen === "bas") s = ayKaydir(b, ISCI_URETIM_EN_COK_AY - 1); else b = ayKaydir(s, -(ISCI_URETIM_EN_COK_AY - 1));
      uyari.textContent = `En çok ${ISCI_URETIM_EN_COK_AY} ay seçilebilir; aralık ayarlandı.`;
    } else uyari.textContent = "";
    d.bas = b; d.bit = s; bas.value = b; bit.value = s;
    yukle();
  }

  const ciz = () => {
    const satirlar = [...veri.satirlar].sort((x, y) => (d.artan ? x.ortalama - y.ortalama : y.ortalama - x.ortalama)
      || x.ad.localeCompare(y.ad, "tr"));
    if (!satirlar.length) {
      govde.replaceChildren(h("div", { class: "bos" }, d.ara.trim() ? `"${d.ara.trim()}" ile eşleşen işçi yok.` : "İşçi yok."));
      return;
    }
    const sirala = h("button", { type: "button", class: "baglanti", "data-sirala": "ortalama",
      title: "Ortalamaya göre sırala", onclick: () => { d.artan = !d.artan; ciz(); } },
      `Aylık ortalama ${d.artan ? "▲" : "▼"}`);
    govde.replaceChildren(
      h("div", { class: "not", style: "padding:0 14px 8px" }, `${sayiYaz(satirlar.length)} işçi · ${veri.aylar.length} ay`),
      h("div", { class: "tablo-kap" }, h("table", { class: "t" },
        h("thead", null, h("tr", null,
          h("th", { scope: "col" }, "İşçi"),
          veri.aylar.map((a) => h("th", { scope: "col", class: "sayi-h" }, ayBaslik(a))),
          h("th", { scope: "col", class: "sayi-h" }, "Toplam"),
          h("th", { scope: "col", class: "sayi-h", "aria-sort": d.artan ? "ascending" : "descending" }, sirala))),
        h("tbody", null, satirlar.map((x) => h("tr", { "data-isci": x.sicil_no },
          h("td", null, h("b", null, x.ad), h("span", { class: "not" }, ` ${x.sicil_no}${x.aktif ? "" : " · pasif"}`)),
          veri.aylar.map((a) => h("td", { class: "sayi-h" }, x.aylar[a] ? sayiYaz(x.aylar[a]) : "–")),
          h("td", { class: "sayi-h" }, sayiYaz(x.toplam)),
          h("td", { class: "sayi-h", "data-ortalama": "" }, h("b", null, sayiYaz(x.ortalama)))))))));
  };

  async function yukle() {
    const no = ++istekNo;
    try {
      const y = await api("GET", "/rapor/isci-aylik", null, { bas_ay: d.bas, bit_ay: d.bit, ara: d.ara.trim() });
      if (no !== istekNo) return;          // arada başka seçim yapıldı
      veri = y;
      ciz();
    } catch (e) { if (no === istekNo) govde.replaceChildren(h("div", { class: "hata-kutu", role: "alert" }, e.message)); }
  }

  kok.replaceChildren(kart("İşçi bazında aylık üretim",
    "Her hücre: o ay kapatılan işlerdeki toplam parça sayısı. Aylık ortalama = seçilen aylardaki toplam ÷ ay sayısı (üretim olmayan ay 0 sayılır).",
    h("div", { class: "arac-cubugu", style: "padding:0 14px 10px" },
      h("span", { class: "etiketli" }, h("span", { class: "not" }, "Başlangıç"), bas),
      h("span", { class: "etiketli" }, h("span", { class: "not" }, "Bitiş"), bit),
      ara, uyari),
    govde));
  yukle();
}

/* ---------- müşteriler ---------- */
// Liste: arama sunucuda (harf büyüklüğü / Türkçe harf duyarsız, adın içinde geçen). Satıra tıklayınca
// müşteri profili: özet + siparişleri, aşağı kaydırdıkça sonraki parti kendiliğinden yüklenir.
function ekranMusteriler(kok) {
  const d = durum.musteriEkrani || (durum.musteriEkrani = { ara: "", secili: null });
  let istekNo = 0, gecikme = null;

  const listeyiCiz = async () => {
    const ara = h("input", { class: "inp", id: "musteri-ara", type: "search", maxlength: "100", placeholder: "Müşteri ara (ör. Mavera)",
      value: d.ara, "aria-label": "Müşteri ara", autocomplete: "off", style: "max-width:320px",
      oninput: (e) => { d.ara = e.target.value; clearTimeout(gecikme); gecikme = setTimeout(yukle, 300); } });
    const govde = h("div", null, h("p", { class: "not" }, "Yükleniyor…"));
    kok.replaceChildren(kart("Müşteriler", "Bir müşteriye tıkla: siparişleri ve tarihleri açılır.",
      h("div", { class: "arac-cubugu" }, ara), govde));
    const yukle = async () => {
      const no = ++istekNo;
      try {
        const l = await api("GET", "/musteriler", null, { ara: d.ara.trim() });
        if (no !== istekNo) return;          // arada yeni arama yazıldı
        govde.replaceChildren(
          h("div", { class: "not", role: "status" }, `${sayiYaz(l.length)} müşteri`),
          tablo(["Müşteri", "Sipariş satırı#", "Son sipariş"], l.map((m) => h("tr", { "data-musteri": m.id },
            h("td", null, h("button", { type: "button", class: "baglanti", onclick: () => { d.secili = m.id; profiliCiz(); } }, m.ad)),
            h("td", { class: "sayi-h" }, sayiYaz(m.siparis_satiri)),
            h("td", null, gunYaz(m.son_siparis)))),
          d.ara.trim() ? `"${d.ara.trim()}" ile eşleşen müşteri yok.` : "Müşteri yok."));
      } catch (e) { if (no === istekNo) govde.replaceChildren(h("div", { class: "hata-kutu", role: "alert" }, e.message)); }
    };
    await yukle();
  };

  const profiliCiz = async () => {
    const geri = h("button", { type: "button", class: "dugme kucuk", "data-geri": "musteriler",
      onclick: () => { d.secili = null; listeyiCiz(); } }, "‹ Müşteriler");
    const geriSatiri = () => h("div", null, geri);
    kok.replaceChildren(geriSatiri(), h("p", { class: "not" }, "Yükleniyor…"));
    let m;
    try { m = await api("GET", `/musteriler/${d.secili}`); }
    catch (e) { kok.replaceChildren(geriSatiri(), h("div", { class: "hata-kutu", role: "alert" }, e.message)); return; }
    const govde = h("tbody");
    const durumSatiri = h("div", { class: "not", role: "status", style: "padding:8px 14px" });
    const isaret = h("div", { class: "kaydir-isaret", "aria-hidden": "true", style: "height:1px" });
    let once = null, devami = true, yukleniyor = false;
    const sonraki = async () => {
      if (!devami || yukleniyor) return;
      yukleniyor = true;
      durumSatiri.textContent = "Yükleniyor…";
      try {
        const y = await api("GET", `/musteriler/${m.id}/siparisler`, null, once ? { once } : null);
        govde.append(...y.satirlar.map((s) => h("tr", { "data-siparis-satir": s.id },
          h("td", null, h("b", null, s.siparis_no || "–")),
          h("td", null, h("b", null, s.parca_kod), s.parca_ad ? ` ${s.parca_ad}` : ""),
          h("td", { class: "sayi-h" }, sayiYaz(s.miktar)),
          h("td", null, gunYaz(s.siparis_tarihi)),
          h("td", null, gunYaz(s.teslim_tarihi)))));
        if (y.satirlar.length) once = y.satirlar[y.satirlar.length - 1].id;
        devami = y.devami;
        durumSatiri.textContent = devami ? "" : (govde.children.length ? `${sayiYaz(govde.children.length)} satırın hepsi gösteriliyor.` : "");
      } catch (e) { durumSatiri.textContent = e.message; }
      yukleniyor = false;
      // Ekran dolmadıysa (kaydırma çubuğu çıkmadıysa) bir parti daha
      if (devami && isaret.isConnected && isaret.getBoundingClientRect().top < window.innerHeight + 200) sonraki();
    };
    const tabloKap = m.siparis_satiri
      ? h("div", { class: "tablo-kap" }, h("table", { class: "t" },
          h("thead", null, h("tr", null, ["Sipariş no", "Parça", "Parça sayısı#", "Sipariş tarihi", "Teslim tarihi"].map((b) =>
            h("th", { scope: "col", class: b.endsWith("#") ? "sayi-h" : null }, b.replace(/#$/, ""))))), govde))
      : h("div", { class: "bos" }, "Bu müşterinin siparişi yok.");
    kok.replaceChildren(geriSatiri(), kart(m.ad,
      `${sayiYaz(m.siparis_satiri)} sipariş satırı · toplam ${sayiYaz(m.toplam_adet)} parça` +
        (m.ilk_siparis ? ` · ilk sipariş ${gunYaz(m.ilk_siparis)}, son sipariş ${gunYaz(m.son_siparis)}` : ""),
      tabloKap, durumSatiri, isaret));
    if (!m.siparis_satiri) return;
    new IntersectionObserver((g, gozcu) => {
      if (!isaret.isConnected) { gozcu.disconnect(); return; }
      if (g.some((x) => x.isIntersecting)) sonraki();
    }, { rootMargin: "200px" }).observe(isaret);
    sonraki();
  };

  if (d.secili) profiliCiz(); else listeyiCiz();
}

// Kaydırdıkça sunucudan parti parti gelen tablo. getir(imlec) → { satirlar: [tr], sonraki, devami }
function partiliTablo(kap, basliklar, getir, bosMetin, ilkParti) {
  const govde = h("tbody");
  const durumSatiri = h("div", { class: "not", role: "status", style: "padding:8px 14px" });
  const isaret = h("div", { class: "kaydir-isaret", "aria-hidden": "true", style: "height:1px" });
  let imlec = null, devami = true, yukleniyor = false, hatali = false, bitti = false;
  const sonraki = async () => {
    if (!devami || yukleniyor || hatali || bitti) return;
    yukleniyor = true;
    durumSatiri.textContent = "Yükleniyor…";
    try {
      const y = await getir(imlec);
      if (bitti) return;                       // arada yeni arama yazıldı ya da sekme değişti
      const ilk = imlec === null;
      govde.append(...y.satirlar);
      imlec = y.sonraki;
      devami = y.devami;
      durumSatiri.textContent = devami ? "" : govde.children.length ? `${sayiYaz(govde.children.length)} satırın hepsi gösteriliyor.` : bosMetin;
      if (ilk && ilkParti) ilkParti();
    } catch (e) {
      if (bitti) return;
      hatali = true;
      durumSatiri.replaceChildren(`${e.message} `, h("button", { type: "button", class: "dugme kucuk", onclick: () => { hatali = false; sonraki(); } }, "Yeniden dene"));
    } finally { yukleniyor = false; }
    if (isaret.isConnected && isaret.getBoundingClientRect().top < window.innerHeight + 200) sonraki();   // ekran dolana kadar
  };
  kap.replaceChildren(h("div", { class: "tablo-kap" }, h("table", { class: "t" },
    h("thead", null, h("tr", null, basliklar.map((b) => h("th", { scope: "col", class: b.endsWith("#") ? "sayi-h" : null }, b.replace(/#$/, ""))))), govde)),
    durumSatiri, isaret);
  const gozcu = new IntersectionObserver((g) => {
    if (!isaret.isConnected) gozcu.disconnect();
    else if (g.some((x) => x.isIntersecting)) sonraki();
  }, { rootMargin: "200px" });
  gozcu.observe(isaret);
  sonraki();
  return { durdur: () => { bitti = true; gozcu.disconnect(); } };
}

function ekranSiparisler(kok) {
  const d = durum.siparisEkrani || (durum.siparisEkrani = { sekme: "siparis", ara: { siparis: "", stok: "" } });
  let yeniAnahtar = null, liste = null, gecikme = null;
  const veri = { parcalar: [] };

  const siparisSatiri = (g) => h("tr", { "data-siparis": g.anahtar, class: g.anahtar === yeniAnahtar ? "yeni-satir" : null },
    h("td", null, h("b", null, g.no || "–")),
    h("td", null, g.musteri),
    h("td", null, g.satirlar.map((s) => h("div", null, h("b", null, s.parca_id_ad), ` × ${sayiYaz(s.miktar)}`))),
    h("td", { class: "sayi-h" }, sayiYaz(g.satirlar.reduce((t, s) => t + s.miktar, 0))),
    h("td", null, gunYaz(g.siparis_tarihi)),
    h("td", null, gunYaz(g.teslim_tarihi)),
    h("td", { class: "sag" }, h("button", { type: "button", class: "dugme kucuk", "data-tekrarla": g.anahtar,
      title: "Aynı müşteri, parça ve adetlerle yeni teslim tarihli sipariş aç", onclick: (e) => tekrarlaAc(g, e.currentTarget) }, "Tekrarla")));
  const stokSatiri = (p) => h("tr", { "data-stok": p.kod },
    h("td", null, h("b", null, p.kod)),
    h("td", null, p.ad || "–"),
    h("td", { class: "sayi-h" }, sayiYaz(p.uretilen)),
    h("td", { class: "sayi-h" }, sayiYaz(p.siparis)),
    h("td", { class: `sayi-h${p.fark < 0 ? " gecikti" : ""}` }, p.fark < 0 ? `${sayiYaz(-p.fark)} eksik` : p.fark ? `${sayiYaz(p.fark)} fazla` : "0"));

  const ciz = () => {
    const stok = d.sekme === "stok";
    const kap = h("div");
    const doldur = () => {
      if (liste) liste.durdur();
      const gorunen = new Map();      // aynı sipariş ikinci kez gelirse (arada satırı silindi) yeni satır açılmaz
      const ara = d.ara[d.sekme].trim(), bos = ara ? `"${ara}" ile eşleşen ${stok ? "parça" : "sipariş"} yok.` : stok ? "Parça yok." : "Sipariş yok.";
      liste = stok
        ? partiliTablo(kap, ["Parça", "Ad", "Üretilen#", "Sipariş edilen#", "Fark#"], async (sonra) => {
            const y = await api("GET", "/stok", null, { ara, sonra });
            return { satirlar: y.satirlar.map(stokSatiri), sonraki: y.satirlar.length ? y.satirlar[y.satirlar.length - 1].kod : sonra, devami: y.devami };
          }, bos)
        : partiliTablo(kap, ["Sipariş no", "Müşteri", "Parçalar", "Toplam parça sayısı#", "Sipariş tarihi", "Teslim tarihi", ""], async (once) => {
            const y = await api("GET", "/siparis/liste", null, { ara, once });
            const yeniler = y.siparisler.flatMap((g) => {
              const tr = siparisSatiri(g), eski = gorunen.get(g.anahtar);
              gorunen.set(g.anahtar, tr);
              if (eski) eski.replaceWith(tr);
              return eski ? [] : [tr];
            });
            return { satirlar: yeniler, sonraki: y.sonraki, devami: y.devami };
          }, bos, () => {
            const tr = yeniAnahtar && kok.querySelector(`tr[data-siparis="${CSS.escape(yeniAnahtar)}"]`);
            if (tr) tr.scrollIntoView({ block: "center" });
          });
    };
    const ara = h("input", { class: "inp", id: "sip-ara", type: "search", maxlength: "100", value: d.ara[d.sekme], autocomplete: "off", style: "max-width:320px",
      placeholder: stok ? "Parça kodu ya da adı" : "Sipariş no, müşteri ya da parça", "aria-label": stok ? "Parça ara" : "Sipariş ara",
      oninput: (e) => { d.ara[d.sekme] = e.target.value; clearTimeout(gecikme); gecikme = setTimeout(doldur, 300); } });
    kok.replaceChildren(
      h("div", { class: "arac-cubugu" },
        h("div", { role: "group", "aria-label": "Bölüm", style: "display:flex;gap:8px" },
          [["siparis", "Siparişler"], ["stok", "Stok"]].map(([ad, t]) => h("button", { type: "button", class: "sekme", "data-sekme": ad,
            "aria-pressed": String(d.sekme === ad), onclick: () => { clearTimeout(gecikme); d.sekme = ad; ciz(); } }, t))),
        h("div", { style: "flex:1 1 10px" }), ara),
      kart(stok ? "Stok" : "Siparişler", stok
        ? "Fark = kapanmış işlerde üretilen − sipariş edilen toplam. Sevkiyat ve sayım henüz girilmediği için depodaki sayılmış stok değildir."
        : "En yeni girilen üstte. Düzenli işler için “Tekrarla”: aynı müşteri, parça ve adetlerle yeni teslim tarihli sipariş açılır; kaydetmeden önce değiştirebilirsin.", kap));
    doldur();
  };

  // Parça listesi ve boş sipariş numarası pencere açılırken sunucudan alınır (listede yalnız görünen siparişler var).
  const tekrarlaAc = async (g, dugme) => {
    dugme.disabled = true;
    try {
      const [parcalar, yeni] = await Promise.all([api("GET", "/tanimlar/parca"), api("GET", "/siparis/yeni-no", null, { eski: g.no || "" })]);
      veri.parcalar = parcalar;
      if (dugme.isConnected) { dugme.disabled = false; dugme.focus(); tekrarlaPenceresi(g, yeni.no); }
    } catch (e) { bildir(e.message); }
    dugme.disabled = false;
  };

  const tekrarlaPenceresi = (g, oneriNo) => {
    const satirlar = g.satirlar.map((s) => ({ parca_id: s.parca_id, miktar: String(s.miktar) }));
    const no = h("input", { class: "inp", id: "tk-no", maxlength: 30, value: oneriNo, autocomplete: "off" });
    const teslim = h("input", { class: "inp", id: "tk-teslim", type: "date", min: bugunIso(), required: true, "aria-required": "true" });
    const govde = h("tbody");
    const ozet = h("div", { class: "tk-ozet", role: "status" });
    const hata = h("div", { role: "alert" });
    const kaydet = h("button", { type: "button", class: "dugme ana", disabled: true }, "Siparişi oluştur");
    const esc = (e) => { if (e.key === "Escape") kapat(); };
    const kapat = () => { perde.remove(); document.removeEventListener("keydown", esc); };
    const parcaAdi = (id) => { const p = veri.parcalar.find((x) => x.id === Number(id)); return p ? p.kod : "?"; };

    const sorunlar = () => {
      const l = [];
      if (!no.value.trim()) l.push("Yeni sipariş no yaz.");
      if (!teslim.value) l.push("Teslim tarihini seç (zorunlu).");
      else if (teslim.value < bugunIso()) l.push("Teslim tarihi bugünden önce olamaz.");
      if (!satirlar.length) l.push("En az bir parça satırı olmalı.");
      satirlar.forEach((s, i) => {
        const n = Number(s.miktar);
        if (!s.parca_id) l.push(`${i + 1}. satırda parça seç.`);
        if (!Number.isInteger(n) || n <= 0) l.push(`${i + 1}. satırın adedi 1 veya daha büyük tam sayı olmalı.`);
      });
      const ids = satirlar.map((s) => Number(s.parca_id)).filter(Boolean);
      const tekrar = ids.find((x, i) => ids.indexOf(x) !== i);
      if (tekrar) l.push(`${parcaAdi(tekrar)} iki satırda var; adetleri tek satırda topla.`);
      return l;
    };

    const guncelle = () => {
      const l = sorunlar();
      const toplam = satirlar.reduce((t, s) => t + (Number(s.miktar) || 0), 0);
      const degisti = JSON.stringify(satirlar.map((s) => [Number(s.parca_id), Number(s.miktar)])) !==
        JSON.stringify(g.satirlar.map((s) => [s.parca_id, s.miktar]));
      ozet.replaceChildren(...[
        h("div", null, h("b", null, "Oluşturulacak sipariş: "), `${no.value.trim() || "?"} · ${g.musteri}`),
        h("div", null, satirlar.map((s) => `${s.parca_id ? parcaAdi(s.parca_id) : "?"} × ${sayiYaz(Number(s.miktar) || 0)}`).join(", ") || "–",
          ` · toplam ${sayiYaz(toplam)} parça`),
        h("div", null, `Sipariş tarihi: bugün (${gunYaz(bugunIso())}) · Teslim: `, h("b", null, teslim.value ? gunYaz(teslim.value) : "seçilmedi")),
        degisti ? h("div", { class: "alt-yazi" }, `Parçalar ya da parça sayıları ${g.no || "kaynak"} siparişinden farklı.`) : null,
        l.length ? h("ul", { class: "tk-sorun" }, l.map((x) => h("li", null, x))) : null].filter(Boolean));
      kaydet.disabled = l.length > 0;
    };

    const satirlariCiz = () => {
      govde.replaceChildren(...satirlar.map((s, i) => h("tr", { "data-satir": i },
        h("td", null, h("select", { class: "inp", "aria-label": `${i + 1}. satır parça`,
          onchange: (e) => { s.parca_id = Number(e.target.value) || null; guncelle(); } },
          h("option", { value: "" }, "Parça seç…"),
          veri.parcalar.map((p) => h("option", { value: p.id, selected: p.id === s.parca_id ? true : null }, `${p.kod}${p.ad ? " · " + p.ad : ""}`)))),
        h("td", null, h("input", { class: "inp sag", type: "number", min: 1, step: 1, value: s.miktar, "aria-label": `${i + 1}. satır parça sayısı`,
          oninput: (e) => { s.miktar = e.target.value; guncelle(); } })),
        h("td", null, h("button", { type: "button", class: "dugme kucuk", "aria-label": `${i + 1}. satırı çıkar`,
          onclick: () => { satirlar.splice(i, 1); satirlariCiz(); } }, "Çıkar")))));
      guncelle();
    };

    no.addEventListener("input", guncelle);
    teslim.addEventListener("input", guncelle);
    teslim.addEventListener("change", guncelle);
    kaydet.addEventListener("click", async () => {
      if (sorunlar().length) return;
      kaydet.disabled = true;
      kaydet.textContent = "Kaydediliyor…";
      try {
        const yeni = await api("POST", "/siparis/tekrarla", {
          kaynak_idler: g.satirlar.map((s) => s.id), siparis_no: no.value.trim(), teslim_tarihi: teslim.value,
          satirlar: satirlar.map((s) => ({ parca_id: Number(s.parca_id), miktar: Number(s.miktar) })) });
        kapat();
        yeniAnahtar = `${yeni[0].siparis_no}|${yeni[0].musteri_id}`;
        bildir(`${yeni[0].siparis_no} siparişi oluşturuldu (teslim ${gunYaz(yeni[0].teslim_tarihi)}).`);
        d.ara.siparis = "";                     // yeni sipariş en üstte görünsün
        ciz();
      } catch (e) {
        hata.replaceChildren(h("div", { class: "hata-kutu" }, e.message));
        kaydet.textContent = "Siparişi oluştur";
        guncelle();
      }
    });

    const perde = h("div", { class: "perde", onclick: (e) => { if (e.target === perde) kapat(); } },
      h("div", { class: "pencere tk-pencere", role: "dialog", "aria-modal": "true", "aria-labelledby": "tk-baslik" },
        h("h2", { id: "tk-baslik" }, `Siparişi tekrarla – ${g.no || "numarasız sipariş"}`),
        h("p", { class: "not" }, "Aynı müşteri, parçalar ve adetlerle yeni sipariş açılır. Teslim tarihini seç; istersen parça ve adetleri değiştir. ",
          "“Siparişi oluştur”a basana kadar hiçbir şey kaydedilmez."),
        h("div", { class: "tk-alanlar" },
          h("label", { class: "alan" }, "Müşteri", h("div", { class: "tk-sabit" }, g.musteri)),
          h("label", { class: "alan" }, "Yeni sipariş no", no),
          h("label", { class: "alan" }, h("span", null, "Teslim tarihi ", h("span", { class: "kirmizi-yazi" }, "*")), teslim,
            g.teslim_tarihi ? h("span", { class: "not" }, `Önceki teslim: ${gunYaz(g.teslim_tarihi)}`) : null)),
        h("div", { class: "tablo-kap" }, h("table", { class: "t tk-tablo" },
          h("thead", null, h("tr", null, h("th", null, "Parça"), h("th", { class: "sayi-h" }, "Parça sayısı"), h("th", null, ""))), govde)),
        h("div", null, h("button", { type: "button", class: "dugme kucuk", onclick: () => { satirlar.push({ parca_id: null, miktar: "" }); satirlariCiz(); } }, "+ Parça ekle")),
        ozet,
        hata,
        h("div", { class: "dugmeler" }, h("button", { type: "button", class: "dugme", onclick: kapat }, "Vazgeç"), kaydet)));
    satirlariCiz();
    document.body.append(perde);
    document.addEventListener("keydown", esc);
    teslim.focus();
  };

  ciz();
}

/* ---------- Makine tanımları ---------- */
function ekranMakineTanim(kok) {
  const d = { makineler: [], kaliplar: {}, baglar: [], takili: [], ara: "", panel: null, secili: null, hata: "" };
  const yaz = yazabilir("makine"), sil = silebilir("makine");

  const yukle = async () => {
    try {
      const [makineler, baglar, takili] = await Promise.all([api("GET", "/tanimlar/makine"), api("GET", "/tanimlar/kalip_pres"),
        api("GET", "/tanimlar/kalip-takili")]);
      d.makineler = makineler;
      d.baglar = baglar;
      d.takili = takili;
      d.kaliplar = {};
      for (const b of baglar) (d.kaliplar[b.pres_id] = d.kaliplar[b.pres_id] || []).push(b.kalip_id_ad);
      ciz();
    } catch (e) {
      kok.replaceChildren(h("div", { class: "hata-kutu", role: "alert" }, e.message));
    }
  };

  const ciz = () => {
    const ara = aramaMetni(d.ara);
    const liste = d.makineler.filter((m) => !ara || aramaMetni(m.makine_kodu).includes(ara));
    const araKutu = h("input", { class: "inp ara", type: "search", maxlength: "100", placeholder: "Makine ara (ör. 170)", value: d.ara,
      "aria-label": "Makine ara", oninput: (e) => { d.ara = e.target.value; ciz(); const y = kok.querySelector(".ara"); y.focus(); y.setSelectionRange(y.value.length, y.value.length); } });
    const tabloSatir = liste.map((m) => h("tr", { class: d.secili === m.id ? "secili" : null },
      h("td", { style: "font-weight:600;white-space:nowrap" }, m.makine_kodu),
      h("td", null, turRozet(m.makine_turu), " ", m.pres_turu || m.cnc_turu || "",
        m.tonaj ? h("div", { class: "alt-yazi" }, `${sayiYaz(m.tonaj)} ton`) : null),
      h("td", null, bakimMetni(m)),
      h("td", null, h("button", {
        type: "button", class: "anahtar", role: "switch", "aria-checked": m.tek_acik_is ? "false" : "true",
        "aria-label": `${m.makine_kodu}: aynı anda birden fazla işçi`,
        onclick: () => cokluDegistir(m),
      }, h("span", { class: "yuva" }), m.tek_acik_is ? "Tek işçi" : "Birden fazla")),
      h("td", null, m.makine_turu === "PRES" ? ((d.kaliplar[m.id] || []).join(", ") || h("span", { class: "alt-yazi" }, "Kalıp bağlı değil")) : h("span", { class: "alt-yazi" }, "–")),
      h("td", { "data-takili": m.makine_kodu }, m.makine_turu === "PRES" ? takiliHucre(m) : h("span", { class: "alt-yazi" }, "–")),
      h("td", null, yaz ? h("div", { style: "display:flex;gap:6px" },
        h("button", { type: "button", class: "dugme kucuk", onclick: () => { d.panel = "duzenle"; d.secili = m.id; d.hata = ""; ciz(); } }, "Düzenle"),
        sil ? h("button", { type: "button", class: "dugme kucuk tehlike", onclick: () => { d.panel = "sil"; d.secili = m.id; d.hata = ""; ciz(); } }, "Sil") : null) : null)));

    kok.replaceChildren(
      h("div", { class: "arac-cubugu" },
        h("div", { class: "aciklama" }, yaz ? (sil ? "Makine ekleyebilir, düzenleyebilir ve silebilirsin. Üzerinde iş kaydı olan makine silinemez."
          : "Makine ekleyebilir ve düzenleyebilirsin. Makineyi yalnız üretim müdürü silebilir.")
          : "Makineleri görebilir, birden fazla işçi ayarını değiştirebilirsin."),
        araKutu,
        yaz ? h("button", { type: "button", class: "dugme ana", onclick: () => { d.panel = "yeni"; d.secili = null; d.hata = ""; ciz(); } }, "+ Makine ekle") : null),
      h("div", { class: "sira" },
        h("section", { class: "kart", style: "flex:999 1 560px;min-width:0" },
          tablo(["Kod", "Tür", "Bakım", "Birden fazla işçi", "Takılabilen kalıplar", "Takılı kalıp", ""], tabloSatir,
            d.makineler.length ? "Bu aramayla eşleşen makine yok." : "Henüz makine tanımlı değil.")),
        d.panel === "sil" ? silPaneli() : d.panel ? formPaneli() : null),
    );
    const ilk = kok.querySelector("aside input, aside .dugme.tehlike");
    if (ilk && d.odak) { ilk.focus(); d.odak = false; }
    paneliGoster(kok);
  };

  const bakimMetni = (m) => {
    if (!m.son_bakim_tarihi || !m.bakim_periyodu_gun) return h("span", { class: "alt-yazi" }, "Tanımlı değil");
    const sonraki = tarihOku(m.son_bakim_tarihi);
    sonraki.setDate(sonraki.getDate() + m.bakim_periyodu_gun);
    const kalan = Math.round((sonraki - new Date(sunucuSaati().toDateString())) / 86400000);
    return h("div", null, sonraki.toLocaleDateString("tr-TR"),
      h("div", { class: `alt-yazi ${kalan < 0 ? "gecikti" : kalan <= 7 ? "yakin" : ""}` },
        kalan < 0 ? `${-kalan} gün gecikti` : `${kalan} gün kaldı · her ${m.bakim_periyodu_gun} günde`));
  };

  // Takılı kalıp: bir kalıp aynı anda tek makineye, bir prese aynı anda tek kalıp takılı (yenisi öncekini söker). Başka prese takılırsa öncekinden düşer;
  // önceki makinede kalıbın açık işi varsa sunucu izin vermez. Sadece bu prese tanımlı kalıplar takılabilir.
  const takiliHucre = (m) => {
    const burada = d.takili.filter((t) => t.pres_id === m.id);
    const tanimli = d.baglar.filter((b) => b.pres_id === m.id && !burada.some((t) => t.kalip_id === b.kalip_id));
    const secim = h("select", { class: "inp kucuk-secim", "aria-label": `${m.makine_kodu}: kalıp tak`,
      onchange: (e) => { const kid = Number(e.target.value); if (kid) kalipTak(kid, m); } },
      h("option", { value: "" }, tanimli.length ? "Kalıp tak…" : "Takılacak kalıp yok"),
      tanimli.map((b) => { const t = d.takili.find((x) => x.kalip_id === b.kalip_id);
        return h("option", { value: b.kalip_id }, t ? `${b.kalip_id_ad} (${t.pres}'den sökülür)` : b.kalip_id_ad); }));
    if (!tanimli.length) secim.disabled = true;
    return h("div", { class: "takili-hucre" },
      burada.length ? burada.map((t) => h("span", { class: "takili-kalip" }, h("b", null, t.kalip),
        h("button", { type: "button", class: "dugme kucuk", "data-sok": t.kalip, title: `${t.kalip} kalıbını ${m.makine_kodu} presinden sök`,
          onclick: () => kalipTak(t.kalip_id, null, t) }, "Sök")))
        : h("span", { class: "alt-yazi" }, "Takılı değil"),
      secim);
  };

  const kalipTak = async (kalipId, m, eski) => {
    const once = d.takili.find((t) => t.kalip_id === kalipId);
    try {
      const r = await api("PUT", `/tanimlar/kalip/${kalipId}/takili`, { pres_id: m ? m.id : null });
      bildir(m ? `${r.kalip} kalıbı ${m.makine_kodu} presine takıldı${once && once.pres !== m.makine_kodu ? `; ${once.pres} presinden söküldü` : ""}${r.sokulen ? `; presteki ${r.sokulen} söküldü` : ""}.`
        : `${eski.kalip} kalıbı ${eski.pres} presinden söküldü.`);
    } catch (e) { bildir(e.message); }
    await yukle();
  };

  const cokluDegistir = async (m) => {
    if (m.bekliyor) return;   // yavaş sunucuda ikinci tıklama: ekran sunucunun tersini göstermesin
    const istenen = !m.tek_acik_is;
    m.bekliyor = true;
    try {
      await api("PUT", `/tanimlar/makine/${m.id}/tek-acik-is`, { tek_acik_is: istenen });
      m.tek_acik_is = istenen ? 1 : 0;
      bildir(`${m.makine_kodu}: ${m.tek_acik_is ? "aynı anda tek işçi" : "birden fazla işçi aynı anda çalışabilir"}.`);
    } catch (e) { bildir(e.message); }
    finally { m.bekliyor = false; }
    ciz();
  };

  const formPaneli = () => {
    const yeni = d.panel === "yeni";
    const m = yeni ? { makine_turu: "PRES", tek_acik_is: 1 } : d.makineler.find((x) => x.id === d.secili);
    const f = { tur: m.makine_turu, coklu: !m.tek_acik_is };
    const alan = (etiket, girdi, not) => h("label", { class: "alan" }, etiket, girdi, not ? h("span", { class: "not" }, not) : null);
    const kod = h("input", { class: "inp", name: "makine_kodu", value: m.makine_kodu || "", placeholder: "Ör. Mk 200", maxlength: 50 });
    const tur = h("select", { class: "inp", name: "makine_turu", onchange: () => { f.tur = tur.value; turAlanlari(); } },
      h("option", { value: "PRES" }, "Pres"), h("option", { value: "CNC" }, "CNC"));
    tur.value = f.tur;
    const presTuru = h("input", { class: "inp", name: "pres_turu", value: m.pres_turu || "", placeholder: "Ör. Eksantrik", maxlength: 50 });
    const cncTuru = h("input", { class: "inp", name: "cnc_turu", value: m.cnc_turu || "", placeholder: "Ör. TORNA", maxlength: 50 });
    const tonaj = h("input", { class: "inp", name: "tonaj", type: "number", min: 1, value: m.tonaj ?? "" });
    const sonBakim = h("input", { class: "inp", name: "son_bakim_tarihi", type: "date", max: bugunIso(), value: m.son_bakim_tarihi || "" });
    const periyot = h("input", { class: "inp", name: "bakim_periyodu_gun", type: "number", min: 1, value: m.bakim_periyodu_gun ?? "" });
    const kapasite = h("input", { class: "inp", name: "kapasite", type: "number", min: 1, max: 168, value: m.kapasite ?? "" });   // saat / hafta
    const presAlan = h("div", { class: "iki" }, alan("Pres türü", presTuru), alan("Tonaj (ton)", tonaj));
    const cncAlan = h("div", null, alan("CNC türü", cncTuru));
    const turAlanlari = () => { presAlan.hidden = f.tur !== "PRES"; cncAlan.hidden = f.tur !== "CNC"; };
    turAlanlari();
    const anahtar = h("button", {
      type: "button", class: "anahtar", role: "switch", "aria-checked": String(f.coklu),
      onclick: () => { f.coklu = !f.coklu; anahtar.setAttribute("aria-checked", String(f.coklu)); },
    }, h("span", { class: "yuva" }), h("span", null, h("b", null, "Aynı anda birden fazla işçi"),
      h("span", { class: "not", style: "display:block" }, "Kapalıysa makinede aynı anda tek açık iş olur.")));
    const hataKutu = h("div", { class: "hata-kutu", role: "alert", hidden: !d.hata }, d.hata);
    const kaydet = h("button", { type: "submit", class: "dugme ana" }, yeni ? "Makineyi ekle" : "Kaydet");
    const sayi = (el) => (el.value === "" ? null : Number(el.value));
    const formVerisi = () => ({
      pres_turu: f.tur === "PRES" ? presTuru.value.trim() || null : null,
      cnc_turu: f.tur === "CNC" ? cncTuru.value.trim() || null : null,
      tonaj: f.tur === "PRES" ? sayi(tonaj) : null,
      son_bakim_tarihi: sonBakim.value || null,
      bakim_periyodu_gun: sayi(periyot),
      kapasite: sayi(kapasite),
      tek_acik_is: !f.coklu,
    });
    const acilis = formVerisi();

    const form = h("form", {
      onsubmit: async (ev) => {
        ev.preventDefault();
        const veri = formVerisi();
        if (yeni) Object.assign(veri, { makine_kodu: kod.value.trim(), makine_turu: f.tur });
        const eksik = (yeni && !veri.makine_kodu) ? "Makine kodunu yaz."
          : (f.tur === "PRES" && !veri.pres_turu) ? "Pres türünü yaz."
          : (f.tur === "PRES" && !veri.tonaj) ? "Tonajı yaz."
          : (f.tur === "CNC" && !veri.cnc_turu) ? "CNC türünü yaz." : "";
        if (eksik) { hataKutu.textContent = eksik; hataKutu.hidden = false; return; }
        // Sadece değişen alanlar gönderilir: form açıkken başkasının yaptığı değişiklik eski değerle ezilmesin.
        const fark = Object.fromEntries(Object.entries(veri).filter(([a, v]) => v !== acilis[a]));
        if (!yeni && !Object.keys(fark).length) { d.panel = null; d.secili = null; ciz(); return; }
        kaydet.disabled = true;
        try {
          const sonuc = yeni ? await api("POST", "/tanimlar/makine", veri) : await api("PUT", `/tanimlar/makine/${m.id}`, fark);
          bildir(yeni ? `${sonuc.makine_kodu} eklendi.` : `${sonuc.makine_kodu} kaydedildi.`);
          d.panel = null; d.secili = sonuc.id;
          await yukle();
        } catch (e) {
          hataKutu.textContent = e.message; hataKutu.hidden = false; kaydet.disabled = false;
        }
      },
    },
      yeni ? alan("Makine kodu", kod) : h("div", null, h("div", { class: "not" }, "Makine kodu"), h("strong", null, m.makine_kodu),
        h("div", { class: "not" }, "Kod eski kayıtlarda kullanıldığı için değiştirilemez.")),
      yeni ? alan("Tür", tur) : h("div", null, h("div", { class: "not" }, "Tür"), turRozet(m.makine_turu)),
      presAlan, cncAlan,
      h("div", { class: "iki" }, alan("Son bakım tarihi", sonBakim), alan("Bakım periyodu (gün)", periyot)),
      alan("Kapasite", kapasite),
      anahtar, hataKutu,
      h("div", { class: "dugmeler" }, kaydet,
        h("button", { type: "button", class: "dugme", onclick: () => { d.panel = null; d.secili = null; ciz(); } }, "Vazgeç")));
    form.style.cssText = "display:flex;flex-direction:column;gap:10px";
    d.odak = true;
    return h("aside", { class: "panel", "aria-label": yeni ? "Yeni makine" : "Makineyi düzenle" },
      h("div", { class: "panel-ust" }, h("h2", null, yeni ? "Yeni makine" : `${m.makine_kodu} – düzenle`)), form);
  };

  const silPaneli = () => {
    const m = d.makineler.find((x) => x.id === d.secili);
    const hataKutu = h("div", { class: "hata-kutu", role: "alert", hidden: !d.hata }, d.hata);
    const sil = h("button", {
      type: "button", class: "dugme tehlike dolu", onclick: async () => {
        sil.disabled = true;
        try {
          await api("DELETE", `/tanimlar/makine/${m.id}`);
          bildir(`${m.makine_kodu} silindi.`);
          d.panel = null; d.secili = null;
          await yukle();
        } catch (e) { hataKutu.textContent = e.message; hataKutu.hidden = false; sil.disabled = false; }
      },
    }, "Evet, sil");
    d.odak = true;
    return h("aside", { class: "panel", "aria-label": "Makineyi sil" },
      h("h2", null, `${m.makine_kodu} silinsin mi?`),
      h("p", { style: "margin:0" }, "Makine listeden kalkar, işçiler bu makinede iş başlatamaz. ",
        "Üzerinde iş kaydı, kalıp bağlantısı ya da atama varsa sunucu silmeye izin vermez; eski kayıtlar korunur."),
      hataKutu,
      h("div", { class: "dugmeler" }, sil,
        h("button", { type: "button", class: "dugme", onclick: () => { d.panel = null; d.secili = null; ciz(); } }, "Vazgeç")));
  };

  kok.append(h("p", { class: "not" }, "Yükleniyor…"));
  yukle();
}

/* ---------- Makineler (vardiya ataması) ----------
   Seçilen günün planı: her makine bir satır, her vardiya bir sütun. Amir ve müdür işçi atar / kaldırır. Prese yalnız
   o presin yetkisi olan pres operatörleri, CNC'ye CNC operatörleri atanabilir (liste ve denetim sunucuda). Her vardiyada
   en az iki usta olmalı: yalnız uyarıdır, atamayı engellemez. Bugün seçiliyken makinede şu an çalışanlar da görünür. */
const VARDIYA_DUZENI = { "3_VARDIYA": "3 vardiya", "2_VARDIYA": "2 vardiya" };
function ekranAtama(kok) {
  const d = durum.atamaEkrani || (durum.atamaEkrani = { tarih: bugunIso(), sistem: null });
  let veri = null, istekNo = 0;

  const gunKaydir = (n) => { const t = tarihOku(d.tarih); t.setDate(t.getDate() + n); d.tarih = t.toLocaleDateString("sv"); yukle(); };

  async function yukle() {
    const no = ++istekNo;
    try {
      const y = await api("GET", "/atama/gun", null, d.sistem ? { tarih: d.tarih, sistem: d.sistem } : { tarih: d.tarih });
      if (no !== istekNo || !kok.isConnected) return;
      veri = y; d.sistem = y.sistem;
      ciz();
    } catch (e) { if (no === istekNo) kok.replaceChildren(h("div", { class: "hata-kutu", role: "alert" }, e.message)); }
  }

  const ata = async (m, v, isciId, secim) => {
    secim.disabled = true;
    try {
      const r = await api("POST", "/atama", { tarih: d.tarih, vardiya_id: v.id, isci_id: isciId, makine_id: m.id });
      bildir(`${r.isci_ad}, ${v.sira}. vardiyada ${m.makine_kodu} makinesine atandı.`);
    } catch (e) { bildir(e.message); }
    await yukle();
  };
  const kaldir = async (a, dugme) => {
    dugme.disabled = true;
    try {
      await api("DELETE", `/atama/${a.id}`);
      bildir(`${a.isci_ad}, ${a.sira}. vardiyada ${a.makine_kodu} atamasından çıkarıldı.`);
    } catch (e) { bildir(e.message); }
    await yukle();
  };

  const hucre = (m, v) => {
    const burada = veri.atamalar.filter((a) => a.makine_id === m.id && a.vardiya_id === v.id);
    const vardiyada = new Set(veri.atamalar.filter((a) => a.vardiya_id === v.id).map((a) => a.isci_id));
    const adaylar = m.uygun_isciler.filter((i) => !vardiyada.has(i.id));
    const secim = h("select", { class: "inp kucuk-secim", "aria-label": `${m.makine_kodu}, ${v.sira}. vardiya: işçi ata`,
      onchange: (e) => { const id = Number(e.target.value); if (id) ata(m, v, id, e.target); } },
      h("option", { value: "" }, adaylar.length ? "+ İşçi ata" : m.uygun_isciler.length ? "Atanacak işçi kalmadı" : "Yetkili işçi yok"),
      adaylar.map((i) => h("option", { value: i.id }, `${i.ad}${i.usta_mi ? " (usta)" : ""}`)));
    if (!adaylar.length) secim.disabled = true;
    return h("td", { "data-hucre": `${m.makine_kodu}|${v.sira}` }, h("div", { class: "atama-hucre" },
      burada.map((a) => h("span", { class: "atama-kisi", "data-isci": a.sicil_no },
        h("span", null, a.isci_ad, a.usta_mi ? h("span", { class: "usta-rozet", title: "Usta" }, "usta") : null),
        h("button", { type: "button", class: "kisi-kaldir", "aria-label": `${a.isci_ad} atamasını kaldır`,
          title: "Atamadan çıkar", onclick: (e) => kaldir(a, e.currentTarget) }, "×"))),
      secim));
  };

  const ciz = () => {
    const tarihKutu = h("input", { class: "inp", type: "date", id: "atama-tarih", value: d.tarih, "aria-label": "Gün", style: "width:170px",
      onchange: (e) => { if (e.target.value) { d.tarih = e.target.value; yukle(); } } });
    const duzen = h("select", { class: "inp", id: "atama-duzen", "aria-label": "Vardiya düzeni", style: "width:auto",
      onchange: (e) => { d.sistem = e.target.value; yukle(); } },
      veri.sistemler.map((s) => h("option", { value: s }, VARDIYA_DUZENI[s] || s)));
    duzen.value = veri.sistem || "";
    const bugunMu = d.tarih === bugunIso();
    const ustaKutusu = veri.vardiyalar.map((v) => {
      const u = veri.ustalar.find((x) => x.vardiya_id === v.id) || { sayi: 0, adlar: [], atanan: 0 };
      const az = u.atanan > 0 && u.sayi < veri.en_az_usta;
      return h("div", { class: `usta-kutu${az ? " az" : ""}`, "data-vardiya": v.sira, role: az ? "alert" : null },
        h("b", null, `${v.sira}. vardiya `), h("span", { class: "not" }, `${String(v.baslangic).slice(0, 5)}–${String(v.bitis).slice(0, 5)}`),
        h("div", null, u.atanan ? `${sayiYaz(u.atanan)} kişi · usta ${u.sayi}` : "Atama yok"),
        az ? h("div", { class: "usta-uyari-metin" }, `En az ${veri.en_az_usta} usta olmalı.`) : null);
    });
    const satirlar = veri.makineler.map((m) => h("tr", { "data-makine": m.makine_kodu },
      h("td", null, h("div", { style: "font-weight:600;white-space:nowrap" }, m.makine_kodu, " ", turRozet(m.makine_turu)),
        m.makine_turu === "PRES" ? h("div", { class: "alt-yazi" }, m.takili_kalip ? `Takılı kalıp: ${m.takili_kalip}` : "Kalıp takılı değil") : null,
        m.acik_isler.length ? h("div", { class: "alt-yazi simdi" }, `Şu an: ${m.acik_isler.map((x) => x.ad).join(", ")}`) : null),
      veri.vardiyalar.map((v) => hucre(m, v))));
    yerlestir(kok,
      h("div", { class: "arac-cubugu" },
        h("div", { class: "aciklama" }, "İşçileri günün vardiyalarına ve makinelere ata. Prese yalnız o presin yetkisi olanlar atanabilir; " +
          "yetkiler Çalışanlar ekranında verilir. İşçi formunda bu atama hazır seçili gelir."),
        h("button", { type: "button", class: "dugme", "aria-label": "Önceki gün", onclick: () => gunKaydir(-1) }, "‹"),
        tarihKutu,
        h("button", { type: "button", class: "dugme", "aria-label": "Sonraki gün", onclick: () => gunKaydir(1) }, "›"),
        bugunMu ? null : h("button", { type: "button", class: "dugme", onclick: () => { d.tarih = bugunIso(); yukle(); } }, "Bugün"),
        veri.sistemler.length > 1 ? duzen : null),
      veri.vardiyalar.length ? h("div", { class: "usta-ozet", role: "group", "aria-label": "Vardiyalardaki usta sayısı" }, ustaKutusu)
        : h("div", { class: "bos" }, "Vardiya tanımlı değil."),
      h("section", { class: "kart" }, veri.vardiyalar.length ? tablo(
        ["Makine", ...veri.vardiyalar.map((v) => `${v.sira}. vardiya (${String(v.baslangic).slice(0, 5)}–${String(v.bitis).slice(0, 5)})`)],
        satirlar, "Henüz makine tanımlı değil. Makine tanımları ekranından ekle.") : null));
  };

  kok.append(h("p", { class: "not" }, "Yükleniyor…"));
  yukle();
}

/* ---------- Kalıp tanımları ----------
   Kalıp, takılabildiği presler (kalıp–pres bağlantısı) ve şu an takılı olduğu pres. Bir prese aynı anda tek kalıp takılır;
   takılı kalıbı amir buradan (ya da Makine tanımlarından) elle seçer. Kalıbın istediği pres tonajı girilirse daha düşük
   tonajlı prese bağlanamaz (sunucu reddeder); alan boş bırakılabilir. İşçi yalnız takılı kalıbın parçalarını görür. */
function ekranKalipTanim(kok) {
  const d = { kaliplar: [], presler: [], baglar: [], takili: [], parcalar: [], ara: "", panel: null, secili: null };
  const yaz = yazabilir("kalip"), sil = silebilir("kalip");

  const yukle = async () => {
    try {
      const [kaliplar, makineler, baglar, takili, parcalar] = await Promise.all([api("GET", "/tanimlar/kalip"),
        api("GET", "/tanimlar/makine"), api("GET", "/tanimlar/kalip_pres"), api("GET", "/tanimlar/kalip-takili"), api("GET", "/tanimlar/parca")]);
      Object.assign(d, { kaliplar, presler: makineler.filter((m) => m.makine_turu === "PRES"), baglar, takili, parcalar });
      if (kok.isConnected) ciz();
    } catch (e) { kok.replaceChildren(h("div", { class: "hata-kutu", role: "alert" }, e.message)); }
  };

  const islem = async (fn, mesaj) => {
    try { const r = await fn(); bildir(typeof mesaj === "function" ? mesaj(r) : mesaj); } catch (e) { bildir(e.message); }
    await yukle();
  };
  const presAdi = (id) => (d.presler.find((p) => p.id === id) || {}).makine_kodu || "?";

  const preslerHucre = (k) => {
    const bagli = d.baglar.filter((b) => b.kalip_id === k.id);
    const eklenebilir = d.presler.filter((p) => !bagli.some((b) => b.pres_id === p.id));
    const secim = h("select", { class: "inp kucuk-secim", "aria-label": `${k.referans_id}: pres bağla`,
      onchange: (e) => { const pid = Number(e.target.value); if (!pid) return; e.target.disabled = true;
        islem(() => api("POST", "/tanimlar/kalip_pres", { kalip_id: k.id, pres_id: pid }), `${k.referans_id} kalıbı ${presAdi(pid)} presine bağlandı.`); } },
      h("option", { value: "" }, eklenebilir.length ? "+ Pres bağla" : "Bağlanacak pres yok"),
      eklenebilir.map((p) => h("option", { value: p.id }, `${p.makine_kodu}${p.tonaj ? ` (${sayiYaz(p.tonaj)} ton)` : ""}`)));
    if (!eklenebilir.length) secim.disabled = true;
    return h("div", { class: "atama-hucre" },
      bagli.length ? bagli.map((b) => h("span", { class: "atama-kisi", "data-pres": b.pres_id_ad }, h("span", null, b.pres_id_ad),
        yaz ? h("button", { type: "button", class: `kisi-kaldir sure-dugme${b.parca_saniye ? "" : " sure-yok"}`, "aria-label": `${k.referans_id} – ${b.pres_id_ad} parça süresi: ${b.parca_saniye ? saniyeYaz(b.parca_saniye) + " saniye" : "girilmemiş"}`,
          title: "Bir parça bu preste kaç saniye", onclick: () => { d.panel = "sure"; d.secili = k.id; ciz(); kok.querySelector(`aside [data-sure="${b.id}"]`)?.focus(); } },
          b.parca_saniye ? `${saniyeYaz(b.parca_saniye)} sn` : "hız gir")
          : h("span", { class: "alt-yazi" }, b.parca_saniye ? `${saniyeYaz(b.parca_saniye)} sn` : "hız yok"),
        yaz ? h("button", { type: "button", class: "kisi-kaldir", "aria-label": `${k.referans_id} – ${b.pres_id_ad} bağlantısını kaldır`,
          title: "Bağlantıyı kaldır", onclick: (e) => { e.currentTarget.disabled = true;
            islem(() => api("DELETE", `/tanimlar/kalip_pres/${b.id}`), `${k.referans_id} kalıbının ${b.pres_id_ad} bağlantısı kaldırıldı.`); } }, "×") : null))
        : h("span", { class: "alt-yazi" }, "Hiçbir prese bağlı değil"),
      yaz ? secim : null);
  };

  const takiliHucre = (k) => {
    const t = d.takili.find((x) => x.kalip_id === k.id);
    const bagli = d.baglar.filter((b) => b.kalip_id === k.id);
    const secim = h("select", { class: "inp kucuk-secim", "aria-label": `${k.referans_id}: takılı olduğu pres`,
      onchange: (e) => { e.target.disabled = true; const pid = Number(e.target.value) || null;
        islem(() => api("PUT", `/tanimlar/kalip/${k.id}/takili`, { pres_id: pid }),
          (r) => (pid ? `${k.referans_id} kalıbı ${r.pres} presine takıldı${r.sokulen ? `; presteki ${r.sokulen} söküldü` : ""}.`
            : `${k.referans_id} kalıbı ${t ? t.pres : ""} presinden söküldü.`)); } },
      h("option", { value: "" }, "Takılı değil"),
      bagli.map((b) => { const preste = d.takili.find((x) => x.pres_id === b.pres_id && x.kalip_id !== k.id);
        return h("option", { value: b.pres_id }, preste ? `${b.pres_id_ad} (${preste.kalip} sökülür)` : b.pres_id_ad); }));
    secim.value = t ? String(t.pres_id) : "";
    if (!bagli.length && !t) secim.disabled = true;
    return h("div", null, secim, t ? h("div", { class: "alt-yazi simdi" }, `${t.pres} presinde`) : null);
  };

  const ciz = () => {
    const ara = aramaMetni(d.ara);
    const liste = d.kaliplar.filter((k) => !ara || aramaMetni(k.referans_id).includes(ara)
      || d.parcalar.some((p) => p.kalip_id === k.id && aramaMetni(p.kod).includes(ara)));
    const araKutu = h("input", { class: "inp ara", type: "search", maxlength: "100", placeholder: "Kalıp ya da parça ara", value: d.ara,
      "aria-label": "Kalıp ara", oninput: (e) => { d.ara = e.target.value; ciz(); const y = kok.querySelector(".ara"); y.focus(); y.setSelectionRange(y.value.length, y.value.length); } });
    const satirlar = liste.map((k) => {
      const parcalar = d.parcalar.filter((p) => p.kalip_id === k.id);
      return h("tr", { "data-kalip": k.referans_id, class: d.secili === k.id ? "secili" : null },
        h("td", { style: "font-weight:600;white-space:nowrap" }, k.referans_id),
        h("td", null, k.pres_tonaji ? `${sayiYaz(k.pres_tonaji)} ton` : h("span", { class: "alt-yazi" }, "Girilmemiş")),
        h("td", null, preslerHucre(k)),
        h("td", { "data-takili": k.referans_id }, takiliHucre(k)),
        h("td", null, parcalar.length ? parcalar.map((p) => p.kod).join(", ") : h("span", { class: "alt-yazi" }, "Parça yok")),
        h("td", null, h("div", { style: "display:flex;gap:6px" },
          yaz ? h("button", { type: "button", class: "dugme kucuk", onclick: () => { d.panel = "duzenle"; d.secili = k.id; ciz(); odakla(); } }, "Düzenle") : null,
          sil ? h("button", { type: "button", class: "dugme kucuk tehlike", onclick: () => { d.panel = "sil"; d.secili = k.id; ciz(); odakla(); } }, "Sil") : null)));
    });
    yerlestir(kok,
      h("div", { class: "arac-cubugu" },
        h("div", { class: "aciklama" }, "Kalıbı takılabildiği preslere bağla, her preste bir parçanın kaç saniye sürdüğünü gir, takılı olduğu presi seç. Bir prese aynı anda tek kalıp takılır; " +
          "işçi formunda yalnız takılı kalıbın parçaları çıkar."),
        araKutu,
        yaz ? h("button", { type: "button", class: "dugme ana", onclick: () => { d.panel = "yeni"; d.secili = null; ciz(); odakla(); } }, "+ Kalıp ekle") : null),
      h("div", { class: "sira" },
        h("section", { class: "kart", style: "flex:999 1 560px;min-width:0" },
          tablo(["Kalıp", "Pres tonajı", "Takılabildiği presler", "Takılı olduğu pres", "Parçalar", ""], satirlar,
            d.kaliplar.length ? "Bu aramayla eşleşen kalıp yok." : "Henüz kalıp tanımlı değil.")),
        d.panel === "sil" ? silPaneli() : d.panel === "sure" ? surePaneli() : d.panel ? formPaneli() : null));
    paneliGoster(kok);
  };
  const odakla = () => kok.querySelector("aside input, aside .dugme.tehlike")?.focus();
  const kapat = () => { d.panel = null; d.secili = null; ciz(); };

  const formPaneli = () => {
    const yeni = d.panel === "yeni";
    const k = yeni ? { referans_id: "", pres_tonaji: null } : d.kaliplar.find((x) => x.id === d.secili);
    const ref = h("input", { class: "inp", name: "referans_id", maxlength: 50, value: k.referans_id, placeholder: "Ör. K-003" });
    const tonaj = h("input", { class: "inp", name: "pres_tonaji", type: "number", min: 1, value: k.pres_tonaji ?? "" });
    const hataKutu = h("div", { class: "hata-kutu", role: "alert", hidden: true });
    const kaydet = h("button", { type: "submit", class: "dugme ana" }, yeni ? "Kalıbı ekle" : "Kaydet");
    const form = h("form", { style: "display:flex;flex-direction:column;gap:10px", onsubmit: async (ev) => {
      ev.preventDefault();
      const veri = { referans_id: ref.value.trim(), pres_tonaji: tonaj.value === "" ? null : Number(tonaj.value) };
      if (!veri.referans_id) { hataKutu.textContent = "Kalıp referansını yaz."; hataKutu.hidden = false; return; }
      const fark = yeni ? veri : Object.fromEntries(Object.entries(veri).filter(([a, v]) => v !== (k[a] ?? null)));
      if (!Object.keys(fark).length) { kapat(); return; }
      kaydet.disabled = true;
      try {
        const r = yeni ? await api("POST", "/tanimlar/kalip", fark) : await api("PUT", `/tanimlar/kalip/${k.id}`, fark);
        bildir(yeni ? `${r.referans_id} eklendi.` : `${r.referans_id} kaydedildi.`);
        d.panel = null; d.secili = r.id;
        await yukle();
      } catch (e) { hataKutu.textContent = e.message; hataKutu.hidden = false; kaydet.disabled = false; }
    } },
      h("label", { class: "alan" }, "Kalıp referansı", ref),
      h("label", { class: "alan" }, "Pres tonajı (ton)", tonaj,
        h("span", { class: "not" }, "Kalıbın istediği en düşük pres tonajı. Bilinmiyorsa boş bırak; girilirse daha düşük tonajlı prese bağlanamaz.")),
      hataKutu,
      h("div", { class: "dugmeler" }, kaydet, h("button", { type: "button", class: "dugme", onclick: kapat }, "Vazgeç")));
    return h("aside", { class: "panel", "aria-label": yeni ? "Yeni kalıp" : "Kalıbı düzenle" },
      h("div", { class: "panel-ust" }, h("h2", null, yeni ? "Yeni kalıp" : `${k.referans_id} – düzenle`)), form);
  };

  // Kalıbın her presteki hızı: aynı kalıp her preste farklı sürede basabilir. Boş bırakılan süre silinir.
  const surePaneli = () => {
    const k = d.kaliplar.find((x) => x.id === d.secili), bagli = d.baglar.filter((b) => b.kalip_id === k.id);
    const hataKutu = h("div", { class: "hata-kutu", role: "alert", hidden: true });
    const kaydet = h("button", { type: "submit", class: "dugme ana" }, "Kaydet");
    const alanlar = bagli.map((b) => {
      const g = sureGirdisi(b.parca_saniye, `${b.pres_id_ad}: bir parça kaç saniye`), not = h("span", { class: "not" });
      const yazNot = () => { const s = sureOku(g.value); not.textContent = s === null ? "Hız girilmemiş" : Number.isNaN(s) ? "Sayı yaz (ör. 12,5)" : `Dakikada ${saniyeYaz(60 / s)} parça`; };
      g.dataset.sure = b.id; g.addEventListener("input", yazNot); yazNot();
      return { b, g, el: h("label", { class: "alan" }, `${b.pres_id_ad} (saniye/parça)`, g, not) };
    });
    const form = h("form", { style: "display:flex;flex-direction:column;gap:10px", onsubmit: async (ev) => {
      ev.preventDefault();
      const kotu = alanlar.find((a) => Number.isNaN(sureOku(a.g.value)));
      if (kotu) { hataKutu.textContent = `${kotu.b.pres_id_ad}: saniyeyi sayıyla yaz (ör. 12 ya da 12,5).`; hataKutu.hidden = false; kotu.g.focus(); return; }
      const degisen = alanlar.filter((a) => sureOku(a.g.value) !== (a.b.parca_saniye ?? null));
      if (!degisen.length) { kapat(); return; }
      kaydet.disabled = true;
      try {
        for (const a of degisen) a.b.parca_saniye = (await api("PUT", `/tanimlar/kalip_pres/${a.b.id}/sure`, { parca_saniye: sureOku(a.g.value) })).parca_saniye;
        bildir(`${k.referans_id} hızları kaydedildi.`);
        d.panel = null;
        await yukle();
      } catch (e) { hataKutu.textContent = e.message; hataKutu.hidden = false; kaydet.disabled = false; }
    } }, alanlar.map((a) => a.el), hataKutu,
      h("div", { class: "dugmeler" }, kaydet, h("button", { type: "button", class: "dugme", onclick: kapat }, "Vazgeç")));
    return h("aside", { class: "panel", "aria-label": "Kalıbın pres hızları" },
      h("div", { class: "panel-ust" }, h("h2", null, `${k.referans_id} – hız`)),
      h("p", { class: "not", style: "margin:0" }, "Bir parça bu preste kaç saniyede çıkıyor? Makine iş yükü ve simülasyon bu süreyi kullanır."), form);
  };

  const silPaneli = () => {
    const k = d.kaliplar.find((x) => x.id === d.secili);
    const hataKutu = h("div", { class: "hata-kutu", role: "alert", hidden: true });
    const evet = h("button", { type: "button", class: "dugme tehlike dolu", onclick: async () => {
      evet.disabled = true;
      try {
        await api("DELETE", `/tanimlar/kalip/${k.id}`);
        bildir(`${k.referans_id} silindi.`);
        d.panel = null; d.secili = null;
        await yukle();
      } catch (e) { hataKutu.textContent = e.message; hataKutu.hidden = false; evet.disabled = false; }
    } }, "Evet, sil");
    return h("aside", { class: "panel", "aria-label": "Kalıbı sil" },
      h("h2", null, `${k.referans_id} silinsin mi?`),
      h("p", { style: "margin:0" }, "Takılı, bir prese bağlı ya da parçası olan kalıp silinemez; önce onları kaldır."),
      hataKutu,
      h("div", { class: "dugmeler" }, evet, h("button", { type: "button", class: "dugme", onclick: kapat }, "Vazgeç")));
  };

  kok.append(h("p", { class: "not" }, "Yükleniyor…"));
  yukle();
}

/* ---------- Parça tanımları ----------
   Her parça ya bir kalıba (preste basılır) ya bir CNC makinesine bağlıdır. Kalıbı hiçbir prese bağlı olmayan parça
   üretilemeyeceği için sunucu kabul etmez. İşçi formunda bir parça yalnız kalıbı o an takılıyken görünür; "Şu an"
   sütunu bunu gösterir. Siparişte ya da iş kaydında kullanılan parça silinemez. */
function ekranParcaTanim(kok) {
  const d = { parcalar: [], kaliplar: [], cncler: [], ara: "", panel: null, secili: null };
  const yaz = yazabilir("parca"), sil = silebilir("parca");

  const yukle = async () => {
    try {
      const o = await api("GET", "/tanimlar/parca-ozet");
      Object.assign(d, { parcalar: o.parcalar, kaliplar: o.kaliplar, cncler: o.cncler });
      if (kok.isConnected) ciz();
    } catch (e) { kok.replaceChildren(h("div", { class: "hata-kutu", role: "alert" }, e.message)); }
  };

  const yerMetni = (p) => (p.kalip_id
    ? h("div", null, h("b", null, `Kalıp ${p.kalip}`), h("div", { class: "alt-yazi" }, p.presler.length ? `Presler: ${p.presler.join(", ")}` : "Kalıp hiçbir prese bağlı değil"))
    : h("div", null, turRozet("CNC"), " ", h("b", null, p.cnc)));
  const simdiMetni = (p) => (p.cnc_id ? h("span", { class: "alt-yazi simdi" }, `${p.cnc} makinesinde`)
    : p.takili_pres ? h("span", { class: "alt-yazi simdi" }, `${p.takili_pres} presinde takılı`)
      : h("span", { class: "alt-yazi" }, "Kalıp takılı değil; işçi formunda görünmez"));

  const ciz = () => {
    const ara = aramaMetni(d.ara);
    const liste = d.parcalar.filter((p) => !ara || [p.kod, p.ad, p.kalip, p.cnc].some((x) => aramaMetni(x).includes(ara)));
    const araKutu = h("input", { class: "inp ara", type: "search", maxlength: "100", placeholder: "Parça, kalıp ya da makine ara", value: d.ara,
      "aria-label": "Parça ara", oninput: (e) => { d.ara = e.target.value; ciz(); const y = kok.querySelector(".ara"); y.focus(); y.setSelectionRange(y.value.length, y.value.length); } });
    const satirlar = liste.map((p) => h("tr", { "data-parca": p.kod, class: d.secili === p.id ? "secili" : null },
      h("td", { style: "font-weight:600;white-space:nowrap" }, p.kod),
      h("td", null, p.ad || h("span", { class: "alt-yazi" }, "–")),
      h("td", null, yerMetni(p)),
      h("td", null, simdiMetni(p)),
      h("td", { class: "sayi-h" }, sayiYaz(p.siparis_sayisi)),
      h("td", { class: "sayi-h" }, sayiYaz(p.is_sayisi)),
      h("td", null, h("div", { style: "display:flex;gap:6px" },
        yaz ? h("button", { type: "button", class: "dugme kucuk", onclick: () => { d.panel = "duzenle"; d.secili = p.id; ciz(); odakla(); } }, "Düzenle") : null,
        sil ? h("button", { type: "button", class: "dugme kucuk tehlike", onclick: () => { d.panel = "sil"; d.secili = p.id; ciz(); odakla(); } }, "Sil") : null))));
    yerlestir(kok,
      h("div", { class: "arac-cubugu" },
        h("div", { class: "aciklama" }, "Parçayı preste basılıyorsa kalıbına, CNC'de işleniyorsa makinesine bağla. " +
          "İşçi formunda parça yalnız kalıbı o an takılıyken çıkar."),
        araKutu,
        yaz ? h("button", { type: "button", class: "dugme ana", onclick: () => { d.panel = "yeni"; d.secili = null; ciz(); odakla(); } }, "+ Parça ekle") : null),
      h("div", { class: "sira" },
        h("section", { class: "kart", style: "flex:999 1 560px;min-width:0" },
          tablo(["Parça kodu", "Parça adı", "Nerede üretilir", "Şu an", "Sipariş#", "İş kaydı#", ""], satirlar,
            d.parcalar.length ? "Bu aramayla eşleşen parça yok." : "Henüz parça tanımlı değil.")),
        d.panel === "sil" ? silPaneli() : d.panel ? formPaneli() : null));
    paneliGoster(kok);
  };
  const odakla = () => kok.querySelector("aside input, aside .dugme.tehlike")?.focus();
  const kapat = () => { d.panel = null; d.secili = null; ciz(); };

  const formPaneli = () => {
    const yeni = d.panel === "yeni";
    const p = yeni ? { kod: "", ad: "", kalip_id: null, cnc_id: null, parca_saniye: null } : d.parcalar.find((x) => x.id === d.secili);
    const f = { yer: p.cnc_id ? "CNC" : "KALIP" };
    const kod = h("input", { class: "inp", name: "kod", maxlength: 50, value: p.kod, placeholder: "Ör. P-1003" });
    const ad = h("input", { class: "inp", name: "ad", maxlength: 100, value: p.ad || "", placeholder: "Ör. Braket" });
    const kalip = h("select", { class: "inp", name: "kalip_id" }, h("option", { value: "" }, "Kalıp seç…"),
      d.kaliplar.map((k) => h("option", { value: k.id, disabled: k.presler.length ? null : true },
        k.presler.length ? `${k.referans_id} (${k.presler.join(", ")})` : `${k.referans_id} (prese bağlı değil)`)));
    kalip.value = p.kalip_id ?? "";
    const cnc = h("select", { class: "inp", name: "cnc_id" }, h("option", { value: "" }, d.cncler.length ? "CNC seç…" : "CNC makinesi yok"),
      d.cncler.map((m) => h("option", { value: m.id }, m.makine_kodu)));
    cnc.value = p.cnc_id ?? "";
    const kalipAlan = h("label", { class: "alan" }, "Kalıp", kalip, h("span", { class: "not" }, "Yalnız bir prese bağlı kalıplar seçilebilir."));
    const sure = sureGirdisi(p.parca_saniye, "Bir parça kaç saniye");
    sure.name = "parca_saniye";
    const cncAlan = h("div", { style: "display:flex;flex-direction:column;gap:10px" }, h("label", { class: "alan" }, "CNC makinesi", cnc),
      h("label", { class: "alan" }, "Süre (saniye/parça)", sure, h("span", { class: "not" }, "Makine iş yükü bu süreyle hesaplanır. Bilinmiyorsa boş bırak.")));
    const yerGoster = () => { kalipAlan.hidden = f.yer !== "KALIP"; cncAlan.hidden = f.yer !== "CNC"; };
    const yer = h("div", { role: "radiogroup", "aria-label": "Nerede üretilir", style: "display:flex;gap:16px" },
      [["KALIP", "Preste (kalıpla)"], ["CNC", "CNC'de"]].map(([v, e]) => h("label", null,
        h("input", { type: "radio", name: "yer", value: v, checked: f.yer === v ? true : null, onchange: () => { f.yer = v; yerGoster(); } }), ` ${e}`)));
    yerGoster();
    const hataKutu = h("div", { class: "hata-kutu", role: "alert", hidden: true });
    const kaydet = h("button", { type: "submit", class: "dugme ana" }, yeni ? "Parçayı ekle" : "Kaydet");
    const form = h("form", { style: "display:flex;flex-direction:column;gap:10px", onsubmit: async (ev) => {
      ev.preventDefault();
      const veri = { kod: kod.value.trim(), ad: ad.value.trim() || null,
        kalip_id: f.yer === "KALIP" ? Number(kalip.value) || null : null, cnc_id: f.yer === "CNC" ? Number(cnc.value) || null : null,
        parca_saniye: f.yer === "CNC" ? sureOku(sure.value) : null };
      const hata = !veri.kod ? "Parça kodunu yaz." : f.yer === "KALIP" && !veri.kalip_id ? "Kalıbı seç."
        : f.yer === "CNC" && !veri.cnc_id ? "CNC makinesini seç."
        : Number.isNaN(veri.parca_saniye) ? "Süreyi sayıyla yaz (ör. 12 ya da 12,5)." : "";
      if (hata) { hataKutu.textContent = hata; hataKutu.hidden = false; return; }
      let fark = veri;
      if (!yeni) {
        fark = Object.fromEntries(Object.entries(veri).filter(([a, v]) => v !== (p[a] ?? null)));
        if ("kalip_id" in fark || "cnc_id" in fark) Object.assign(fark, { kalip_id: veri.kalip_id, cnc_id: veri.cnc_id, parca_saniye: veri.parca_saniye });   // birlikte değişir
      }
      if (!Object.keys(fark).length) { kapat(); return; }
      kaydet.disabled = true;
      try {
        const r = yeni ? await api("POST", "/tanimlar/parca", fark) : await api("PUT", `/tanimlar/parca/${p.id}`, fark);
        bildir(yeni ? `${r.kod} eklendi.` : `${r.kod} kaydedildi.`);
        d.panel = null; d.secili = r.id;
        await yukle();
      } catch (e) { hataKutu.textContent = e.message; hataKutu.hidden = false; kaydet.disabled = false; }
    } },
      h("label", { class: "alan" }, "Parça kodu", kod, yeni ? null : h("span", { class: "not" }, "İş kaydı ya da siparişi olan parçanın kodu değiştirilemez.")),
      h("label", { class: "alan" }, "Parça adı", ad),
      h("div", { class: "alan" }, "Nerede üretilir", yer),
      kalipAlan, cncAlan, hataKutu,
      h("div", { class: "dugmeler" }, kaydet, h("button", { type: "button", class: "dugme", onclick: kapat }, "Vazgeç")));
    return h("aside", { class: "panel", "aria-label": yeni ? "Yeni parça" : "Parçayı düzenle" },
      h("div", { class: "panel-ust" }, h("h2", null, yeni ? "Yeni parça" : `${p.kod} – düzenle`)), form);
  };

  const silPaneli = () => {
    const p = d.parcalar.find((x) => x.id === d.secili);
    const hataKutu = h("div", { class: "hata-kutu", role: "alert", hidden: true });
    const evet = h("button", { type: "button", class: "dugme tehlike dolu", onclick: async () => {
      evet.disabled = true;
      try {
        await api("DELETE", `/tanimlar/parca/${p.id}`);
        bildir(`${p.kod} silindi.`);
        d.panel = null; d.secili = null;
        await yukle();
      } catch (e) { hataKutu.textContent = e.message; hataKutu.hidden = false; evet.disabled = false; }
    } }, "Evet, sil");
    return h("aside", { class: "panel", "aria-label": "Parçayı sil" },
      h("h2", null, `${p.kod} silinsin mi?`),
      h("p", { style: "margin:0" }, "Siparişte ya da iş kaydında kullanılan parça silinemez; eski kayıtlar korunur."),
      hataKutu,
      h("div", { class: "dugmeler" }, evet, h("button", { type: "button", class: "dugme", onclick: kapat }, "Vazgeç")));
  };

  kok.append(h("p", { class: "not" }, "Yükleniyor…"));
  yukle();
}

/* ---------- Çalışanlar ----------
   İki bölüm. "İşçiler" (amir ve müdür): sicil, ad, görev, usta, aktif ve pres yetkileri. Usta işaretinin sistemde
   yetkisi yoktur (giriş yapamaz, onaylayamaz); yalnız "her vardiyada en az iki usta" uyarısı için sayılır.
   "Kullanıcılar" (yalnız üretim müdürü): amir / müdür hesapları, rol, şifre, aktiflik. */
const GOREV_ADI = { PRES: "Pres operatörü", CNC: "CNC operatörü", KALITE_KONTROL: "Kalite kontrol", AMBAR: "Ambar",
  KALIP_USTASI: "Kalıp ustası", KALIP_BAKIM_ONARIM: "Kalıp bakım onarım", MAKINE_BAKIM_ONARIM: "Makine bakım onarım", DIGER: "Diğer" };
const gorevAdi = (g) => GOREV_ADI[g] || g;

function ekranCalisanlar(kok) {
  const mudur = durum.kullanici.rol === "MUDUR";
  const d = durum.calisanEkrani || (durum.calisanEkrani = { bolum: "isci", ara: "", gorev: "", pasif: false });
  if (!mudur) d.bolum = "isci";
  const v = { isciler: [], yetkiler: [], presler: [], acik: [], kullanicilar: [], panel: null, secili: null };
  const yaz = yazabilir("isci"), sil = silebilir("isci");
  const enAzUsta = (durum.meta && durum.meta.en_az_usta) || EN_AZ_USTA;

  const yukle = async () => {
    try {
      const [isciler, yetkiler, makineler, acik, kullanicilar] = await Promise.all([api("GET", "/tanimlar/isci"),
        api("GET", "/tanimlar/isci_pres"), api("GET", "/tanimlar/makine"), api("GET", "/kayitlar", null, { acik: true }),
        mudur ? api("GET", "/kullanicilar") : Promise.resolve([])]);
      Object.assign(v, { isciler, yetkiler, presler: makineler.filter((m) => m.makine_turu === "PRES"), acik, kullanicilar });
      if (kok.isConnected) ciz();
    } catch (e) { kok.replaceChildren(h("div", { class: "hata-kutu", role: "alert" }, e.message)); }
  };
  const islem = async (fn, mesaj) => {
    try { await fn(); bildir(mesaj); } catch (e) { bildir(e.message); }
    await yukle();
  };
  const odakla = () => kok.querySelector("aside input:not([type=checkbox]), aside select")?.focus();
  const kapat = () => { v.panel = null; v.secili = null; ciz(); };

  const ciz = () => {
    const sekmeler = mudur ? h("div", { class: "sekmeler", role: "tablist", "aria-label": "Çalışanlar bölümleri" },
      [["isci", "İşçiler"], ["kullanici", "Kullanıcılar (amir / müdür)"]].map(([b, e]) => h("button", {
        type: "button", role: "tab", class: "sekme", "aria-selected": String(d.bolum === b), "aria-pressed": String(d.bolum === b), "data-bolum": b,
        onclick: () => { d.bolum = b; v.panel = null; v.secili = null; ciz(); } }, e))) : null;
    yerlestir(kok, sekmeler, d.bolum === "kullanici" ? kullaniciBolumu() : isciBolumu());
    paneliGoster(kok);
  };

  /* ----- işçiler ----- */
  const presHucre = (i) => {
    if (i.operator_turu !== "PRES") return h("span", { class: "alt-yazi" }, "–");
    const bagli = v.yetkiler.filter((y) => y.isci_id === i.id);
    const eklenebilir = v.presler.filter((p) => !bagli.some((y) => y.pres_id === p.id));
    const secim = h("select", { class: "inp kucuk-secim", "aria-label": `${i.ad}: pres yetkisi ver`,
      onchange: (e) => { const pid = Number(e.target.value); if (!pid) return; e.target.disabled = true;
        islem(() => api("POST", "/tanimlar/isci_pres", { isci_id: i.id, pres_id: pid }),
          `${i.ad}: ${v.presler.find((p) => p.id === pid).makine_kodu} yetkisi verildi.`); } },
      h("option", { value: "" }, eklenebilir.length ? "+ Yetki ver" : "Bütün preslerde yetkili"),
      eklenebilir.map((p) => h("option", { value: p.id }, p.makine_kodu)));
    if (!eklenebilir.length) secim.disabled = true;
    return h("div", { class: "atama-hucre" },
      bagli.length ? bagli.map((y) => h("span", { class: "atama-kisi", "data-pres": y.pres_id_ad }, h("span", null, y.pres_id_ad),
        yaz ? h("button", { type: "button", class: "kisi-kaldir", "aria-label": `${i.ad}: ${y.pres_id_ad} yetkisini kaldır`, title: "Yetkiyi kaldır",
          onclick: (e) => { e.currentTarget.disabled = true;
            islem(() => api("DELETE", `/tanimlar/isci_pres/${y.id}`), `${i.ad}: ${y.pres_id_ad} yetkisi kaldırıldı.`); } }, "×") : null))
        : h("span", { class: "alt-yazi" }, "Pres yetkisi yok"),
      yaz ? secim : null);
  };

  const isciBolumu = () => {
    const ara = aramaMetni(d.ara);
    const liste = v.isciler.filter((i) => (d.pasif || i.aktif) && (!d.gorev || i.operator_turu === d.gorev)
      && (!ara || aramaMetni(i.ad).includes(ara) || String(i.SicilNo).includes(d.ara.trim())));
    const ustalar = v.isciler.filter((i) => i.aktif && i.usta_mi);
    const ustaAz = ustalar.length < enAzUsta;
    const pasifSayi = v.isciler.filter((i) => !i.aktif).length;
    const gorevSecim = h("select", { class: "inp", "aria-label": "Görev", style: "width:auto", onchange: (e) => { d.gorev = e.target.value; ciz(); } },
      h("option", { value: "" }, "Bütün görevler"), (durum.meta.operator_turleri || Object.keys(GOREV_ADI)).map((g) => h("option", { value: g }, gorevAdi(g))));
    gorevSecim.value = d.gorev;
    const araKutu = h("input", { class: "inp ara", type: "search", maxlength: "100", placeholder: "Ad ya da sicil ara", value: d.ara,
      "aria-label": "İşçi ara", oninput: (e) => { d.ara = e.target.value; ciz(); const y = kok.querySelector(".ara"); y.focus(); y.setSelectionRange(y.value.length, y.value.length); } });
    const acikIs = (i) => v.acik.find((k) => k.sicil_no === i.SicilNo);
    const satirlar = liste.map((i) => h("tr", { "data-isci": i.SicilNo, class: v.secili === i.id ? "secili" : null },
      h("td", { style: "white-space:nowrap" }, i.SicilNo),
      h("td", { style: "font-weight:600" }, i.ad),
      h("td", null, gorevAdi(i.operator_turu)),
      h("td", null, i.usta_mi ? h("span", { class: "usta-rozet", style: "margin:0" }, "usta") : h("span", { class: "alt-yazi" }, "–")),
      h("td", null, presHucre(i)),
      h("td", null, !i.aktif ? h("span", { class: "alt-yazi" }, "Pasif")
        : acikIs(i) ? h("span", { class: "alt-yazi simdi" }, `Şu an ${acikIs(i).makine_kodu}`) : "Aktif"),
      h("td", null, h("div", { style: "display:flex;gap:6px" },
        yaz ? h("button", { type: "button", class: "dugme kucuk", onclick: () => { v.panel = "duzenle"; v.secili = i.id; ciz(); odakla(); } }, "Düzenle") : null,
        sil ? h("button", { type: "button", class: "dugme kucuk tehlike", onclick: () => { v.panel = "sil"; v.secili = i.id; ciz(); } }, "Sil") : null))));
    return [
      h("div", { class: "arac-cubugu" },
        h("div", { class: "aciklama" }, "Pres yetkisi işçinin hangi preslere atanabileceğini ve hangilerinde iş açabileceğini belirler. " +
          "Usta işaretinin yetkisi yoktur; yalnız vardiya uyarıları için sayılır."),
        araKutu, gorevSecim,
        pasifSayi ? h("label", { class: "grafik-secim" }, h("input", { type: "checkbox", checked: d.pasif ? true : null,
          onchange: (e) => { d.pasif = e.target.checked; ciz(); } }), ` Pasifleri göster (${pasifSayi})`) : null,
        yaz ? h("button", { type: "button", class: "dugme ana", onclick: () => { v.panel = "yeni"; v.secili = null; ciz(); odakla(); } }, "+ İşçi ekle") : null),
      h("div", { class: `usta-ozet` }, h("div", { class: `usta-kutu${ustaAz ? " az" : ""}`, "data-usta-ozet": "", role: ustaAz ? "alert" : null },
        h("b", null, `Aktif usta: ${ustalar.length}`),
        h("div", null, ustalar.length ? ustalar.map((u) => u.ad).join(", ") : "Usta işaretli aktif işçi yok."),
        ustaAz ? h("div", { class: "usta-uyari-metin" }, `Her vardiyada en az ${enAzUsta} usta olmalı; usta sayısı buna yetmiyor.`)
          : h("div", { class: "not" }, `Her vardiyada en az ${enAzUsta} usta olmalı (Makineler ekranında vardiya bazında uyarır).`))),
      h("div", { class: "sira" },
        h("section", { class: "kart", style: "flex:999 1 560px;min-width:0" },
          tablo(["Sicil", "Ad soyad", "Görev", "Usta", "Pres yetkileri", "Durum", ""], satirlar,
            v.isciler.length ? "Bu seçime uyan işçi yok." : "Henüz işçi tanımlı değil.")),
        v.panel === "sil" ? isciSilPaneli() : v.panel ? isciFormu() : null)];
  };

  const isciFormu = () => {
    const yeni = v.panel === "yeni";
    const i = yeni ? { SicilNo: "", ad: "", operator_turu: "PRES", usta_mi: 0, aktif: 1 } : v.isciler.find((x) => x.id === v.secili);
    const sicil = h("input", { class: "inp", name: "SicilNo", maxlength: 5, inputmode: "numeric", value: i.SicilNo, placeholder: "Ör. 00160" });
    const ad = h("input", { class: "inp", name: "ad", maxlength: 100, value: i.ad, placeholder: "Ad soyad" });
    const gorev = h("select", { class: "inp", name: "operator_turu" },
      (durum.meta.operator_turleri || Object.keys(GOREV_ADI)).map((g) => h("option", { value: g }, gorevAdi(g))));
    gorev.value = i.operator_turu;
    const usta = h("input", { type: "checkbox", name: "usta_mi", checked: i.usta_mi ? true : null });
    const aktif = h("input", { type: "checkbox", name: "aktif", checked: i.aktif ? true : null });
    const hataKutu = h("div", { class: "hata-kutu", role: "alert", hidden: true });
    const kaydet = h("button", { type: "submit", class: "dugme ana" }, yeni ? "İşçiyi ekle" : "Kaydet");
    const form = h("form", { style: "display:flex;flex-direction:column;gap:10px", onsubmit: async (ev) => {
      ev.preventDefault();
      const veri = { SicilNo: sicil.value.trim(), ad: ad.value.trim(), operator_turu: gorev.value, usta_mi: usta.checked ? 1 : 0, aktif: aktif.checked ? 1 : 0 };
      const hata = !veri.SicilNo ? "Sicil numarasını yaz." : !/^[0-9]{1,5}$/.test(veri.SicilNo) ? "Sicil no en çok 5 rakam olmalı."
        : !veri.ad ? "Ad soyadı yaz." : "";
      if (hata) { hataKutu.textContent = hata; hataKutu.hidden = false; return; }
      const fark = yeni ? veri : Object.fromEntries(Object.entries(veri).filter(([a, x]) => x !== (a === "usta_mi" || a === "aktif" ? Number(i[a]) : i[a])));
      if (!Object.keys(fark).length) { kapat(); return; }
      kaydet.disabled = true;
      try {
        const r = yeni ? await api("POST", "/tanimlar/isci", fark) : await api("PUT", `/tanimlar/isci/${i.id}`, fark);
        bildir(yeni ? `${r.ad} eklendi.` : `${r.ad} kaydedildi.`);
        v.panel = null; v.secili = r.id;
        await yukle();
      } catch (e) { hataKutu.textContent = e.message; hataKutu.hidden = false; kaydet.disabled = false; }
    } },
      h("label", { class: "alan" }, "Sicil no", sicil, yeni ? h("span", { class: "not" }, "İşçi tablette bu numarayla girer.") : null),
      h("label", { class: "alan" }, "Ad soyad", ad),
      h("label", { class: "alan" }, "Görev", gorev, h("span", { class: "not" }, "Pres yetkisi yalnız pres operatörüne verilir.")),
      h("label", null, usta, " Usta", h("span", { class: "not", style: "display:block" }, "Yetki vermez; vardiyadaki usta sayısı uyarısı için sayılır.")),
      yeni ? null : h("label", null, aktif, " Aktif", h("span", { class: "not", style: "display:block" }, "Pasif işçi tablete giremez ve vardiyaya atanamaz.")),
      hataKutu,
      h("div", { class: "dugmeler" }, kaydet, h("button", { type: "button", class: "dugme", onclick: kapat }, "Vazgeç")));
    return h("aside", { class: "panel", "aria-label": yeni ? "Yeni işçi" : "İşçiyi düzenle" },
      h("div", { class: "panel-ust" }, h("h2", null, yeni ? "Yeni işçi" : `${i.ad} – düzenle`)), form);
  };

  const isciSilPaneli = () => {
    const i = v.isciler.find((x) => x.id === v.secili);
    const hataKutu = h("div", { class: "hata-kutu", role: "alert", hidden: true });
    const evet = h("button", { type: "button", class: "dugme tehlike dolu", onclick: async () => {
      evet.disabled = true;
      try {
        await api("DELETE", `/tanimlar/isci/${i.id}`);
        bildir(`${i.ad} silindi.`);
        v.panel = null; v.secili = null;
        await yukle();
      } catch (e) { hataKutu.textContent = e.message; hataKutu.hidden = false; evet.disabled = false; }
    } }, "Evet, sil");
    setTimeout(() => evet.isConnected && evet.focus(), 0);
    return h("aside", { class: "panel", "aria-label": "İşçiyi sil" },
      h("h2", null, `${i.ad} silinsin mi?`),
      h("p", { style: "margin:0" }, "Yalnız yanlış girilmiş, hiç kaydı olmayan işçi silinir. İşten ayrılan işçiyi Düzenle'den pasife al; eski kayıtları korunur."),
      hataKutu,
      h("div", { class: "dugmeler" }, evet, h("button", { type: "button", class: "dugme", onclick: kapat }, "Vazgeç")));
  };

  /* ----- kullanıcılar (yalnız müdür) ----- */
  const kullaniciBolumu = () => {
    const satirlar = v.kullanicilar.map((k) => h("tr", { "data-kullanici": k.kullanici_adi, class: v.secili === k.id ? "secili" : null },
      h("td", { style: "font-weight:600" }, k.kullanici_adi),
      h("td", null, k.ad_soyad, k.id === durum.kullanici.id ? h("span", { class: "not" }, " (sen)") : null),
      h("td", null, rolAdi(k.rol)),
      h("td", null, k.aktif ? "Aktif" : h("span", { class: "alt-yazi" }, "Pasif")),
      h("td", null, h("button", { type: "button", class: "dugme kucuk", onclick: () => { v.panel = "kduzenle"; v.secili = k.id; ciz(); odakla(); } }, "Düzenle"))));
    return [
      h("div", { class: "arac-cubugu" },
        h("div", { class: "aciklama" }, "Programa giren amir ve müdür hesapları. Kullanıcı ekleme ve rol verme yalnız üretim müdüründedir; " +
          "amir müdürün diğer bütün işlerini yapar. Hesap silinmez, pasife alınır."),
        h("button", { type: "button", class: "dugme ana", onclick: () => { v.panel = "kyeni"; v.secili = null; ciz(); odakla(); } }, "+ Kullanıcı ekle")),
      h("div", { class: "sira" },
        h("section", { class: "kart", style: "flex:999 1 560px;min-width:0" },
          tablo(["Kullanıcı adı", "Ad soyad", "Rol", "Durum", ""], satirlar, "Kullanıcı yok.")),
        v.panel ? kullaniciFormu() : null)];
  };

  const kullaniciFormu = () => {
    const yeni = v.panel === "kyeni";
    const k = yeni ? { kullanici_adi: "", ad_soyad: "", rol: "AMIR", aktif: 1 } : v.kullanicilar.find((x) => x.id === v.secili);
    const kad = h("input", { class: "inp", name: "kullanici_adi", maxlength: 50, value: k.kullanici_adi, autocomplete: "off" });
    const adSoyad = h("input", { class: "inp", name: "ad_soyad", maxlength: 100, value: k.ad_soyad });
    const rol = h("select", { class: "inp", name: "rol" }, h("option", { value: "AMIR" }, "Vardiya amiri"), h("option", { value: "MUDUR" }, "Üretim müdürü"));
    rol.value = k.rol;
    const sifre = h("input", { class: "inp", name: "sifre", type: "password", autocomplete: "new-password" });   // uzunluğu form kendi söyler
    const aktif = h("input", { type: "checkbox", name: "aktif", checked: k.aktif ? true : null });
    const hataKutu = h("div", { class: "hata-kutu", role: "alert", hidden: true });
    const kaydet = h("button", { type: "submit", class: "dugme ana" }, yeni ? "Kullanıcıyı ekle" : "Kaydet");
    const form = h("form", { style: "display:flex;flex-direction:column;gap:10px", onsubmit: async (ev) => {
      ev.preventDefault();
      const hata = yeni && !kad.value.trim() ? "Kullanıcı adını yaz." : !adSoyad.value.trim() ? "Ad soyadı yaz."
        : (yeni || sifre.value) && sifre.value.length < 6 ? "Şifre en az 6 karakter olmalı." : "";
      if (hata) { hataKutu.textContent = hata; hataKutu.hidden = false; return; }
      let veri;
      if (yeni) veri = { kullanici_adi: kad.value.trim(), ad_soyad: adSoyad.value.trim(), rol: rol.value, sifre: sifre.value };
      else {
        veri = {};
        if (adSoyad.value.trim() !== k.ad_soyad) veri.ad_soyad = adSoyad.value.trim();
        if (rol.value !== k.rol) veri.rol = rol.value;
        if ((aktif.checked ? 1 : 0) !== Number(k.aktif)) veri.aktif = aktif.checked;
        if (sifre.value) veri.sifre = sifre.value;
        if (!Object.keys(veri).length) { kapat(); return; }
      }
      kaydet.disabled = true;
      try {
        const r = yeni ? await api("POST", "/kullanicilar", veri) : await api("PUT", `/kullanicilar/${k.id}`, veri);
        bildir(yeni ? `${r.kullanici_adi} eklendi.` : `${r.kullanici_adi} kaydedildi.`);
        v.panel = null; v.secili = r.id;
        await yukle();
      } catch (e) { hataKutu.textContent = e.message; hataKutu.hidden = false; kaydet.disabled = false; }
    } },
      yeni ? h("label", { class: "alan" }, "Kullanıcı adı", kad) : h("div", null, h("div", { class: "not" }, "Kullanıcı adı"), h("strong", null, k.kullanici_adi)),
      h("label", { class: "alan" }, "Ad soyad", adSoyad),
      h("label", { class: "alan" }, "Rol", rol),
      h("label", { class: "alan" }, yeni ? "Şifre" : "Yeni şifre", sifre, h("span", { class: "not" }, yeni ? "En az 6 karakter." : "Boş bırakılırsa değişmez. Değişirse o kişinin açık oturumları kapanır.")),
      yeni ? null : h("label", null, aktif, " Aktif", h("span", { class: "not", style: "display:block" }, "Pasif hesap giriş yapamaz. Son aktif müdür pasif yapılamaz.")),
      hataKutu,
      h("div", { class: "dugmeler" }, kaydet, h("button", { type: "button", class: "dugme", onclick: kapat }, "Vazgeç")));
    return h("aside", { class: "panel", "aria-label": yeni ? "Yeni kullanıcı" : "Kullanıcıyı düzenle" },
      h("div", { class: "panel-ust" }, h("h2", null, yeni ? "Yeni kullanıcı" : `${k.kullanici_adi} – düzenle`)), form);
  };

  kok.append(h("p", { class: "not" }, "Yükleniyor…"));
  yukle();
}

/* ---------- Raporlar ----------
   İki rapor. "İşçi aylık üretim": her işçinin ay ay parça sayısı ve aylık ortalaması (İşçi üretimi ekranıyla aynı).
   "Duruşlar": seçilen tarih aralığında duruş dakikalarının kaynağa göre toplamı (İşçi / Kalıp / Makine; kaynağı
   belirsiz olan ayrı), her kaynağın sebepleri ve makine kırılımı. Performans yüzdesi gösterilmez. */
const RAPOR_KAYNAK = [["ISCI", "İşçi kaynaklı"], ["KALIP", "Kalıp kaynaklı"], ["MAKINE", "Makine kaynaklı"], ["YOK", "Kaynağı belirsiz"]];
const dakikaMetni = (dk) => { dk = Number(dk || 0); const s = Math.floor(dk / 60), d = dk % 60;
  return s ? `${sayiYaz(s)} sa ${d} dk` : `${d} dk`; };

function ekranRaporlar(kok) {
  const d = durum.raporEkrani || (durum.raporEkrani = { bolum: "isci", aralik: "30", bas: "", bit: "" });
  const sekmeler = h("div", { class: "sekmeler", role: "tablist", "aria-label": "Raporlar" },
    [["isci", "İşçi aylık üretim"], ["durus", "Duruşlar (kaynağa göre)"]].map(([b, e]) => h("button", {
      type: "button", role: "tab", class: "sekme", "aria-selected": String(d.bolum === b), "aria-pressed": String(d.bolum === b), "data-bolum": b,
      onclick: () => { d.bolum = b; ekranRaporlar(kok); } }, e)));
  const govde = h("div");
  kok.replaceChildren(sekmeler, govde);
  if (d.bolum === "isci") ekranIsciUretim(govde);
  else durusRaporu(govde, d);
}

function durusRaporu(kok, d) {
  let istekNo = 0;
  const araligiKur = () => {
    const bugun = sunucuSaati();
    if (d.aralik === "30") { const b = new Date(bugun); b.setDate(b.getDate() - 29); d.bas = b.toLocaleDateString("sv"); d.bit = bugunIso(); }
    else if (d.aralik === "buay") { d.bas = `${bugunIso().slice(0, 7)}-01`; d.bit = bugunIso(); }
    else if (d.aralik === "gecen") {
      const ilk = new Date(bugun.getFullYear(), bugun.getMonth() - 1, 1), son = new Date(bugun.getFullYear(), bugun.getMonth(), 0);
      d.bas = ilk.toLocaleDateString("sv"); d.bit = son.toLocaleDateString("sv");
    }
  };
  if (d.aralik !== "ozel" || !d.bas) araligiKur();

  const aralik = h("select", { class: "inp", id: "rapor-aralik", "aria-label": "Tarih aralığı", style: "width:auto",
    onchange: (e) => { d.aralik = e.target.value; if (d.aralik !== "ozel") araligiKur(); bas.value = d.bas; bit.value = d.bit; yukle(); } },
    [["30", "Son 30 gün"], ["buay", "Bu ay"], ["gecen", "Geçen ay"], ["ozel", "Tarih seç"]].map(([v, e]) => h("option", { value: v }, e)));
  aralik.value = d.aralik;
  const tarih = (deger, etiket, fn) => h("input", { class: "inp", type: "date", value: deger, max: bugunIso(), "aria-label": etiket, style: "width:160px",
    onchange: (e) => { if (!e.target.value) return; fn(e.target.value); d.aralik = "ozel"; aralik.value = "ozel"; yukle(); } });
  const bas = tarih(d.bas, "Başlangıç", (v) => { d.bas = v; });
  bas.id = "rapor-bas";
  const bit = tarih(d.bit, "Bitiş", (v) => { d.bit = v; });
  bit.id = "rapor-bit";
  const icerik = h("div", null, h("p", { class: "not" }, "Yükleniyor…"));

  const ciz = (r) => {
    const enBuyuk = Math.max(1, ...r.kaynaklar.map((k) => k.dakika));
    const kartlar = RAPOR_KAYNAK.map(([kod, etiket]) => {
      const k = r.kaynaklar.find((x) => x.kaynak === kod) || { dakika: 0, sebepler: [] };
      return h("section", { class: "kart kaynak-kart", "data-kaynak": kod },
        h("div", { class: "baslik" }, h("h2", null, etiket)),
        h("div", { class: "kaynak-toplam" }, h("b", null, `${sayiYaz(k.dakika)} dk`), h("span", { class: "not" }, ` (${dakikaMetni(k.dakika)})`)),
        h("div", { class: "kaynak-cubuk", "aria-hidden": "true" }, h("span", { style: `width:${Math.round((k.dakika / enBuyuk) * 100)}%` })),
        k.sebepler.length ? h("ul", { class: "kaynak-sebep" }, k.sebepler.map((s) => h("li", null, h("span", null, s.etiket), h("b", null, `${sayiYaz(s.dakika)} dk`))))
          : h("div", { class: "alt-yazi" }, "Bu aralıkta duruş yok."));
    });
    const satirlar = r.makineler.map((m) => h("tr", { "data-makine": m.makine_kodu },
      h("td", { style: "font-weight:600" }, m.makine_kodu),
      RAPOR_KAYNAK.map(([kod]) => h("td", { class: "sayi-h" }, sayiYaz(m.kaynaklar[kod] || 0))),
      h("td", { class: "sayi-h" }, h("b", null, sayiYaz(m.toplam))),
      h("td", { class: "sayi-h" }, sayiYaz(m.kayit))));
    icerik.replaceChildren(
      h("div", { class: "durus-ozet" }, h("span", null, "Toplam duruş ", h("b", { "data-toplam": "" }, `${sayiYaz(r.toplam_dakika)} dk`),
        ` (${dakikaMetni(r.toplam_dakika)})`), h("span", { class: "not" }, `${sayiYaz(r.kayit)} iş kaydı · ${gunYaz(r.bas)} – ${gunYaz(r.bit)}`)),
      h("div", { class: "kaynak-kartlar" }, kartlar),
      kart("Makine bazında", "Dakika; her makinede duruşların kaynağa göre toplamı.",
        tablo(["Makine", ...RAPOR_KAYNAK.map(([, e]) => `${e} dk#`), "Toplam dk#", "İş kaydı#"], satirlar, "Bu aralıkta iş kaydı yok.")));
  };

  async function yukle() {
    const no = ++istekNo;
    if (d.bas > d.bit) { icerik.replaceChildren(h("div", { class: "hata-kutu", role: "alert" }, "Başlangıç tarihi bitişten sonra olamaz.")); return; }
    try {
      const r = await api("GET", "/rapor/durus-kaynak", null, { bas: d.bas, bit: d.bit });
      if (no === istekNo && kok.isConnected) ciz(r);
    } catch (e) { if (no === istekNo) icerik.replaceChildren(h("div", { class: "hata-kutu", role: "alert" }, e.message)); }
  }

  kok.replaceChildren(
    h("div", { class: "arac-cubugu" },
      h("div", { class: "aciklama" }, "Duruşlar sebeplerin kaynağına göre toplanır: işçi, kalıp ya da makine. Kaynağı Duruş sebepleri ekranında belirlenir."),
      aralik, h("span", { class: "etiketli" }, h("span", { class: "not" }, "Başlangıç"), bas), h("span", { class: "etiketli" }, h("span", { class: "not" }, "Bitiş"), bit)),
    icerik);
  yukle();
}

/* ---------- Duruş sebepleri ----------
   Listeyi vardiya amiri ve müdür düzenler. Bir sebep genel olabilir ya da bir makineye / kalıba bağlanır; işçi işi
   kapatırken yalnız genel olanları, o makineninkileri ve takılı kalıbınkileri görür. Sebep silinmez, kaldırılır. */
const DURUS_KAYNAK = [["ISCI", "İşçi kaynaklı"], ["KALIP", "Kalıp kaynaklı"], ["MAKINE", "Makine kaynaklı"]];
const kaynakAdi = (k) => (DURUS_KAYNAK.find(([a]) => a === k) || [null, "Belirsiz"])[1];

function ekranDurusSebepleri(kok) {
  const d = { liste: [], makineler: [], baglar: [], rapor: null, panel: null, kaynak: "", kapali: false };

  const yukle = async () => {
    try {
      const bas = sunucuSaati(); bas.setDate(bas.getDate() - 29);
      const [liste, makineler, baglar, rapor] = await Promise.all([api("GET", "/durus-sebepleri"), api("GET", "/tanimlar/makine"),
        api("GET", "/tanimlar/kalip_pres"), api("GET", "/rapor/durus", null, { bas: bas.toLocaleDateString("sv"), bit: bugunIso() })]);
      Object.assign(d, { liste, makineler, baglar, rapor });
      durum.meta.durus_sebepleri = liste;
      if (kok.isConnected) ciz();
    } catch (e) { kok.replaceChildren(h("div", { class: "hata-kutu", role: "alert" }, e.message)); }
  };

  const yer = (s) => [s.makine, s.kalip ? `${s.kalip} takılıyken` : null].filter(Boolean).join(", ") || "Bütün makineler";

  const acKapat = async (s, dugme) => {
    dugme.disabled = true;
    try {
      await api("PUT", `/durus-sebepleri/${s.id}`, { aktif: !s.aktif });
      bildir(s.aktif ? `${s.etiket} listeden kaldırıldı; eski kayıtlarda görünmeye devam eder.` : `${s.etiket} yeniden açıldı.`);
      if (d.panel === s.id) d.panel = null;
    } catch (e) { bildir(e.message); }
    await yukle();
  };

  const ciz = () => {
    const dakika = Object.fromEntries(d.rapor.sebepler.map((x) => [x.ad, x.dakika]));
    const kapali = d.liste.filter((s) => !s.aktif).length;
    const satirlar = d.liste.filter((s) => (d.kapali || s.aktif) && (!d.kaynak || s.kaynak === d.kaynak));
    const secim = h("select", { class: "inp", "aria-label": "Kaynak", style: "width:auto", onchange: (e) => { d.kaynak = e.target.value; ciz(); } },
      h("option", { value: "" }, "Bütün kaynaklar"), DURUS_KAYNAK.map(([k, e]) => h("option", { value: k }, e)));
    secim.value = d.kaynak;
    yerlestir(kok,
      h("div", { class: "arac-cubugu" },
        h("div", { class: "aciklama" }, "İşçi işi kapatırken genel sebepleri, çalıştığı makineninkileri ve takılı kalıbınkileri görür."),
        secim,
        kapali ? h("label", { class: "grafik-secim" }, h("input", { type: "checkbox", checked: d.kapali ? true : null,
          onchange: (e) => { d.kapali = e.target.checked; ciz(); } }), ` Kaldırılanları göster (${kapali})`) : null,
        h("button", { type: "button", class: "dugme ana", onclick: () => { d.panel = "yeni"; ciz(); odakla(); } }, "+ Sebep ekle")),
      h("div", { class: "durus-ozet", role: "group", "aria-label": "Son 30 gün, kaynağa göre" }, h("span", { class: "not" }, "Son 30 gün:"),
        d.rapor.kaynaklar.map((k) => h("span", { "data-kaynak": k.kaynak || "YOK" }, `${k.etiket} `, h("b", null, `${sayiYaz(k.dakika)} dk`)))),
      h("div", { class: "sira" },
        h("section", { class: "kart", style: "flex:999 1 560px;min-width:0" },
          tablo(["Sebep", "Kaynak", "Nerede görünür", "Son 30 gün dk#", ""], satirlar.map((s) =>
            h("tr", { class: d.panel === s.id ? "secili" : null, "data-sebep": s.ad },
              h("td", { style: "font-weight:600" }, s.etiket, s.aktif ? null : h("div", { class: "alt-yazi" }, "Listeden kaldırıldı")),
              h("td", null, s.kaynak ? kaynakAdi(s.kaynak) : h("span", { class: "alt-yazi" }, "Belirsiz")),
              h("td", null, yer(s)),
              h("td", { class: "sayi-h" }, sayiYaz(dakika[s.ad])),
              h("td", null, s.sabit ? h("span", { class: "alt-yazi" }, "Her zaman açık") : h("div", { style: "display:flex;gap:6px" },
                h("button", { type: "button", class: "dugme kucuk", onclick: () => { d.panel = s.id; ciz(); odakla(); } }, "Düzenle"),
                h("button", { type: "button", class: "dugme kucuk", onclick: (e) => acKapat(s, e.currentTarget) }, s.aktif ? "Kaldır" : "Yeniden aç"))))),
            "Bu seçime uyan sebep yok.")),
        d.panel ? panel() : null));
    paneliGoster(kok);
  };
  const odakla = () => kok.querySelector("aside input")?.focus();

  const panel = () => {
    const yeni = d.panel === "yeni";
    const s = yeni ? { etiket: "", kaynak: "", makine_id: null, kalip_id: null } : d.liste.find((x) => x.id === d.panel);
    const kapat = () => { d.panel = null; ciz(); };
    const ad = h("input", { class: "inp", name: "ad", maxlength: 60, value: s.etiket, placeholder: "Ör. Sensör arızası" });
    const kaynak = h("div", { role: "radiogroup", "aria-label": "Kaynak", style: "display:flex;flex-direction:column;gap:4px" },
      DURUS_KAYNAK.map(([k, e]) => h("label", null, h("input", { type: "radio", name: "kaynak", value: k, checked: s.kaynak === k ? true : null }), ` ${e}`)));
    const makine = h("select", { class: "inp", name: "makine_id", onchange: () => kalipDoldur(null) }, h("option", { value: "" }, "Bütün makineler"),
      d.makineler.map((m) => h("option", { value: m.id }, m.makine_kodu)));
    makine.value = s.makine_id ?? "";
    const kalip = h("select", { class: "inp", name: "kalip_id" });
    function kalipDoldur(secili) {      // makine seçiliyse yalnız ona takılabilen kalıplar
      const onceki = secili ?? (Number(kalip.value) || null), mid = Number(makine.value) || null;
      const kaliplar = [...new Map(d.baglar.filter((b) => !mid || b.pres_id === mid).map((b) => [b.kalip_id, b.kalip_id_ad]))]
        .sort((a, b) => a[1].localeCompare(b[1], "tr"));
      if (secili && !kaliplar.some(([i]) => i === secili)) kaliplar.push([secili, s.kalip]);    // bağlantısı sonradan silinmiş kalıp
      kalip.replaceChildren(h("option", { value: "" }, kaliplar.length ? "Kalıptan bağımsız" : "Bu makineye takılan kalıp yok"),
        ...kaliplar.map(([i, a]) => h("option", { value: i }, a)));
      kalip.value = kaliplar.some(([i]) => i === onceki) ? onceki : "";
    }
    kalipDoldur(s.kalip_id);
    const hataKutu = h("div", { class: "hata-kutu", role: "alert", hidden: true });
    const kaydet = h("button", { type: "submit", class: "dugme ana" }, yeni ? "Sebebi ekle" : "Kaydet");
    const form = h("form", { style: "display:flex;flex-direction:column;gap:10px", onsubmit: async (ev) => {
      ev.preventDefault();
      const veri = { ad: ad.value.trim(), kaynak: form.querySelector("input[name=kaynak]:checked")?.value || null,
        makine_id: Number(makine.value) || null, kalip_id: Number(kalip.value) || null };
      const hata = !veri.ad ? "Sebebi yaz." : !veri.kaynak ? "Kaynağı seç: işçi, kalıp ya da makine." : "";
      if (hata) { hataKutu.textContent = hata; hataKutu.hidden = false; return; }
      // Yalnız değişen alanlar gider: form açıkken başkasının yaptığı değişiklik ezilmesin
      const ilk = { ad: s.etiket, kaynak: s.kaynak, makine_id: s.makine_id, kalip_id: s.kalip_id };
      const fark = yeni ? veri : Object.fromEntries(Object.entries(veri).filter(([a, v]) => v !== ilk[a]));
      if (!Object.keys(fark).length) { kapat(); return; }
      kaydet.disabled = true;
      try {
        const r = yeni ? await api("POST", "/durus-sebepleri", fark) : await api("PUT", `/durus-sebepleri/${s.id}`, fark);
        bildir(yeni ? `${r.etiket} eklendi.` : `${r.etiket} kaydedildi.`);
        d.panel = null;
        await yukle();
      } catch (e) { hataKutu.textContent = e.message; hataKutu.hidden = false; kaydet.disabled = false; }
    } },
      h("label", { class: "alan" }, "Sebep", ad),
      h("div", { class: "alan" }, "Kaynak", kaynak),
      h("label", { class: "alan" }, "Makine", makine),
      h("label", { class: "alan" }, "Kalıp", kalip, h("span", { class: "not" }, "Kalıp seçilirse sebep yalnız o kalıp takılıyken görünür.")),
      yeni ? null : h("div", { class: "not" }, "Ad ya da kaynak değişince bu sebebin eski kayıtlarında ve raporlarda da yeni hali görünür."),
      hataKutu,
      h("div", { class: "dugmeler" }, kaydet, h("button", { type: "button", class: "dugme", onclick: kapat }, "Vazgeç")));
    return h("aside", { class: "panel", "aria-label": yeni ? "Yeni duruş sebebi" : "Duruş sebebini düzenle" },
      h("div", { class: "panel-ust" }, h("h2", null, yeni ? "Yeni duruş sebebi" : `${s.etiket} – düzenle`)), form);
  };

  kok.append(h("p", { class: "not" }, "Yükleniyor…"));
  yukle();
}

/* ---------- açık pencerede klavye ----------
   Tab / Shift+Tab açık pencerenin (.perde) içinde döner; arkadaki menüye geçip pencere açıkken ekran
   değiştirilemez. Pencere kapanınca odak onu açan düğmeye (hâlâ sayfadaysa) döner. */
let pencereOncesiOdak = null;
document.addEventListener("focusin", (e) => { if (!e.target.closest(".perde")) pencereOncesiOdak = e.target; });
document.addEventListener("keydown", (e) => {
  if (e.key !== "Tab") return;
  const p = [...document.querySelectorAll(".perde")].pop();
  if (!p) return;
  const odaklar = [...p.querySelectorAll('button, input, select, textarea, a[href], [tabindex]:not([tabindex="-1"])')]
    .filter((x) => !x.disabled && x.offsetParent !== null);
  if (!odaklar.length) return;
  const ilk = odaklar[0], son = odaklar[odaklar.length - 1], simdi = document.activeElement;
  if (!p.contains(simdi) || (e.shiftKey && simdi === ilk) || (!e.shiftKey && simdi === son)) {
    e.preventDefault();
    (e.shiftKey ? son : ilk).focus();
  }
});
new MutationObserver((degisimler) => {
  const kapandi = degisimler.some((d) => [...d.removedNodes].some((n) => n.classList && n.classList.contains("perde")));
  if (kapandi && !document.querySelector(".perde") && pencereOncesiOdak && pencereOncesiOdak.isConnected) pencereOncesiOdak.focus();
}).observe(document.body, { childList: true });

/* ---------- başlangıç ---------- */
function basla() { girisEkrani(); }
if (kopru()) basla();
else window.addEventListener("pywebviewready", basla, { once: true });
