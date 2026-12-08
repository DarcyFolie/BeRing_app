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
            └──────── Graph API (envois) ────────┴──── LLMService ──> Claude / Gemini (Vertex UE), Mistral
                                                 PostgreSQL 17 + pgvector
```

Un seul processus : l'API reçoit, RANGE et répond 200 ; le travailleur (dans le même processus)
joue les tours depuis la file. Pas de frontend : l'interface des membres et des admins est WhatsApp.

## Stack

- Python 3.12, FastAPI, SQLAlchemy 2 **asynchrone** (asyncpg), Alembic, pydantic-settings.
- PostgreSQL 17 + pgvector, Docker Compose (projet `bering`), prod sur le VPS Infomaniak de Bhoa.
- Modèles : `LLMService` (rôles `writer` = Claude, `fast` = Gemini ; Mistral en rechange).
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
| `bering/services/` | Logique : réception, envoi, tour, membres, langue |
| `bering/routers/` | Endpoints fins (webhook, santé) |
| `bering/cli.py` | Commandes de l'équipe (`python -m bering.cli …`) |
| `migrations/` | Alembic (async) |
| `deploy/` | Dockerfile, compose de prod, blocs Nginx, sauvegarde |

## Commandes essentielles

```bash
cp .env.example .env && docker compose up -d --build     # tout démarrer (migrations comprises)
open http://localhost:8010/dev/wa/console                # parler à BeRing comme sur WhatsApp
docker compose exec backend python -m pytest             # tests (base bering_test, aucun appel réel)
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
- **Contenu de tiers dans un prompt** (profil d'un autre membre, page web) : borné par `citer`.
- **Simulateur** (`/dev/wa`) : monté seulement en dev/test ; il rend ce que NOUS croyons que Meta
  rend — un premier essai avec un vrai numéro reste la preuve (`docs/WHATSAPP.md`).
- **Copies iCloud « … 2.py »** : à ignorer (le dépôt vit dans `~/Developer`, hors iCloud).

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
- `docs/FEUILLE_DE_ROUTE.md` — phases 1 à 5.
- `docs/historique/` — journal daté des décisions et des défauts.
