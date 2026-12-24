# Référence

## Commandes

Tout passe par le conteneur (`docker compose exec backend …`) : le `python` de l'hôte est un 3.9.

```bash
docker compose up -d --build                  # base + API (les migrations s'appliquent au démarrage)
docker compose logs -f backend
docker compose exec postgres psql -U bering bering    # la base de dev (port hôte 5436)
docker compose down                            # arrêter (le volume bering_pgdata reste)
```

### Tests et qualité

```bash
docker compose exec backend python -m pytest                    # tout : 418 tests
docker compose exec backend python -m pytest tests/test_tour.py -x
docker compose exec backend ruff check bering migrations tests
```

Les tests tournent sur `bering_test` (créée au premier démarrage du volume par
`deploy/initdb/`), remise à zéro par les migrations à chaque session (descendre puis remonter).
Aucun test n'appelle Meta ni un modèle : le simulateur et un faux fournisseur les remplacent.

| Fichier | Ce qu'il tient |
|---|---|
| `test_socle.py` | téléphone, langue, découpage, signature, lecture des notifications |
| `test_configuration.py` | résidence UE, refus au démarrage, simulateur jamais en prod |
| `test_base.py` | migrations sans écart, CHECK des statuts = code, chiffrement et rotation, consentements |
| `test_file.py` | dédoublonnage, un tour à la fois par membre, recul, abandon, bail expiré |
| `test_webhook.py` | signature, idempotence, rafale = un tour, statuts qui ne reculent pas |
| `test_envoi.py` | fenêtre de 24 h, accord pour un modèle, refus de Meta, ce qu'on réessaie ou non ; la boîte d'envoi (ordre, attente hors fenêtre, réponse perdue, envois concurrents) |
| `test_llm.py` | comptage de chaque appel, JSON, quarantaine, garde de structure des imports |
| `test_tour.py` | un tour de bout en bout : accord d'abord, rafale, reprise, panne de Meta rejouée sans redécider |
| `test_orchestrateur.py` | analyse → actions : accueil et questions, profil et sources, demandes (vague, massive, plafond), pause, suppression, gardes |
| `test_matching.py` | filtres stricts, langue, ordre des vecteurs, seuil, anonymat du classement, panne rejouée |
| `test_opt_in.py` | double accord : A, validation de l'équipe, B, présentation, refus et raison relayée, délais et relance |
| `test_admin.py` | commandes de l'équipe sur WhatsApp (sans modèle, journalisées) ; `fiche` et `stats` avec les retours ; `effacer` (confirmation, ce qui part, ce qui reste, l'autre prévenu ou recherché) |
| `test_renvois.py` | l'autre angle, les sources externes (quand, une fois, région, priorité), les liens morts |
| `test_suggestion.py` | la suggestion après des nouvelles ou un appel : une personne, sinon une recherche à lancer, sinon rien ; quand elle se tait ; la réponse du membre |
| `test_besoins.py` | les besoins non couverts : notés, levés, qualifiés, la commande `besoins` |
| `test_memoire.py` | la mémoire résumée : ce qui se plie, ce qui reste tel quel, panne, course entre deux résumés |
| `test_inscription.py` | `POST /inscription` : validation, accords, pot de miel, plafond par IP, réponse identique (nouveau ou connu), modèle d'accueil, premier message sans seconde demande d'accord |
| `test_retours.py` | le retour après une rencontre : un lien à chacun, la page, lien inconnu ou expiré, l'agrégat (deux retours au moins) sur la carte et au classement |
| `test_site.py` | le site vitrine : chaque clé du HTML traduite (et rien d'orphelin), ce que lisent `film.js` et `script.js` dans les trois langues, cases d'accord, langues et champs envoyés = ceux du backend, même plan pour la confidentialité dans ses trois articles |
| `test_proactif.py` | propositions proactives : qui la ronde revoit, plafond toutes sources confondues, seuil plus haut, même double accord ; plafond des experts sur 30 jours |

Le faux fournisseur (`tests/faux.py`) passe par `LLMService` comme un vrai : chaque test
scénarise ce que rend chaque usage (`analyse_tour`, `reponse_membre`, `classement`,
`relais_refus`, `memoire`) et les vecteurs sont des sacs de mots hachés.

### Banc LIVE des prompts

```bash
docker compose exec backend python -m pytest tests/bench_prompts.py -v -s -rs
docker compose exec backend python -m pytest tests/bench_prompts.py -k classement -s
```

35 cas sur de VRAIS modèles (Vertex UE), la base de test et le simulateur : l'analyse d'un tour
en fr, nl, en (14), le classement sur le cercle de démonstration (10), le classement proactif
(2 : un besoin évident, des besoins vagues qui ne doivent rien déclencher), la rédaction (4),
le relais d'un refus (4), un parcours complet jusqu'à la présentation. La marche à suivre pour
brancher Vertex : `docs/GOOGLE_CLOUD.md`. Ignoré sans
`GOOGLE_CLOUD_PROJECT` (ou clé) ; une sonde ignore le banc si un rôle est injoignable. Chaque
cas imprime ce que le modèle a rendu (`-s`) ; les appels sont comptés dans `llm_calls` de
`bering_test`.

### Migrations

```bash
docker compose exec backend alembic revision --autogenerate -m "description"
# RELIRE la révision ; un statut ajouté à une énumération = une révision écrite à la main
docker compose exec backend alembic upgrade head
docker compose exec backend alembic check     # doit dire « No new upgrade operations detected »
```

### CLI de l'équipe

```bash
docker compose exec backend python -m bering.cli llm-check       # writer, fast, vecteurs ET voix
docker compose exec backend python -m bering.cli demo-membres    # dev : 28 membres fictifs (+32 499 00 01 01 à 29)
docker compose exec backend python -m bering.cli membre-ajouter --tel "+32 470 12 34 56" --prenom Camille --langue fr --accord
docker compose exec backend python -m bering.cli modele --tel "+32 470 12 34 56"            # hello_world
docker compose exec backend python -m bering.cli envoyer --tel "+32 470 12 34 56" --texte "…"  # fenêtre de 24 h
docker compose exec backend python -m bering.cli appel --tel "+32 470 12 34 56"             # invitation à un appel vocal
docker compose exec backend python -m bering.cli appel --tel "+32 470 12 34 56" --lien-seul # le lien, sans l'envoyer
docker compose exec backend python -m bering.cli usage --jours 7
docker compose exec backend python -m bering.cli file
docker compose exec backend python -m bering.cli verifier-liens  # les 40 liens du répertoire externe
```

## Le simulateur WhatsApp (dev)

`WHATSAPP_SIMULATOR=true` et `WHATSAPP_GRAPH_URL=http://127.0.0.1:8000/dev/wa/graph` dans `.env`.

| Route | Rôle |
|---|---|
| `GET /dev/wa/console` | page de discussion (le téléphone d'un membre) |
| `POST /dev/wa/inbound` | `{"phone", "name", "text", "button_id", "reply_to"}` → notification SIGNÉE postée au vrai webhook (un clic de bouton, une réponse « en citant ») |
| `GET /dev/wa/thread?phone=…` | le fil d'un numéro, tel qu'en base, avec `wamid` et boutons |
| `GET /dev/wa/members` | les membres, pour changer de téléphone dans la console |
| `POST /dev/wa/graph/{version}/{pnid}/messages` | la Graph API : jeton, règle des 24 h, statuts renvoyés |

```bash
curl -s -X POST localhost:8010/dev/wa/inbound -H 'Content-Type: application/json' \
  -d '{"phone":"+32 470 12 34 56","name":"Camille","text":"Bonjour"}'
curl -s "localhost:8010/dev/wa/thread?phone=%2B32470123456"
```

Dans la console, les boutons des messages se cliquent, et un sélecteur change de membre :
lancer `demo-membres`, écrire en tant que demandeur, puis passer sur le téléphone de la
personne proposée pour accepter.

## Les commandes de l'équipe sur WhatsApp

Un numéro de `ADMIN_PHONES` qui écrit à BeRing parle à l'équipe, sans modèle ni accord.
Chaque action est gardée dans `admin_actions`.

| Commande | Effet |
|---|---|
| `✅ CODE` (ou `ok`, `oui` en citant le message) | valide une proposition : elle part vers B |
| `❌ CODE raison` | la refuse ; A n'en sait rien, la recherche reprend |
| `attente` | les propositions qui attendent l'équipe |
| `fiche +32…` | le profil d'un membre, ses retours reçus (commentaires compris), sa mémoire |
| `ajouter +32 475 … Prénom Nom [fr|nl|en] [accord]` | un membre de la base de départ |
| `type +32… demandeur|hybride|expert`, `pause +32…`, `reprise +32…` | |
| `validation on|off` | valider ou non chaque proposition avant B |
| `stats` | membres, demandes et propositions par statut ; propositions proactives ; retours |
| `besoins [jours]` | les profils demandés que le cercle n'a pas (90 jours par défaut), les plus demandés d'abord, par région, sans nom de membre |
| `effacer +32…` puis `effacer +32… confirmer` | efface ses données, après sa demande par email (§ 8) : voir ci-dessous |

**Effacer** (`services/effacement.py`) retire ses messages (et sa boîte), son profil (mémoire et
vecteurs), ses demandes, ses noms et son email, les commentaires de retours sur ses rencontres,
les textes des propositions où il figure, et les messages de l'équipe qui portaient son numéro.
Restent : une ligne-témoin (statut `supprime` et numéro, pour ne plus rien lui envoyer), ses
accords et leur retrait, les propositions réduites à leurs dates et statuts, les notes sans
commentaire, `llm_calls`. Une proposition en cours tombe : B est prévenu s'il devait répondre,
la demande de A repart en recherche. Un membre de l'équipe ne s'efface pas ainsi.

## Ports

| Service | Hôte | Conteneur |
|---|---|---|
| API | 8010 | 8000 |
| PostgreSQL | 5436 | 5432 |

(Bhoa garde 8001 et 5435 ; les deux tournent ensemble sur le Mac.)

## Les tables

| Table | Contenu |
|---|---|
| `members` | un par numéro ; nom, e-mail, nom de profil WhatsApp CHIFFRÉS ; langue, statut, type |
| `consents` | registre en ajout seul ; la dernière décision par type fait foi |
| `messages` | entrants et sortants, corps CHIFFRÉ, statut de traitement ou de livraison, code d'erreur de Meta |
| `jobs` | la file de tâches |
| `llm_calls` | chaque appel à un modèle : rôle, objet, jetons, latence, coût s'il est connu |
| `member_profiles` | rôle, entreprise, projets, besoins, apports CHIFFRÉS ; secteur, taille, région, stade en clair (vocabulaire fermé, filtrable) ; source de chaque champ ; deux vecteurs (apports, besoins) ; la mémoire résumée (CHIFFRÉE) et la date qu'elle couvre ; la dernière revue proactive |
| `requests` | les demandes : brouillon, ouverte, en proposition, satisfaite, annulée, expirée ; vecteur de la demande |
| `matches` | les propositions : code à 4 caractères, statut du double accord, score, raisons et aperçus pour chaque côté, raison d'un refus |
| `feedbacks` | un retour par rencontre et par membre : empreinte du jeton, échéance, eu lieu ou non, note 1-5, commentaire CHIFFRÉ |
| `calls` | les appels vocaux : empreinte du code du lien, statut (prévu, en cours, terminé, expiré), partie atteinte, secondes, transcription et compte rendu CHIFFRÉS |
| `admin_actions` | ce que l'équipe a fait, par qui |
| `app_settings` | les réglages changés à chaud (`validation`) |

Les tâches de la file : `tour_whatsapp`, `boite` (renvoyer une boîte après une panne),
`chercher`, `plonger` (vecteurs d'un profil), `relayer_refus`, `expirer_a`, `relancer_b`,
`expirer_b`, `expirer_demande`, `resumer` (mémoire, 10 min après un tour), `bienvenue_site`
(modèle d'accueil après le formulaire), `demander_retour` (7 jours après une présentation),
`ronde_proactive` (une fois par jour, semée au démarrage), `proactif` (un membre revu) et
`clore_appel` (compte rendu d'un appel : tout de suite s'il a raccroché, 20 min après une page
quittée).

## Les routes publiques

| Route | Rôle |
|---|---|
| `POST /whatsapp/webhook`, `GET /whatsapp/webhook` | notifications de Meta (signées), vérification |
| `POST /inscription` | le formulaire du site (§ 7.3) : prénom, nom, email, téléphone, langue, les quatre accords ; pot de miel `site_web`, 5 essais par IP et par heure ; rend `{"ok", "whatsapp"}` (un lien wa.me), la même réponse pour un numéro connu. En prod, à la même adresse que le site (Nginx) ; CORS (`SITE_ORIGINS`) seulement pour un site hébergé ailleurs |
| `GET /retour/{jeton}`, `POST /retour/{jeton}` | la page du retour après une rencontre (fr, nl, en), sans compte ni JavaScript ; 404 si le lien est inconnu ou expiré |
| `GET /appel/{code}`, `WS /appel/{code}/ws` | la salle d'appel (fr, nl, en) et sa ligne : PCM 16 kHz monte, PCM 24 kHz descend, JSON `pret`, `partie`, `texte`, `interrompu`, `fin` ; `{"t": "raccrocher"}` remonte. Origin vérifiée, une page à la fois, 128 Kio et 40 trames/s au plus ; 404 (page) ou 4404 (ligne) si le lien est inconnu, expiré ou terminé |
| `GET /health` | santé (base comprise) |
