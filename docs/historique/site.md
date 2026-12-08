# Le site vitrine

## 2026-12-08 — Dans le dépôt, servi par le Nginx du VPS, au même domaine que l'API

**Question** : un hébergeur de sites statiques à part, ou le serveur d'Infomaniak ?
**Décision** : le site vit dans `site/` (HTML, CSS, JS sans construction, comme celui de Bhoa)
et le Nginx du VPS le sert au même domaine que l'API. Le formulaire appelle `/inscription` à
la même adresse : pas de CORS, pas de jeton entre deux services, et les coordonnées des
inscrits ne transitent par aucun hébergeur de plus (§ 8 : en Europe). Le serveur ne fait que
lire des fichiers ; un `git pull` le met à jour. Le site reste portable : `config.js` → `api`
et `SITE_ORIGINS` suffisent pour l'héberger ailleurs. En dev, l'API le sert à sa racine
(`APP_ENV=dev` seulement), pour que le formulaire suive le même chemin qu'en prod.

**Le « waouh » du haut de page** n'est pas une vidéo : deux téléphones jouent, dans le
navigateur, le vrai parcours (une demande, une proposition anonyme, le double oui, les deux
fiches), avec les vrais textes de `bering/textes.py` raccourcis. Net à toutes les tailles,
traduit, quelques kilo-octets ; le temps s'arrête quand le film n'est pas vu. La frappe suit
le temps écoulé et non le nombre d'images : dans un onglet ralenti, elle se traînait à une
lettre par seconde. Une vraie vidéo d'ambiance peut s'ajouter derrière (`config.js` → `video`).

**Vérifié** de bout en bout : une inscription par la page crée un membre `prospect` (source
`site`), ses quatre accords versionnés `site-2026-12`, et la tâche `bienvenue_site`.

## 2026-12-08 — L'adresse du visiteur venait de l'en-tête qu'il écrit lui-même

**Constat** : Nginx transmettait `X-Forwarded-For $proxy_add_x_forwarded_for`, et Uvicorn
(`--forwarded-allow-ips="*"`, 0.52) retient la PREMIÈRE adresse de cet en-tête, celle que le
visiteur peut envoyer. Le plafond du formulaire (5 essais par IP et par heure) se contournait
en changeant l'en-tête à chaque essai.
**Décision** : `X-Forwarded-For $remote_addr` dans les quatre `location` relayées (Nginx est
le seul à parler au backend).

## 2026-12-08 — Les trois langues gardées par un test dérivé des fichiers

**Décision** : le français est écrit dans le HTML, NL et EN dans `i18n.js` sous la même clé ;
la confidentialité a un `<article>` complet par langue. `tests/test_site.py` lit les fichiers
eux-mêmes : clés manquantes ou orphelines, attribut de traduction que `script.js` ne lit pas,
clés du film et des messages, cases d'accord, langues et champs envoyés face au modèle
`Formulaire` du backend, même plan (titres, puces, repères, liens) dans les trois articles de
la confidentialité. **Vérifié** en réintroduisant chacun des dix défauts : un test rougit
chaque fois.

## 2026-12-08 — Deuxième version : deux personnes, un fil, de vraies conversations WhatsApp

**Retour** : la première version restait trop proche du site de Bhoa (nuit, corail, serif) ;
le film devait se lire comme une vraie conversation WhatsApp ; il manquait une place pour une
vidéo. **Décision** : le haut de page met les deux personnes de part et d'autre du titre —
celle qui cherche (indigo) à gauche, celle qui peut aider (orange) à droite — et BeRing au
milieu, sur un fil qui touche les deux téléphones. Un point suit le message (Camille → BeRing →
Camille → Sophie) et le fil s'allume d'un bout à l'autre au double oui. Les téléphones
reproduisent WhatsApp en thème clair : fond beige à motifs, bulles vertes et blanches avec
leur pointe, coches bleues, « écrit… » dans l'en-tête, dates en pastilles, boutons de
réponse, fiche de contact. Les messages sont coupés comme on écrit (« Un CFO à temps
partiel 🙏 » puis la suite), et Camille remercie à la fin. Sous le haut de page, un écran
16:9 attend le film (`config.js` → `video`, chargé au clic) ; sans lui, un ciel animé et
« Bientôt ». Sur mobile, les deux téléphones se superposent et celui qui parle passe devant.

**Piège** : la classe `in` d'une bulle reçue héritait du conteneur de page `.in` (72 px de
marge) : le texte s'enroulait dans une colonne étroite. Les bulles portent `recu` / `envoye`.
Et la garde de `tests/test_site.py` lisait `S.demande1` comme `S.demande` (chiffres exclus de
l'expression) : elle a rougi à tort, corrigée en `\w+`.

