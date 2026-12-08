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
docker compose exec backend python -m pytest                    # tout (≈ 25 s)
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
| `test_envoi.py` | fenêtre de 24 h, accord pour un modèle, refus de Meta, ce qu'on réessaie ou non |
| `test_llm.py` | comptage de chaque appel, JSON, quarantaine, garde de structure des imports |
| `test_tour.py` | **la phase 0 de bout en bout** : un message envoyé et reçu |

### Migrations

```bash
docker compose exec backend alembic revision --autogenerate -m "description"
# RELIRE la révision ; un statut ajouté à une énumération = une révision écrite à la main
docker compose exec backend alembic upgrade head
docker compose exec backend alembic check     # doit dire « No new upgrade operations detected »
```

### CLI de l'équipe

```bash
docker compose exec backend python -m bering.cli llm-check
docker compose exec backend python -m bering.cli membre-ajouter --tel "+32 470 12 34 56" --prenom Camille --langue fr --accord
docker compose exec backend python -m bering.cli modele --tel "+32 470 12 34 56"            # hello_world
docker compose exec backend python -m bering.cli envoyer --tel "+32 470 12 34 56" --texte "…"  # fenêtre de 24 h
docker compose exec backend python -m bering.cli usage --jours 7
docker compose exec backend python -m bering.cli file
```

## Le simulateur WhatsApp (dev)

`WHATSAPP_SIMULATOR=true` et `WHATSAPP_GRAPH_URL=http://127.0.0.1:8000/dev/wa/graph` dans `.env`.

| Route | Rôle |
|---|---|
| `GET /dev/wa/console` | page de discussion (le téléphone d'un membre) |
| `POST /dev/wa/inbound` | `{"phone", "name", "text"}` → notification SIGNÉE postée au vrai webhook |
| `GET /dev/wa/thread?phone=…` | le fil d'un numéro, tel qu'en base |
| `POST /dev/wa/graph/{version}/{pnid}/messages` | la Graph API : jeton, règle des 24 h, statuts renvoyés |

```bash
curl -s -X POST localhost:8010/dev/wa/inbound -H 'Content-Type: application/json' \
  -d '{"phone":"+32 470 12 34 56","name":"Camille","text":"Bonjour"}'
curl -s "localhost:8010/dev/wa/thread?phone=%2B32470123456"
```

## Ports

| Service | Hôte | Conteneur |
|---|---|---|
| API | 8010 | 8000 |
| PostgreSQL | 5436 | 5432 |

(Bhoa garde 8001 et 5435 ; les deux tournent ensemble sur le Mac.)

## Les tables (phase 0)

| Table | Contenu |
|---|---|
| `members` | un par numéro ; nom, e-mail, nom de profil WhatsApp CHIFFRÉS ; langue, statut, type |
| `consents` | registre en ajout seul ; la dernière décision par type fait foi |
| `messages` | entrants et sortants, corps CHIFFRÉ, statut de traitement ou de livraison, code d'erreur de Meta |
| `jobs` | la file de tâches |
| `llm_calls` | chaque appel à un modèle : rôle, objet, jetons, latence, coût s'il est connu |
