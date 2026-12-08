# Le site vitrine

Une page (`index.html`) et sa page de confidentialité. Du HTML, du CSS et du JavaScript
sans construction ni dépendance : ce qui est dans ce dossier est ce qui est servi.

| Fichier | Rôle |
|---|---|
| `index.html` | la page, en FRANÇAIS (la source) ; chaque texte traduit porte une clé `data-t`, `data-t-html` ou `data-t-aria` |
| `i18n.js` | les mêmes clés en néerlandais et en anglais ; les messages du formulaire (`BERING_MSG`) et le script du film (`BERING_FILM`) dans les trois langues |
| `film.js` | le film du haut de page : deux téléphones jouent une demande, une proposition anonyme et le double oui |
| `script.js` | la langue, l'en-tête, le ciel animé, la vidéo d'ambiance (si elle existe), le formulaire |
| `config.js` | ce qui change d'un hébergement à l'autre : adresse de l'API, version des accords, vidéo, email de contact |
| `confidentialite.html`, `page.js` | la confidentialité, un `<article>` complet par langue |
| `styles.css` | la palette et les polices du site de Bhoa (corail, encre, papier ; Newsreader, Inter, Caveat) |

## Voir le site en local

Le backend de dev le sert à sa racine (`APP_ENV=dev`) : <http://localhost:8010/>, et
`?lang=nl` ou `?lang=en`. Le formulaire écrit dans la base de dev ; le message de bienvenue
part dans le simulateur (<http://localhost:8010/dev/wa/console>).

## Où il vit en production

Sur le VPS, servi par le Nginx de Bhoa, au **même domaine** que l'API
(`deploy/nginx/bering-https.conf.template`, `docs/DEPLOIEMENT.md`) : le formulaire appelle
`/inscription` à la même adresse (pas de CORS), et les inscriptions ne passent par aucun
hébergeur de plus. Un `git pull` sur le serveur suffit pour le mettre à jour.

Il reste portable : hébergé ailleurs (un hébergeur de sites statiques), il suffit de mettre
l'adresse de l'API dans `config.js` (`api`) et l'adresse du site dans `SITE_ORIGINS` du
backend.

## Les trois langues

La langue voyage dans l'adresse (`?lang=nl`), jamais dans un cookie : le site ne dépose
rien chez le visiteur. Changer une phrase française = changer aussi ses deux traductions.
`tests/test_site.py` vérifie que chaque clé existe dans chaque langue, que les cases d'accord
et les champs envoyés sont ceux du backend, et que la confidentialité a le même plan dans
ses trois articles.

## Avant la mise en ligne

- **`config.js` → `contact`** : l'adresse email de contact (la même que `CONTACT_EMAIL`).
- **`confidentialite.html`** : les repères surlignés (`<mark>`) : la société, la durée de
  conservation d'une inscription sans réponse, le stockage des messages chez Meta. À faire
  relire.
- **Les polices** viennent encore de Google Fonts : chaque visite envoie l'adresse IP du
  visiteur à Google. Les héberger ici (`assets/fonts/`, fichiers `woff2`, licence OFL), puis
  retirer `fonts.googleapis.com` et `fonts.gstatic.com` des pages et de la
  `Content-Security-Policy` du Nginx.
- **La vidéo d'ambiance** (facultative) : un fichier court, muet, en boucle
  (`assets/video/hero.mp4`, quelques Mo au plus), déclaré dans `config.js` → `video`. Le film
  des téléphones et le ciel restent devant elle. Sans vidéo, le ciel animé suffit.
- **`versionAccords`** dans `config.js` change chaque fois qu'un texte d'accord change : la
  version est rangée avec chaque accord donné.
