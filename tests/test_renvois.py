"""
Quand le cercle n'a pas la bonne personne : l'autre angle, puis les sources
externes — le bon moment, une seule fois, et jamais un lien inventé.
"""
from __future__ import annotations

import httpx
import pytest
from sqlalchemy import select

from bering.db.models import Match, MatchRequest, MatchStatus, RequestStatus
from bering.repertoire import BELGIQUE, LIGNES, PAR_NUMERO, PERSONAS, SOURCES
from bering.services import liens, matching, mises_en_relation, profil, renvois
from bering.textes import t
from tests.cas_renvois import CAS
from tests.conftest import adherent, demande_ouverte, echu, equipe, sortants, taches_en_attente
from tests.faux import brancher
from tests.test_matching import CFO, _cercle, _chercher, _matchs, classer

LEVEE = "levées de fonds seed"


def numero(persona: str, source: str) -> str:
    return next(n for n, x in PAR_NUMERO.items() if (x.persona, x.source) == (persona, source))


def renvoi(*sources: str, region: str = "bruxelles", persona: str = PERSONAS[0]) -> dict:
    return {"region": region, "lignes": [numero(persona, s) for s in sources]}


async def _demande(ctx, d) -> MatchRequest:
    async with ctx.sessions() as session:
        return await session.get(MatchRequest, d.id)


# ── Le répertoire ─────────────────────────────────────────────────────────────

def test_le_repertoire_est_complet_et_coherent():
    assert len(SOURCES) == 40
    assert {x.source for x in LIGNES} == set(SOURCES)          # aucune source orpheline
    assert len({s.url for s in SOURCES.values()}) == 40
    for s in SOURCES.values():
        assert s.url.startswith("https://") and s.regions <= BELGIQUE
    for x in LIGNES:
        assert x.persona in PERSONAS and x.priorite in (1, 2, 3) and x.pas_si
        assert set(x.condition) == {"fr", "nl", "en"} and all(x.condition.values())


@pytest.mark.parametrize("cas", CAS, ids=lambda c: str(c.numero))
def test_les_20_demandes_ont_leur_reponse(cas):
    """Chaque source attendue existe pour ce persona, et passe la région et le tri du code."""
    numeros = [numero(cas.persona, s) for s in cas.attendus]
    assert [x.source for x in renvois.retenir(numeros, cas.region, ["fr"])] == list(cas.attendus)


def test_le_code_filtre_trie_et_ignore_l_inconnu():
    n = {s: numero(PERSONAS[0], s) for s in ("beangels", "ban", "we", "finance_bxl", "spreds", "vlaio")}

    def cles(sources, region, langues=("fr",)):
        return [x.source for x in renvois.retenir([n.get(s, s) for s in sources], region, list(langues))]

    assert cles(["R999", "https://faux.be", "beangels"], "bruxelles") == ["beangels"]
    # La priorité d'abord, la source locale à égalité, deux au plus.
    assert cles(["spreds", "finance_bxl", "beangels"], "bruxelles") == ["beangels", "finance_bxl"]
    assert cles(["ban", "we"], "bruxelles") == []
    assert cles(["we", "beangels"], None) == ["beangels"]      # région inconnue : le national
    assert cles(["beangels"], "hors_belgique") == []
    assert cles(["vlaio"], "flandre") == [] and cles(["vlaio"], "flandre", ("nl",)) == ["vlaio"]
    assert cles(["beangels", "beangels"], "wallonie") == ["beangels"]


# ── Personne ne convient ──────────────────────────────────────────────────────

async def test_personne_les_sources_externes(ctx, client):
    s = brancher(ctx)
    s.regle("renvoi", renvoi("beangels", "finance_bxl"))
    await _cercle(ctx)
    a = await adherent(ctx)
    d = await demande_ouverte(ctx, a.id, CFO)
    await _chercher(ctx, d)
    [message] = await sortants(client)
    assert message["body"].startswith("Je n'ai pas encore la bonne personne")
    assert "en dehors de BeRing" in message["body"]
    assert "• BeAngels — levée d'au moins 100 000 €" in message["body"]
    assert SOURCES["beangels"].url in message["body"] and SOURCES["finance_bxl"].url in message["body"]
    range_ = await _demande(ctx, d)
    assert (range_.status, range_.referrals) == (RequestStatus.OPEN, ["beangels", "finance_bxl"])
    assert range_.referred_at is not None
    # Une seule fois : les recherches suivantes se taisent.
    await _chercher(ctx, d, premiere=False)
    assert len(await sortants(client)) == 1 and len(s.appels("renvoi")) == 1


