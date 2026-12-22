"""
Le profil d'un membre : ce qu'on en retient, ce qu'on en montre, et à qui.

Trois vues d'un même profil, qui ne se mélangent jamais :
- le **résumé** (`resume`) : pour le membre lui-même, tout ce qu'on a retenu ;
- la **carte anonyme** (`carte_anonyme`) : pour l'autre membre d'une proposition,
  avant le double accord — ni nom, ni entreprise, ni rien qui identifie ;
- la **fiche de contact** (`fiche_contact`) : après le double accord seulement.

`fuite` vérifie qu'un texte rédigé par un modèle (raison d'un match, réponse à
une question sur un profil) ne contient ni le nom ni l'entreprise de la
personne qu'il doit garder anonyme : un modèle qui « oublie » la consigne ne
doit pas suffire à trahir quelqu'un.
"""
from __future__ import annotations

import logging
import re
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from bering.contexte import Contexte
from bering.core.temps import maintenant
from bering.db.models import DIMENSIONS, Member, MemberProfile, ProfileSource
from bering.llm.types import EmbedRequest
from bering.textes import LANGUES, RUBRIQUES, VOCABULAIRES, champ, libelle

logger = logging.getLogger(__name__)

# Clés de l'analyse (en français, comme le prompt) → colonnes du profil.
CORRESPONDANCE = {
    "role": "role", "entreprise": "company", "secteur": "sector", "taille": "company_size",
    "region": "region", "stade": "stage", "projets": "projects",
    "besoins": "needs", "apports": "offers", "situation": "situation",
}
VOCABULAIRE_DE = {"sector": "secteur", "company_size": "taille", "region": "region",
                  "stage": "stade", "situation": "situation"}
# Les questions de l'accueil, dans l'ordre : ce qu'il faut pour être proposé à
# quelqu'un (`minimal`). Taille et stade viendront des appels, sans insister.
# L'accueil en texte, dans l'ordre : qui il est, puis ce qu'il vit, ce qui lui
# manque et ce qu'il apporte — de quoi chercher pour lui ET le proposer aux autres.
QUESTIONS = {"role": "q_role", "sector": "q_sector", "region": "q_region",
             "projects": "q_projects", "needs": "q_needs", "offers": "q_offers"}
MAX_ELEMENTS = 8          # besoins ou apports retenus, au plus
MAX_FAITS = 12            # faits gardés par rubrique, les plus récents
MAX_RELANCES = 2          # questions qui creusent un même sujet, au plus
MAX_RELANCES_ACCUEIL = 6  # et sur tout l'accueil
# Selon la situation, l'ordre change : à qui ne travaille plus, on demande ce qu'il
# aimerait partager avant ce qu'il cherche.
ORDRES = {"experience": ("role", "sector", "offers", "projects", "region", "needs"),
          "transition": ("role", "sector", "projects", "offers", "region", "needs")}
# Un changement ici refait les vecteurs du profil.
CHAMPS_MATCHING = {"role", "sector", "region", "offers", "needs", "projects", "company_size",
                   "stage", "situation", "details"}
# Dans une fiche anonyme : tout, sauf ce qui nomme et ce qui ne regarde que BeRing.
RUBRIQUES_TUES = {"organisations", "preferences"}
_RANG = {ProfileSource.AI: 0, ProfileSource.MEMBER: 1, ProfileSource.ADMIN: 2}


async def obtenir(session: AsyncSession, membre_id: uuid.UUID) -> MemberProfile:
    """Le profil du membre, créé vide s'il n'existe pas (sûr sous concurrence)."""
    await session.execute(insert(MemberProfile).values(member_id=membre_id, field_sources={})
                          .on_conflict_do_nothing(index_elements=[MemberProfile.member_id]))
    return (await session.execute(
        select(MemberProfile).where(MemberProfile.member_id == membre_id))).scalar_one()


