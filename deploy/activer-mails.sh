#!/usr/bin/env bash
# Active le mail à l'équipe (services/courriel), relance BeRing et envoie un mail
# d'ESSAI (personne fictive) aux destinataires. À lancer sur le serveur :
#   deploy/activer-mails.sh [destinataires, séparés par une virgule]
# Le compte qui envoie n'est demandé que s'il manque dans .env.prod.
set -euo pipefail
cd "$(dirname "$0")/.."
ENV=.env.prod
COMPOSE=(docker compose -f deploy/docker-compose.prod.yml --env-file "$ENV")

if [ "$(docker exec bering-db psql -U bering -d bering -tAc \
  "select count(*) from calls where status = 'en_cours' and started_at > now() - interval '20 minutes'")" != 0 ]; then
  echo "Un appel est en cours : relancez dans quelques minutes."; exit 1
fi
valeur() { grep -E "^$1=" "$ENV" | tail -1 | cut -d= -f2- || true; }
A="${1:-}"; DE="$(valeur SMTP_USER)"; MOT="$(valeur SMTP_PASSWORD)"
[ -n "$A" ] || read -rp "Destinataires (séparés par une virgule) : " A
if [ -z "$DE" ] || [ -z "$MOT" ]; then
  read -rp "Compte Gmail qui envoie : " DE
  read -rsp "Mot de passe d'application (rien ne s'affiche) : " MOT; echo
fi
A="${A//[[:space:]]/}"; DE="${DE//[[:space:]]/}"; MOT="${MOT//[[:space:]]/}"
[ -n "$A" ] && [ -n "$DE" ] && [ -n "$MOT" ] || { echo "Il manque une réponse : rien n'est changé."; exit 1; }
umask 077
cp -p "$ENV" "$ENV.avant-mails"
{ grep -vE '^(TEAM_EMAILS|SMTP_HOST|SMTP_PORT|SMTP_USER|SMTP_PASSWORD)=' "$ENV"
  printf 'TEAM_EMAILS=%s\nSMTP_HOST=smtp.gmail.com\nSMTP_PORT=587\nSMTP_USER=%s\nSMTP_PASSWORD=%s\n' "$A" "$DE" "$MOT"
} > "$ENV.nouveau"
mv "$ENV.nouveau" "$ENV"
"${COMPOSE[@]}" up -d backend 2>&1 | tail -1
for _ in $(seq 30); do
  docker exec bering-backend python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/health')" 2>/dev/null && break
  sleep 1
done
docker exec -i bering-backend python - <<'PY'
import asyncio
from bering.config import get_settings
from bering.core.temps import maintenant
from bering.db.models import Member
from bering.services import courriel

s = get_settings()
m = Member(first_name="Camille", last_name="Essai (personne fictive)", phone="32499000000",
           email="camille.essai@example.com", preferred_language="fr", updated_at=maintenant())
msg = courriel.composer(s, m, {g: True for g in courriel.ACCORDS})
del msg["Subject"]
msg["Subject"] = "[ESSAI] Nouvelle demande d'invitation BeRing"
try:
    asyncio.run(courriel.expedier(s, msg))
    print("Mail d'essai envoyé : regardez les boîtes des destinataires (et les indésirables).")
except courriel.EnvoiEchoue as exc:
    print(f"ÉCHEC : {exc}. Code 535 : mot de passe d'application refusé.")
PY
