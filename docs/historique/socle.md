# Socle (phase 0)

## 2026-12-08 — Départ depuis Bhoa

Repris : chiffrement Fernet, garde de résidence UE, quarantaine (`citer`), lecture du premier
objet JSON, classement des erreurs de WhatsApp par code, signature du webhook, consigne de
langue en dernier, singletons créés au démarrage. Refait : accès asynchrone, UUID et
`timestamptz`, statuts contraints, échec de modèle typé, file de tâches en base, simulateur.
Le détail et les raisons : `docs/ARCHITECTURE.md`.

## 2026-12-08 — Alembic croit les CHECK des statuts supprimés

**Constat** : `alembic check` signale six `remove_constraint` sur une base à jour.
**Cause** : Alembic compare les CHECK, mais pas ceux qu'un `Enum(create_constraint=True)`
attache à son type ; il ne voit que ceux de la base.
**Décision** : `migrations/env.py` les écarte de la comparaison (`include_object`), et
`tests/test_base.py` compare lui-même les valeurs permises par la base à celles du code.
Vérifié en ajoutant un statut sans révision : le test échoue.

## 2026-12-08 — Messages « en cours » orphelins

**Constat** : un tour qui tombe en route (processus arrêté) laissait ses messages « en cours »
pour toujours ; la tâche reprise ne trouvait rien à traiter, le membre n'avait pas de réponse.
**Décision** : un tour reprend les messages « en cours » de son membre (aucun autre tour de ce
membre ne peut tourner en même temps), sauf si une réponse est partie après eux : ils sont alors
clos sans doublon. Tests : `test_tour_tombe_en_route_repris`, `test_orphelin_deja_repondu_pas_de_doublon`.

**Piège rencontré au passage** : une mise à jour ORM (`session.execute(update(...))`) change aussi
les objets déjà chargés dans la session ; filtrer ensuite sur `m.status` ne voyait plus les
orphelins. On filtre sur les identifiants.

## 2026-12-08 — Tâche qui fait tomber le processus à chaque essai

Une tâche dont le bail expire au dernier essai était reprise sans fin. Elle est maintenant
abandonnée (`_ABANDONNER_EXPIREES`). Test : `test_bail_expire_au_dernier_essai_la_tache_est_abandonnee`.

## 2026-12-08 — Le simulateur acceptait un jeton révoqué

Il comparait le jeton présenté à celui… du client qui le présentait. Il compare maintenant à la
configuration, comme Meta compare à ce qu'il a émis. Test : `test_jeton_revoque`.

## 2026-12-08 — Sortie JSON non nettoyée

Les bornes de quarantaine qui fuyaient dans une sortie JSON n'étaient retirées que du texte
libre. `LLMService` nettoie maintenant aussi la structure lue. Test : `test_sortie_json_lue_et_nettoyee`.

## 2026-12-08 — Réponse dans la langue du PREMIER message

**Constat** (essai dans la console du simulateur) : un membre qui écrit d'abord en français
puis en néerlandais recevait encore une réponse en français : la langue devinée au premier
message, rangée dans `preferred_language`, l'emportait sur celle du message.
**Décision** : la langue du message l'emporte ; la langue rangée ne sert que si le message ne
la dit pas (« ok », « 👍 »). Test : `test_on_repond_dans_la_langue_du_message`.

## 2026-12-10 — Un serveur d'essai sans numéro Meta : bering.bhoa.app

**Constat** : pas encore de domaine ni de numéro Meta, mais les fondateurs veulent voir le
site sur leurs téléphones et parler à BeRing (réponses, liens d'appel, appels).
**Décision** : `APP_ENV=staging` peut tourner sur le simulateur, à une condition vérifiée au
démarrage : la Graph API est celle de CE processus (`environnement.GRAPH_LOCAL`) ; en prod le
simulateur reste refusé. Nginx n'ouvre la console que sur `wa.bering.bhoa.app`, derrière un
mot de passe, et seulement ses quatre routes (pas la fausse Graph API). Bhoa est arrêté (pas
effacé) et `bhoa.app` montre sa page « Temporairement hors ligne », servie par un petit Nginx
(`deploy/portail/`) qui reprend ses volumes de certificats. La console devient un téléphone
WhatsApp : identité gardée dans le navigateur, liens cliquables, *gras*, boutons à usage unique.
**Test** : `tests/test_configuration.py` (essai accepté ; refusé hors Graph locale, en HTTP,
sans clé, ou en prod) ; la configuration Nginx essayée en local (`nginx -t`, codes par nom).

## 2026-12-15 — Brancher le vrai projet Google : régions et quotas

**Constat** (`llm-check`) : la clé posée à la racine (`/app/gcp-credentials.json`) n'était pas
montée dans le conteneur ; `gemini-embedding-001` répond 404 en `eu` (servi en `europe-west1`),
alors que `gemini-3.8-flash` n'existe qu'en `eu` ; Claude répond 429 en `eu` (quota à zéro
pour Opus, Sonnet et Haiku) ; puis Gemini Flash répond 403 « eligible paid billing account ».
**Décision** : la clé va dans `secrets/service-account.json` ; `GEMINI_EMBED_LOCATION` donne aux
vecteurs leur propre région (vérifiée par la résidence UE). Quota Claude et facturation :
côté console Google, à l'équipe.
**Tests** : `tests/test_configuration.py`.

## 2026-12-15 — Pas de Claude : Gemini rédige et classe

**Décision** : `LLM_ROLE_WRITER=gemini` par défaut (dev, essai, prod) : tout passe par le
crédit Google, Claude serait facturé à part. Les limites de sortie des rédactions passent à
8000 jetons (réponse, point de la semaine) et 6000 (relais d'un refus) : Gemini compte sa
réflexion dans la limite, un message tronqué tomberait sur le texte fixe.

## 2026-12-22 — Gemini engorgé : le secours part en parallèle

`gemini-3.8-flash` (point `eu`) a cessé de répondre à temps : 30 à 67 s par appel, puis rien en
70 s, depuis la machine de dev comme depuis le serveur ; `gemini-3.5-flash`, même point : 3 s. Le
secours ne partait que sur une ERREUR, donc après le délai de 120 s. Désormais il part aussi après
`PATIENCE_S` (12 s, contre 4 s pour un tour ordinaire) ; la première bonne réponse gagne, l'autre
appel est abandonné (Google peut le facturer ; `llm_calls` ne compte que le gagnant).
Test : `tests/test_gemini_secours.py`.