def _peut_ecrire(sources: dict[str, str], cle: str, source: ProfileSource) -> bool:
    deja = sources.get(cle)
    return deja is None or _RANG[ProfileSource(deja)] <= _RANG[source]


def _liste(valeur: Any) -> list[str]:
    if not isinstance(valeur, list):
        return []
    return [str(v).strip()[:200] for v in valeur if str(v).strip()]


def _details(actuels: dict[str, list[str]], bruts: Any, remplacer: bool) -> dict[str, list[str]]:
    """
    Les faits par rubrique : ils s'ajoutent (sans doublon, les plus récents
    gardés). Une correction du membre remplace la rubrique dont elle parle.
    """
    nouveaux: dict[str, list[str]] = {}
    for x in bruts if isinstance(bruts, list) else []:
        if not isinstance(x, dict) or x.get("rubrique") not in RUBRIQUES:
            continue                               # rubrique inventée : pas rangée
        fait = str(x.get("fait") or "").strip()[:300]
        if fait:
            nouveaux.setdefault(x["rubrique"], []).append(fait)
    sortie = dict(actuels)
    for rubrique, faits in nouveaux.items():
        vus = {} if remplacer else {f.casefold(): f for f in actuels.get(rubrique, [])}
        for f in faits:
            vus.setdefault(f.casefold(), f)
        sortie[rubrique] = list(vus.values())[-MAX_FAITS:]
    return sortie


def appliquer(profil: MemberProfile, membre: Member, faits: dict[str, Any],
              source: ProfileSource) -> list[str]:
    """
    Écrit les faits d'une analyse (ou d'une commande de l'équipe). Rend les
    champs changés. Une valeur dite par le membre — ou posée par l'équipe —
    n'est jamais écrasée par une déduction de l'IA. Les besoins et apports
    déduits s'AJOUTENT ; corrigés par le membre, ils REMPLACENT.
    """
    sources = dict(profil.field_sources or {})
    changes: list[str] = []

    for cle_membre, attribut in (("prenom", "first_name"), ("nom", "last_name")):
        valeur = str(faits.get(cle_membre) or "").strip()[:80]
        if valeur and valeur != getattr(membre, attribut) and _peut_ecrire(sources, attribut, source):
            setattr(membre, attribut, valeur)
            sources[attribut] = source.value
            changes.append(attribut)

    for cle, colonne in CORRESPONDANCE.items():
        brut = faits.get(cle)
        if colonne in ("needs", "offers"):
            nouveaux = _liste(brut)
            if not nouveaux or not _peut_ecrire(sources, colonne, source):
                continue
            actuels = list(getattr(profil, colonne) or [])
            if source == ProfileSource.AI and sources.get(colonne) != ProfileSource.MEMBER.value:
                valeur = actuels + [n for n in nouveaux if n.lower() not in
                                    {a.lower() for a in actuels}]
            else:
                valeur = nouveaux
            valeur = valeur[-MAX_ELEMENTS:]
            if valeur != actuels:
                setattr(profil, colonne, valeur)
                sources[colonne] = source.value
                changes.append(colonne)
            continue
        valeur = str(brut or "").strip()[:300]
        if not valeur:
            continue
        if colonne in VOCABULAIRE_DE and valeur not in VOCABULAIRES[VOCABULAIRE_DE[colonne]]:
            continue   # hors vocabulaire : on ne range pas une catégorie inventée
        if valeur != getattr(profil, colonne) and _peut_ecrire(sources, colonne, source):
            setattr(profil, colonne, valeur)
            sources[colonne] = source.value
            changes.append(colonne)

    details = _details(profil.details or {}, faits.get("details"),
                       remplacer=source != ProfileSource.AI)
    if details != (profil.details or {}):
        profil.details = details
        changes.append("details")

    langues = [lg for lg in _liste(faits.get("langues")) if lg in LANGUES]
    if langues and not set(langues) <= set(membre.languages or []):
        membre.languages = sorted(set(membre.languages or []) | set(langues))
        changes.append("languages")

    if changes:
        profil.field_sources = sources          # nouvel objet : SQLAlchemy voit le changement
        profil.updated_at = maintenant()
    return changes


