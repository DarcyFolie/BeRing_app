# BeRing

Superconnecteur IA pour dirigeants de PME et de startups en Belgique. On lui parle sur
WhatsApp ; il comprend ce dont on a besoin, trouve la bonne personne parmi les membres, et
présente les deux — seulement si les deux acceptent.

Spécification produit : [docs/SPEC_PRODUIT.md](docs/SPEC_PRODUIT.md).

## Démarrer (développement)

Prérequis : Docker Desktop.

```bash
cp .env.example .env
docker compose up -d --build
curl http://localhost:8010/health        # {"status":"ok","base":true}
```

Puis ouvrir **http://localhost:8010/dev/wa/console** : une page de discussion qui joue le
téléphone d'un membre. Le message passe par le vrai chemin — webhook signé, rangement, file,
tour, envoi — et la réponse revient avec ses coches (envoyé, délivré, lu).

Sans clé de modèle, BeRing demande l'accord puis répond avec un texte fixe dans la langue du
membre (fr, nl, en). Avec un projet Google Cloud (Vertex), il comprend avec Gemini et rédige
avec Claude : voir `.env.example`.

Pour essayer une mise en relation :

```bash
docker compose exec backend python -m bering.cli demo-membres   # 17 membres fictifs
```

puis, dans la console, écrire une demande (« je cherche un CFO à temps partiel pour notre
levée seed »), accepter la proposition, et passer sur le téléphone de la personne proposée
(sélecteur de membre de la console) pour accepter à son tour.

## Tests

```bash
docker compose exec backend python -m pytest
```

Ils tournent sur la base `bering_test`, sans appeler ni Meta ni un modèle. Le banc LIVE des
prompts et du matching, sur de vrais modèles : `tests/bench_prompts.py`
([docs/REFERENCE.md](docs/REFERENCE.md)).

## Documentation

| Document | Contenu |
|---|---|
| [docs/REFERENCE.md](docs/REFERENCE.md) | Commandes, CLI, tests, simulateur |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Architecture, et ce qui vient de Bhoa |
| [docs/WHATSAPP.md](docs/WHATSAPP.md) | Brancher un vrai numéro WhatsApp (Meta) |
| [docs/DEPLOIEMENT.md](docs/DEPLOIEMENT.md) | Production sur le VPS Infomaniak |
| [docs/GOOGLE_CLOUD.md](docs/GOOGLE_CLOUD.md) | Brancher Vertex AI (Claude, Gemini, vecteurs) |
| [docs/FEUILLE_DE_ROUTE.md](docs/FEUILLE_DE_ROUTE.md) | Phases 1 à 5 (0, 1, 2 et 4 faites en local) |
