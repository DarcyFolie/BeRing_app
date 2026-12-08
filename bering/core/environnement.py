"""
Le démarrage refuse une configuration fausse, au lieu de la découvrir au
premier message d'un membre.

Chaque règle ici est une erreur qu'on aurait sinon apprise en production :
données chiffrées perdues au redémarrage (pas de clé), webhook qui accepte des
messages non signés (WhatsApp à moitié configuré), faux Meta branché en
production, lien envoyé en HTTP.
"""
from __future__ import annotations

import logging

from bering.config import Settings, secret
from bering.core import residence

logger = logging.getLogger(__name__)


def problemes(settings: Settings) -> list[str]:
    erreurs: list[str] = []

    if settings.whatsapp_partially_configured:
        erreurs.append(
            "WhatsApp est à moitié configuré : WHATSAPP_ACCESS_TOKEN, "
            "WHATSAPP_PHONE_NUMBER_ID, WHATSAPP_APP_SECRET et WHATSAPP_VERIFY_TOKEN "
            "vont ensemble.")

    if settings.is_production_like:
        if not secret(settings.encryption_key):
            erreurs.append("ENCRYPTION_KEY manquante.")
        if not settings.public_url.startswith("https://"):
            erreurs.append(f"PUBLIC_URL={settings.public_url} : HTTPS exigé hors du dev.")
        if settings.whatsapp_simulator:
            erreurs.append("WHATSAPP_SIMULATOR=true : le faux Meta n'existe qu'en dev et en test.")
        if settings.whatsapp_graph_url.rstrip("/") != "https://graph.facebook.com":
            erreurs.append(
                f"WHATSAPP_GRAPH_URL={settings.whatsapp_graph_url} : le jeton d'accès "
                "partirait ailleurs que chez Meta.")
    return erreurs


def verifier_au_demarrage(settings: Settings) -> None:
    erreurs = problemes(settings)
    if erreurs and (settings.is_production_like or settings.whatsapp_partially_configured):
        raise RuntimeError("Configuration refusée :\n" + "\n".join(f"  · {e}" for e in erreurs))
    for e in erreurs:  # pragma: no cover — rien d'autre n'arrive ici aujourd'hui
        logger.warning("[configuration] %s", e)
    residence.verifier_au_demarrage(settings)
