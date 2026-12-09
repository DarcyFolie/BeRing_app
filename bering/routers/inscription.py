"""
`POST /inscription` — le formulaire du site vitrine (spécification § 7.3).

Public : le site est une page statique, il n'a ni compte ni secret à
présenter. La porte tient par : la validation (téléphone, e-mail, les quatre
accords), un champ piège que seul un robot remplit, un plafond par adresse IP,
et le CORS limité aux origines du site (`SITE_ORIGINS`, dans `main`).

La réponse est la même pour un nouveau venu et pour un membre : le
formulaire ne révèle pas qui fait partie du cercle.
"""
from __future__ import annotations

import logging
import re
import time
from collections import deque
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from bering.core import telephone
from bering.services import inscription

logger = logging.getLogger(__name__)
router = APIRouter()

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# Un humain s'inscrit une fois ; cinq essais par heure et par adresse IP suffisent
# (une erreur de frappe, un second membre d'un même bureau).
PLAFOND = 5
PERIODE_S = 3600
_ESSAIS: dict[str, deque[float]] = {}


class Formulaire(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    prenom: str = Field(min_length=1, max_length=80)
    nom: str = Field(default="", max_length=80)
    email: str = Field(max_length=254)
    telephone: str = Field(max_length=40)
    langue: Literal["fr", "nl", "en"] = "fr"
    # Les accords, par leur nom (`ConsentKind`) : trois requis, un facultatif.
    accords: dict[str, bool]
    version_accords: str = Field(default="v1", max_length=32, pattern=r"^[\w.-]+$")
    # Le champ piège : caché par le site, vide pour un humain.
    site_web: str = Field(default="", max_length=200)

    @field_validator("email")
    @classmethod
    def _email(cls, valeur: str) -> str:
        if not EMAIL.match(valeur):
            raise ValueError("adresse e-mail invalide")
        return valeur.lower()

    @field_validator("telephone")
    @classmethod
    def _telephone(cls, valeur: str) -> str:
        try:
            return telephone.normaliser(valeur)
        except telephone.NumeroInvalide as exc:
            raise ValueError("numéro de téléphone invalide") from exc

    @field_validator("accords")
    @classmethod
    def _accords(cls, valeur: dict[str, bool]) -> dict[str, bool]:
        manquants = [g.value for g in inscription.ACCORDS if valeur.get(g.value) is not True]
        if manquants:
            raise ValueError(f"accords manquants : {', '.join(manquants)}")
        return valeur


def _plafond_atteint(adresse: str) -> bool:
    maintenant = time.monotonic()
    if len(_ESSAIS) > 10_000:
        _ESSAIS.clear()          # borné : une rafale d'adresses ne remplit pas la mémoire
    essais = _ESSAIS.setdefault(adresse, deque())
    while essais and maintenant - essais[0] > PERIODE_S:
        essais.popleft()
    if len(essais) >= PLAFOND:
        return True
    essais.append(maintenant)
    return False


@router.post("/inscription")
async def inscrire(formulaire: Formulaire, request: Request) -> dict:
    ctx = request.app.state.ctx
    adresse = request.client.host if request.client else "?"
    if _plafond_atteint(adresse):
        raise HTTPException(status_code=429, detail="trop d'essais, réessayez plus tard")
    reponse = {"ok": True, "whatsapp": inscription.lien_whatsapp(ctx, formulaire.langue)}
    if formulaire.site_web:
        logger.info("[inscription] Champ piège rempli : ignorée.")
        return reponse
    await inscription.inscrire(ctx, inscription.Inscrit(
        prenom=formulaire.prenom, nom=formulaire.nom, email=formulaire.email,
        numero=formulaire.telephone, langue=formulaire.langue,
        version=formulaire.version_accords,
        facultatifs=frozenset(g for g in inscription.FACULTATIFS
                              if formulaire.accords.get(g.value) is True)))
    return reponse
