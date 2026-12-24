(function () {
  var form = document.getElementById("kayit");
  if (!form) return;

  // Toplam duruş canlı (sadece "işi kapat" ekranında)
  var girisler = form.querySelectorAll(".durus-giris");
  var toplam = document.getElementById("toplam");
  function topla() {
    var t = 0;
    for (var i = 0; i < girisler.length; i++) {
      var v = parseInt(girisler[i].value, 10);
      if (v > 0) t += v;
    }
    toplam.value = t;
    toplam.textContent = t;
  }
  if (toplam) {
    for (var i = 0; i < girisler.length; i++) girisler[i].addEventListener("input", topla);
    topla();
  }

  // Makine / parça arama: yazdıkça kutucuklar süzülür; büyük/küçük harf, boşluk, tire, nokta önemsizdir
  function sade(s) { return (s || "").toLocaleLowerCase("tr").replace(/[\s\-_.]/g, ""); }
  Array.prototype.forEach.call(form.querySelectorAll(".secici-ara"), function (ara) {
    var liste = document.getElementById(ara.getAttribute("data-liste"));
    var yok = document.getElementById(ara.getAttribute("data-yok"));
    var kutular = Array.prototype.slice.call(liste.querySelectorAll(".makine"));
    function suz() {
      var q = sade(ara.value);
      var gorunen = kutular.filter(function (k) {
        var kod = sade(k.getAttribute("data-kod"));
        return !q || kod.indexOf(q) > -1;
      });
      if (q && gorunen.length === 1) gorunen[0].querySelector("input").checked = true;  // tek eşleşme: seç
      kutular.forEach(function (k) {  // seçili kutu aramada eşleşmese de görünür kalır
        k.hidden = gorunen.indexOf(k) < 0 && !k.querySelector("input").checked;
      });
      yok.hidden = gorunen.length > 0;
    }
    ara.addEventListener("input", suz);
    ara.addEventListener("keydown", function (e) {
      if (e.key !== "Enter") return;
      e.preventDefault(); suz();
      var sonraki = alanlar.filter(function (a) {  // aramadan sonraki ilk alan (parça → adet), yoksa düğme
        return ara.compareDocumentPosition(a) & Node.DOCUMENT_POSITION_FOLLOWING;
      })[0] || form.querySelector("button[type=submit]");
      sonraki.focus();
    });
    var secili = liste.querySelector("input:checked");
    if (secili) secili.closest(".makine").scrollIntoView({block: "nearest"});
  });

  // Enter bir sonraki alana geçer; son alanda gönderir
  var alanlar = Array.prototype.slice.call(
    form.querySelectorAll("input:not([type=hidden]):not([type=radio]):not([type=search]), select"));
  form.addEventListener("keydown", function (e) {
    if (e.key !== "Enter" || e.target.tagName === "BUTTON") return;
    var i = alanlar.indexOf(e.target);
    if (i > -1 && i < alanlar.length - 1) {
      e.preventDefault();
      alanlar[i + 1].focus();
      if (alanlar[i + 1].select) alanlar[i + 1].select();
    }
  });

  // Makine ("İşe başla") ya da parça ("İşi kapat") seçilmeden gönderme; ikinci tıklamayı engelle
  var zorunlu = [["makine_kodu", "Makine seç.", "makine_ara"], ["parca_kodu", "Parça seç.", "parca_ara"]];
  form.addEventListener("submit", function (e) {
    var eksik = zorunlu.filter(function (z) {
      return form.querySelector("input[name=" + z[0] + "]") && !form.querySelector("input[name=" + z[0] + "]:checked");
    })[0];
    if (eksik) {
      e.preventDefault();
      var kutu = document.getElementById("istemci-hata");
      if (!kutu) {
        kutu = document.createElement("p");
        kutu.id = "istemci-hata";
        kutu.className = "hata kutu";
        kutu.setAttribute("role", "alert");
        form.parentNode.insertBefore(kutu, form);
      }
      kutu.textContent = eksik[1];
      document.getElementById(eksik[2]).focus();
      return;
    }
    var btn = form.querySelector("button[type=submit]");
    btn.disabled = true;
    btn.textContent = "Gönderiliyor";
    // Ağ kesik/yavaşsa düğme sonsuza dek kilitli kalmasın: bir süre sonra yeniden basılabilir.
    // Sunucu tekrarı tanır (aynı makinede ikinci "Başla", kapanmış işe ikinci "Kapat" kayıt açmaz).
    clearTimeout(btnZaman);
    btnZaman = setTimeout(function () { btn.disabled = false; btn.textContent = "Tekrar gönder"; }, 15000);
  });

  // Hata sayfasından "Geri" ile dönülünce tarayıcı sayfayı kilitli düğmeyle geri getirir: düğmeyi aç
  var btnZaman = null;
  var btnIlk = (form.querySelector("button[type=submit]") || {}).textContent;
  window.addEventListener("pageshow", function () {
    var btn = form.querySelector("button[type=submit]");
    if (!btn) return;
    clearTimeout(btnZaman);
    btn.disabled = false;
    btn.textContent = btnIlk;
  });
})();
