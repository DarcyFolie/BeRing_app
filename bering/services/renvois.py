"""
Les SOURCES EXTERNES : quand personne dans le cercle ne convient (ou qu'une
demande ne peut pas attendre), deux liens au plus, pris dans `repertoire.py`.

Le modèle choisit des numéros de lignes ; le CODE garantit le reste : la région,
la langue du site, l'ordre des priorités, deux sources au plus, et le texte. Un
numéro inconnu est ignoré : aucun lien ne peut être inventé.
"""
from __future__ import annotations

import logging

from bering.contexte import Contexte
from bering.db.models import Member, MemberProfile
from bering.llm.quarantaine import citer
from bering.llm.types import LLMMessage, LLMRequest, Role
from bering.prompts import renvoi as prompt
from bering.repertoire import BELGIQUE, PAR_NUMERO, SOURCES, Ligne
from bering.services import membres, profil
from bering.textes import REGIONS

logger = logging.getLogger(__name__)

MAX_RENVOIS = 2


def retenir(numeros: list[str], region: str | None, langues: list[str]) -> list[Ligne]:
    """
    Les lignes choisies par le modèle, filtrées et triées. Région inconnue :
    seulement ce qui vaut pour toute la Belgique. Le besoin de la première ligne
    passe devant ; puis la priorité ; à égalité, la source la plus locale.
    """
    retenues: list[Ligne] = []
    for numero in numeros:
        ligne = PAR_NUMERO.get(str(numero).strip().upper())
        if ligne is None or any(x.source == ligne.source for x in retenues):
            continue
        source = SOURCES[ligne.source]
        locale = region in source.regions if region else source.regions == BELGIQUE
        if locale and (source.langue is None or source.langue in langues):
            retenues.append(ligne)
    if not retenues:
        return []
    besoin = retenues[0].besoin
    retenues.sort(key=lambda x: (x.besoin != besoin, x.priorite, len(SOURCES[x.source].regions)))
    return retenues[:MAX_RENVOIS]


async def choisir(ctx: Contexte, besoin: str, a: Member, pa: MemberProfile) -> list[Ligne] | None:
    """Les sources pour ce besoin ; `[]` si rien ne convient, `None` si le modèle a échoué."""
    r = await ctx.llm.complete(Role.FAST, LLMRequest(
        system=prompt.SYSTEME,
        messages=[LLMMessage("user", prompt.message(
            citer(besoin, "besoin du membre", 3000),
            citer(profil.fiche_anonyme(pa), "fiche anonyme du membre", 3000)))],
        purpose="renvoi", member_id=a.id, max_output_tokens=4000, json_schema=prompt.SCHEMA))
    if not r.ok or r.data is None:
        logger.warning("[renvois] Le modèle n'a pas pu choisir (%s).", r.error_kind)
        return None
    region = r.data.get("region")
    if region not in REGIONS:
        region = pa.region
    langues = list(a.languages or []) or [membres.langue(a)]
    return retenir(list(r.data.get("lignes") or []), region, langues)


def lignes_de_texte(lignes: list[Ligne], langue: str) -> str:
    return "\n\n".join(
        f"• {SOURCES[x.source].nom} — {x.condition.get(langue, x.condition['fr'])}\n"
        f"{SOURCES[x.source].url}" for x in lignes)
