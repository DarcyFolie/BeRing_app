# Déploiement — VPS Infomaniak (partagé avec Bhoa)

BeRing tourne sur le VPS Lite de Bhoa (Infomaniak, Plan-les-Ouates, 4 Go + 4 Go de swap), à
côté de lui, sans rien lui prendre :

```
Internet ──443──> bloom-nginx (Bhoa) ──réseau « passerelle »──> bering-backend ──> bering-db
                       │                                         (réseau privé de BeRing)
                       └──> conteneurs de Bhoa (leur réseau à eux)
```

- **Un seul Nginx** (celui de Bhoa tient 80 et 443) : BeRing y ajoute deux blocs `server`.
- **Le site vitrine** (`site/`) est servi par ce même Nginx, sur le même domaine que l'API :
  le formulaire appelle `/inscription` à la même adresse (pas de CORS), et les données des
  inscrits ne passent par aucun hébergeur de plus. Le serveur ne fait que lire des fichiers.
- **Un réseau dédié, `passerelle`**, ne relie que Nginx et l'API de BeRing. Ni la base de BeRing
  ni les conteneurs de Bhoa n'y sont.
- **Certificats** : le Certbot de Bhoa renouvelle aussi celui de BeRing.
- **Mémoire bornée** : 768 Mo pour l'API, 512 Mo pour la base.

> Rien de ce qui suit n'a encore été fait sur le serveur. Chaque étape qui touche Bhoa
> (Nginx) se fait avec un `nginx -t` AVANT le rechargement : ce Nginx sert aussi bhoa.app.

## 0. Prérequis

- Le **domaine** de BeRing (ex. `<domaine>`, qui porte le site ET le webhook) avec un
  enregistrement A vers l'IP du VPS.
- Le **projet Google Cloud** de BeRing, Vertex AI activé, un compte de service (rôle
  « Vertex AI User ») et sa clé JSON.
- L'accès SSH au serveur (`serveur-pilote`).

## 1. Le code et la configuration

```bash
cd /root && git clone https://github.com/DarcyFolie/BeRing_app.git && cd BeRing_app
cp deploy/env.prod.example .env.prod && chmod 600 .env.prod
# Remplir .env.prod : POSTGRES_PASSWORD, ENCRYPTION_KEY, GOOGLE_CLOUD_PROJECT, WHATSAPP_*…
#   ENCRYPTION_KEY : python3 -c "import base64,os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"
install -m 600 /chemin/vers/cle.json secrets/service-account.json
```

Garder **une copie de `ENCRYPTION_KEY` hors du serveur** (le coffre du Mac) : sans elle, les
données chiffrées ne se relisent jamais, sauvegardes comprises.

## 2. Le réseau partagé, et Nginx de Bhoa en HTTP seulement

```bash
docker network create passerelle
```

Dans `/root/Bhoa-app/docker-compose.prod.yml`, service `nginx` (changement à reporter aussi
dans le dépôt de Bhoa) :

```yaml
    networks: [default, passerelle]
    environment:
      DOMAIN: ${DOMAIN}
      BERING_DOMAIN: ${BERING_DOMAIN}      # dans le .env de Bhoa
    volumes:
      # … les montages existants, plus :
      - /root/BeRing_app/deploy/nginx/bering-http.conf.template:/etc/nginx/templates/bering-http.conf.template:ro
# et en bas du fichier :
networks:
  passerelle:
    external: true
```

Seulement le bloc **HTTP** pour l'instant : le bloc HTTPS pointe vers un certificat qui
n'existe pas encore, et Nginx refuserait de démarrer — bhoa.app avec.

```bash
cd /root/Bhoa-app
docker compose -f docker-compose.prod.yml up -d nginx
docker exec bloom-nginx nginx -t && curl -sI http://<domaine-bering>/ | head -1   # 301
```

## 3. Le certificat

```bash
cd /root/Bhoa-app
docker compose -f docker-compose.prod.yml run --rm --entrypoint certbot certbot \
  certonly --webroot -w /var/www/certbot -d <domaine-bering> --email <email> --agree-tos --no-eff-email
```

## 4. Nginx en HTTPS

Ajouter le second montage et celui du site, puis recréer Nginx :

```yaml
      - /root/BeRing_app/deploy/nginx/bering-https.conf.template:/etc/nginx/templates/bering-https.conf.template:ro
      - /root/BeRing_app/site:/srv/bering-site:ro
```

