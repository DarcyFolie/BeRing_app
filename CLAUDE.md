# BeRing — guide Claude

> **Ce fichier reste COURT.** Il est chargé dans chaque session. L'historique des décisions,
> des mesures et des défauts trouvés va dans `docs/historique/` (une entrée datée par thème),
> jamais ici. Les commandes complètes sont dans `docs/REFERENCE.md`.

Superconnecteur IA pour dirigeants de PME et de startups en Belgique : on parle à BeRing sur
WhatsApp (texte, puis voix), il met en relation les bonnes personnes, toujours en double opt-in.
Spécification : `docs/SPEC_PRODUIT.md`. Phase en cours et suivantes : `docs/FEUILLE_DE_ROUTE.md`.
Successeur de Bhoa (`../../Bhoa/Bloom-app`), dont il reprend les briques éprouvées.

## Vue d'ensemble

```
Meta (WhatsApp Cloud API) ──webhook signé──> backend FastAPI (:8010 en dev) ──> file de tâches (PostgreSQL)
            ^                                    │                                    │
            └──────── Graph API (envois) ────────┴──── LLMService ──> Gemini (Vertex UE), Mistral
                                                 PostgreSQL 17 + pgvector
```

Un seul processus : l'API reçoit, RANGE et répond 200 ; le travailleur (dans le même processus)
joue les tours depuis la file. Pas de frontend : l'interface des membres et des admins est WhatsApp.

## Stack

- Python 3.12, FastAPI, SQLAlchemy 2 **asynchrone** (asyncpg), Alembic, pydantic-settings.
- PostgreSQL 17 + pgvector, Docker Compose (projet `bering`), prod sur le VPS Infomaniak de Bhoa.
- Modèles : `LLMService` (rôles `writer` et `fast` = Gemini, choix de coût : pas de Claude ; Mistral en rechange).
- WhatsApp Cloud API en direct (Graph v26.0) ; simulateur local en dev.

## Layout

