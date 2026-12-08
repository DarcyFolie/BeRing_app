"""
Les fournisseurs de modèles. PRIVÉS : seul `bering.llm.service` les importe.

Un fournisseur ne lève jamais pour une panne de l'API : il rend un
`LLMResult` en échec, avec une catégorie stable. Il ne compte rien non plus —
c'est le service qui compte, une fois, pour tous.
"""
from __future__ import annotations

from typing import Protocol

from bering.llm.types import EmbedRequest, EmbedResult, LLMRequest, LLMResult


class Fournisseur(Protocol):
    nom: str
    modele_par_defaut: str

    async def complete(self, modele: str, demande: LLMRequest) -> LLMResult: ...

    async def fermer(self) -> None: ...


class FournisseurDeVecteurs(Protocol):
    """Un fournisseur qui sait aussi rendre des vecteurs (Gemini)."""

    async def embed(self, modele: str, demande: EmbedRequest) -> EmbedResult: ...