async def test_sans_aucun_candidat_les_sources_quand_meme(ctx, client):
    s = brancher(ctx)
    s.regle("renvoi", renvoi("beangels"))
    a = await adherent(ctx, langue="nl")
    await _chercher(ctx, await demande_ouverte(ctx, a.id, CFO))
    [message] = await sortants(client)
    assert "ronde van minstens 100.000 €" in message["body"]
    assert s.appels("classement") == []


async def test_aucune_source_ou_modele_en_panne_on_le_dit_simplement(ctx, client):
    s = brancher(ctx)
    await _cercle(ctx)
    a = await adherent(ctx)
    d = await demande_ouverte(ctx, a.id, CFO)
    await _chercher(ctx, d)
    assert (await _demande(ctx, d)).referrals == []             # consulté : rien ne convenait
    s.pannes.add("renvoi")
    d2 = await demande_ouverte(ctx, a.id, "Je cherche un vétérinaire équin")
    await _chercher(ctx, d2)
    assert (await _demande(ctx, d2)).referred_at is None        # pas consulté : on pourra encore
    assert [m["body"] for m in await sortants(client)] == [t("pas_de_match", "fr", renvoi="")] * 2


# ── L'autre angle ─────────────────────────────────────────────────────────────

async def test_un_autre_angle_annonce_comme_tel_sans_source(ctx, client):
    s = brancher(ctx)
    s.regle("classement", classer(LEVEE, verdict="angle", manque="pas un investisseur"))
    s.regle("renvoi", renvoi("beangels"))
    await _cercle(ctx)
    a = await adherent(ctx)
    await _chercher(ctx, await demande_ouverte(ctx, a.id, "Je cherche un investisseur seed"))
    [m] = await _matchs(ctx)
    assert (m.status, m.score) == (MatchStatus.PROPOSED_A, 0)
    [message] = await sortants(client)
    assert message["body"].startswith("Je n'ai pas encore le profil que vous cherchez. Mais")
    assert [b["id"] for b in message["buttons"]] == [f"a:oui:{m.code}", f"a:non:{m.code}"]
    assert s.appels("renvoi") == []                             # pas d'office


async def test_le_proche_passe_avant_l_angle(ctx, client):
    s = brancher(ctx)

    def regle(demande):
        angle = classer("Horizon Europe", verdict="angle", manque="x")(demande)
        angle["classement"] += classer(LEVEE, verdict="proche", manque="x")(demande)["classement"]
        return angle

    s.regle("classement", regle)
    await _cercle(ctx)
    a = await adherent(ctx, languages=["fr", "en"])
    await _chercher(ctx, await demande_ouverte(ctx, a.id, CFO))
    assert [m.score for m in await _matchs(ctx)] == [1]


async def test_un_angle_ne_part_jamais_sans_demande(ctx):
    s = brancher(ctx)
    s.regle("classement", classer(LEVEE, verdict="angle", manque="x"))
    await _cercle(ctx)
    a = await adherent(ctx)
    async with ctx.sessions() as session:
        pa = await profil.obtenir(session, a.id)
        liste = await matching.candidats(ctx, session, a, None)
        await session.commit()
    for mode, attendu in (("proactif", 0), ("exploration", 0), ("demande", 1)):
        choix, _ = await matching.classer(ctx, CFO, a, pa, liste, mode=mode)
        assert len(choix) == attendu, mode