Avant la mise en ligne du site : `contact` dans `site/config.js` (la même adresse que
`CONTACT_EMAIL`), et les repères surlignés de `site/confidentialite.html` (société, durée,
stockage de Meta). Voir `site/README.md`.

```bash
docker compose -f docker-compose.prod.yml up -d nginx && docker exec bloom-nginx nginx -t
curl -s https://bhoa.app/api/health        # Bhoa toujours là
curl -sI https://<domaine-bering>/ | head -1   # 200 : le site
```

## 5. BeRing

```bash
cd /root/BeRing_app
docker compose -f deploy/docker-compose.prod.yml --env-file .env.prod build backend
docker compose -f deploy/docker-compose.prod.yml --env-file .env.prod up -d
docker logs bering-backend --tail 20     # « [démarrage] BeRing (prod) — WhatsApp : Meta — modèles : … »
curl -s https://<domaine-bering>/health  # {"status":"ok","base":true}
curl -s -o /dev/null -w '%{http_code}\n' https://<domaine-bering>/dev/wa/console   # 404
docker exec bering-backend python -m bering.cli llm-check
```

Le démarrage **refuse** une configuration fausse et le dit dans les journaux : clé de
chiffrement absente, `PUBLIC_URL` en HTTP, simulateur allumé, Graph API autre que Meta,
région de modèle hors UE, WhatsApp à moitié configuré.

Puis déclarer le webhook chez Meta (`docs/WHATSAPP.md`, étape 2).

## Serveur d'essai (bering.bhoa.app) — Bhoa hors ligne

Pour éprouver BeRing avant d'avoir un domaine et un numéro Meta, le VPS sert :

| Adresse | Ce qu'on y trouve |
|---|---|
| `https://bhoa.app` | la page « Temporairement hors ligne » de Bhoa (503) |
| `https://bering.bhoa.app` | le site de BeRing, l'inscription, les appels (`/appel/<code>`) |
| `https://wa.bering.bhoa.app` | le simulateur WhatsApp, derrière un mot de passe |

Bhoa est **arrêté, pas effacé** : `docker compose down` sans `-v` garde sa base, ses
fichiers et ses certificats (volumes `bloom_*`), son code reste dans `/root/Bhoa-app`, sur
GitHub et sur le Mac. Un petit Nginx, `portail-nginx` (`deploy/portail/`), prend 80 et 443 à
sa place et reprend ses volumes de certificats.

BeRing y tourne en `APP_ENV=staging` (`deploy/env.essai.example`) : HTTPS et clé de
chiffrement exigés comme en production, mais WhatsApp passe par le simulateur du processus.
Les liens d'appel et de retour partent vers `https://bering.bhoa.app`, et s'ouvrent depuis
la discussion du simulateur.

### Mise en place (dans l'ordre)

0. **DNS** (chez le registraire de bhoa.app) : deux enregistrements A vers l'IP du VPS,
   `bering.bhoa.app` et `wa.bering.bhoa.app`. Attendre qu'ils résolvent (`dig +short`).
