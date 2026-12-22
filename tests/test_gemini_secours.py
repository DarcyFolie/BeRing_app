"""Le secours de Gemini : quand le principal échoue, et quand il tarde."""
from __future__ import annotations

import asyncio

import pytest

from bering.llm.fournisseurs.gemini import Gemini
from bering.llm.types import LLMMessage, LLMRequest, LLMResult

DEMANDE = LLMRequest(system="", messages=[LLMMessage("user", "Bonjour")], purpose="test")


def _gemini(principal, secours) -> tuple[Gemini, list[str]]:
    """Chaque modèle : (délai en secondes, code d'erreur ou None)."""
    g = Gemini(None, "principal", "secours")
    g.patience = 0.05
    journal: list[str] = []

    async def appel(modele, demande):
        delai, code = principal if modele == "principal" else secours
        journal.append(modele)
        try:
            await asyncio.sleep(delai)
        except asyncio.CancelledError:
            journal.append(f"{modele} abandonné")
            raise
        if code:
            return LLMResult.echec("gemini", modele, "panne"), code
        return LLMResult(ok=True, provider="gemini", model=modele, text="ok"), None

    g._appel = appel
    return g, journal


@pytest.mark.parametrize("principal, secours, modele, ok", [
    ((0, None), (0, None), "principal", True),        # à l'heure : jamais de secours
    ((0, 503), (0, None), "secours", True),           # en panne : bascule
    ((0, 400), (0, None), "principal", False),        # requête refusée : inutile d'insister
    ((5, None), (0, None), "secours", True),          # engorgé : le secours passe devant
    ((0.1, None), (5, None), "principal", True),      # en retard, mais premier quand même
    ((0.1, None), (0, 503), "principal", True),       # secours en panne : on attend le principal
])
async def test_secours(principal, secours, modele, ok):
    g, _ = _gemini(principal, secours)
    r = await asyncio.wait_for(g.complete("principal", DEMANDE), 2)
    assert (r.model, r.ok) == (modele, ok)


async def test_l_appel_en_retard_est_abandonne():
    g, journal = _gemini((5, None), (0, None))
    await g.complete("principal", DEMANDE)
    await asyncio.sleep(0)
    assert journal == ["principal", "secours", "principal abandonné"]