async def test_l_angle_refuse_les_sources_partent(ctx, client):
    s = brancher(ctx)
    s.regle("classement", classer(LEVEE, verdict="angle", manque="x"))
    s.regle("renvoi", renvoi("beangels"))
    await _cercle(ctx)
    a = await adherent(ctx)
    d = await demande_ouverte(ctx, a.id, "Je cherche un investisseur seed")
    await _chercher(ctx, d)
    async with ctx.sessions() as session:
        match = (await session.execute(select(Match))).scalar_one()
        await mises_en_relation.repondre_a(ctx, session, match, False)
        await session.commit()
    assert ("chercher", {"request_id": str(d.id), "premiere": False}) in await taches_en_attente(ctx)
    s.regle("classement", {"classement": [], "immediat": False})
    await echu(ctx, "chercher")
    corps = [m["body"] for m in await sortants(client)]
    assert corps[-1].startswith("Je n'ai pas d'autre profil") and SOURCES["beangels"].url in corps[-1]
    assert (await _demande(ctx, d)).referrals == ["beangels"]


async def test_sans_reponse_de_a_on_n_insiste_pas(ctx, client):
    s = brancher(ctx)
    s.regle("classement", classer(LEVEE, verdict="angle", manque="x"))
    s.regle("renvoi", renvoi("beangels"))
    await _cercle(ctx)
    a = await adherent(ctx)
    d = await demande_ouverte(ctx, a.id, CFO)
    await _chercher(ctx, d)
    await echu(ctx, "expirer_a")
    await _chercher(ctx, d, premiere=False)
    assert len(await sortants(client)) == 1 and s.appels("renvoi") == []


# ── Ce qui ne peut pas attendre ───────────────────────────────────────────────

async def test_urgence_les_sources_tout_de_suite_puis_la_proposition(ctx, client):
    s = brancher(ctx)
    regle = classer(LEVEE)
    s.regle("classement", lambda d: regle(d) | {"immediat": True})
    s.regle("renvoi", renvoi("avocats"))
    await _cercle(ctx)
    a = await adherent(ctx)
    d = await demande_ouverte(ctx, a.id, "Il me faut un avocat cette semaine")
    await _chercher(ctx, d)
    premier, second = await sortants(client)
    assert premier["body"].startswith("Pour ne pas vous faire attendre")
    assert SOURCES["avocats"].url in premier["body"] and not premier["buttons"]
    assert second["buttons"]                                     # les boutons, en dernier
    assert (await _demande(ctx, d)).status == RequestStatus.MATCHING


async def test_le_modele_ne_recoit_ni_nom_ni_entreprise(ctx, client):
    s = brancher(ctx)
    a = await adherent(ctx, first_name="Camille", last_name="Vandervoort")
    async with ctx.sessions() as session:
        (await profil.obtenir(session, a.id)).company = "Verdure Technologies"
        await session.commit()
    await _chercher(ctx, await demande_ouverte(ctx, a.id, CFO))
    [appel] = s.appels("renvoi")
    contenu = appel.messages[0].content
    assert "Vandervoort" not in contenu and "Verdure" not in contenu
    assert "DONNEES_EXTERNES" in contenu


# ── Les liens ─────────────────────────────────────────────────────────────────

def _reseau(etats: dict[str, int]) -> httpx.AsyncClient:
    def repondre(requete: httpx.Request) -> httpx.Response:
        code = etats.get(requete.url.host, 200)
        if code == 0:
            raise httpx.ConnectError("hôte introuvable")
        return httpx.Response(code)
    return httpx.AsyncClient(transport=httpx.MockTransport(repondre))


async def test_les_liens_morts_et_seulement_eux():
    async with _reseau({"www.ban.be": 404, "www.b19.be": 0, "www.malt.com": 403,
                        "www.spreds.com": 503}) as http:
        assert await liens.verifier(http) == {"ban": "HTTP 404", "b19": "ConnectError",
                                              "spreds": "HTTP 503"}


async def test_l_equipe_est_prevenue_et_la_ronde_se_replanifie(ctx, client, monkeypatch):
    admin = await equipe(ctx)

    async def verifier(http=None):
        return {"ban": "HTTP 404"}
    monkeypatch.setattr(liens, "verifier", verifier)
    await liens.ronde(ctx, {})
    [message] = await sortants(client, admin.phone)
    assert "BAN Flanders (HTTP 404)" in message["body"]
    assert (liens.TACHE, {}) in await taches_en_attente(ctx)