def minimal(profil: MemberProfile | None) -> bool:
    """Assez pour être proposé à quelqu'un : qui il est, où, et ce qu'il cherche ou apporte."""
    return bool(profil and profil.role and profil.sector and profil.region
                and (profil.offers or profil.needs))


def prochaine_question(profil: MemberProfile) -> str | None:
    """
    Le premier champ de l'accueil encore vide et jamais demandé. Une question
    restée sans réponse n'est pas reposée (« zéro friction ») ; un champ déjà
    rempli (dit spontanément) n'en appelle pas.
    """
    for colonne in ORDRES.get(profil.situation or "", tuple(QUESTIONS)):
        if not getattr(profil, colonne) and colonne not in (profil.asked_fields or []):
            return colonne
    return None


def relance_possible(profil: MemberProfile) -> str | None:
    """
    De quoi creuser encore le sujet en cours : la marque à ranger dans
    `asked_fields` (« role+1 »), ou rien quand on l'a assez creusé. Le modèle dit
    QUOI creuser ; combien de fois, c'est le code.
    """
    demandes = profil.asked_fields or []
    if sum("+" in x for x in demandes) >= MAX_RELANCES_ACCUEIL:
        return None
    sujet = next((x for x in reversed(demandes) if "+" not in x), "role")
    deja = sum(x.startswith(f"{sujet}+") for x in demandes)
    return f"{sujet}+{deja + 1}" if deja < MAX_RELANCES else None


def accueil_fini(profil: MemberProfile) -> bool:
    """Tout a été rempli ou demandé une fois : le résumé peut partir."""
    return bool(profil.role or profil.situation) and prochaine_question(profil) is None


# ── Les trois vues ────────────────────────────────────────────────────────────

def resume(profil: MemberProfile, membre: Member, langue: str) -> str:
    """Pour le membre lui-même : tout ce qu'on a retenu."""
    lignes = []
    if profil.role:
        role = profil.role + (f" — {profil.company}" if profil.company else "")
        lignes.append(f"• {champ('role', langue)} : {role}")
    if profil.situation:
        lignes.append(f"• {champ('situation', langue)} : "
                      f"{libelle('situation', profil.situation, langue)}")
    elif profil.company:
        lignes.append(f"• {champ('entreprise', langue)} : {profil.company}")
    for cle, vocab, colonne in (("secteur", "secteur", "sector"), ("region", "region", "region"),
                                ("taille", "taille", "company_size"), ("stade", "stade", "stage")):
        valeur = libelle(vocab, getattr(profil, colonne), langue)
        if valeur:
            lignes.append(f"• {champ(cle, langue)} : {valeur}")
    if profil.projects:
        lignes.append(f"• {champ('projets', langue)} : {profil.projects}")
    if profil.needs:
        lignes.append(f"• {champ('besoins', langue)} : {'; '.join(profil.needs)}")
    if profil.offers:
        lignes.append(f"• {champ('apports', langue)} : {'; '.join(profil.offers)}")
    lignes += [f"• {RUBRIQUES[r].get(langue) or RUBRIQUES[r]['fr']} : {'; '.join(faits)}"
               for r, faits in _dans_l_ordre(profil.details)]
    if membre.languages:
        lignes.append(f"• {champ('langues', langue)} : {', '.join(membre.languages).upper()}")
    return "\n".join(lignes)


def _dans_l_ordre(details: dict[str, list[str]] | None) -> list[tuple[str, list[str]]]:
    return [(r, details[r]) for r in RUBRIQUES if details and details.get(r)]


