# Brancher Google Cloud (Vertex AI, région UE)

BeRing appelle ses modèles par Vertex AI dans l'UE : **Gemini** (rédaction, classement,
analyse de chaque message, voix) et **gemini-embedding-001** (vecteurs du matching). Claude
reste branchable (`LLM_ROLE_WRITER=claude`) mais n'est pas utilisé : il serait facturé à part
(choix du 2026-12-15) ; l'étape 3 est alors sans objet. Un seul projet suffit pour le développement et la production au départ.

Chaque étape se vérifie avant de passer à la suivante ; la dernière (`llm-check`) dit si tout
répond.

## 1. Le crédit

1. Console Google Cloud → **Facturation** → **Crédits** : appliquer le code reçu (KBC Start it).
2. Vérifier que le crédit apparaît sur le **compte de facturation** qui portera le projet.
3. Lire la **portée** du crédit sur cette page. Claude sur Vertex est un modèle « partenaire » :
   s'assurer que le crédit le couvre aussi, pas seulement les services de Google. Sinon, Claude
   serait facturé à part.

## 2. Le projet

```bash
gcloud projects create <ID_DU_PROJET> --name="BeRing"
gcloud billing projects link <ID_DU_PROJET> --billing-account=<COMPTE_DE_FACTURATION>
gcloud services enable aiplatform.googleapis.com --project=<ID_DU_PROJET>
```

(Ou depuis la console : nouveau projet, l'associer au compte de facturation crédité, puis
**API et services** → activer **Vertex AI API**.)

## 3. Claude dans le Model Garden

Vertex AI → **Model Garden** → **Claude Opus 5.5** → **Activer** (accepter les conditions
d'Anthropic). Vérifier sur la fiche du modèle qu'il est proposé dans la région UE : BeRing
l'appelle en région `eu` (`CLAUDE_VERTEX_REGION`), jamais `global`.

## 4. Le compte de service

```bash
gcloud iam service-accounts create bering-backend --project=<ID_DU_PROJET>
gcloud projects add-iam-policy-binding <ID_DU_PROJET> \
  --member="serviceAccount:bering-backend@<ID_DU_PROJET>.iam.gserviceaccount.com" \
  --role="roles/aiplatform.user"
gcloud iam service-accounts keys create service-account.json \
  --iam-account=bering-backend@<ID_DU_PROJET>.iam.gserviceaccount.com
```

Si la création de clé est refusée, une règle de l'organisation l'interdit
(`iam.disableServiceAccountKeyCreation`) : l'assouplir pour ce projet, dans
**IAM et administration** → **Règles d'administration**.

Puis, sur le Mac :

```bash
cd ~/Developer/Startup/BeRing/BeRing_app
mkdir -p secrets && install -m 600 ~/Downloads/service-account.json secrets/service-account.json
```

La clé ne va jamais dans le dépôt (`.gitignore` l'écarte) ; une copie dans le coffre, comme
`ENCRYPTION_KEY`.

## 5. La configuration

Dans `.env` :

```bash
GOOGLE_CLOUD_PROJECT=<ID_DU_PROJET>
GOOGLE_APPLICATION_CREDENTIALS=/app/secrets/service-account.json   # déjà la valeur par défaut
```

puis recharger le backend : `docker compose up -d backend`.

## 6. Vérifier

```bash
docker compose exec backend python -m bering.cli llm-check
```

Lignes `OK` attendues : `writer` et `fast` (Gemini), `embed`, `voix`. Claude n'est pas utilisé (coût) : son étape 3 est facultative. Une ligne en échec
donne sa catégorie :

| Catégorie | Cause probable |
|---|---|
| `acces` | clé absente, mal montée, ou rôle « Vertex AI User » manquant |
| `modele_introuvable` | modèle pas activé dans le Model Garden, ou pas proposé dans la région |
| `quota` | quota du modèle à zéro dans la région : demander une hausse (IAM et administration → Quotas) |
| `non_configure` | `GOOGLE_CLOUD_PROJECT` vide, ou backend pas rechargé |

## 7. Lancer le banc des prompts

```bash
docker compose exec backend python -m bering.cli demo-membres          # la console, pour essayer à la main
docker compose exec backend python -m pytest tests/bench_prompts.py -v -s -rs
```

35 cas (`docs/REFERENCE.md`). Les jetons consommés par le banc sont rangés dans `llm_calls` de
la base `bering_test` ; ceux de la console, dans la base de dev (`python -m bering.cli usage`).
