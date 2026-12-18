# Le site vitrine

L'accueil (`index.html`), la page d'inscription (`rejoindre.html`, où mènent tous les boutons « Demander une invitation ») et la page de confidentialité. Du HTML, du CSS et du JavaScript
sans construction ni dépendance : ce qui est dans ce dossier est ce qui est servi.

| Fichier | Rôle |
|---|---|
| `index.html` | la page, en FRANÇAIS (la source) ; chaque texte traduit porte une clé `data-t`, `data-t-html` ou `data-t-aria` |
| `i18n.js` | les mêmes clés en néerlandais et en anglais ; les messages du formulaire (`BERING_MSG`), le script du film (`BERING_FILM`) et les exemples de « Pour qui » (`BERING_PROFILS`) dans les trois langues. Le site tutoie (« tu », « je » en néerlandais) |
| `film.js` | le haut de page : deux conversations WhatsApp (celui qui cherche, celui qui aide) et le fil qui les relie ; quatre histoires (une ligne discrète nomme celle qui est jouée) ; le téléphone de droite dort jusqu'à la notification de BeRing ; une demande, une proposition anonyme, le double oui |
| `rejoindre.html` | le formulaire d'inscription, sur sa propre page ; traduit et envoyé par `script.js` |
| `profils.js` | « Pour qui » : les cinq profils (des onglets) et ce que chacun peut demander (`BERING_PROFILS` dans `i18n.js`) |
| `script.js` | (accueil et inscription) la langue, l'en-tête, l'écran du film (le ciel animé, puis la vidéo si elle est déclarée), le formulaire |
| `config.js` | ce qui change d'un hébergement à l'autre : adresse de l'API, version des accords, vidéo et affiche du film, email de contact |
| `confidentialite.html`, `page.js` | la confidentialité, un `<article>` complet par langue |
| `styles.css` | blanc et encre, l'indigo de celle qui cherche et l'orange de celle qui aide (le dégradé de l'une à l'autre : la mise en relation) ; Inter et Inter Tight ; les téléphones reproduisent WhatsApp en thème clair |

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
- **Le film** : l'écran sous le haut de page l'attend. Un `mp4` (H.264, 1080p, sous-titres
  incrustés si l'on y parle : beaucoup le regardent sans le son) dans `assets/video/`,
  déclaré dans `config.js` → `video`, et une image d'affiche → `affiche`. Il ne se charge
  qu'au clic. Sans vidéo, l'écran montre le ciel animé et « Bientôt ». Au-delà de quelques
  dizaines de Mo, le garder hors du dépôt (servi à côté, même domaine).
- **`versionAccords`** dans `config.js` change chaque fois qu'un texte d'accord change : la
  version est rangée avec chaque accord donné.
