/*
 * Le film du haut de page : deux conversations WhatsApp, et le fil entre elles.
 * À gauche, Camille demande ; BeRing lui propose quelqu'un sans le nommer ; elle
 * dit oui. À droite, Sophie reçoit à son tour un aperçu anonyme, et dit oui.
 * Le fil du milieu suit le message (Camille → BeRing → Camille → Sophie) et
 * s'allume d'un bout à l'autre au double oui. Ce n'est pas une vidéo : la scène
 * est jouée par le navigateur, nette à toutes les tailles, traduite, légère.
 *
 * Le temps ne court que si la scène est visible (onglet ouvert, haut de page à
 * l'écran) ; une nouvelle langue relance le film. Avec « réduire les
 * animations », la scène finale s'affiche, immobile.
 *
 * `window.BeringFilm.jouer(langue)` : appelé par script.js au chargement et à
 * chaque changement de langue. Les textes : `BERING_FILM` dans i18n.js.
 */
(function () {
  "use strict";

  var scene = document.querySelector(".scene");
  if (!scene) return;
  var A = scene.querySelector(".phone-a");
  var B = scene.querySelector(".phone-b");
  var fin = scene.querySelector(".film-fin");
  var etapes = scene.querySelectorAll(".film-etapes li");
  var calme = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var S = {};                       // les textes de la langue jouée

  // ── L'horloge : elle s'arrête quand le film n'est pas vu ────────────────
  var visible = true, onglet = !document.hidden, generation = 0;
  function enMarche() { return visible && onglet; }
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(function (e) { visible = e[0].isIntersecting; }, { threshold: 0.15 })
      .observe(scene);
  }
  document.addEventListener("visibilitychange", function () { onglet = !document.hidden; });

  function Arret() {}
  function attendre(ms, gen) {
    return new Promise(function (resoudre, rejeter) {
      var reste = ms, avant = performance.now();
      (function tic(t) {
        if (gen !== generation) return rejeter(new Arret());
        if (enMarche()) reste -= t - avant;
        avant = t;
        if (reste <= 0) return resoudre();
        requestAnimationFrame(tic);
      })(avant);
    });
  }
  // Une image : rend le temps écoulé depuis la précédente (zéro si le film est en pause).
  function image(gen) {
    return new Promise(function (resoudre, rejeter) {
      var avant = performance.now();
      requestAnimationFrame(function (t) {
        if (gen !== generation) return rejeter(new Arret());
        resoudre(enMarche() ? t - avant : 0);
      });
    });
  }

  // ── Ce qu'on fait dans un téléphone ────────────────────────────────────
  function fil(tel) { return tel.querySelector(".ph-fil"); }
  function heure() {
    var d = new Date();
    return ("0" + d.getHours()).slice(-2) + ":" + ("0" + d.getMinutes()).slice(-2);
  }
  function defiler(tel) {
    var corps = tel.querySelector(".ph-corps");
    corps.scrollTo({ top: corps.scrollHeight, behavior: calme ? "auto" : "smooth" });
  }
  function ajouter(tel, el) { fil(tel).appendChild(el); defiler(tel); return el; }
  function el(balise, classe, texte) {
    var n = document.createElement(balise);
    if (classe) n.className = classe;
    if (texte !== undefined) n.textContent = texte;
    return n;
  }

  // Qui a parlé en dernier dans ce fil : la bulle suivante n'a sa pointe que
  // si l'on change d'interlocuteur (ou après une date), comme dans WhatsApp.
  function dernierSens(tel) {
    var d = fil(tel).lastElementChild;
    if (!d || d.classList.contains("sep")) return null;
    return d.classList.contains("envoye") ? "envoye" : "recu";
  }
  function bulleSeule(tel, texte, sens, h) {
    var b = el("div", "b " + sens, texte);
    if (dernierSens(tel) !== sens) b.classList.add("queue");
    b.appendChild(el("span", "h", h || heure()));
    return b;
  }
  function bulle(tel, texte, sens, h) { return ajouter(tel, bulleSeule(tel, texte, sens, h)); }

  // Un message de BeRing suivi de ses boutons de réponse.
  function groupe(tel, texte, libelles) {
    var g = el("div", "groupe");
    var b = bulleSeule(tel, texte, "recu");
    var boutons = el("div", "boutons");
    libelles.forEach(function (l) { boutons.appendChild(el("span", "", l)); });
    g.appendChild(b);
    g.appendChild(boutons);
    return ajouter(tel, g);
  }
  function separateur(tel, texte) { return ajouter(tel, el("div", "sep", texte)); }

  // La fiche de l'autre, comme un contact partagé.
  function contact(tel, nom, role, cote) {
    var c = el("div", "contact");
    var haut = el("div", "contact-haut");
    var ini = el("span", "ini ini-" + cote, nom.split(" ").map(function (m) { return m[0]; }).join(""));
    var qui = el("div", "contact-qui");
    qui.appendChild(el("b", "", nom));
    qui.appendChild(el("small", "", role));
    haut.appendChild(ini);
    haut.appendChild(qui);
    c.appendChild(haut);
    c.appendChild(el("span", "contact-action", S.ecrire));
    return ajouter(tel, c);
  }

  function etat(tel, ecrit) {
    var e = tel.querySelector(".ph-etat");
    e.textContent = ecrit ? S.ecrit : S.enligne;
    e.classList.toggle("ecrit", ecrit);
  }
  // BeRing écrit : WhatsApp le dit dans l'en-tête de la conversation.
  async function ecrit(tel, ms, gen) {
    etat(tel, true);
    try { await attendre(ms, gen); } finally { etat(tel, false); }
  }

  // La frappe suit le temps écoulé, pas le nombre d'images : un appareil lent
  // (ou un onglet ralenti) tape aussi vite, par paquets de lettres.
  async function taper(tel, texte, gen) {
    var champ = tel.querySelector(".ph-tape"), ecoule = 0, n = 0;
    while (n < texte.length) {
      ecoule += await image(gen);
      n = Math.min(texte.length, Math.floor(ecoule / 34));
      champ.textContent = texte.slice(0, Math.max(1, n));
    }
    await attendre(380, gen);
    champ.textContent = "";
    bulle(tel, texte, "envoye");
  }
  async function toucher(g, i, gen) {
    var boutons = g.querySelector(".boutons");
    var bouton = boutons.children[i];
    bouton.classList.add("touche");
    await attendre(420, gen);
    boutons.classList.add("fait");
    bulle(g.closest(".phone"), bouton.textContent, "envoye");
  }

  function phase(p) { scene.dataset.phase = p; }
  function voirB(oui) { scene.classList.toggle("voir-b", oui); }   // petits écrans : qui est devant
  function etape(n) {
    etapes.forEach(function (li) { li.classList.toggle("actif", +li.dataset.etape === n); });
  }
  function remettre() {
    [A, B].forEach(function (tel) {
      fil(tel).innerHTML = "";
      tel.querySelector(".ph-tape").textContent = "";
      etat(tel, false);
    });
    voirB(false);
    phase("");
    etape(0);
    fin.classList.remove("vue");
  }

  // Ce que chaque conversation montre déjà quand le film commence.
  function decor() {
    separateur(A, S.hier);
    bulle(A, S.accueil_a, "recu", "18:42");
    separateur(B, S.lundi);
    bulle(B, S.accueil_b, "recu", "11:05");
  }

  // ── Le script ──────────────────────────────────────────────────────────
  async function film(gen) {
    remettre();
    decor();
    await attendre(900, gen);

    // 1. Camille demande ; sa demande part vers BeRing.
    etape(1);
    phase("demande");
    await taper(A, S.demande1, gen);
    await attendre(250, gen);
    await taper(A, S.demande2, gen);
    await attendre(450, gen);
    phase("recherche");
    await ecrit(A, 1300, gen);
    bulle(A, S.recherche, "recu");
    await attendre(1500, gen);

    // 2. Le lendemain, une proposition anonyme ; Camille dit oui.
    etape(2);
    separateur(A, S.aujourdhui);
    await attendre(600, gen);
    phase("vers-a");
    await ecrit(A, 1200, gen);
    bulle(A, S.proposition_a, "recu");
    await attendre(350, gen);
    var choixA = groupe(A, S.profil_a, [S.a_oui, S.a_non]);
    await attendre(3000, gen);
    await toucher(choixA, 0, gen);
    phase("a-oui");
    await attendre(500, gen);
    await ecrit(A, 900, gen);
    bulle(A, S.a_accepte, "recu");
    await attendre(1200, gen);

    // 3. À Sophie, sans nommer Camille ; Sophie dit oui.
    voirB(true);
    phase("vers-b");
    await attendre(900, gen);
    separateur(B, S.aujourdhui);
    await ecrit(B, 1100, gen);
    bulle(B, S.proposition_b, "recu");
    await attendre(300, gen);
    var choixB = groupe(B, S.profil_b, [S.b_oui, S.b_non]);
    await attendre(2900, gen);
    etape(3);
    await toucher(choixB, 0, gen);
    await attendre(500, gen);

    // Le double oui : le fil s'allume, chacun reçoit la fiche de l'autre.
    phase("relie");
    await Promise.all([ecrit(A, 900, gen), ecrit(B, 900, gen)]);
    bulle(A, S.presentation, "recu");
    bulle(B, S.presentation, "recu");
    await attendre(450, gen);
    contact(A, "Sophie Lambert", S.contact_b, "b");
    contact(B, "Camille Durand", S.contact_a, "a");
    await attendre(300, gen);
    bulle(A, S.suite, "recu");
    bulle(B, S.suite, "recu");
    fin.textContent = S.fin;
    fin.classList.add("vue");
    await attendre(1700, gen);
    voirB(false);
    await attendre(600, gen);
    await taper(A, S.merci_a, gen);
    await attendre(4500, gen);
  }

  // La scène finale, immobile (« réduire les animations »).
  function tableau() {
    remettre();
    decor();
    bulle(A, S.demande1, "envoye");
    bulle(A, S.demande2, "envoye");
    separateur(A, S.aujourdhui);
    bulle(A, S.presentation, "recu");
    contact(A, "Sophie Lambert", S.contact_b, "b");
    bulle(A, S.merci_a, "envoye");
    separateur(B, S.aujourdhui);
    bulle(B, S.proposition_b, "recu");
    bulle(B, S.b_oui, "envoye");
    bulle(B, S.presentation, "recu");
    contact(B, "Camille Durand", S.contact_a, "a");
    phase("relie");
    etape(3);
    fin.textContent = S.fin;
    fin.classList.add("vue");
  }

  async function boucle(gen) {
    try {
      while (gen === generation) await film(gen);
    } catch (e) {
      if (!(e instanceof Arret)) throw e;
    }
  }

  window.BeringFilm = {
    jouer: function (langue) {
      S = (window.BERING_FILM || {})[langue] || window.BERING_FILM.fr;
      generation += 1;
      if (calme) return tableau();
      boucle(generation);
    }
  };
})();
