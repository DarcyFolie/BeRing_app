"""
Les BESOINS NON COUVERTS : ce que les membres cherchent et que le cercle n'a pas.
Pour l'équipe, c'est la liste des profils à inviter en priorité.

- **Noté** (`noter`) par le matching, dans la transaction de la décision, dès
  qu'une recherche ne trouve pas de profil « exact » : même si un « proche » ou un
  autre angle est proposé, le profil demandé manque. **Levé** (`lever`) dès
  qu'un « exact » arrive.
- **Qualifié** (tâche `qualifier_besoin`) : le type de profil (vocabulaire fermé,
  en clair, pour compter) et un libellé court (chiffré). À part, pour ne pas
  faire attendre le membre ; une panne du modèle la rejoue.
- **Lu** (`bilan`) par l'équipe : `besoins` sur WhatsApp, sans modèle. Aucun nom
  de membre : des profils, des nombres, des régions.

Une demande satisfaite ou annulée ne compte plus ; une demande EXPIRÉE, si : le
profil n'est jamais venu.
"""
from __future__ import annotations

import logging
import uuid
from collections import Counter, defaultdict
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from bering.contexte import Contexte
from bering.core.temps import maintenant
from bering.db.models import MatchRequest, Member, MemberProfile, RequestStatus
from bering.jobs import file
from bering.llm.quarantaine import citer
from bering.llm.types import LLMMessage, LLMRequest, Role
from bering.prompts import besoin as prompt
from bering.textes import libelle

logger = logging.getLogger(__name__)

TACHE = "qualifier_besoin"
JOURS = 90
MAX_PROFILS = 10        # un message WhatsApp reste lisible
MAX_EXEMPLES = 3
COUVERTES = (RequestStatus.SATISFIED, RequestStatus.CANCELLED)


class QualificationIndisponible(Exception):
    """Le modèle n'a pas répondu : la tâche sera rejouée (avec recul)."""


async def noter(session: AsyncSession, demande: MatchRequest) -> None:
    """Le cercle n'a pas ce profil (une fois : la première date reste)."""
    if demande.uncovered_at is None:
        demande.uncovered_at = maintenant()
        await file.ajouter(session, TACHE, {"request_id": str(demande.id)},
                           dedup_key=f"{TACHE}:{demande.id}")


def lever(demande: MatchRequest) -> None:
    """Un profil « exact » est arrivé."""
    demande.uncovered_at = None


async def qualifier(ctx: Contexte, payload: dict[str, Any]) -> None:
    """Gestionnaire de `qualifier_besoin`."""
    demande_id = uuid.UUID(payload["request_id"])
    async with ctx.sessions() as session:
        demande = await session.get(MatchRequest, demande_id)
        if demande is None or demande.uncovered_at is None or demande.missing_profile:
            return
        texte, membre_id = demande.body, demande.member_id
        await session.commit()
    r = await ctx.llm.complete(Role.FAST, LLMRequest(
        system=prompt.SYSTEME,
        messages=[LLMMessage("user", citer(texte, "demande d'un membre", 3000))],
        purpose="besoin", member_id=membre_id, max_output_tokens=2000, json_schema=prompt.SCHEMA))
    if not r.ok or r.data is None:
        raise QualificationIndisponible(r.error_kind or "?")
    genre = r.data.get("profil")
    async with ctx.sessions() as session:
        demande = await session.get(MatchRequest, demande_id, with_for_update=True)
        if demande is not None:      # effacée pendant l'appel, sinon
            demande.missing_profile = genre if genre in prompt.PROFILS else "autre"
            demande.missing_label = str(r.data.get("libelle") or "").strip()[:120] or None
        await session.commit()


async def bilan(session: AsyncSession, jours: int = JOURS) -> str:
    """Les profils qui manquent, les plus demandés d'abord (en membres, puis en demandes)."""
    lignes = (await session.execute(
        select(MatchRequest, MemberProfile.region)
        .join(Member, Member.id == MatchRequest.member_id)
        .outerjoin(MemberProfile, MemberProfile.member_id == MatchRequest.member_id)
        .where(MatchRequest.uncovered_at > maintenant() - timedelta(days=jours),
               MatchRequest.status.not_in(COUVERTES), Member.is_admin.is_(False))
        .order_by(MatchRequest.uncovered_at.desc()))).all()
    if not lignes:
        return f"Aucun besoin non couvert sur {jours} jours."
    groupes: dict[str | None, list[tuple[MatchRequest, str | None]]] = defaultdict(list)
    for demande, region in lignes:
        groupes[demande.missing_profile].append((demande, region))

    def membres(groupe) -> int:
        return len({d.member_id for d, _r in groupe})

    # Pas encore qualifiés (modèle en panne) : comptés, en dernier.
    ordre = sorted(groupes.items(), key=lambda x: (x[0] is None, -membres(x[1]), -len(x[1])))
    sortie = [f"Profils à inviter en priorité ({jours} jours) : {_n(len(lignes), 'demande')} sans "
              f"le bon profil, {_n(membres(lignes), 'membre')}."]
    for rang, (genre, groupe) in enumerate(ordre[:MAX_PROFILS], start=1):
        regions = Counter(libelle("region", r, "fr") or "région inconnue" for _d, r in groupe)
        exemples = list(dict.fromkeys(d.missing_label for d, _r in groupe if d.missing_label))
        nom = prompt.PROFILS.get(genre or "", "Pas encore classé")
        sortie.append(
            f"{rang}. {nom} — {_n(len(groupe), 'demande')}, {_n(membres(groupe), 'membre')} ("
            + ", ".join(f"{r} {n}" for r, n in regions.most_common()) + ")"
            + "".join(f"\n   • {x}" for x in exemples[:MAX_EXEMPLES]))
    if len(ordre) > MAX_PROFILS:
        sortie.append(f"… et {_n(len(ordre) - MAX_PROFILS, 'autre type')} de profil.")
    return "\n\n".join(sortie)


def _n(n: int, mot: str) -> str:
    pluriel = " ".join(m + "s" for m in mot.split())
    return f"{n} {mot if n == 1 else pluriel}"
