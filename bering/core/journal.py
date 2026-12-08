"""
Les journaux.

Règle : un journal ne contient jamais un contenu de message ni un numéro en
clair (`telephone.masquer`). Il dit ce qui s'est passé, à qui (identifiant
interne), et le code d'erreur — assez pour enquêter, rien à divulguer.
"""
from __future__ import annotations

import logging


def configurer(niveau: str = "INFO") -> None:
    logging.basicConfig(
        level=niveau.upper(),
        format="%(asctime)s %(levelname)s %(name)s — %(message)s",
    )
    # Les bibliothèques HTTP journalisent les URL, donc parfois des jetons.
    for bavard in ("httpx", "httpcore", "google_genai", "anthropic"):
        logging.getLogger(bavard).setLevel(logging.WARNING)