def carte_anonyme(profil: MemberProfile, langue: str, *, apports: bool = False,
                  besoins: bool = False) -> str:
    """Pour l'autre membre, AVANT le double accord : aucun nom, aucune entreprise."""
    lignes = []
    if profil.role:
        lignes.append(f"• {profil.role}")
    contexte = [v for v in (libelle("secteur", profil.sector, langue),
                            libelle("region", profil.region, langue),
                            libelle("taille", profil.company_size, langue),
                            libelle("stade", profil.stage, langue)) if v]
    if contexte:
        lignes.append("• " + " · ".join(contexte))
    if apports and profil.offers:
        lignes.append(f"• {champ('apporte', langue)} : {'; '.join(profil.offers[:4])}")
    if besoins and profil.needs:
        lignes.append(f"• {champ('cherche', langue)} : {'; '.join(profil.needs[:4])}")
    return "\n".join(lignes)


def carte_proposition(profil: MemberProfile, apercu: str, langue: str, retours: str = "") -> str:
    """
    La carte d'une proposition, pour l'AUTRE membre : l'aperçu anonyme écrit
    dans sa langue (classement), puis le contexte en vocabulaire fermé.
    """
    contexte = [v for v in (libelle("secteur", profil.sector, langue),
                            libelle("region", profil.region, langue),
                            libelle("taille", profil.company_size, langue),
                            libelle("stade", profil.stage, langue)) if v]
    lignes = [f"• {apercu.strip()}"] if apercu.strip() else []
    if contexte:
        lignes.append("• " + " · ".join(contexte))
    if retours:
        lignes.append(f"• {retours}")    # agrégé, jamais un avis cité (§ 8)
    return "\n".join(lignes)


def fiche_anonyme(profil: MemberProfile, retours: str = "") -> str:
    """
    Tout ce qui sert au classement, SANS nom ni entreprise (en français pour le
    vocabulaire fermé ; les champs libres dans la langue de leur auteur).
    """
    lignes = [f"Rôle : {profil.role}" if profil.role else None,
              f"Situation : {libelle('situation', profil.situation, 'fr')}"
              if profil.situation else None]
    contexte = [v for v in (libelle("secteur", profil.sector, "fr"),
                            libelle("region", profil.region, "fr"),
                            libelle("taille", profil.company_size, "fr"),
                            libelle("stade", profil.stage, "fr")) if v]
    if contexte:
        lignes.append("Contexte : " + " · ".join(contexte))
    if profil.offers:
        lignes.append("Peut apporter : " + "; ".join(profil.offers))
    if profil.needs:
        lignes.append("Cherche en général : " + "; ".join(profil.needs))
    if profil.projects:
        lignes.append(f"Projets : {profil.projects}")
    noms = _organisations(profil)
    for rubrique, faits in _dans_l_ordre(profil.details):
        surs = [f for f in faits if not fuite(f, noms)]     # un nom d'entreprise le trahirait
        if surs and rubrique not in RUBRIQUES_TUES:
            lignes.append(f"{RUBRIQUES[rubrique]['fr']} : {'; '.join(surs)}")
    if retours:
        lignes.append(f"Retours des membres rencontrés : {retours}")
    return "\n".join(ligne for ligne in lignes if ligne)


def fiche_contact(membre: Member, profil: MemberProfile | None) -> str:
    """APRÈS le double accord : qui, où, et le lien pour lui écrire."""
    nom = " ".join(p for p in (membre.first_name, membre.last_name) if p) or (
        membre.wa_profile_name or "")
    detail = ", ".join(p for p in ((profil.role if profil else None),
                                   (profil.company if profil else None)) if p)
    entete = f"{nom} — {detail}" if nom and detail else (nom or detail)
    return f"{entete}\nhttps://wa.me/{membre.phone}"


# ── La garde d'anonymat ──────────────────────────────────────────────────────