| Chemin | Rôle |
|---|---|
| `bering/config.py` | TOUTES les variables d'environnement (une seule source) |
| `bering/core/` | Chiffrement, résidence UE, garde de configuration, temps, téléphone |
| `bering/db/` | Modèles SQLAlchemy, session asynchrone |
| `bering/jobs/file.py` | File de tâches en base + travailleur |
| `bering/llm/` | `service.py` = la seule porte ; `fournisseurs/` privés ; quarantaine, JSON, tarifs |
| `bering/whatsapp/` | Client Graph, lecture des notifications, simulateur |
| `bering/services/` | Logique : réception, envoi (boîte), tour, orchestrateur, profil, mémoire, matching, mises en relation, retours, proactif, inscription, effacement, admin, tâches, appels (voix) |
| `bering/prompts/` | Les prompts : analyse d'un tour, réponse, classement, relais d'un refus, mémoire, appel |
| `bering/textes.py` | Tous les textes FIXES (fr, nl, en) et les vocabulaires fermés du profil |
| `bering/repertoire.py` | Les 40 sources EXTERNES (persona, besoin, région, priorité, condition) |
| `bering/demo.py` | Le cercle FICTIF de 28 membres (dev et tests, jamais en prod) |
| `bering/routers/` | Endpoints fins (webhook, santé, inscription du site, page du retour, salle d'appel) |
| `bering/cli.py` | Commandes de l'équipe (`python -m bering.cli …`) |
| `migrations/` | Alembic (async) |
| `deploy/` | Dockerfile, compose de prod, blocs Nginx, sauvegarde |
| `site/` | Le site vitrine : HTML/CSS/JS sans construction (`site/README.md`) |

## Commandes essentielles

```bash
cp .env.example .env && docker compose up -d --build     # tout démarrer (migrations comprises)
open http://localhost:8010/dev/wa/console                # parler à BeRing comme sur WhatsApp
open http://localhost:8010/                              # le site vitrine (servi par l'API en dev)
docker compose exec backend python -m pytest             # tests (base bering_test, aucun appel réel)
docker compose exec backend python -m pytest tests/bench_prompts.py -v -s   # banc LIVE des prompts
docker compose exec backend python -m bering.cli demo-membres        # 28 membres fictifs + vecteurs
docker compose exec backend ruff check bering migrations tests
docker compose exec backend alembic revision --autogenerate -m "…"   # puis RELIRE la révision
docker compose exec backend python -m bering.cli llm-check           # clés et régions des modèles
```

## Points piégeux

- **Interpréteur = conteneur.** Le `python` de l'hôte est un 3.9 ; tout passe par `docker compose exec backend`.
- **Ports** : API 8010, PostgreSQL 5436 (Bhoa garde 8001 et 5435 sur la même machine).
- **Alembic** : une révision `--autogenerate` sur une base à jour sort VIDE (`alembic check`, testé) ;
  sinon on corrige le MODÈLE. Les colonnes chiffrées s'écrivent `sa.Text()` dans les révisions.
- **Statuts** : VARCHAR + CHECK nommé (`_statut`). Alembic ne compare pas ces CHECK : un statut
  ajouté au code exige une révision écrite À LA MAIN (`tests/test_base.py` le vérifie).
- **Chiffrement au repos** (`EncryptedString`, `EncryptedJSON`, Fernet + rotation) : aucune
  comparaison SQL sur une colonne chiffrée. `ENCRYPTION_KEY` perdue = données perdues.
- **Résidence UE** (`core/residence.py`) : stricte en staging/prod, le démarrage REFUSE une sortie
  hors UE. Claude seulement par Vertex en région UE ; jamais `global`. Jamais de bascule d'un
  fournisseur vers un autre.
- **Tout appel au modèle passe par `LLMService.complete`** (compté dans `llm_calls`, sortie
  nettoyée). Un test refuse tout import des fournisseurs ou des SDK ailleurs.
- **Un échec de modèle rend `LLMResult(ok=False)`**, jamais une exception : l'appelant a un repli.
- **Jamais de transaction ouverte pendant un appel réseau** (Meta, modèle) : écrire, valider,
  appeler, rouvrir.
- **Webhook** : signé (`X-Hub-Signature-256`, octets BRUTS) ; on RANGE avant de répondre 200 ;
  idempotent par `wa_message_id`. Le tour part de la file, jamais du webhook.
- **WhatsApp** : message libre seulement dans les 24 h (`HorsFenetre`) ; un MODÈLE seulement avec
  l'accord `contact_whatsapp` ou si la personne a écrit. Une réponse de Meta perdue n'est JAMAIS
  réessayée (doublon possible).
- **Le jour est celui de Bruxelles** (`core.temps.aujourdhui()`) ; les horodatages sont en UTC.
- **Téléphones** rangés en E.164 sans « + » (`core.telephone.normaliser`), MASQUÉS dans les journaux.
- **Consigne de langue EN DERNIER** dans un prompt, rédigée dans la langue visée.
- **Boîte d'envoi** : ce que décide un tour ou une tâche se DÉPOSE (`envoi.deposer`) dans la
  transaction de la décision, puis part (`vider_boite`, `expedier`). Jamais d'appel à Meta pour
  une décision prise : une panne rejoue l'ENVOI, jamais la décision.
- **Orchestrateur** : trois transactions, aucun appel au modèle dedans. L'accord et les boutons
  se jouent SANS modèle. Le schéma d'analyse : tout champ requis, « inconnu » plutôt que null.
- **Anonymat avant le double accord** : le classement ne voit que des fiches anonymes
  (`profil.fiche_anonyme` : ni nom, ni entreprise, ni numéro). Tout texte qui part vers l'autre
  passe `profil.fuite` contre ses `identifiants` : une fuite ÉCARTE le texte, elle ne part jamais.
- **Plafonds** (`matching.sollicites`) : une sollicitation tous les `cap_days` jours, TOUTES
  sources confondues (proposé en B, ou en A sans demande : proactif). Tout nouveau chemin qui
  propose quelqu'un passe par `matching.candidats` / `proactif.eligibles`, jamais à côté.
- **Sources externes** (`repertoire.py`, `services/renvois.py`) : le modèle ne rend que des NUMÉROS
  de lignes ; noms, liens, conditions et filtre de région viennent du code. Jamais un organisme ou
  un lien écrit par le modèle. Une fois par demande (`requests.referred_at`).
- **Suggestion de la semaine** (`services/suggestion.py`) : une recherche suggérée attend au statut
  `suggeree` ; ce n'est PAS une demande en cours. Elle n'entre dans aucun compte avant le « oui ».
- **Appels** (`/appel/<code>`) : la voix passe par `LLMService.voix` (compté, rôle `voix`) ;
  une session Live par partie. Le son n'est jamais gardé : la transcription seulement.
- **Retours** : aux membres, seulement l'AGRÉGAT (deux rencontres notées au moins), jamais un
  commentaire ; le jeton n'est gardé qu'en empreinte (`feedbacks.token_hash`).
- **Profil** : `profil.appliquer` et ses sources (`ia` < `membre` < `admin`) ; jamais un champ
  écrit en direct. Une correction du membre remplace, une déduction de l'IA s'ajoute.
- **Mémoire adaptative** (`prompts/rubriques.py`) : `situation` décide de ce qu'on cherche à savoir,
  `details` garde les faits par rubrique. Ne jamais présumer un emploi ni une entreprise. Le modèle
  dit QUOI creuser (`approfondir`), le code combien de fois. Les organisations passées identifient.
- **Contenu de tiers dans un prompt** (profil d'un autre membre, page web) : borné par `citer`.
- **Simulateur** (`/dev/wa`) : monté en dev/test, et en staging (serveur d'essai `bering.bhoa.app`,
  console sur `wa.bering.bhoa.app` derrière mot de passe, `deploy/portail/`) ; jamais en prod. Il rend ce que NOUS croyons que Meta
  rend — un premier essai avec un vrai numéro reste la preuve (`docs/WHATSAPP.md`).
- **Banc LIVE** (`tests/bench_prompts.py`) : pas ramassé par `pytest` seul ; ignoré sans projet
  Google Cloud. Un cas qui rougit se corrige dans son PROMPT, pas en relâchant l'assertion.
- **Copies iCloud « … 2.py »** : à ignorer (le dépôt vit dans `~/Developer`, hors iCloud).
- **Site vitrine** (`site/`) : le français est dans le HTML, NL et EN dans `i18n.js` sous la même
  clé (`tests/test_site.py`). Servi par l'API en dev, par Nginx en prod au même domaine que
  `/inscription` (pas de CORS). La confidentialité décrit le code : un changement de ce qui est
  gardé, montré ou effacé se reporte dans ses trois articles.

## Conventions de code

- Routers fins, logique dans `services/`. Identifiants en anglais, **commentaires et docstrings en français**.
- Un test de structure se DÉRIVE du dépôt et se vérifie en réintroduisant le défaut.
- Pas de chiffre inventé (prix, quotas) : une valeur sans source n'entre pas dans le code.
- Pas de table sans code qui l'écrit ni test qui la lit : chaque phase apporte les siennes.

## Où lire la suite

- `docs/REFERENCE.md` — commandes, tests, CLI, simulateur.
- `docs/ARCHITECTURE.md` — ce qui vient de Bhoa, ce qui change, et pourquoi.
- `docs/WHATSAPP.md` — compte Meta, numéro de test, webhook, modèles, appels.
- `docs/DEPLOIEMENT.md` — VPS Infomaniak partagé avec Bhoa, Nginx, certificats, sauvegardes.
- `docs/FEUILLE_DE_ROUTE.md` — phases 1 à 5 (1 à 4 faites en local ; la voix réelle reste à éprouver).
- `docs/GOOGLE_CLOUD.md` — brancher Vertex (crédit, projet, Claude, compte de service), puis le banc.
- `docs/historique/` — journal daté des décisions et des défauts.
