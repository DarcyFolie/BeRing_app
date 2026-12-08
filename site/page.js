/*
 * Les pages de texte (confidentialite.html) : chaque langue y est un <article>
 * complet ; on montre celui de `?lang=` et l'on garde la langue dans les liens
 * vers l'accueil. Comme sur l'accueil, rien n'est déposé chez le visiteur.
 */
(function () {
  "use strict";

  var CONFIG = window.BERING_CONFIG || {};
  var LANGUES = ["fr", "nl", "en"];

  function langueDeDepart() {
    var demandee = new URLSearchParams(location.search).get("lang");
    if (LANGUES.indexOf(demandee) >= 0) return demandee;
    var liste = navigator.languages || [navigator.language || "fr"];
    for (var i = 0; i < liste.length; i++) {
      var l = String(liste[i]).slice(0, 2).toLowerCase();
      if (LANGUES.indexOf(l) >= 0) return l;
    }
    return "fr";
  }

  function appliquer(l) {
    var article = document.querySelector('article[data-langue="' + l + '"]');
    if (!article) return;
    document.querySelectorAll("article[data-langue]").forEach(function (a) { a.hidden = a !== article; });
    document.documentElement.lang = l;
    document.title = article.querySelector("h1").textContent + " — BeRing";
    document.querySelectorAll(".langs button").forEach(function (b) {
      b.setAttribute("aria-pressed", String(b.dataset.lang === l));
    });
    document.querySelectorAll("[data-accueil]").forEach(function (a) {
      a.href = "index.html" + (l === "fr" ? "" : "?lang=" + l);
    });
    var url = new URL(location.href);
    if (l === "fr") url.searchParams.delete("lang"); else url.searchParams.set("lang", l);
    history.replaceState(null, "", url);
  }

  // L'adresse de contact vient de config.js ; sans elle, le repère « à compléter » reste.
  var mail = String(CONFIG.contact || "").trim();
  if (/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(mail)) {
    document.querySelectorAll("[data-contact]").forEach(function (a) {
      a.href = "mailto:" + mail;
      a.textContent = mail;
    });
  }

  document.querySelectorAll(".langs button").forEach(function (b) {
    b.addEventListener("click", function () { appliquer(b.dataset.lang); window.scrollTo(0, 0); });
  });
  appliquer(langueDeDepart());
})();