def _organisations(profil: MemberProfile | None) -> list[str]:
    """
    Son entreprise, et celles d'avant : « ancien patron de X » dit qui c'est.
    Le nom seul, même si le modèle y a joint une fonction ou des dates.
    """
    if profil is None:
        return []
    bruts = [profil.company, *(profil.details or {}).get("organisations", [])]
    noms = [re.split(r"\s*[(,;:]|\s[–—-]\s", b)[0].strip() for b in bruts if b]
    return [n for n in noms if len(n) >= 3]


def identifiants(membre: Member, profil: MemberProfile | None) -> list[str]:
    """Ce qui trahirait la personne : prénom, nom, nom WhatsApp, entreprises, numéro."""
    termes = [membre.first_name, membre.last_name, membre.wa_profile_name,
              profil.company if profil else None, *_organisations(profil)]
    sortie = [t.strip() for t in termes if t and len(t.strip()) >= 3]
    sortie.append(membre.phone[-6:])
    return sortie


def fuite(texte: str, termes: list[str]) -> bool:
    """Le texte contient-il un de ces termes (mot entier, sans casse) ?"""
    for terme in termes:
        if re.search(rf"(?<!\w){re.escape(terme)}(?!\w)", texte, re.IGNORECASE):
            return True
    return False


# ── Les vecteurs ─────────────────────────────────────────────────────────────

_RUBRIQUES_APPORTS = {"parcours", "expertises", "secteurs_connus", "realisations", "reseau",
                      "activite", "criteres", "transmission"}
_RUBRIQUES_BESOINS = {"activite", "equipe", "defis", "criteres", "transmission"}


def texte_apports(profil: MemberProfile) -> str:
    parties = [profil.role, libelle("secteur", profil.sector, "fr"),
               libelle("stade", profil.stage, "fr"),
               "Peut apporter : " + "; ".join(profil.offers or []) if profil.offers else None,
               profil.projects,
               *(f"{RUBRIQUES[r]['fr']} : {'; '.join(faits)}"
                 for r, faits in _dans_l_ordre(profil.details) if r in _RUBRIQUES_APPORTS)]
    return ". ".join(p for p in parties if p)


def texte_besoins(profil: MemberProfile) -> str:
    parties = [profil.role, libelle("secteur", profil.sector, "fr"),
               "Cherche : " + "; ".join(profil.needs or []) if profil.needs else None,
               *(f"{RUBRIQUES[r]['fr']} : {'; '.join(faits)}"
                 for r, faits in _dans_l_ordre(profil.details) if r in _RUBRIQUES_BESOINS)]
    return ". ".join(p for p in parties if p)


# Les échecs qui ne passeront pas en réessayant : on continue sans vecteurs (le
# matching les range en dernier) plutôt que d'user la file.
ECHECS_DURABLES = {"non_configure", "non_supporte", "acces", "requete", "modele_introuvable"}


class VecteursIndisponibles(Exception):
    """Une panne passagère du fournisseur de vecteurs : la tâche sera rejouée."""


async def plonger(ctx: Contexte, membre_id: uuid.UUID) -> bool:
    """
    (Re)calcule les vecteurs du profil. Faux si le fournisseur n'est pas là ;
    lève `VecteursIndisponibles` sur une panne passagère.
    """
    async with ctx.sessions() as session:
        profil = await obtenir(session, membre_id)
        await session.commit()
    textes = [texte_apports(profil) or "-", texte_besoins(profil) or "-"]
    rendu = await ctx.llm.embed(EmbedRequest(textes, purpose="vecteurs_profil",
                                             member_id=membre_id, dimensions=DIMENSIONS))
    if not rendu.ok:
        if rendu.error_kind in ECHECS_DURABLES:
            return False
        raise VecteursIndisponibles(rendu.error_kind or "?")
    async with ctx.sessions() as session:
        profil = await obtenir(session, membre_id)
        profil.offers_embedding, profil.needs_embedding = rendu.vectors
        profil.embedding_model = rendu.model
        profil.embedded_at = maintenant()
        await session.commit()
    return True
