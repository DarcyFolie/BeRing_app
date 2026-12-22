"""Une seule question par message : la détection, puis la réécriture."""
from __future__ import annotations

import pytest

from bering.services import questions
from bering.textes import LANGUES, t
from tests.conftest import adherent, ecrire, sortants
from tests.faux import analyse, brancher

DOUBLE = ("C'est un profil précieux. Concrètement, que fait votre startup dans l'énergie et quel "
          "est votre principal défi en ce moment ?")


@pytest.mark.parametrize(("texte", "attendu"), [
    (DOUBLE, True),
    ("Que faites-vous ? Et depuis quand ?", True),
    ("Combien de personnes dirigiez-vous, et comment les avez-vous recrutées ?", True),
    ("Quelle est votre expertise et souhaitez-vous la partager ?", True),
    ("Hoeveel winkels had u, en hoe wilt u starters helpen?", True),
    ("What do you do and who would you like to meet?", True),
    ("Que fait votre startup ?", False),
    ("Et quel est votre principal défi ?", False),
    ("C'est clair, et votre parcours est riche. Qu'avez-vous appris ?", False),
    ("Comment mettez-vous en relation experts et startups ?", False),
    ("Que faites-vous, ou qu'avez-vous fait jusqu'ici ?", False),
    ("Hoe helpt u ondernemers en starters?", False),
    ("How do you connect experts and founders?", False),
    ("Merci, c'est noté.", False),
])
def test_doubles(texte, attendu):
    assert questions.doubles(texte) is attendu


@pytest.mark.parametrize("langue", LANGUES)
@pytest.mark.parametrize("cle", ["bienvenue", "q_role", "q_sector", "q_region", "q_projects",
                                 "q_needs", "q_offers"])
def test_nos_propres_questions_sont_simples(cle, langue):
    assert not questions.doubles(t(cle, langue))


async def _tour(ctx, client, *redactions: str) -> tuple[str, int]:
    s = brancher(ctx)
    await adherent(ctx)
    s.regle("analyse_tour", analyse("info_profil", faits={"role": "CTO"}))
    restantes = list(redactions)
    s.regle("reponse_membre", lambda d: restantes.pop(0))
    await ecrire(client, "Je suis CTO")
    await ctx.travailleur.vider()
    return (await sortants(client))[-1]["body"], len(s.appels("reponse_membre"))


async def test_une_double_question_est_reecrite(ctx, client):
    assert await _tour(ctx, client, DOUBLE, "Que fait votre startup ?") == (
        "Que fait votre startup ?", 2)


async def test_une_question_simple_part_telle_quelle(ctx, client):
    assert await _tour(ctx, client, "Que fait votre startup ?") == ("Que fait votre startup ?", 1)


async def test_une_reecriture_ratee_ne_boucle_pas(ctx, client):
    assert await _tour(ctx, client, DOUBLE, DOUBLE) == (DOUBLE, 2)
