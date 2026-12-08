"""
Le chiffrement au repos des colonnes sensibles (Fernet, AES-128-CBC + HMAC).

Repris de Bhoa (`core/security_db.py`), avec sa rotation de clés :
`ENCRYPTION_KEY` chiffre, `ENCRYPTION_PREVIOUS_KEYS` (CSV) ne sert qu'à relire
ce qui a été écrit avant une rotation. `MultiFernet` chiffre toujours avec la
PREMIÈRE clé : l'ordre de la liste est la procédure.

Procédure de rotation :
  1. générer une clé : `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` ;
  2. déplacer la clé courante dans ENCRYPTION_PREVIOUS_KEYS, poser la nouvelle
     dans ENCRYPTION_KEY, redéployer — tout reste lisible ;
  3. rechiffrer l'existant (script à écrire le jour où on en a besoin) ;
  4. vider ENCRYPTION_PREVIOUS_KEYS : c'est seulement là qu'une fuite est refermée.

Deux différences avec Bhoa, voulues :

- **Une valeur illisible lève, elle ne se maquille pas.** Rendre le texte
  chiffré tel quel, ou une chaîne vide, ferait partir un message vide ou du
  charabia chez un membre ; une exception arrête le traitement et se voit.
- **Pas de clé par entreprise.** Bhoa était multi-entreprises, avec un
  cloisonnement par locataire. BeRing n'a qu'un exploitant — l'équipe — et
  aucun membre n'accède à la base : une clé de plateforme suffit.

Règle qui découle du chiffrement, comme dans Bhoa : AUCUNE comparaison SQL sur
une colonne chiffrée (ni égalité, ni jointure, ni GROUP BY). Fernet est non
déterministe : deux chiffrements du même texte diffèrent.
"""
from __future__ import annotations

import json
import logging
from functools import lru_cache
from typing import Any

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from bering.config import get_settings, secret

logger = logging.getLogger(__name__)


class ChiffrementIndisponible(RuntimeError):
    """Aucune clé utilisable : rien de sensible ne peut s'écrire ni se lire."""


@lru_cache
def _suite() -> MultiFernet:
    settings = get_settings()
    courante = secret(settings.encryption_key)
    if not courante:
        if settings.is_production_like:
            raise ChiffrementIndisponible(
                "ENCRYPTION_KEY manquante : les données chiffrées seraient perdues "
                "au prochain redémarrage.")
        # Dev et tests : une clé jetable, et on le dit.
        logger.warning("[chiffrement] Aucune ENCRYPTION_KEY : clé temporaire, "
                       "les données chiffrées seront illisibles après redémarrage.")
        courante = Fernet.generate_key().decode()
    cles = [courante]
    for ancienne in secret(settings.encryption_previous_keys).split(","):
        ancienne = ancienne.strip()
        if ancienne and ancienne not in cles:
            cles.append(ancienne)
    if len(cles) > 1:
        logger.info("[chiffrement] Rotation en cours : %d clé(s) de déchiffrement.", len(cles))
    return MultiFernet([Fernet(c) for c in cles])


def chiffrer(texte: str) -> str:
    return _suite().encrypt(texte.encode("utf-8")).decode("ascii")


def dechiffrer(jeton: str) -> str:
    try:
        return _suite().decrypt(jeton.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        # Ni le jeton ni le texte dans le message : ce serait les journaliser.
        raise ChiffrementIndisponible(
            "Valeur chiffrée illisible avec les clés en place (clé changée sans "
            "ENCRYPTION_PREVIOUS_KEYS ?).") from exc


def verifier_au_demarrage() -> None:
    """Un aller-retour : une clé mal formée doit arrêter le démarrage, pas le
    premier message d'un membre."""
    if dechiffrer(chiffrer("bering")) != "bering":  # pragma: no cover
        raise ChiffrementIndisponible("Aller-retour de chiffrement incohérent.")


class EncryptedString(TypeDecorator):
    """Une chaîne chiffrée en base, en clair dans le code."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: str | None, dialect) -> str | None:
        if value is None:
            return None
        return chiffrer(value)

    def process_result_value(self, value: str | None, dialect) -> str | None:
        if value is None:
            return None
        return dechiffrer(value)


class EncryptedJSON(TypeDecorator):
    """Un objet JSON chiffré en base (sérialisé, puis chiffré d'un bloc)."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: Any, dialect) -> str | None:
        if value is None:
            return None
        return chiffrer(json.dumps(value, ensure_ascii=False, separators=(",", ":")))

    def process_result_value(self, value: str | None, dialect) -> Any:
        if value is None:
            return None
        return json.loads(dechiffrer(value))
