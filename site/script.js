/*
 * Le site (index.html et rejoindre.html) : la langue (qu'il passe aussi au
 * film et aux profils), l'en-tête, l'écran du film (le ciel animé en attendant
 * la vidéo, puis la vidéo si config.js en déclare une), et le formulaire qui
 * appelle `POST /inscription` du backend (bering/routers/inscription.py).
 *
 * La langue voyage dans l'adresse (`?lang=nl`), jamais dans un cookie ni dans
 * le stockage local : le site ne dépose rien chez le visiteur.
 */
(function () {
  "use strict";

  var CONFIG = window.BERING_CONFIG || {};
  var I18N = window.BERING_I18N || {};
  var MSG = window.BERING_MSG || {};
  var LANGUES = ["fr", "nl", "en"];
  var langue = "fr";

  // ── La langue ────────────────────────────────────────────────────────────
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

  function traduire(cle) {
    return langue === "fr" ? null : (I18N[langue] || {})[cle];
  }

  function appliquer(l) {
    langue = l;
    document.documentElement.lang = l;
    document.querySelectorAll("[data-t]").forEach(function (el) {
      if (el.dataset.fr === undefined) el.dataset.fr = el.textContent;
      el.textContent = traduire(el.dataset.t) || el.dataset.fr;
    });
    document.querySelectorAll("[data-t-html]").forEach(function (el) {
      if (el.dataset.frHtml === undefined) el.dataset.frHtml = el.innerHTML;
      // Le dictionnaire est le nôtre (i18n.js) : jamais un texte venu d'ailleurs.
      el.innerHTML = traduire(el.dataset.tHtml) || el.dataset.frHtml;
    });
    document.querySelectorAll("[data-t-aria]").forEach(function (el) {
      if (el.dataset.frAria === undefined) el.dataset.frAria = el.getAttribute("aria-label") || "";
      el.setAttribute("aria-label", traduire(el.dataset.tAria) || el.dataset.frAria);
    });
    document.querySelectorAll(".langs button").forEach(function (b) {
      b.setAttribute("aria-pressed", String(b.dataset.lang === l));
    });
    // Les liens vers les autres pages gardent la langue (ancre comprise).
    var suffixe = l === "fr" ? "" : "?lang=" + l;
    document.querySelectorAll('a[href^="confidentialite.html"], a[href^="rejoindre.html"], a[data-accueil]').forEach(function (a) {
      if (a.dataset.cible === undefined) a.dataset.cible = a.getAttribute("href");
      var morceaux = a.dataset.cible.split("#");
      a.href = morceaux[0] + suffixe + (morceaux[1] ? "#" + morceaux[1] : "");
    });
    var radio = document.querySelector('input[name="langue"][value="' + l + '"]');
    if (radio && !radio.form.dataset.langueChoisie) radio.checked = true;
    var url = new URL(location.href);
    if (l === "fr") url.searchParams.delete("lang"); else url.searchParams.set("lang", l);
    history.replaceState(null, "", url);
    if (window.BeringFilm) window.BeringFilm.jouer(l);
    if (window.BeringProfils) window.BeringProfils.langue(l);
  }

  function msg(cle) {
    return (MSG[langue] || MSG.fr)[cle] || MSG.fr[cle];
  }

  // ── L'en-tête : un trait dessous dès qu'on quitte le haut de page ────────
  var entete = document.querySelector(".top");
  var attente = false;
  function surDefilement() {
    if (attente || entete.classList.contains("defile") && document.body.classList.contains("page-texte")) return;
    attente = true;
    requestAnimationFrame(function () {
      entete.classList.toggle("defile", scrollY > 24);
      attente = false;
    });
  }

  // ── Le ciel de l'écran : les membres, et des liens qui s'allument ───────
  function ciel() {
    var toile = document.querySelector(".ecran-ciel");
    if (!toile || !toile.getContext) return;
    var ctx = toile.getContext("2d");
    var calme = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    var points = [], liens = [], l = 0, h = 0, dernier = 0, prochainLien = 0, vu = true;

    function dimensionner() {
      var r = Math.min(window.devicePixelRatio || 1, 2);
      l = toile.clientWidth; h = toile.clientHeight;
      toile.width = l * r; toile.height = h * r;
      ctx.setTransform(r, 0, 0, r, 0, 0);
      var n = Math.round(Math.min(90, (l * h) / 16000));
      points = [];
      for (var i = 0; i < n; i++) {
        points.push({ x: Math.random() * l, y: Math.random() * h, r: Math.random() * 1.3 + .5,
                      p: Math.random() * Math.PI * 2, v: Math.random() * .8 + .4 });
      }
    }
    function nouveauLien(t) {
      for (var essai = 0; essai < 20; essai++) {
        var a = points[Math.floor(Math.random() * points.length)];
        var b = points[Math.floor(Math.random() * points.length)];
        var d = Math.hypot(a.x - b.x, a.y - b.y);
        if (a !== b && d > 120 && d < 420) return liens.push({ a: a, b: b, t0: t });
      }
    }
    function dessiner(t) {
      ctx.clearRect(0, 0, l, h);
      points.forEach(function (p) {
        var lum = calme ? .5 : .35 + .35 * Math.sin(p.p + t / 1000 * p.v);
        ctx.fillStyle = "rgba(240,234,224," + lum.toFixed(3) + ")";
        ctx.beginPath(); ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2); ctx.fill();
      });
      liens = liens.filter(function (k) {
        var age = (t - k.t0) / 1000;
        if (age > 3.4) return false;
        var trace = Math.min(1, age / 1.2), alpha = age < 1.9 ? 1 : 1 - (age - 1.9) / 1.5;
        var mx = (k.a.x + k.b.x) / 2, my = (k.a.y + k.b.y) / 2 - Math.hypot(k.a.x - k.b.x, k.a.y - k.b.y) * .28;
        // De l'indigo (celle qui cherche) à l'orange (celle qui aide).
        var degrade = ctx.createLinearGradient(k.a.x, k.a.y, k.b.x, k.b.y);
        degrade.addColorStop(0, "rgba(91,92,246," + (.9 * alpha).toFixed(3) + ")");
        degrade.addColorStop(1, "rgba(255,107,61," + (.9 * alpha).toFixed(3) + ")");
        ctx.strokeStyle = degrade;
        ctx.lineWidth = 1.4;
        ctx.beginPath();
        for (var s = 0; s <= 24 * trace; s++) {
          var u = s / 24, x = (1 - u) * (1 - u) * k.a.x + 2 * (1 - u) * u * mx + u * u * k.b.x;
          var y = (1 - u) * (1 - u) * k.a.y + 2 * (1 - u) * u * my + u * u * k.b.y;
          if (s === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
        }
        ctx.stroke();
        [k.a, k.b].forEach(function (p, i) {
          if (i === 1 && trace < 1) return;
          ctx.fillStyle = (i ? "rgba(255,107,61," : "rgba(124,125,255,") + alpha.toFixed(3) + ")";
          ctx.beginPath(); ctx.arc(p.x, p.y, 2.6, 0, Math.PI * 2); ctx.fill();
        });
        return true;
      });
    }
    function tic(t) {
      requestAnimationFrame(tic);
      if (!vu || document.hidden || t - dernier < 33) return;   // ~30 images/s, et rien hors champ
      dernier = t;
      if (t > prochainLien) { nouveauLien(t); prochainLien = t + 1400 + Math.random() * 1400; }
      dessiner(t);
    }
    dimensionner();
    window.addEventListener("resize", dimensionner);
    if (calme) return dessiner(0);
    if ("IntersectionObserver" in window) {
      new IntersectionObserver(function (e) { vu = e[0].isIntersecting; }).observe(toile);
    }
    requestAnimationFrame(tic);
  }

  // ── L'écran du film ─────────────────────────────────────────────────────
  // Sans vidéo déclarée (config.js → video) : le ciel et « Bientôt ». Avec :
  // le bouton lance la vidéo, chargée seulement à ce moment-là.
  function ecran() {
    var cadre = document.querySelector(".ecran");
    if (!cadre) return;
    var v = cadre.querySelector(".ecran-video");
    var bouton = cadre.querySelector(".ecran-play");
    var calme = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (calme || !("IntersectionObserver" in window)) cadre.classList.add("vu");
    else {
      new IntersectionObserver(function (e, obs) {
        if (e[0].isIntersecting) { cadre.classList.add("vu"); obs.disconnect(); }
      }, { threshold: 0.2 }).observe(cadre);
    }
    var src = String(CONFIG.video || "").trim();
    if (!src) return;
    cadre.dataset.etat = "pret";
    bouton.disabled = false;
    if (CONFIG.affiche) { v.poster = CONFIG.affiche; v.hidden = false; }   // l'affiche couvre le ciel
    bouton.addEventListener("click", function () {
      if (!v.src) v.src = src;
      v.hidden = false;
      v.controls = true;
      cadre.dataset.etat = "lecture";
      v.play().catch(function () {});
    });
  }

  // ── Le formulaire ───────────────────────────────────────────────────────
  var EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

  function formulaire() {
    var form = document.getElementById("formulaire");
    if (!form) return;                      // il vit sur rejoindre.html
    var erreur = form.querySelector(".erreur");
    var bouton = form.querySelector('button[type="submit"]');
    var merci = document.getElementById("merci");

    // « Tout accepter » coche tous les accords ; tout coché, il les décoche.
    var tout = document.getElementById("tout-accepter");
    var cases = form.querySelectorAll('input[name="accord"]');
    function toutCoche() {
      return Array.prototype.every.call(cases, function (c) { return c.checked; });
    }
    function suivre() { tout.setAttribute("aria-pressed", String(toutCoche())); }
    tout.addEventListener("click", function () {
      var cocher = !toutCoche();
      cases.forEach(function (c) { c.checked = cocher; c.removeAttribute("aria-invalid"); });
      suivre();
    });
    cases.forEach(function (c) { c.addEventListener("change", suivre); });

    form.querySelectorAll('input[name="langue"]').forEach(function (r) {
      r.addEventListener("change", function () { form.dataset.langueChoisie = "1"; });
    });

    function signaler(cle, champ) {
      form.querySelectorAll("[aria-invalid]").forEach(function (c) { c.removeAttribute("aria-invalid"); });
      erreur.textContent = msg(cle);
      erreur.hidden = false;
      if (champ) { champ.setAttribute("aria-invalid", "true"); champ.focus(); }
    }

    form.addEventListener("submit", async function (e) {
      e.preventDefault();
      erreur.hidden = true;
      var f = form.elements;
      var prenom = f.prenom.value.trim(), email = f.email.value.trim(), tel = f.telephone.value.trim();
      var accords = {};
      form.querySelectorAll('input[name="accord"]').forEach(function (c) { accords[c.value] = c.checked; });

      if (!prenom) return signaler("prenom", f.prenom);
      if (!EMAIL.test(email)) return signaler("email", f.email);
      if (tel.replace(/\D/g, "").length < 9) return signaler("tel", f.telephone);
      var manque = form.querySelector('input[name="accord"][required]:not(:checked)');
      if (manque) return signaler("accords", manque);

      bouton.disabled = true;
      var texteBouton = bouton.textContent;
      bouton.textContent = msg("envoi");
      var arret = new AbortController();
      var minuterie = setTimeout(function () { arret.abort(); }, 15000);
      try {
        var r = await fetch((CONFIG.api || "") + "/inscription", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          signal: arret.signal,
          body: JSON.stringify({
            prenom: prenom, nom: f.nom.value.trim(), email: email, telephone: tel,
            langue: form.querySelector('input[name="langue"]:checked').value,
            accords: accords, version_accords: CONFIG.versionAccords || "v1",
            site_web: f.site_web.value
          })
        });
        if (r.status === 429) return signaler("plafond");
        if (r.status === 422) {
          var detail = JSON.stringify((await r.json().catch(function () { return {}; })).detail || "");
          if (detail.indexOf("telephone") >= 0) return signaler("tel", f.telephone);
          if (detail.indexOf("email") >= 0) return signaler("email", f.email);
          if (detail.indexOf("accords") >= 0) return signaler("accords");
          return signaler("serveur");
        }
        if (!r.ok) return signaler("serveur");
        var donnees = await r.json();
        remercier(prenom, donnees.whatsapp);
      } catch (err) {
        signaler("reseau");
      } finally {
        clearTimeout(minuterie);
        bouton.disabled = false;
        bouton.textContent = texteBouton;
      }
    });

    function remercier(prenom, lien) {
      merci.querySelector(".merci-titre").textContent = msg("merci").replace("{prenom}", prenom);
      var wa = document.getElementById("ouvrir-wa");
      var avecLien = /^https:\/\/wa\.me\/\d+/.test(lien || "");
      if (avecLien) wa.href = lien;
      wa.hidden = !avecLien;
      merci.querySelector(".merci-lien").hidden = !avecLien;
      merci.querySelector(".merci-sans").hidden = avecLien;
      form.hidden = true;
      merci.hidden = false;
      // Sur téléphone, « Et ensuite ? » n'apparaît qu'à ce moment-là (CSS).
      form.parentNode.classList.add("envoye");
      merci.focus();
      merci.scrollIntoView({ block: "center", behavior: "smooth" });
    }
  }

  // ── Les étapes sur iPad et téléphone : un carrousel, et ses numéros ──────────────
  // Les numéros des étapes à l'écran s'allument ; un numéro touché fait glisser
  // jusqu'à son étape. Sur ordi, les quatre sont visibles et les numéros cachés (CSS).
  function etapes() {
    var liste = document.querySelector(".etapes-4");
    var points = document.querySelectorAll(".etapes-points span");
    if (!liste || !points.length) return;
    var cartes = liste.children;
    // Allumés : les numéros des étapes dont le milieu est à l'écran (deux sur
    // iPad, une sur téléphone).
    function actif() {
      var cadre = liste.getBoundingClientRect();
      for (var k = 0; k < cartes.length; k++) {
        var r = cartes[k].getBoundingClientRect(), milieu = (r.left + r.right) / 2;
        points[k].classList.toggle("actif", milieu > cadre.left && milieu < cadre.right);
      }
    }
    points.forEach(function (p, k) {
      p.addEventListener("click", function () {
        liste.scrollTo({ left: cartes[k].offsetLeft - liste.firstElementChild.offsetLeft, behavior: "smooth" });
      });
    });
    liste.addEventListener("scroll", actif, { passive: true });
    actif();
  }

  // ── Démarrage ───────────────────────────────────────────────────────────
  document.querySelectorAll(".langs button").forEach(function (b) {
    b.addEventListener("click", function () { appliquer(b.dataset.lang); });
  });
  window.addEventListener("scroll", surDefilement, { passive: true });
  surDefilement();
  ciel();
  ecran();
  formulaire();
  etapes();
  appliquer(langueDeDepart());
})();
