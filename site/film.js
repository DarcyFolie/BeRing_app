/*
 * Le film d'ouverture : deux téléphones, une demande, une proposition anonyme,
 * le double oui. Ce n'est pas une vidéo mais une scène jouée par le navigateur
 * (comme le film de Bhoa) : nette à toutes les tailles, traduite, légère.
 *
 * Le temps ne court que si le film est visible (onglet ouvert, haut de page à
 * l'écran) ; une nouvelle langue relance le film depuis le début. Avec
 * « réduire les animations », la scène finale s'affiche, immobile.
 *
 * `window.BeringFilm.jouer(langue)` : appelé par script.js au chargement et à
 * chaque changement de langue.
 */
(function () {
  "use strict";

  var film = document.querySelector(".film");
  if (!film) return;
  var A = film.querySelector(".phone-a");
  var B = film.querySelector(".phone-b");
  var fin = film.querySelector(".film-fin");
  var etapes = film.querySelectorAll(".film-etapes li");
  var calme = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // ── L'horloge : elle s'arrête quand le film n'est pas vu ────────────────
  var visible = true, onglet = !document.hidden, generation = 0;
  function enMarche() { return visible && onglet; }
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(function (e) { visible = e[0].isIntersecting; }, { threshold: 0.15 })
      .observe(film);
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
  function bulle(tel, texte, sens) {
    var b = document.createElement("div");
    b.className = "b " + sens;
    b.textContent = texte;
    var h = document.createElement("span");
    h.className = "h";
    h.textContent = heure();
    b.appendChild(h);
    return ajouter(tel, b);
  }
  function boutons(tel, libelles) {
    var bloc = document.createElement("div");
    bloc.className = "boutons";
    libelles.forEach(function (l) {
      var s = document.createElement("span");
      s.textContent = l;
      bloc.appendChild(s);
    });
    return ajouter(tel, bloc);
  }
  function separateur(tel, texte) {
    var s = document.createElement("div");
    s.className = "sep";
    s.textContent = texte;
    return ajouter(tel, s);
  }
  function contact(tel, nom, role) {
    var c = document.createElement("div");
    c.className = "contact";
    var ini = document.createElement("span");
    ini.className = "ini";
    ini.textContent = nom.split(" ").map(function (m) { return m[0]; }).join("");
    var qui = document.createElement("div");
    var b = document.createElement("b");
    b.textContent = nom;
    var s = document.createElement("small");
    s.textContent = role;
    qui.appendChild(b);
    qui.appendChild(s);
    c.appendChild(ini);
    c.appendChild(qui);
    return ajouter(tel, c);
  }

  async function ecrit(tel, ms, gen) {
    var e = document.createElement("div");
    e.className = "ecrit";
    e.innerHTML = "<i></i><i></i><i></i>";
    ajouter(tel, e);
    try { await attendre(ms, gen); } finally { e.remove(); }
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
  // La frappe suit le temps écoulé, pas le nombre d'images : un appareil lent
  // (ou un onglet ralenti) tape aussi vite, par paquets de lettres.
  async function taper(tel, texte, gen) {
    var champ = tel.querySelector(".ph-tape"), ecoule = 0, n = 0;
    while (n < texte.length) {
      ecoule += await image(gen);
      n = Math.min(texte.length, Math.floor(ecoule / 36));
      champ.textContent = texte.slice(0, Math.max(1, n));
    }
    await attendre(450, gen);
    champ.textContent = "";
    bulle(tel, texte, "out");
  }
  async function toucher(bloc, i, gen) {
    var bouton = bloc.children[i];
    bouton.classList.add("touche");
    await attendre(420, gen);
    bloc.classList.add("fait");
    bulle(bloc.closest(".phone"), bouton.textContent, "out");
  }

  function etape(n) {
    etapes.forEach(function (li) { li.classList.toggle("actif", +li.dataset.etape === n); });
  }
  function remettre() {
    [A, B].forEach(function (tel) {
      fil(tel).innerHTML = "";
      tel.querySelector(".ph-tape").textContent = "";
    });
    film.classList.remove("voir-b", "voir-deux", "fini");
    fin.classList.remove("vue");
    etape(0);
  }

  // Ce que chaque téléphone montre déjà quand le film commence.
  function decor(S) {
    bulle(A, S.accueil_a, "in");
    separateur(B, S.hier);
    bulle(B, S.accueil_b, "in");
  }

  // ── Le script ──────────────────────────────────────────────────────────
  async function scene(S, gen) {
    remettre();
    decor(S);
    await attendre(900, gen);
    etape(1);
    await taper(A, S.demande, gen);
    await attendre(500, gen);
    await ecrit(A, 1300, gen);
    bulle(A, S.recherche, "in");
    await attendre(1700, gen);

    etape(2);
    separateur(A, S.lendemain);
    await attendre(700, gen);
    await ecrit(A, 1500, gen);
    bulle(A, S.proposition_a, "in");
    var choixA = boutons(A, [S.a_oui, S.a_non]);
    await attendre(3400, gen);
    await toucher(choixA, 0, gen);
    await attendre(700, gen);
    await ecrit(A, 1000, gen);
    bulle(A, S.a_accepte, "in");
    await attendre(1500, gen);

    film.classList.add("voir-b");
    await attendre(900, gen);
    await ecrit(B, 1100, gen);
    bulle(B, S.proposition_b, "in");
    var choixB = boutons(B, [S.b_oui, S.b_non]);
    await attendre(3200, gen);
    etape(3);
    await toucher(choixB, 0, gen);
    await attendre(1000, gen);

    film.classList.remove("voir-b");
    film.classList.add("voir-deux");
    await attendre(600, gen);
    bulle(A, S.presentation, "in");
    contact(A, "Sophie Lambert", S.contact_b);
    bulle(B, S.presentation, "in");
    contact(B, "Camille Durand", S.contact_a);
    await attendre(900, gen);
    film.classList.add("fini");
    fin.textContent = S.fin;
    fin.classList.add("vue");
    await attendre(5200, gen);
  }

  // La scène finale, immobile (« réduire les animations »).
  function tableau(S) {
    remettre();
    decor(S);
    bulle(A, S.demande, "out");
    bulle(A, S.presentation, "in");
    contact(A, "Sophie Lambert", S.contact_b);
    bulle(B, S.proposition_b, "in");
    bulle(B, S.b_oui, "out");
    bulle(B, S.presentation, "in");
    contact(B, "Camille Durand", S.contact_a);
    film.classList.add("voir-deux", "fini");
    fin.textContent = S.fin;
    fin.classList.add("vue");
  }

  async function boucle(S, gen) {
    try {
      while (gen === generation) await scene(S, gen);
    } catch (e) {
      if (!(e instanceof Arret)) throw e;
    }
  }

  window.BeringFilm = {
    jouer: function (langue) {
      var S = (window.BERING_FILM || {})[langue] || window.BERING_FILM.fr;
      generation += 1;
      if (calme) return tableau(S);
      boucle(S, generation);
    }
  };
})();
