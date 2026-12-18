/*
 * Le film du haut de page : deux conversations WhatsApp, et le fil entre elles.
 * À gauche, celui qui cherche décrit son problème ; BeRing lui propose quelqu'un
 * sans le nommer ; il dit oui. À droite, le téléphone de celui qui peut aider
 * est en veille (écran assombri, l'heure se devine) : il s'allume quand BeRing
 * lui écrit (la notification sur l'écran verrouillé), s'ouvre sur la proposition anonyme, et il dit oui.
 * Le fil du milieu suit le message et s'allume d'un bout à l'autre au double
 * oui. Ce n'est pas une vidéo : la scène est jouée par le navigateur, nette à
 * toutes les tailles, traduite, légère.
 *
 * Quatre histoires (`BERING_FILM[langue].scenarios`) passent l'une après
 * l'autre ; sous le fil, une ligne discrète nomme celle qui est jouée et
 * « Autre exemple » passe à la suivante.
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
  var sujetNom = scene.querySelector(".film-sujet-nom");
  var autre = scene.querySelector(".film-autre");
  var calme = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var S = {};                       // les textes de la langue jouée
  var langue = "fr";
  var numero = 0;                   // l'histoire jouée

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
  // « Merci {a} » : les prénoms de l'histoire jouée.
  function remplir(texte, sc) {
    return texte.replace("{a}", sc.a_nom).replace("{b}", sc.b_nom);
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

  // L'appel d'onboarding, comme un appel dans l'historique de la conversation.
  function appel(tel, duree, h) {
    var c = el("div", "b recu queue b-appel");
    c.appendChild(el("span", "b-appel-icone"));
    var t = el("span", "b-appel-texte");
    t.appendChild(el("b", "", S.appel));
    t.appendChild(el("small", "", duree));
    c.appendChild(t);
    c.appendChild(el("span", "h", h));
    return ajouter(tel, c);
  }

  // La fiche de l'autre, comme un contact partagé.
  function contact(tel, nom, role, cote) {
    var c = el("div", "contact");
    var haut = el("div", "contact-haut");
    var ini = el("span", "ini ini-" + cote, nom.charAt(0));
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

  // ── L'écran du téléphone de droite : noir, réveillé, ouvert ─────────────
  // data-ecran : "eteint" (en veille, assombri), "veille" (écran verrouillé, allumé),
  // "notif" (la notification est arrivée), "" (la conversation est ouverte).
  function ecranB(e) { B.dataset.ecran = e; }
  function dateDuJour() {
    try {
      return new Date().toLocaleDateString(langue, { weekday: "long", day: "numeric", month: "long" });
    } catch (e) { return ""; }
  }
  // L'écran en veille montre déjà l'heure et la date, assombries.
  function veille() {
    B.querySelector(".veille-h").textContent = heure();
    B.querySelector(".veille-date").textContent = dateDuJour();
  }
  async function reveiller(texte, gen) {
    veille();
    B.querySelector(".notif-texte").textContent = texte;
    B.querySelector(".notif-quand").textContent = S.maintenant;
    B.querySelector(".notif").classList.remove("touche");
    ecranB("veille");
    await attendre(450, gen);
    ecranB("notif");
  }
  async function ouvrirNotif(gen) {
    B.querySelector(".notif").classList.add("touche");
    await attendre(320, gen);
    ecranB("");
  }

  function phase(p) { scene.dataset.phase = p; }
  function voirB(oui) { scene.classList.toggle("voir-b", oui); }   // petits écrans : qui est devant
  function etape(n) {
    etapes.forEach(function (li) { li.classList.toggle("actif", +li.dataset.etape === n); });
  }
  function legendes(sc) {
    A.parentNode.querySelector(".poste-qui").innerHTML = "";
    B.parentNode.querySelector(".poste-qui").innerHTML = "";
    [[A, sc.a_nom, sc.a_role], [B, sc.b_nom, sc.b_role]].forEach(function (x) {
      var f = x[0].parentNode.querySelector(".poste-qui");
      f.appendChild(el("b", "", x[1]));
      f.appendChild(document.createTextNode(" · " + x[2]));
    });
  }
  function marquerSujet() { sujetNom.textContent = S.scenarios[numero].sujet; }
  // Les deux téléphones à la même heure, la vraie, comme les bulles et l'écran
  // en veille ; elle avance d'elle-même.
  function horloges() {
    var h = heure();
    scene.querySelectorAll(".ph-statut b").forEach(function (b) { b.textContent = h; });
  }
  horloges();
  setInterval(horloges, 15000);

  function remettre(sc) {
    [A, B].forEach(function (tel) {
      fil(tel).innerHTML = "";
      tel.querySelector(".ph-tape").textContent = "";
      etat(tel, false);
    });
    ecranB("eteint");
    veille();
    voirB(false);
    phase("");
    etape(0);
    fin.classList.remove("vue");
    legendes(sc);
    marquerSujet();
  }

  // Ce que chaque conversation montre déjà quand le film commence : l'appel
  // d'onboarding, puis le premier message de BeRing.
  function decor(sc) {
    separateur(A, S.lundi);
    appel(A, S.appel_a, "9:05");
    bulle(A, remplir(S.accueil_a, sc), "recu", "9:12");
    separateur(B, S.il_y_a);
    appel(B, S.appel_b, "17:58");
    bulle(B, remplir(S.accueil_b, sc), "recu", "18:04");
  }

  // ── Le script ──────────────────────────────────────────────────────────
  async function film(gen) {
    var sc = S.scenarios[numero];
    remettre(sc);
    decor(sc);
    await attendre(900, gen);

    // 1. Il décrit son problème ; sa demande part vers BeRing.
    etape(1);
    phase("demande");
    await taper(A, sc.demande, gen);
    await attendre(450, gen);

    // 2. BeRing cherche dans le cercle.
    etape(2);
    phase("recherche");
    await ecrit(A, 1300, gen);
    bulle(A, S.recherche, "recu");
    await attendre(1500, gen);

    // 3. Une proposition anonyme ; il dit oui.
    etape(3);
    separateur(A, S.aujourdhui);
    await attendre(600, gen);
    phase("vers-a");
    await ecrit(A, 1200, gen);
    bulle(A, S.proposition_a, "recu");
    await attendre(350, gen);
    var choixA = groupe(A, sc.profil_a, [S.a_oui, S.a_non]);
    await attendre(3000, gen);
    await toucher(choixA, 0, gen);
    phase("a-oui");
    await attendre(500, gen);
    await ecrit(A, 900, gen);
    bulle(A, S.a_accepte, "recu");
    await attendre(1000, gen);

    // À l'autre, sans le nommer : son téléphone s'allume sur la notification.
    voirB(true);
    phase("vers-b");
    await attendre(1100, gen);
    separateur(B, S.aujourdhui);
    var choixB = groupe(B, sc.profil_b, [sc.b_oui, S.b_non]);
    await reveiller(sc.profil_b, gen);
    await attendre(1900, gen);
    await ouvrirNotif(gen);
    defiler(B);
    await attendre(2600, gen);

    // 4. Le double oui : le fil s'allume, chacun reçoit la fiche de l'autre.
    etape(4);
    await toucher(choixB, 0, gen);
    await attendre(500, gen);
    phase("relie");
    await Promise.all([ecrit(A, 900, gen), ecrit(B, 900, gen)]);
    bulle(A, remplir(S.final_a, sc), "recu");
    bulle(B, remplir(S.final_b, sc), "recu");
    await attendre(450, gen);
    contact(A, sc.b_nom, sc.b_role, "b");
    contact(B, sc.a_nom, sc.a_role, "a");
    fin.textContent = S.fin;
    fin.classList.add("vue");
    await attendre(1700, gen);
    voirB(false);
    await attendre(600, gen);
    await taper(A, S.merci_a, gen);
    await attendre(4000, gen);
  }

  // La scène finale, immobile (« réduire les animations »).
  function tableau() {
    var sc = S.scenarios[numero];
    remettre(sc);
    decor(sc);
    ecranB("");
    bulle(A, sc.demande, "envoye");
    separateur(A, S.aujourdhui);
    bulle(A, remplir(S.final_a, sc), "recu");
    contact(A, sc.b_nom, sc.b_role, "b");
    separateur(B, S.aujourdhui);
    bulle(B, sc.profil_b, "recu");
    bulle(B, sc.b_oui, "envoye");
    bulle(B, remplir(S.final_b, sc), "recu");
    contact(B, sc.a_nom, sc.a_role, "a");
    phase("relie");
    etape(4);
    fin.textContent = S.fin;
    fin.classList.add("vue");
  }

  async function boucle(gen) {
    try {
      while (gen === generation) {
        await film(gen);
        numero = (numero + 1) % S.scenarios.length;
      }
    } catch (e) {
      if (!(e instanceof Arret)) throw e;
    }
  }

  function lancer() {
    generation += 1;
    if (calme) return tableau();
    boucle(generation);
  }

  // « Autre exemple » : l'histoire suivante, depuis le début.
  autre.addEventListener("click", function () {
    numero = (numero + 1) % S.scenarios.length;
    lancer();
  });

  window.BeringFilm = {
    jouer: function (l) {
      langue = l;
      S = (window.BERING_FILM || {})[l] || window.BERING_FILM.fr;
      lancer();
    }
  };
})();
