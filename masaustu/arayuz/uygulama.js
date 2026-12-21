/* Soylu Üretim Takip – amir ve müdür ekranları.
   Sunucuya Python köprüsü (window.pywebview.api) üzerinden bağlanır.
   Veriler ekrana hep textContent ile yazılır (innerHTML kullanılmaz). */
"use strict";

// Açık iş onaylanamaz; onay bekleyen sayılarına sadece kapanmış işler girer.
const kapanmis = (l) => l.filter((x) => x.kapanis_zamani);
const EN_AZ_USTA = 2;          // her vardiyada en az bu kadar usta çalışmalı (sadece uyarı)
const UZUN_SAAT = 11;          // bu kadar saattir açık iş "unutulmuş olabilir" uyarısı verir
const YENILEME_SN = 60;        // Bugün ekranı bu aralıkla yenilenir

const durum = { kullanici: null, meta: null, ekran: "bugun", git: null, surum: "", zamanlayici: null, rozet: { bekleyen: 0, uzun: 0 } };

const EKRANLAR = [
  ["bugun", "Bugün", ekranBugun],
  ["kayitlar", "İş kayıtları", ekranKayitlar],
  ["isyuku", "Makine iş yükü", ekranMakineIsYuku],
  ["simulasyon", "Simülasyon", ekranSimulasyon],
  ["atama", "Makineler", null],
  ["tanim", "Makine tanımları", ekranMakineTanim],
  ["kalip", "Kalıp tanımları", null],
  ["parca", "Parça tanımları", null],
  ["calisan", "Çalışanlar", null],
  ["siparis", "Siparişler ve stok", ekranSiparisler],
  ["raporlar", "Raporlar", null],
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
  for (const c of cocuklar.flat()) {
    if (c === null || c === undefined || c === false) continue;
    e.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return e;
}
const $ = (s) => document.querySelector(s);
const sayiYaz = (n) => Number(n || 0).toLocaleString("tr-TR");
const tarihOku = (s) => (s ? new Date(String(s).replace(" ", "T")) : null);
const ikiHane = (n) => String(n).padStart(2, "0");
const saatYaz = (d) => (d ? `${ikiHane(d.getHours())}:${ikiHane(d.getMinutes())}` : "–");
function gunSaatYaz(d) {
  if (!d) return "–";
  const bugun = new Date();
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
  const d = new Date();
  return `${d.toLocaleDateString("tr-TR", { day: "numeric", month: "long", year: "numeric", weekday: "long" })} · saat ${saatYaz(d)}`;
}
const yazabilir = (tanim) => {
  const t = durum.meta && durum.meta.tanimlar.find((x) => x.ad === tanim);
  return !!(t && durum.kullanici && (t.yazabilen || ["AMIR", "MUDUR"]).includes(durum.kullanici.rol));
};
function bildir(metin) {
  const b = h("div", { class: "bildirim", role: "status" }, metin);
  document.body.append(b);
  setTimeout(() => b.remove(), 3000);
}

/* ---------- sunucu ---------- */
const kopru = () => window.pywebview && window.pywebview.api;

async function api(yontem, yol, govde = null, parametre = null) {
  const y = await kopru().istek(yontem, yol, govde, parametre);
  if (y.durum === 401 && durum.kullanici) {
    durum.kullanici = null;
    girisEkrani("Oturumun kapandı. Yeniden giriş yap.");
    throw new Error("Oturum kapalı.");
  }
  if (y.durum < 200 || y.durum >= 300) throw new Error((y.veri && y.veri.hata) || `Sunucu hatası (${y.durum}).`);
  return y.veri;
}

/* ---------- giriş ---------- */
async function girisEkrani(mesaj, bilgi) {
  durdurZamanlayici();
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
      dugme.textContent = "Bağlanıyor…";
      try {
        const y = await kopru().giris(sunucu.value, kad.value, sifre.value);
        if (y.durum !== 200) throw new Error((y.veri && y.veri.hata) || "Giriş yapılamadı.");
        durum.kullanici = y.veri;
        durum.meta = await api("GET", "/meta");
        durum.ekran = "bugun";
        anaEkran();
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
  window.scrollTo(0, 0);           // içerik kendi alanında kayar; yeni ekran baştan açılır (main yeni)
  if (fn) fn(icerik);
  else icerik.append(h("div", { class: "yer-tutucu" }, `${baslik} ekranı sıradaki parçada gelecek.`));
}

function durdurZamanlayici() {
  if (durum.zamanlayici) clearInterval(durum.zamanlayici);
  durum.zamanlayici = null;
}

const rolAdi = (rol) => (rol === "MUDUR" ? "Üretim müdürü" : "Vardiya amiri");

// Çıkış: köprüdeki giriş anahtarı silinir, bu kullanıcıya ait ekran durumu (simülasyon senaryosu dahil)
// temizlenir, giriş ekranı açılır. Sonraki girişte her şey baştan yüklenir.
async function cikis() {
  durdurZamanlayici();
  const ad = durum.kullanici ? durum.kullanici.ad_soyad : "";
  try { await kopru().cikis(); } catch (e) { /* köprü cevap vermese de oturum burada kapanır */ }
  Object.assign(durum, { kullanici: null, meta: null, ekran: "bugun", git: null, rozet: { bekleyen: 0, uzun: 0 } });
  delete durum.sim;
  delete durum.isYuku;
  delete durum.bugunYuk;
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

/* ---------- Bugün ---------- */
function ekranBugun(kok) {
  kok.append(h("p", { class: "not" }, "Yükleniyor…"));
  const yukle = async () => {
    try {
      const [kayitlar, acikIsler, bekleyen, bakim, makineler] = await Promise.all([
        api("GET", "/kayitlar", null, { adet: 500 }),
        api("GET", "/kayitlar", null, { acik: true, adet: 1000 }),
        api("GET", "/kayitlar", null, { onay_durumu: "BEKLIYOR", adet: 500 }).then(kapanmis),
        api("GET", "/rapor/bakim", null, { gun: 7 }),
        api("GET", "/tanimlar/makine"),
      ]);
      const yuk = await bugunYuku().catch(() => null);   // grafik gelmezse ekranın geri kalanı yine açılır
      if (durum.ekran !== "bugun") return;
      bugunCiz(kok, kayitlar, acikIsler, bekleyen, bakim, makineler, yuk);
      const s = $("#saat");
      if (s) s.textContent = bugunMetni();
    } catch (e) {
      kok.replaceChildren(h("div", { class: "hata-kutu", role: "alert" }, e.message));
    }
  };
  yukle();
  durum.zamanlayici = setInterval(yukle, YENILEME_SN * 1000);
}

// Bugün ekranındaki küçük makine iş yükü grafiği: içinde bulunulan hafta (ISO). 5 dakikada bir yenilenir.
async function bugunYuku() {
  const c = durum.bugunYuk;
  if (c && Date.now() - c.zaman < 5 * 60 * 1000) return c;
  const bugun = new Date().toLocaleDateString("sv"), ay = bugun.slice(0, 7);
  const kaydir = (n) => { const [y, a] = ay.split("-").map(Number), t = y * 12 + a - 1 + n;
    return `${Math.floor(t / 12)}-${String((t % 12) + 1).padStart(2, "0")}`; };
  for (const a of [ay, kaydir(1), kaydir(-1)]) {   // hafta, perşembesinin düştüğü aya sayılır
    const v = await api("GET", "/rapor/makine-is-yuku", null, { ay: a });
    const hf = v.haftalar.find((x) => x.bas <= bugun && bugun <= x.bit);
    if (!hf) continue;
    const satirlar = v.makineler.map((m) => { const saat = (m.toplam.haftalar[hf.hafta] || { saat: 0 }).saat, kap = m.haftalik_kapasite || null;
      return { kod: m.makine_kodu, tur: m.makine_turu, saat, kap, yuzde: kap ? (saat / kap) * 100 : null }; })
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

function bugunCiz(kok, kayitlar, acikIsler, bekleyen, bakim, makineler, yuk) {
  const simdi = new Date();
  const acik = acikIsler
    .map((x) => ({ ...x, dk: dakikaFark(tarihOku(x.giris_zamani), simdi) }))
    .sort((a, b) => b.dk - a.dk);
  const uzun = acik.filter((x) => x.dk >= UZUN_SAAT * 60);
  const kapali = kayitlar.filter((x) => x.kapanis_zamani)
    .sort((a, b) => tarihOku(b.kapanis_zamani) - tarihOku(a.kapanis_zamani));
  const son24 = kapali.filter((x) => dakikaFark(tarihOku(x.kapanis_zamani), simdi) <= 1440);
  const acikMakine = new Set(acik.map((x) => x.makine_kodu));
  const bostakiler = makineler.filter((m) => !acikMakine.has(m.makine_kodu));
  const makineAyar = Object.fromEntries(makineler.map((m) => [m.makine_kodu, m]));
  // Şu an çalışan usta: işe başlamış (açık işi olan) ve "usta" işaretli işçiler.
  // Kimse çalışmıyorken (fabrika boşken) uyarı çıkmaz; sadece uyarıdır, işi engellemez.
  const ustalar = [...new Map(acik.filter((x) => x.isci_usta).map((x) => [x.sicil_no, x.isci_ad])).values()];
  const ustaAz = acik.length > 0 && ustalar.length < EN_AZ_USTA;

  const rozetDegisti = durum.rozet.uzun !== uzun.length || durum.rozet.bekleyen !== bekleyen.length;
  durum.rozet = { uzun: uzun.length, bekleyen: bekleyen.length };
  if (rozetDegisti) menuRozetleri();

  const sayilar = [
    ["Şu an açık iş", acik.length, uzun.length ? `${uzun.length} tanesi ${UZUN_SAAT} saati geçti` : "Hepsi normal sürede"],
    ["Onay bekleyen kayıt", bekleyen.length, "Onayın bekleniyor"],
    ["Son 24 saatte üretilen", sayiYaz(son24.reduce((t, r) => t + (r.adet || 0), 0)), `${son24.length} iş kapandı`],
    ["Bakımı yaklaşan", `${bakim.length} makine`, "7 gün içinde ya da gecikmiş"],
  ];

  kok.replaceChildren(
    ...uzun.map((x) => h("div", { class: "uyari-serit", role: "alert" },
      h("div", { style: "flex:1" }, h("strong", null, `${x.isci_ad} (${x.sicil_no}) – ${x.makine_kodu}: `),
        `${sureYaz(x.dk)} süredir açık. İşi kapatmayı unutmuş olabilir.`),
      h("button", { type: "button", class: "dugme tehlike", onclick: () => isiKapatGit(x.id) }, "İşi kapat"))),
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
          tablo(["İşçi", "Makine", "Giriş – kapanış", "Süre", "Adet#", "Durum"], kapali.slice(0, 10).map((x) => {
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
        kart("Onay bekleyen kayıtlar", bekleyen.length > 8 ? `En eski 8 tanesi; toplam ${bekleyen.length}.` : null,
          tablo(["İşçi", "Makine", "Tarih", "Adet#"], bekleyen.slice(-8).reverse().map((x) => h("tr", null,
            h("td", null, x.isci_ad),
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
      api("GET", "/kayitlar", null, { onay_durumu: "BEKLIYOR", adet: 5000 }).then(kapanmis)]);
    const simdi = new Date();
    durum.rozet = { uzun: acik.filter((x) => dakikaFark(tarihOku(x.giris_zamani), simdi) >= UZUN_SAAT * 60).length, bekleyen: bekleyen.length };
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
  adet: "Adet", diger_aciklama: "Diğer duruşun sebebi", onay_durumu: "Durum", vardiya_tarih: "Tarih", sicil_no: "Sicil no" };
const kayitDurum = (x) => (x.kapanis_zamani ? x.onay_durumu : "ACIK");
const yerelZaman = (s) => (s ? String(s).replace(" ", "T").slice(0, 16) : "");   // datetime-local değeri
const isOnaylar = () => ["AMIR", "MUDUR"].includes(durum.kullanici.rol);   // amir de müdür de onaylar (Berkay'ın kararı)

function isiKapatGit(kayitId) {
  durum.git = { kayit: kayitId, panel: "kapat" };
  durum.ekran = "kayitlar";
  anaEkran();
}

function ekranKayitlar(kok) {
  const git = durum.git || {};
  durum.git = null;
  const d = { liste: [], filtre: git.kayit ? "ACIK" : "TUMU", gun: git.kayit ? "" : "30", ara: "",
    secili: git.kayit || null, panel: git.panel || null, gecmis: [], parcalar: [] };
  const sebepler = durum.meta.durus_sebepleri;
  const etiket = (a) => ALAN_ETIKET[a] || (sebepler.find((s) => s.ad === a) || {}).etiket || a;

  const yukle = async () => {
    try {
      const p = { adet: 2000 };
      if (d.gun) { const b = new Date(); b.setDate(b.getDate() - Number(d.gun)); p.bas = b.toLocaleDateString("sv"); }
      [d.liste] = await Promise.all([api("GET", "/kayitlar", null, p), rozetYenile()]);
      if (d.secili && !d.liste.some((x) => x.id === d.secili)) {
        try { d.liste.unshift(await api("GET", `/kayitlar/${d.secili}`)); } catch { d.secili = null; d.panel = null; }
      }
      if (d.secili) await seciliYukle();
      ciz();
    } catch (e) { kok.replaceChildren(h("div", { class: "hata-kutu", role: "alert" }, e.message)); }
  };

  const seciliYukle = async () => {
    const x = d.liste.find((k) => k.id === d.secili);
    const [gecmis, parcalar] = await Promise.all([
      api("GET", `/kayitlar/${d.secili}/gecmis`),
      api("GET", "/kayitlar/uygun-parcalar", null, { makine_kodu: x.makine_kodu })]);
    d.gecmis = gecmis; d.parcalar = parcalar;
  };

  const sec = async (id, panel = null) => {
    d.secili = id; d.panel = panel; d.hata = "";
    try { await seciliYukle(); } catch (e) { bildir(e.message); }
    ciz();
  };

  const onayla = async (idler) => {
    try {
      if (idler.length === 1) await api("POST", `/kayitlar/${idler[0]}/onayla`);
      else await api("POST", "/kayitlar/onayla", { idler });
      bildir(idler.length === 1 ? "Kayıt onaylandı." : `${idler.length} kayıt onaylandı.`);
      await yukle();
    } catch (e) { bildir(e.message); }
  };

  const ciz = () => {
    const ara = d.ara.toLocaleLowerCase("tr").replace(/[\s\-_.]/g, "");
    const uyan = (x) => !ara || `${x.isci_ad}${x.sicil_no}${x.makine_kodu}${x.parca_kodu || ""}`
      .toLocaleLowerCase("tr").replace(/[\s\-_.]/g, "").includes(ara);
    const aranan = d.liste.filter(uyan);
    const sayi = (f) => aranan.filter((x) => f === "TUMU" || kayitDurum(x) === f).length;
    const satirlar = aranan.filter((x) => d.filtre === "TUMU" || kayitDurum(x) === d.filtre);
    const bekleyen = aranan.filter((x) => x.kapanis_zamani && x.onay_durumu !== "ONAYLANDI");
    const simdi = new Date();
    const dar = !!d.secili;   // panel açıkken ayrıntıdaki sütunlar tabloda gizlenir

    const araKutu = h("input", { class: "inp ara", type: "search", placeholder: "İşçi, sicil, makine, parça", value: d.ara,
      "aria-label": "Kayıt ara", oninput: (e) => { d.ara = e.target.value; ciz(); const y = kok.querySelector(".ara"); y.focus(); y.setSelectionRange(y.value.length, y.value.length); } });
    const gun = h("select", { class: "inp", "aria-label": "Tarih aralığı", style: "width:140px",
      onchange: (e) => { d.gun = e.target.value; yukle(); } }, GUN_SECENEK.map(([v, t]) => h("option", { value: v }, t)));
    gun.value = d.gun;

    kok.replaceChildren(
      h("div", { class: "arac-cubugu" },
        h("div", { role: "group", "aria-label": "Durum", style: "display:flex;gap:8px;flex-wrap:wrap" },
          DURUM_FILTRE.map(([f, t]) => h("button", { type: "button", class: "sekme", "aria-pressed": String(d.filtre === f), "data-filtre": f,
            onclick: () => { d.filtre = f; ciz(); } }, `${t} (${sayi(f)})`))),
        h("div", { style: "flex:1 1 10px" }),
        gun, araKutu,
        isOnaylar() && bekleyen.length ? h("button", { type: "button", class: "dugme yesil",
          onclick: () => onayla(bekleyen.map((x) => x.id)) }, `Bekleyenlerin hepsini onayla (${bekleyen.length})`) : null),
      h("div", { class: "sira" },
        h("section", { class: "kart", style: "flex:999 1 560px;min-width:0" },
          tablo(["İşçi", "Makine", "Giriş – kapanış", "Süre", ...(dar ? [] : ["Parça"]), "Adet#", ...(dar ? [] : ["Duruş dk#"]), "Durum", ""], satirlar.map((x) => {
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
              h("td", null, acik ? h("span", { class: "etiket-rozet acik" }, "Açık") : onayRozet(x.onay_durumu)),
              h("td", null, h("div", { style: "display:flex;gap:6px;white-space:nowrap" },
                acik ? h("button", { type: "button", class: "dugme kucuk ana", onclick: () => sec(x.id, "kapat") }, "İşi kapat")
                  : isOnaylar() && x.onay_durumu !== "ONAYLANDI"
                    ? h("button", { type: "button", class: "dugme kucuk yesil dolu", onclick: () => onayla([x.id]) }, "Onayla") : null)));
          }), d.liste.length ? "Bu filtrede kayıt yok." : "Bu tarih aralığında kayıt yok.")),
        d.secili ? detayPaneli() : null));
    const odak = kok.querySelector("aside [data-odak]");
    if (odak && d.odak) { odak.focus(); d.odak = false; }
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
      bilgi("Süre", sureYaz(dakikaFark(g, c || new Date())) + (c ? "" : " (sürüyor)")), bilgi("Parça", x.parca_kodu || "–"));
    let govde;
    if (d.panel === "kapat" || d.panel === "duzelt") govde = formu(x);
    else if (!c) {
      govde = h("div", { style: "display:flex;flex-direction:column;gap:8px" },
        h("div", { class: "bilgi-kutu" }, "Bu iş hâlâ açık. İşçi kapatmayı unuttuysa adet ve duruşları buradan girip kapatabilirsin."),
        h("button", { type: "button", class: "dugme ana", style: "align-self:flex-start", onclick: () => { d.panel = "kapat"; d.hata = ""; ciz(); } }, "İşi kapat"));
    } else {
      const dolu = sebepler.filter((s) => x[s.ad]);
      govde = h("div", { style: "display:flex;flex-direction:column;gap:6px" },
        h("div", { class: "satir-ara" }, h("span", null, "Adet"), h("strong", null, sayiYaz(x.adet))),
        h("div", { style: "font-weight:600;margin-top:4px" }, "Duruşlar (dk)"),
        dolu.length ? dolu.map((s) => h("div", { class: "satir-ara kesik" }, h("span", null, s.etiket + (s.ad === "diger_durus" && x.diger_aciklama ? ` (${x.diger_aciklama})` : "")), h("span", null, x[s.ad])))
          : h("div", { class: "not" }, "Duruş girilmemiş."),
        h("div", { class: "satir-ara", style: "font-weight:700" }, h("span", null, "Toplam duruş"), h("span", null, `${x.toplam_durus} dk`)),
        x.onaylayan ? h("div", { class: "not" }, `Onaylayan: ${x.onaylayan}`) : null,
        h("div", { class: "dugmeler" },
          h("button", { type: "button", class: "dugme", onclick: () => { d.panel = "duzelt"; d.hata = ""; ciz(); } }, "Düzelt"),
          isOnaylar() && x.onay_durumu !== "ONAYLANDI" ? h("button", { type: "button", class: "dugme yesil dolu", onclick: () => onayla([x.id]) }, "Onayla") : null));
    }
    return h("aside", { class: "panel", "aria-label": "Kayıt ayrıntısı" }, ust, ozet, govde,
      d.panel ? null : gecmisBlok());
  };

  const gecmisBlok = () => h("div", { style: "border-top:1px solid var(--cizgi-acik);padding-top:10px;display:flex;flex-direction:column;gap:6px" },
    h("div", { style: "font-weight:600" }, "Değişiklik geçmişi"),
    d.gecmis.length ? d.gecmis.map((k) => {
      const kim = k.kullanici || (k.sicil_no ? `İşçi (${k.sicil_no})` : "–");
      const eski = k.eski_deger ? JSON.parse(k.eski_deger) : {}, yeni = k.yeni_deger ? JSON.parse(k.yeni_deger) : {};
      const ne = k.islem === "EKLE" ? "İşe başladı."
        : k.islem === "ONAYLA" ? "Onayladı."
        : Object.keys(yeni).map((a) => `${etiket(a)}: ${eski[a] ?? "–"} → ${yeni[a] ?? "–"}`).join(" · ") || "Değişiklik";
      return h("div", { style: "font-size:12px" }, h("span", { class: "not" }, `${gunSaatYaz(tarihOku(k.zaman))} · ${kim}`), h("div", null, ne));
    }) : h("div", { class: "not" }, "Kayıt yok."));

  const formu = (x) => {
    const kapatma = d.panel === "kapat";
    const sayiGirdi = (ad, deger) => h("input", { class: "inp sag", type: "number", min: 0, name: ad, value: deger ?? 0, style: "width:96px;height:30px", oninput: toplamYaz });
    const giris = h("input", { class: "inp", type: "datetime-local", name: "giris_zamani", value: yerelZaman(x.giris_zamani) });
    const kapanis = h("input", { class: "inp", type: "datetime-local", name: "kapanis_zamani",
      value: kapatma ? yerelZaman(new Date().toLocaleString("sv")) : yerelZaman(x.kapanis_zamani) });
    const parca = h("select", { class: "inp", name: "parca_kodu", "data-odak": "" },
      h("option", { value: "" }, "Parça seç"),
      d.parcalar.map((p) => h("option", { value: p.kod }, p.ad ? `${p.kod} – ${p.ad}` : p.kod)));
    parca.value = x.parca_kodu || "";
    const adet = sayiGirdi("adet", kapatma ? 0 : x.adet);
    const durusGirdi = Object.fromEntries(sebepler.map((s) => [s.ad, sayiGirdi(s.ad, kapatma ? 0 : x[s.ad])]));
    const aciklama = h("input", { class: "inp", name: "diger_aciklama", maxlength: 200, value: x.diger_aciklama || "", placeholder: "Diğer duruşun sebebi" });
    const toplam = h("span", null, "0 dk");
    function toplamYaz() { if (toplam) toplam.textContent = `${sebepler.reduce((t, s) => t + (Number(durusGirdi[s.ad].value) || 0), 0)} dk`; }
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
          ...Object.fromEntries(sebepler.map((s) => [s.ad, Number(durusGirdi[s.ad].value) || 0])),
        };
        if (!kapatma) yeni.giris_zamani = giris.value || null;
        const hata = !yeni.parca_kodu ? "Parça seç."
          : !yeni.kapanis_zamani ? "Kapanış saatini gir."
          : yeni.diger_durus && !yeni.diger_aciklama ? "Diğer duruş için sebep yaz."
          : !yeni.diger_durus && yeni.diger_aciklama ? "Diğer duruş için dakika gir." : "";
        if (hata) { hataKutu.textContent = hata; hataKutu.hidden = false; return; }
        // Sadece değişen alanlar gönderilir (geçmişte de sadece onlar görünür).
        const fark = Object.fromEntries(Object.entries(yeni).filter(([a, v]) => {
          const eski = a.endsWith("_zamani") ? yerelZaman(x[a]) : x[a] ?? null;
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
      satir("Adet", adet),
      h("div", { style: "font-weight:600;margin-top:4px" }, "Duruşlar (dk)"),
      sebepler.map((s) => satir(s.etiket, durusGirdi[s.ad])),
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
  const sinif = yuzde > 100 ? "dol dol-asim" : yuzde >= 85 ? "dol dol-yakin" : "dol";
  return h("span", { class: sinif }, `%${yuzde.toLocaleString("tr-TR", { maximumFractionDigits: 1 })}`);
}

/* Makine iş yükü grafiği: eski kapasite uygulamasındaki "Grafik" sekmesi (Makine iş yükü ve Bugün ekranında). */
const UYARI_SINIRI = 85, ASIM_SINIRI = 100;
const durumu = (p) => (p === null ? { ad: "Kapasite girilmemiş", sinif: "yok" }
  : p > ASIM_SINIRI ? { ad: "Kapasite üstü (darboğaz)", sinif: "asim" }
  : p >= UYARI_SINIRI ? { ad: `%${UYARI_SINIRI}–${ASIM_SINIRI} arası`, sinif: "uyari" } : { ad: `%${UYARI_SINIRI} ve altı`, sinif: "iyi" });
const yuzdeYaz = (p) => `%${p.toLocaleString("tr-TR", { maximumFractionDigits: 1 })}`;

const SVG = "http://www.w3.org/2000/svg";
const svgOge = (ad, nit, ...c) => { const e = document.createElementNS(SVG, ad);
  for (const [k, x] of Object.entries(nit || {})) if (x !== null && x !== undefined) e.setAttribute(k, x);
  for (const x of c.flat()) if (x !== null && x !== undefined) e.append(x); return e; };

// satirlar: [{kod, tur, saat, kap, yuzde}]; kucuk: Bugün ekranındaki küçük hâli
const sutunGrafigi = (satirlar, kucuk = false) => {
  const G = Math.max(kucuk ? 300 : 520, satirlar.length * (kucuk ? 70 : 90)), Y = kucuk ? 210 : 320, sol = 52, sag = 12, ust = 26, alt = 40;
  const enCok = Math.max(1, ...satirlar.map((x) => Math.max(x.saat, x.kap || 0))) * 1.08;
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
    ipucu.replaceChildren(h("b", null, x.kod), ` · ${x.tur}`,
      h("div", null, `Yük: ${saatMetni(x.saat)} sa`), h("div", null, `Kapasite: ${x.kap ? saatMetni(x.kap) + " sa" : "girilmemiş"}`),
      x.yuzde !== null ? h("div", null, `Doluluk: ${yuzdeYaz(x.yuzde)} · ${du.ad}`) : null);
    ipucu.hidden = false;
    const kutu = kap.getBoundingClientRect();
    ipucu.style.left = `${Math.min(e.clientX - kutu.left + 12, kutu.width - 220)}px`;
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

const EN_COK_AY = 6;   // sunucudaki sınır (makine_is_yuku.EN_COK_AY): hafta adları aralıkta tekrarlanmasın

function ekranMakineIsYuku(kok) {
  // Haftalık ve Grafik görünümü bir ay aralığını gösterir (bitiş = seçili ay, varsayılan 3 ay); Aylık görünüm tek ay.
  const d = durum.isYuku || (durum.isYuku = { ay: null, gorunum: "HAFTALIK", ayAdedi: 3, aylar: [], veri: null,
    grafikDonem: "TOPLAM", sadeceUst: false, grafikMusteri: "" });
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
    kok.replaceChildren(h("p", { class: "not" }, "Yükleniyor…"));
    try {
      if (!d.aylar.length) d.aylar = await api("GET", "/rapor/makine-is-yuku/aylar");
      if (!d.ay || !d.aylar.includes(d.ay)) d.ay = new Date().toLocaleDateString("sv").slice(0, 7);
      if (!d.aylar.includes(d.ay)) d.aylar.unshift(d.ay);
      const bas = basAy();
      d.veri = await api("GET", "/rapor/makine-is-yuku", null, bas === d.ay ? { ay: d.ay } : { ay: bas, bitis: d.ay });
      ciz();
    } catch (e) { kok.replaceChildren(h("div", { class: "hata-kutu", role: "alert" }, e.message)); }
  };
  const ayaGit = (ay) => { d.ay = ay; yukle(); };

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
      d.aylar.map((a) => h("option", { value: a, selected: a === deger ? true : null }, ayAdi(a))));
    const ok = (yon) => h("button", { class: "dugme kucuk", type: "button", "aria-label": yon < 0 ? "Önceki ay" : "Sonraki ay",
      disabled: (yon < 0 ? i >= d.aylar.length - 1 : i <= 0) ? true : null, onclick: () => ayaGit(d.aylar[i - yon]) }, yon < 0 ? "‹" : "›");
    const cubuk = h("div", { class: "arac-cubugu is-yuku-cubuk" },
      aralikli()
        ? h("div", { class: "aralik", role: "group", "aria-label": "Ay aralığı" }, ok(-1),
            h("span", { class: "not" }, "Başlangıç"), aySecimi("Başlangıç ayı", basAy(), (a) => aralikKur(a, d.ay)),
            h("span", { class: "not" }, "Bitiş"), aySecimi("Bitiş ayı", d.ay, (a) => aralikKur(basAy(), a)), ok(1),
            h("span", { class: "not aralik-ozet" }, `${d.ayAdedi} ay (en çok ${EN_COK_AY})`))
        : [ok(-1), aySecimi("Ay", d.ay, ayaGit), ok(1)],
      h("div", { role: "group", "aria-label": "Görünüm", class: "sekmeler" },
        [["HAFTALIK", "Haftalık"], ["AYLIK", "Aylık"], ["GRAFIK", "Grafik"]].map(([k, e]) =>
          h("button", { type: "button", class: "sekme", "data-gorunum": k, "aria-pressed": d.gorunum === k ? "true" : "false",
            onclick: () => { if (d.gorunum !== k) { d.gorunum = k; yukle(); } } }, e))),
      h("div", { class: "aciklama" },
        `${aralikAdi(v)}: ${v.haftalar.length} hafta (${kisaTarih(v.bas)} – ${kisaTarih(v.bit)}). ` +
        "Adet ve saat kapanmış iş kayıtlarından; saat = kapanış − giriş."),
    );
    const atla = v.makineler.length > 1 ? h("nav", { class: "makine-atla", "aria-label": "Makineye git" },
      v.makineler.map((m) => h("button", { type: "button", class: "sekme kucuk",
        onclick: () => { if (d.gorunum === "GRAFIK") { d.gorunum = "HAFTALIK"; ciz(); }
          document.getElementById(makineId(m))?.scrollIntoView({ behavior: "smooth", block: "start" }); } },
        m.makine_kodu, " ", dolulukHucre(m.toplam.doluluk)))) : null;
    const kartlar = d.gorunum === "GRAFIK" ? [grafikKarti()]
      : v.makineler.length
      ? v.makineler.map((m) => makineKarti(m, v.haftalar))
      : [h("div", { class: "bos" }, "Tanımlı makine yok. Makine tanımları ekranından ekleyin.")];
    kok.replaceChildren(h("div", { class: "yapiskan-ust" }, cubuk, atla), ...kartlar);
  };

  const makineId = (m) => "my-" + m.makine_kodu.replace(/[^A-Za-z0-9]/g, "_");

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
    const musteri = (v.musteriler || []).find((x) => String(x.id) === String(d.grafikMusteri || ""));
    if (!musteri) d.grafikMusteri = "";
    else ad += ` · ${musteri.ad}`;
    let satirlar = v.makineler.map((m) => {
      const saat = musteri
        ? m.parcalar.filter((p) => (p.musteriler || []).includes(musteri.id))
          .reduce((t, p) => t + haftalar.reduce((u, hf) => u + (p.haftalar[hf.hafta] ? p.haftalar[hf.hafta].saat : 0), 0), 0)
        : haftalar.reduce((t, hf) => t + (m.toplam.haftalar[hf.hafta] ? m.toplam.haftalar[hf.hafta].saat : 0), 0);
      const kap = m.haftalik_kapasite ? m.haftalik_kapasite * haftalar.length : null;
      return { kod: m.makine_kodu, tur: m.makine_turu, saat, kap, yuzde: kap ? (saat / kap) * 100 : null };
    });
    if (d.sadeceUst) satirlar = satirlar.filter((s) => s.yuzde !== null && s.yuzde > UYARI_SINIRI);
    satirlar.sort((a, b) => b.saat - a.saat || (a.kod < b.kod ? -1 : 1));
    return { ad, satirlar, musteri };
  };

  const grafikKarti = () => {
    const v = d.veri, { ad, satirlar, musteri } = grafikVerisi();
    const musteriSecim = h("select", { class: "inp", "aria-label": "Müşteri", style: "width:auto;min-width:180px",
      onchange: (e) => { d.grafikMusteri = e.target.value; ciz(); } },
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
        h("div", { class: "grafik-kontrol" }, h("span", { class: "not" }, "Dönem"), donem,
          h("span", { class: "not" }, "Müşteri"), musteriSecim, ust)),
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
      h("div", { class: "not" }, `${m.parcalar.length} parça referansı · ${kap} · ${d.veri.aylar.length > 1 ? "Aralık" : "Ay"} doluluğu `,
        dolulukHucre(m.toplam.doluluk)));
    const govde = m.parcalar.length
      ? (d.gorunum === "HAFTALIK" ? haftalikTablo(m, haftalar) : aylikTablo(m))
      : h("div", { class: "bos" }, "Bu makineye bağlı parça yok ve bu dönemde kayıt girilmemiş.");
    return h("section", { class: "kart makine-kart", id: makineId(m), "data-makine": m.makine_kodu }, baslik, govde);
  };

  const th = (metin, sag, title) => h("th", { scope: "col", class: sag ? "sayi-h" : null, title: title || null }, metin);
  const td = (icerik, sag) => h("td", { class: sag ? "sayi-h" : null }, icerik);
  const referans = (p) => [td(h("b", null, p.kod)), td(p.ad || h("span", { class: "alt-yazi" }, "–"))];

  const haftalikTablo = (m, haftalar) => h("div", { class: "tablo-kap" }, h("table", { class: "t is-yuku" },
    h("thead", null,
      // Birden çok ay: haftaların üstünde ay adları (her ayın haftaları art arda)
      d.veri.aylar.length > 1 ? h("tr", { class: "ay-satiri" }, h("th", { colspan: 2 }),
        d.veri.aylar.map((a) => h("th", { scope: "colgroup", colspan: haftalar.filter((hf) => hf.ay === a).length, class: "ay-grup" }, ayAdi(a))),
        h("th", { colspan: 2 })) : null,
      h("tr", null, th("Referans"), th("Parça adı"),
        haftalar.map((hf, i) => { const t = th(haftaBaslik(hf), true, haftaUzun(hf));
          if (i && hf.ay !== haftalar[i - 1].ay) t.classList.add("ay-basi"); return t; }),
        th("Toplam adet", true), th("Toplam saat", true))),
    h("tbody", null, m.parcalar.map((p) => h("tr", null, ...referans(p),
      haftalar.map((hf) => { const x = p.haftalar[hf.hafta];
        return td(x.adet || x.saat ? [h("div", null, sayiYaz(x.adet)), h("div", { class: "alt-yazi" }, `${saatMetni(x.saat)} sa`)]
          : h("span", { class: "alt-yazi" }, "–"), true); }),
      td(sayiYaz(p.adet), true), td(saatMetni(p.saat), true)))),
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
      th("Üretilen adet", true), th("Çalışma saati", true), th("Makinedeki payı", true))),
    h("tbody", null, m.parcalar.map((p) => h("tr", null, ...referans(p),
      td(p.siparis ? sayiYaz(p.siparis) : h("span", { class: "alt-yazi" }, "–"), true),
      td(sayiYaz(p.adet), true), td(saatMetni(p.saat), true),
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
const BIRIMLER = [["SAAT", "Saat"], ["YUZDE", "%"], ["ADET", "Adet"]];
// Setup süresi ŞİMDİLİK KAPALI (yeniden tanımlanacak): hesap yalnız üretim süresiyle; setup alanı, sütunu ve
// uyarıları gösterilmez. Geri açmak için true yap (sunucuda da backend/app/simulasyon.py SETUP_ETKIN).
const SETUP_ETKIN = false;
const yuzdeMetni = (x) => (x === null || x === undefined ? "–" : `%${Number(x).toLocaleString("tr-TR", { maximumFractionDigits: 1 })}`);

function ekranSimulasyon(kok) {
  const d = durum.sim || (durum.sim = { ay: null, aylar: [], setupDk: 60, aktarimlar: [], sonuc: null, kaynak: null,
    parca: null, hedef: null, birim: "YUZDE", miktar: "", gorunum: "AYLIK", sadeceDegisen: true });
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
      const s = await api("POST", "/rapor/simulasyon", senaryoGovde());
      if (no !== istekNo || !kok.isConnected) return;
      d.sonuc = s;
      if (d.kaynak && !makine(d.kaynak)) d.kaynak = null;
      if (d.parca && !isBul(d.kaynak, d.parca)) { d.parca = null; d.hedef = null; }
      ciz();
    } catch (e) {
      if (no !== istekNo) return;
      bildir(e.message);
      if (!d.sonuc) kok.replaceChildren(h("div", { class: "hata-kutu", role: "alert" }, e.message));
    }
  };

  const yukle = async () => {
    kok.replaceChildren(h("p", { class: "not" }, "Yükleniyor…"));
    try {
      if (!d.aylar.length) d.aylar = await api("GET", "/rapor/makine-is-yuku/aylar");
      if (!d.ay) d.ay = new Date().toLocaleDateString("sv").slice(0, 7);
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
    const x = Number(String(d.miktar).replace(",", "."));
    if (!String(d.miktar).trim() || !Number.isFinite(x)) return null;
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
      const ek = is * oran + (is > 0 ? setup : 0);
      haftalar[hf.hafta] = m.sonra.haftalar[hf.hafta].saat + ek;
      toplam += ek;
    }
    const kap = m.haftalik_kapasite;
    const tasan = kap ? d.sonuc.haftalar.filter((hf) => haftalar[hf.hafta] > kap + 1e-9 && m.sonra.haftalar[hf.hafta].saat <= kap + 1e-9)
      .map((hf) => hf.hafta) : [];
    const setupSayisi = SETUP_ETKIN && bolunur ? Object.values(p.haftalar).filter((s) => s > 0).length : 0;
    return { toplam, doluluk: m.aylik_kapasite ? (toplam / m.aylik_kapasite) * 100 : null, tasan, setupSayisi,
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
    const sinif = v.doluluk === null ? "" : v.doluluk > 100 ? " asim" : v.doluluk >= 85 ? " yakin" : "";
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
      h("td", { class: "sayi-h" }, saatMetni(p.saat)),
      h("td", { class: "sayi-h" }, sayiYaz(p.adet)),
      h("td", { class: "sayi-h" }, ver ? h("span", { class: "etiket-rozet onaylandi" }, yuzdeMetni(ver * 100)) : h("span", { class: "alt-yazi" }, "–")),
      h("td", null, p.alternatifler.length
        ? p.alternatifler.map((a) => h("button", { type: "button", class: "sekme kucuk", disabled: p.saat > 0 ? null : true,
          "data-aktar": a, title: `${p.kod} işini ${a} presine aktar`, onclick: () => isSec(p.kod, a) }, "→ ", a))
        : h("span", { class: "alt-yazi" }, m.makine_turu === "CNC" ? "CNC işi: aktarılamaz" : "Kalıbı başka prese tanımlı değil")));
    });
    return kart(`İşler – ${m.makine_kodu}`,
      "Bir işin “→ pres” düğmesine basın ya da satırı tutup alternatif makinenin kartına sürükleyin. Saat ve adet seçili ayın kapanmış kayıtlarından.",
      tablo(["Referans", "Parça adı", "Saat#", "Adet#", "Senaryoda#", "Aktar"], satirlar, "Bu makineye bağlı iş yok."));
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
        : `= ${saatMetni(oran * p.saat)} saat = ${yuzdeMetni(oran * 100)} = ${sayiYaz(Math.round(oran * p.adet))} adet` +
          (oran > kalan + 1e-9 ? ` · ⚠ en çok ${yuzdeMetni(kalan * 100)} aktarılabilir` : oran <= 0 ? " · ⚠ 0'dan büyük olmalı" : ""));
      ipucu.classList.toggle("kotu", kotu && oran !== null);
      ekleDugme.disabled = kotu || !d.hedef;
      const m = d.hedef && makine(d.hedef);
      const e = !kotu && m ? hedefEtkisi(p, d.hedef, oran) : null;
      etki.replaceChildren(...(e ? [
        h("div", { class: "sim-etki-satir" }, h("b", null, d.hedef), ": ",
          m.sonra.doluluk === null ? `${saatMetni(m.sonra.saat)} sa` : yuzdeMetni(m.sonra.doluluk), " → ",
          m.sonra.doluluk === null ? `${saatMetni(e.toplam)} sa` : dolulukHucre(Math.round(e.doluluk * 10) / 10),
          " · ", h("b", null, d.kaynak), " ", saatMetni(m === makine(d.kaynak) ? 0 : -oran * p.saat), " sa"),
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
        `${d.kaynak} · ${saatMetni(p.saat)} saat · ${sayiYaz(p.adet)} adet · aktarılabilir ${yuzdeMetni(kalan * 100)}`)),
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
      h("td", { class: "sayi-h" }, yuzdeMetni(a.oran * 100)), h("td", { class: "sayi-h" }, sayiYaz(x.adet)),
      h("td", { class: "sayi-h" }, saatMetni(x.saat)),
      SETUP_ETKIN ? h("td", { class: "sayi-h" }, x.setup_saat ? saatMetni(x.setup_saat) : "–") : null,
      h("td", null, h("button", { type: "button", class: "dugme kucuk", "aria-label": `${a.parca} aktarımını sil`, onclick: () => sil(i) }, "Sil"))); });
    if (satirlar.length) satirlar.push(h("tr", { class: "toplam" }, h("td", { colspan: 4 }, h("b", null, "Toplam")),
      h("td", { class: "sayi-h" }, sayiYaz(det.reduce((t, x) => t + x.adet, 0))),
      h("td", { class: "sayi-h" }, h("b", null, saatMetni(d.sonuc.ozet.tasinan_saat))),
      SETUP_ETKIN ? h("td", { class: "sayi-h" }, saatMetni(d.sonuc.ozet.ek_setup_saat)) : null, h("td", null)));
    return kart(`Senaryo (${d.aktarimlar.length} aktarım)`, "Aynı iş + aynı hedef tek satırda toplanır." +
      (SETUP_ETKIN ? " Hedefte setup: iş bölündüğü için eklenen setup." : ""),
      tablo(["Kaynak", "Hedef", "İş", "Pay#", "Adet#", "Üretim saati#", ...(SETUP_ETKIN ? ["Hedefte setup (sa)#"] : []), ""], satirlar,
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
    kok.replaceChildren(
      h("div", { class: "yapiskan-ust" }, cubugu, ozetSerit()),
      h("p", { class: "not sim-yardim" }, d.parca ? `${d.parca} için hedef seçin: yalnız yeşil çerçeveli makineler (işin kalıbının tanımlı olduğu presler). CNC'ye ve kalıbın tanımlı olmadığı prese aktarılamaz.`
        : d.kaynak ? "Aşağıdaki listeden bir iş seçin ya da tutup bir makine kartına sürükleyin." : "Başlamak için işlerini aktarmak istediğiniz makineyi seçin."),
      h("div", { class: "sim-makineler", role: "group", "aria-label": "Makineler" }, d.sonuc.makineler.map(makineKarti)),
      h("div", { class: "sira" }, h("div", { class: "genis" }, isTablosu()), h("div", { class: "dar" }, aktarimPaneli())),
      senaryoListesi(), karsilastirma());
  };

  /* --- uygula: ayrı onay ekranı --- */
  const uygulaEkrani = async () => {
    let plan;
    try { plan = await api("POST", "/rapor/simulasyon/uygula/onizleme", senaryoGovde()); }
    catch (e) { bildir(e.message); return; }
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

  if (d.sonuc && d.sonuc.ay === d.ay) { ciz(); hesapla(); } else yukle();
}

/* ---------- Siparişler ve stok ----------
   Bir sipariş = aynı sipariş no ve müşteriyi taşıyan satırlar (her satır bir parça + adet).
   "Tekrarla": aynı müşteri, parçalar ve adetlerle yeni sipariş; yeni teslim tarihi zorunlu.
   Kaydetmeden önce onay penceresinde parça / adet değiştirilebilir, satır eklenip çıkarılabilir. */
const gunYaz = (s) => (s ? new Date(String(s).slice(0, 10) + "T00:00").toLocaleDateString("tr-TR") : "–");
const bugunIso = () => new Date().toLocaleDateString("sv");

function siparisGruplari(satirlar) {
  const gruplar = new Map();
  for (const s of satirlar) {
    const anahtar = s.siparis_no ? `${s.siparis_no}|${s.musteri_id}` : `id:${s.id}`;
    if (!gruplar.has(anahtar)) gruplar.set(anahtar, { anahtar, no: s.siparis_no, musteri_id: s.musteri_id, musteri: s.musteri_id_ad,
      siparis_tarihi: s.siparis_tarihi, teslim_tarihi: s.teslim_tarihi, satirlar: [] });
    gruplar.get(anahtar).satirlar.push(s);
  }
  return [...gruplar.values()];
}

function yeniSiparisNo(eski, kullanilan) {
  const kok = eski ? eski.replace(/-T\d+$/, "") : `SP-${bugunIso().replaceAll("-", "")}`;
  for (let n = 1; n < 1000; n++) {
    const aday = `${kok.slice(0, 30 - `-T${n}`.length)}-T${n}`;
    if (!kullanilan.has(aday)) return aday;
  }
  return "";
}

function ekranSiparisler(kok) {
  let veri = { satirlar: [], parcalar: [] }, yeniAnahtar = null;

  const yukle = async () => {
    kok.replaceChildren(h("p", { class: "not" }, "Yükleniyor…"));
    try {
      const [satirlar, parcalar] = await Promise.all([api("GET", "/siparis"), api("GET", "/tanimlar/parca")]);
      veri = { satirlar, parcalar };
      ciz();
    } catch (e) { kok.replaceChildren(h("div", { class: "hata-kutu", role: "alert" }, e.message)); }
  };

  const ciz = () => {
    const gruplar = siparisGruplari(veri.satirlar);
    const satirlar = gruplar.map((g) => h("tr", { "data-siparis": g.anahtar, class: g.anahtar === yeniAnahtar ? "yeni-satir" : null },
      h("td", null, h("b", null, g.no || "–")),
      h("td", null, g.musteri),
      h("td", null, g.satirlar.map((s) => h("div", null, h("b", null, s.parca_id_ad), ` × ${sayiYaz(s.miktar)}`))),
      h("td", { class: "sayi-h" }, sayiYaz(g.satirlar.reduce((t, s) => t + s.miktar, 0))),
      h("td", null, gunYaz(g.siparis_tarihi)),
      h("td", null, gunYaz(g.teslim_tarihi)),
      h("td", { class: "sag" }, h("button", { type: "button", class: "dugme kucuk", "data-tekrarla": g.anahtar,
        title: "Aynı müşteri, parça ve adetlerle yeni teslim tarihli sipariş aç", onclick: () => tekrarlaPenceresi(g) }, "Tekrarla"))));
    kok.replaceChildren(
      kart("Siparişler", "Düzenli işler için “Tekrarla”: aynı müşteri, parça ve adetlerle yeni teslim tarihli sipariş açılır; kaydetmeden önce kontrol edip değiştirebilirsin.",
        tablo(["Sipariş no", "Müşteri", "Parçalar", "Toplam adet#", "Sipariş tarihi", "Teslim tarihi", ""], satirlar, "Sipariş yok.")));
    if (yeniAnahtar) {
      const tr = kok.querySelector(`tr[data-siparis="${CSS.escape(yeniAnahtar)}"]`);
      if (tr) tr.scrollIntoView({ block: "center" });
    }
  };

  const tekrarlaPenceresi = (g) => {
    const kullanilan = new Set(veri.satirlar.map((s) => s.siparis_no).filter(Boolean));
    const satirlar = g.satirlar.map((s) => ({ parca_id: s.parca_id, miktar: String(s.miktar) }));
    const no = h("input", { class: "inp", id: "tk-no", maxlength: 30, value: yeniSiparisNo(g.no, kullanilan), autocomplete: "off" });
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
      else if (kullanilan.has(no.value.trim())) l.push(`${no.value.trim()} numaralı sipariş zaten var.`);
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
          ` · toplam ${sayiYaz(toplam)} adet`),
        h("div", null, `Sipariş tarihi: bugün (${gunYaz(bugunIso())}) · Teslim: `, h("b", null, teslim.value ? gunYaz(teslim.value) : "seçilmedi")),
        degisti ? h("div", { class: "alt-yazi" }, `Parça / adet ${g.no || "kaynak"} siparişinden farklı.`) : null,
        l.length ? h("ul", { class: "tk-sorun" }, l.map((x) => h("li", null, x))) : null].filter(Boolean));
      kaydet.disabled = l.length > 0;
    };

    const satirlariCiz = () => {
      govde.replaceChildren(...satirlar.map((s, i) => h("tr", { "data-satir": i },
        h("td", null, h("select", { class: "inp", "aria-label": `${i + 1}. satır parça`,
          onchange: (e) => { s.parca_id = Number(e.target.value) || null; guncelle(); } },
          h("option", { value: "" }, "Parça seç…"),
          veri.parcalar.map((p) => h("option", { value: p.id, selected: p.id === s.parca_id ? true : null }, `${p.kod}${p.ad ? " · " + p.ad : ""}`)))),
        h("td", null, h("input", { class: "inp sag", type: "number", min: 1, step: 1, value: s.miktar, "aria-label": `${i + 1}. satır adet`,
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
        await yukle();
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
          h("thead", null, h("tr", null, h("th", null, "Parça"), h("th", { class: "sayi-h" }, "Adet"), h("th", null, ""))), govde)),
        h("div", null, h("button", { type: "button", class: "dugme kucuk", onclick: () => { satirlar.push({ parca_id: null, miktar: "" }); satirlariCiz(); } }, "+ Parça ekle")),
        ozet,
        hata,
        h("div", { class: "dugmeler" }, h("button", { type: "button", class: "dugme", onclick: kapat }, "Vazgeç"), kaydet)));
    satirlariCiz();
    document.body.append(perde);
    document.addEventListener("keydown", esc);
    teslim.focus();
  };

  yukle();
}

/* ---------- Makine tanımları ---------- */
function ekranMakineTanim(kok) {
  const d = { makineler: [], kaliplar: {}, baglar: [], takili: [], ara: "", panel: null, secili: null, hata: "" };
  const yaz = yazabilir("makine");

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
    const ara = d.ara.toLocaleLowerCase("tr").replace(/[\s\-_.]/g, "");
    const liste = d.makineler.filter((m) => !ara || m.makine_kodu.toLocaleLowerCase("tr").replace(/[\s\-_.]/g, "").includes(ara));
    const araKutu = h("input", { class: "inp ara", type: "search", placeholder: "Makine ara (ör. 170)", value: d.ara,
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
        h("button", { type: "button", class: "dugme kucuk tehlike", onclick: () => { d.panel = "sil"; d.secili = m.id; d.hata = ""; ciz(); } }, "Sil")) : null)));

    kok.replaceChildren(
      h("div", { class: "arac-cubugu" },
        h("div", { class: "aciklama" }, yaz ? "Makine ekleyebilir, düzenleyebilir ve silebilirsin. Üzerinde iş kaydı olan makine silinemez."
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
  };

  const bakimMetni = (m) => {
    if (!m.son_bakim_tarihi || !m.bakim_periyodu_gun) return h("span", { class: "alt-yazi" }, "Tanımlı değil");
    const sonraki = tarihOku(m.son_bakim_tarihi);
    sonraki.setDate(sonraki.getDate() + m.bakim_periyodu_gun);
    const kalan = Math.round((sonraki - new Date(new Date().toDateString())) / 86400000);
    return h("div", null, sonraki.toLocaleDateString("tr-TR"),
      h("div", { class: `alt-yazi ${kalan < 0 ? "gecikti" : kalan <= 7 ? "yakin" : ""}` },
        kalan < 0 ? `${-kalan} gün gecikti` : `${kalan} gün kaldı · her ${m.bakim_periyodu_gun} günde`));
  };

  // Takılı kalıp: bir kalıp aynı anda tek makineye takılı. Başka prese takılırsa öncekinden düşer;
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
      bildir(m ? `${r.kalip} kalıbı ${m.makine_kodu} presine takıldı${once && once.pres !== m.makine_kodu ? `; ${once.pres} presinden söküldü` : ""}.`
        : `${eski.kalip} kalıbı ${eski.pres} presinden söküldü.`);
    } catch (e) { bildir(e.message); }
    await yukle();
  };

  const cokluDegistir = async (m) => {
    try {
      await api("PUT", `/tanimlar/makine/${m.id}/tek-acik-is`, { tek_acik_is: !m.tek_acik_is });
      m.tek_acik_is = m.tek_acik_is ? 0 : 1;
      bildir(`${m.makine_kodu}: ${m.tek_acik_is ? "aynı anda tek işçi" : "birden fazla işçi aynı anda çalışabilir"}.`);
      ciz();
    } catch (e) { bildir(e.message); }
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
    const sonBakim = h("input", { class: "inp", name: "son_bakim_tarihi", type: "date", value: m.son_bakim_tarihi || "" });
    const periyot = h("input", { class: "inp", name: "bakim_periyodu_gun", type: "number", min: 1, value: m.bakim_periyodu_gun ?? "" });
    const kapasite = h("input", { class: "inp", name: "kapasite", type: "number", min: 1, value: m.kapasite ?? "" });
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

    const form = h("form", {
      onsubmit: async (ev) => {
        ev.preventDefault();
        const veri = {
          pres_turu: f.tur === "PRES" ? presTuru.value.trim() || null : null,
          cnc_turu: f.tur === "CNC" ? cncTuru.value.trim() || null : null,
          tonaj: f.tur === "PRES" ? sayi(tonaj) : null,
          son_bakim_tarihi: sonBakim.value || null,
          bakim_periyodu_gun: sayi(periyot),
          kapasite: sayi(kapasite),
          tek_acik_is: !f.coklu,
        };
        if (yeni) Object.assign(veri, { makine_kodu: kod.value.trim(), makine_turu: f.tur });
        const eksik = (yeni && !veri.makine_kodu) ? "Makine kodunu yaz."
          : (f.tur === "PRES" && !veri.pres_turu) ? "Pres türünü yaz."
          : (f.tur === "PRES" && !veri.tonaj) ? "Tonajı yaz."
          : (f.tur === "CNC" && !veri.cnc_turu) ? "CNC türünü yaz." : "";
        if (eksik) { hataKutu.textContent = eksik; hataKutu.hidden = false; return; }
        kaydet.disabled = true;
        try {
          const sonuc = yeni ? await api("POST", "/tanimlar/makine", veri) : await api("PUT", `/tanimlar/makine/${m.id}`, veri);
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
        } catch (e) { hataKutu.textContent = e.message; hataKutu.hidden = false; }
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

/* ---------- başlangıç ---------- */
function basla() { girisEkrani(); }
if (kopru()) basla();
else window.addEventListener("pywebviewready", basla, { once: true });
