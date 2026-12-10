#!/usr/bin/env bash
# Ajoute (ou remplace) l'accès d'une personne au simulateur WhatsApp du serveur d'essai.
#
#   ssh -t serveur-pilote /root/BeRing_app/deploy/portail/ajouter-testeur.sh alex
#
# Le mot de passe est demandé deux fois, sans écho, puis haché (bcrypt) par
# `htpasswd` ; il ne passe ni par la ligne de commande ni par un fichier.
# Nginx relit le fichier à chaque requête : rien à redémarrer.
set -euo pipefail

nom="${1:-}"
[[ "$nom" =~ ^[a-z0-9_-]{2,32}$ ]] || { echo "Usage : $0 <prénom> (minuscules, sans espace)"; exit 1; }

fichier="$(cd "$(dirname "$0")/../.." && pwd)/secrets/essai.htpasswd"
[ -t 0 ] || { echo "Lancer avec ssh -t (il faut un terminal pour taper le mot de passe)."; exit 1; }

read -r -s -p "Mot de passe pour $nom : " mdp; echo
read -r -s -p "Encore une fois : " mdp2; echo
[ "$mdp" = "$mdp2" ] || { echo "Les deux ne correspondent pas."; exit 1; }
[ ${#mdp} -ge 10 ] || { echo "10 caractères au moins."; exit 1; }

ligne="$(printf '%s\n' "$mdp" | docker run --rm -i httpd:2.4-alpine htpasswd -niB "$nom")"
unset mdp mdp2

touch "$fichier" && chmod 644 "$fichier"
# Remplace l'ancienne ligne de cette personne, s'il y en a une ; le fichier
# garde son inode (il est monté seul dans portail-nginx).
autres="$(grep -v "^$nom:" "$fichier" || true)"
{ [ -n "$autres" ] && printf '%s\n' "$autres"; printf '%s\n' "$ligne"; } > "$fichier"
echo "Accès enregistré pour $nom : https://wa.bering.bhoa.app"
