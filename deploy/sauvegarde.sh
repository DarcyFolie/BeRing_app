#!/bin/sh
# Sauvegarde de BeRing, sur l'HÔTE (pas dans un conteneur) : base + secrets,
# chiffrée pour une clé `age` dont le serveur n'a que la moitié PUBLIQUE.
#
# Pourquoi les secrets avec la base : les noms, e-mails et messages sont
# chiffrés (Fernet). Un dump sans ENCRYPTION_KEY se restaure… en charabia.
# Une sauvegarde partielle est pire qu'une absente : elle rassure (leçon de Bhoa).
#
#   AGE_DESTINATAIRE=age1…  [RCLONE_CIBLE=remote:dossier]  deploy/sauvegarde.sh
#
# Restaurer (sur le Mac, qui a la clé privée) :
#   age -d -i cle-sauvegarde.txt bering-AAAAMMJJ-HHMM.tar.age | tar -x -C /tmp/restauration
#   docker exec -i bering-db pg_restore -U bering -d bering --clean --if-exists < base.dump
set -eu

RACINE=$(cd "$(dirname "$0")/.." && pwd)
DEST=${SAUVEGARDE_DEST:-/root/sauvegardes-bering}
RETENTION_JOURS=${RETENTION_JOURS:-14}
: "${AGE_DESTINATAIRE:?AGE_DESTINATAIRE manquant (clé publique age, « age1… »)}"
command -v age >/dev/null || { echo "age absent (apt install age)" >&2; exit 1; }

HORODATAGE=$(date -u +%Y%m%d-%H%M)
TMP=$(mktemp -d)
# Le dossier temporaire contient la base EN CLAIR : il part même sur erreur.
trap 'rm -rf "$TMP"' EXIT INT TERM
umask 077
mkdir -p "$DEST"

docker exec bering-db pg_dump -U bering -Fc -d bering > "$TMP/base.dump"
# Un dump tronqué est un fichier valide : on vérifie qu'il se relit.
docker exec -i bering-db pg_restore --list < "$TMP/base.dump" > /dev/null

cp "$RACINE/.env.prod" "$TMP/env.prod"
cp -R "$RACINE/secrets" "$TMP/secrets"
git -C "$RACINE" rev-parse HEAD > "$TMP/version.txt" 2>/dev/null || true

ARCHIVE="$DEST/bering-$HORODATAGE.tar.age"
tar -C "$TMP" -cf - . | age -r "$AGE_DESTINATAIRE" -o "$ARCHIVE.tmp"
mv "$ARCHIVE.tmp" "$ARCHIVE"

if [ -n "${RCLONE_CIBLE:-}" ]; then
  rclone copy "$ARCHIVE" "$RCLONE_CIBLE" ${RCLONE_CONFIG:+--config "$RCLONE_CONFIG"}
fi

find "$DEST" -name 'bering-*.tar.age' -mtime +"$RETENTION_JOURS" -delete
echo "Sauvegarde : $ARCHIVE ($(du -h "$ARCHIVE" | cut -f1))"
