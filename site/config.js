/*
 * Ce qui change d'un hébergement à l'autre (le reste du site est identique).
 *
 * api            : où joindre le backend. Vide = la même adresse que le site
 *                  (le Nginx de prod sert le site ET relaie /inscription) ;
 *                  sinon, l'adresse du backend, qui doit alors lister le site
 *                  dans SITE_ORIGINS.
 * versionAccords : la version des textes d'accord du formulaire, rangée avec
 *                  chaque accord (`site-<version>`). À changer quand un texte
 *                  d'accord change.
 * video          : le film, joué dans l'écran sous le haut de page
 *                  (ex. "assets/video/bering.mp4") ; vide = l'écran affiche
 *                  le ciel animé et « Bientôt ».
 * affiche        : l'image montrée avant la lecture (ex. "assets/video/affiche.jpg") ;
 *                  vide = le ciel animé.
 * contact        : l'adresse où écrire (suppression, droits), la même que
 *                  CONTACT_EMAIL du backend. Vide = un repère « à compléter »
 *                  sur la page de confidentialité.
 */
window.BERING_CONFIG = {
  api: "",
  versionAccords: "2026-12b",
  video: "",
  affiche: "",
  contact: "beringbelgium@gmail.com"
};
