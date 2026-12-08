"""
Lire une notification de Meta : des messages reçus, des statuts de livraison.

Fonctions pures, sans base ni réseau. Ce qui n'est pas compris est ignoré en
silence (Meta ajoute des champs et des types au fil des versions) ; ce qui est
mal formé aussi — on ne refuse jamais une notification signée, sans quoi Meta
la rejoue en boucle.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from bering.core import telephone
from bering.core.temps import depuis_horodatage, maintenant

# Les types qui portent du texte lisible.
LISIBLES = {"text", "interactive", "button"}


@dataclass(frozen=True)
class MessageEntrant:
    wamid: str
    telephone: str          # forme rangée (E.164 sans « + »)
    nom_profil: str | None
    horodatage: datetime
    genre: str              # text, interactive, button, audio, image…
    texte: str | None       # le texte, le titre d'un choix, ou la légende d'un média
    en_reponse_a: str | None
    choix_id: str | None    # l'identifiant d'un bouton ou d'une ligne de liste


@dataclass(frozen=True)
class StatutLivraison:
    wamid: str
    statut: str             # sent, delivered, read, failed
    horodatage: datetime
    code_erreur: int | None
    titre_erreur: str | None


Evenement = MessageEntrant | StatutLivraison


def lire(charge: dict[str, Any], phone_number_id: str) -> list[Evenement]:
    evenements: list[Evenement] = []
    for entree in charge.get("entry") or []:
        for changement in entree.get("changes") or []:
            if changement.get("field") != "messages":
                continue
            valeur = changement.get("value") or {}
            # Une application Meta peut servir plusieurs numéros : on ne lit que
            # ce qui s'adresse au nôtre.
            if (valeur.get("metadata") or {}).get("phone_number_id") != phone_number_id:
                continue
            noms = {c.get("wa_id"): (c.get("profile") or {}).get("name")
                    for c in valeur.get("contacts") or []}
            for brut in valeur.get("messages") or []:
                message = _message(brut, noms)
                if message is not None:
                    evenements.append(message)
            for brut in valeur.get("statuses") or []:
                statut = _statut(brut)
                if statut is not None:
                    evenements.append(statut)
    return evenements


def _horodatage(brut: Any) -> datetime:
    try:
        return depuis_horodatage(brut)
    except (TypeError, ValueError):
        return maintenant()


def _message(brut: dict[str, Any], noms: dict[Any, Any]) -> MessageEntrant | None:
    wamid, expediteur = brut.get("id"), brut.get("from")
    if not wamid or not expediteur:
        return None
    try:
        numero = telephone.normaliser(str(expediteur))
    except telephone.NumeroInvalide:
        return None
    genre = str(brut.get("type") or "unknown")
    texte, choix = _texte_et_choix(genre, brut)
    contexte = brut.get("context") or {}
    return MessageEntrant(
        wamid=str(wamid), telephone=numero, nom_profil=noms.get(expediteur),
        horodatage=_horodatage(brut.get("timestamp")), genre=genre[:16],
        texte=texte, en_reponse_a=contexte.get("id"), choix_id=choix)


def _texte_et_choix(genre: str, brut: dict[str, Any]) -> tuple[str | None, str | None]:
    if genre == "text":
        return (brut.get("text") or {}).get("body"), None
    if genre == "interactive":
        inter = brut.get("interactive") or {}
        reponse = inter.get("button_reply") or inter.get("list_reply") or {}
        return reponse.get("title"), reponse.get("id")
    if genre == "button":   # bouton de réponse rapide d'un modèle de message
        bouton = brut.get("button") or {}
        return bouton.get("text"), bouton.get("payload")
    if genre in ("image", "video", "document"):
        return (brut.get(genre) or {}).get("caption"), None
    if genre == "reaction":
        return (brut.get("reaction") or {}).get("emoji"), None
    return None, None


def _statut(brut: dict[str, Any]) -> StatutLivraison | None:
    wamid, statut = brut.get("id"), brut.get("status")
    if not wamid or statut not in ("sent", "delivered", "read", "failed"):
        return None
    erreur = (brut.get("errors") or [{}])[0]
    code = erreur.get("code")
    return StatutLivraison(
        wamid=str(wamid), statut=statut, horodatage=_horodatage(brut.get("timestamp")),
        code_erreur=int(code) if isinstance(code, int | str) and str(code).isdigit() else None,
        titre_erreur=(erreur.get("title") or None) and str(erreur.get("title"))[:200])