1. **Le code et la configuration** :
   ```bash
   cd /root && git clone git@github.com:DarcyFolie/BeRing_app.git && cd BeRing_app
   cp deploy/env.essai.example .env.prod && chmod 600 .env.prod && mkdir -p secrets && chmod 700 secrets
   # Secrets générés sur place, jamais affichés :
   sed -i "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(openssl rand -hex 24)|" .env.prod
   sed -i "s|^ENCRYPTION_KEY=.*|ENCRYPTION_KEY=$(python3 -c 'import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).decode())')|" .env.prod
   for v in WHATSAPP_ACCESS_TOKEN WHATSAPP_APP_SECRET WHATSAPP_VERIFY_TOKEN; do
     sed -i "s|^$v=.*|$v=$(openssl rand -hex 24)|" .env.prod; done
   ```
   Les clés des modèles (projet Google, ou clé d'Anthropic) s'ajoutent ensuite dans
   `.env.prod` ; un `up -d backend` les prend.
2. **Le mot de passe du simulateur** (un par personne) :
   ```bash
   ssh -t serveur-pilote /root/BeRing_app/deploy/portail/ajouter-testeur.sh alex
   ssh -t serveur-pilote /root/BeRing_app/deploy/portail/ajouter-testeur.sh leo
   ```
   Son compte membre se déclare dans `.env.prod` (`SIMULATOR_TESTERS=leo:+32499000300:Léo`,
   un numéro fictif) : à sa première connexion, la console l'ouvre sur ce numéro, inscrit
   comme par le site, et le modèle d'accueil l'y attend.
   (Pas de `docker run -i … htpasswd -nB` à travers ssh : sans terminal propre, la touche
   Entrée n'arrête pas la saisie et `htpasswd` lit au-delà de 256 caractères.)
3. **Le certificat des sous-domaines**, pendant que `bloom-nginx` tient encore le port 80
   (son bloc 80 répond au défi pour tout nom) :
   ```bash
   cd /root/Bhoa-app && docker compose -f docker-compose.prod.yml run --rm --entrypoint certbot certbot \
     certonly --webroot -w /var/www/certbot -d bering.bhoa.app -d wa.bering.bhoa.app \
     --email <email> --agree-tos --no-eff-email
   ```
4. **La bascule** (quelques secondes sans site sur bhoa.app) :
   ```bash
   docker network create passerelle 2>/dev/null || true
   cd /root/Bhoa-app && docker compose -f docker-compose.prod.yml down          # SANS -v
   cd /root/BeRing_app && docker compose -f deploy/portail/docker-compose.yml up -d
   docker exec portail-nginx nginx -t
   docker compose -f deploy/docker-compose.prod.yml --env-file .env.prod up -d --build
   curl -sI https://bhoa.app | head -1                 # 503 : hors ligne
   curl -s https://bering.bhoa.app/health              # {"status":"ok","base":true}
   curl -sI https://wa.bering.bhoa.app/dev/wa/console | head -1   # 401 sans mot de passe
   ```
   La sauvegarde de Bhoa (`bhoa-sauvegarde.timer`) échouera tant que sa base est arrêtée :
   `systemctl stop bhoa-sauvegarde.timer` pendant l'essai.

### Rallumer Bhoa

```bash
cd /root/BeRing_app && docker compose -f deploy/portail/docker-compose.yml down
cd /root/Bhoa-app && docker compose -f docker-compose.prod.yml up -d
systemctl start bhoa-sauvegarde.timer
```

BeRing reste alors joignable seulement si `bloom-nginx` porte ses blocs (étapes 2 à 4
ci-dessus).

### Mettre à jour l'essai

```bash
cd /root/BeRing_app && git pull --ff-only
docker compose -f deploy/docker-compose.prod.yml --env-file .env.prod up -d --build backend
```

Le site se met à jour avec le `git pull` seul.

## Mettre à jour

```bash
cd /root/BeRing_app
deploy/sauvegarde.sh                       # avant chaque déploiement
git pull --ff-only
docker compose -f deploy/docker-compose.prod.yml --env-file .env.prod build backend
docker compose -f deploy/docker-compose.prod.yml --env-file .env.prod up -d backend
```

Le site se met à jour avec le `git pull` seul : Nginx lit les fichiers du dépôt (pas de
construction, pas de redémarrage). Les migrations s'appliquent au démarrage du conteneur
(`deploy/entrypoint.sh`). Une
construction à la fois : sans swap, un `build` saturait les 4 Go (leçon de Bhoa, 28 oct. 2026).

## Sauvegardes

`deploy/sauvegarde.sh` prend la base, `.env.prod` et `secrets/`, les chiffre pour une clé
publique `age` (la privée reste sur le Mac), et peut pousser l'archive hors site (rclone).

```bash
AGE_DESTINATAIRE=age1… RCLONE_CIBLE=swissbackup:bering-sauvegardes deploy/sauvegarde.sh
```

**Avant le premier vrai membre** : la brancher sur un minuteur systemd (comme
`bhoa-sauvegarde.timer`), et éprouver une restauration complète une fois. L'abonnement Swiss
Backup n'a qu'un appareil, déjà pris par le serveur : un second conteneur (bucket) du même
appareil suffit.

## Revenir en arrière

```bash
git checkout <commit-précédent> && docker compose -f deploy/docker-compose.prod.yml --env-file .env.prod up -d --build backend
```

Une migration descendue se fait à la main (`alembic downgrade -1` dans le conteneur), après
sauvegarde. Retirer BeRing de Nginx = retirer ses trois montages et recréer `bloom-nginx`.
