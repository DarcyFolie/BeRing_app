"""
Les tarifs CONNUS, en dollars par million de jetons, et leur source.

Un modèle absent d'ici a un coût inconnu, et le compteur le dit (`None`) au
lieu de l'estimer : un coût deviné ressemble à un coût mesuré. Ajouter un
tarif = le recopier de la page officielle, avec la date et la plateforme.

Attention : les tarifs de Claude ci-dessous sont ceux de l'API d'Anthropic.
Claude sur Vertex (Google Cloud) a sa propre grille, à vérifier sur la page
tarifaire de Vertex AI avant de s'y fier.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Tarif:
    entree: float          # $ / M jetons d'entrée non cachés
    sortie: float          # $ / M jetons de sortie (réflexion comprise)
    entree_cachee: float   # $ / M jetons lus dans le cache
    source: str


TARIFS: dict[str, Tarif] = {
    "claude-opus-5-5": Tarif(4.00, 20.00, 0.20, "API Anthropic, relevé du 3 nov. 2026"),
    "claude-sonnet-5-5": Tarif(2.00, 10.00, 0.10, "API Anthropic, relevé du 3 nov. 2026"),
}


# L'écriture dans le cache (durée de 5 min) coûte 1,25 fois l'entrée.
FACTEUR_ECRITURE_CACHE = 1.25


def cout_usd_micro(modele: str, entree: int, sortie: int, lue_en_cache: int,
                   ecrite_en_cache: int = 0) -> int | None:
    """Le coût en micro-dollars, ou `None` si le tarif n'est pas connu.

    `entree` compte les jetons d'entrée ni lus ni écrits dans le cache (forme
    d'Anthropic, où les trois comptes sont disjoints).
    """
    tarif = TARIFS.get(modele)
    if tarif is None:
        return None
    dollars = (entree * tarif.entree
               + ecrite_en_cache * tarif.entree * FACTEUR_ECRITURE_CACHE
               + lue_en_cache * tarif.entree_cachee
               + sortie * tarif.sortie) / 1e6
    return round(dollars * 1e6)
