/*
 * « Pour qui » : les cinq profils, et ce que chacun peut demander au cercle.
 * Un profil choisi (un onglet), un exemple à la fois. Les exemples défilent
 * seuls, puis l'on passe au profil suivant ; dès que le visiteur choisit un
 * profil ou un exemple, le défilement s'arrête : il a la main.
 *
 * Le défilement ne court que si la section est à l'écran ; avec « réduire les
 * animations », il ne démarre pas.
 *
 * `window.BeringProfils.langue(l)` : appelé par script.js à chaque langue.
 * Les textes : `BERING_PROFILS` dans i18n.js.
 */
(function () {
  "use strict";

  var bloc = document.querySelector(".profils");
  if (!bloc) return;
  var onglets = bloc.querySelectorAll("[data-profil]");
  var genre = bloc.querySelector(".exemple-genre");
  var texte = bloc.querySelector(".exemple-texte");
  var paire = bloc.querySelector(".exemple-paire");
  var compte = bloc.querySelector(".exemple-compte");
  var carte = bloc.querySelector(".exemple");
  var calme = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var COULEURS = ["#5B5CF6", "#FF6B3D", "#0C0D10", "#4338CA", "#5E6470"];

  var T = {}, profil = 0, index = 0, auto = !calme, vu = false, minuterie = null;

  // Les exemples d'un profil : ce qu'il demande, puis ce qu'il y gagne.
  function liste() {
    return T.exemples.filter(function (e) { return e[0] === profil; });
  }

  function montrer() {
    var l = liste(), n = l.length;
    index = ((index % n) + n) % n;
    var e = l[index];
    onglets.forEach(function (b) {
      var choisi = +b.dataset.profil === profil;
      b.setAttribute("aria-selected", String(choisi));
      b.tabIndex = choisi ? 0 : -1;
    });
    genre.textContent = e[2] === "a" ? T.demande.replace("{qui}", T.qui[e[0]]) : T.gagnent;
    texte.textContent = T.guillemets[0] + e[3] + T.guillemets[1];
    paire.innerHTML = "";
    [e[0], e[1]].forEach(function (i) {
      var p = document.createElement("span");
      p.className = "pt";
      p.style.background = COULEURS[i];
      paire.appendChild(p);
    });
    paire.appendChild(document.createTextNode(T.profils[e[0]] + " ↔ " + T.profils[e[1]]));
    compte.textContent = (index + 1) + " / " + n;
    carte.classList.remove("arrive"); void carte.offsetWidth; carte.classList.add("arrive");
  }

  // ── Le défilement ──────────────────────────────────────────────────────
  function tic() {
    if (!vu || document.hidden) return;
    if (index + 1 >= liste().length) { profil = (profil + 1) % onglets.length; index = 0; }
    else index += 1;
    montrer();
  }
  function main() {                // le visiteur a la main : on s'arrête
    auto = false;
    if (minuterie) { clearInterval(minuterie); minuterie = null; }
  }
  if (auto) minuterie = setInterval(tic, 4200);
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(function (e) { vu = e[0].isIntersecting; }, { threshold: 0.3 }).observe(bloc);
  } else vu = true;

  onglets.forEach(function (b, i) {
    b.addEventListener("click", function () { main(); profil = +b.dataset.profil; index = 0; montrer(); });
    // Les flèches passent d'un onglet à l'autre, comme dans tout groupe d'onglets.
    b.addEventListener("keydown", function (ev) {
      var pas = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[ev.key];
      if (!pas) return;
      ev.preventDefault();
      var suivant = onglets[(i + pas + onglets.length) % onglets.length];
      suivant.focus();
      suivant.click();
    });
  });
  bloc.querySelectorAll("[data-pas]").forEach(function (b) {
    b.addEventListener("click", function () { main(); index += +b.dataset.pas; montrer(); });
  });

  window.BeringProfils = {
    langue: function (l) {
      T = (window.BERING_PROFILS || {})[l] || window.BERING_PROFILS.fr;
      montrer();
    }
  };
})();
