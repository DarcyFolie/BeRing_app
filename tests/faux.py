"""
Un faux fournisseur de modèles pour TOUS les rôles, scénarisé par usage
(`purpose`) : l'analyse rend ce que le test décide, le classement aussi, les
vecteurs sont des sacs de mots hachés (deux textes qui partagent des mots
sont proches). Aucun réseau ; chaque appel passe quand même par `LLMService`
(routage, lecture du JSON, garde de quarantaine, comptage).
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Callable
from typing import Any

from bering.llm.service import LLMService
from bering.llm.types import EmbedRequest, EmbedResult, LLMRequest, LLMResult, Usage

Regle = Callable[[LLMRequest], Any]


def analyse(*intentions: str, faits: dict | None = None, demande: dict | None = None,
            proposition: dict | None = None, raison_refus: str = "",
            expert_probable: bool = False, approfondir: str = "") -> dict[str, Any]:
    """Une sortie d'analyse COMPLÈTE (tous les champs du schéma), avec ce qu'on précise."""
    base_faits = {"prenom": "", "nom": "", "role": "", "entreprise": "", "secteur": "inconnu",
                  "taille": "inconnu", "region": "inconnu", "stade": "inconnu", "projets": "",
                  "besoins": [], "apports": [], "langues": [], "situation": "inconnu",
                  "details": []}
    base_demande = {"texte": "", "assez_precise": False, "question": "", "massive": False}
    return {"intentions": list(intentions) or ["salutation"],
            "faits": base_faits | (faits or {}),
            "demande": base_demande | (demande or {}),
            "proposition": {"code": "", "decision": "aucune"} | (proposition or {}),
            "raison_refus": raison_refus, "expert_probable": expert_probable,
            "approfondir": approfondir}


def dernier(demande: LLMRequest) -> str:
    """Le dernier tour de parole du membre."""
    return demande.messages[-1].content if demande.messages else ""


def vecteur(texte: str, dimensions: int = 768) -> list[float]:
    v = [0.0] * dimensions
    for mot in re.findall(r"\w{4,}", texte.lower()):
        v[int(hashlib.md5(mot.encode()).hexdigest(), 16) % dimensions] += 1.0
    norme = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / norme for x in v]


class Scenario:
    nom = "faux"
    modele_par_defaut = "faux-1"

    def __init__(self) -> None:
        self.regles: dict[str, Regle] = {
            "analyse_tour": lambda d: analyse(),
            "reponse_membre": lambda d: "Réponse rédigée.",
            "classement": lambda d: {"classement": [], "immediat": False},
            "suggestion": lambda d: {"candidat": "", "recherche": "", "message": ""},
            "besoin": lambda d: {"profil": "autre", "libelle": "profil rare"},
            "renvoi": lambda d: {"region": "inconnue", "lignes": []},
            "relais_refus": lambda d: "Le moment ne s'y prête pas pour cette personne.",
            "memoire": lambda d: "- Prépare une levée seed pour Verdure.",
            "nouvelles": lambda d: "Bonjour Camille ! Où en est votre levée seed ?",
        }
        self.demandes: list[LLMRequest] = []
        self.pannes: set[str] = set()
        self.vecteurs = True

    def regle(self, purpose: str, sortie: Regle | Any) -> None:
        self.regles[purpose] = sortie if callable(sortie) else (lambda d: sortie)

    def appels(self, purpose: str) -> list[LLMRequest]:
        return [d for d in self.demandes if d.purpose == purpose]

    async def complete(self, modele: str, demande: LLMRequest) -> LLMResult:
        self.demandes.append(demande)
        if demande.purpose in self.pannes:
            return LLMResult.echec(self.nom, modele, "panne")
        sortie = self.regles[demande.purpose](demande)
        texte = sortie if isinstance(sortie, str) else json.dumps(sortie, ensure_ascii=False)
        return LLMResult(ok=True, provider=self.nom, model=modele, text=texte,
                         usage=Usage(input_tokens=100, output_tokens=20))

    async def embed(self, modele: str, demande: EmbedRequest) -> EmbedResult:
        if not self.vecteurs:
            return EmbedResult.echec(self.nom, modele, "non_configure")
        return EmbedResult(ok=True, provider=self.nom, model=modele,
                           vectors=[vecteur(t, demande.dimensions) for t in demande.texts],
                           usage=Usage(input_tokens=len(demande.texts)))

    async def fermer(self) -> None:
        pass


def brancher(ctx) -> Scenario:
    """Le scénario sert tous les rôles (writer, fast, embed) du contexte."""
    scenario = Scenario()
    ctx.llm = LLMService(ctx.settings, ctx.sessions, {"claude": scenario, "gemini": scenario})
    return scenario
