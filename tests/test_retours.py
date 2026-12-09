"""Le retour après une rencontre : un lien à chacun, une page sans compte, un agrégat discret."""
from __future__ import annotations

import re
import uuid
from datetime import timedelta

from sqlalchemy import select, update

from bering import demo
from bering.core.temps import maintenant
from bering.db.models import ConsentKind, Feedback, Match, MatchStatus, Member
from bering.services import membres, retours
from tests.conftest import adherent, demande_ouverte, echu, sortants, taches_en_attente
from tests.faux import brancher
from tests.test_matching import CFO, SOPHIE, _chercher, classer
from tests.test_opt_in import _clic, _proposition


async def _presentes(ctx, client) -> Match:
    """Camille (A) et Sophie (B), présentées l'une à l'autre."""
    _s, _a, _d, m = await _proposition(ctx, client, validation=False)
    await _clic(ctx, client, f"a:oui:{m.code}")
    await _clic(ctx, client, f"b:oui:{m.code}", tel=SOPHIE)
    async with ctx.sessions() as session:
        m = await session.get(Match, m.id)
    assert m.status == MatchStatus.INTRODUCED
    return m


def _jeton(texte: str) -> str:
    return re.search(r"/retour/(\S+)", texte).group(1)


async def test_un_lien_a_chacun_apres_la_presentation(ctx, client):
    m = await _presentes(ctx, client)
    assert ("demander_retour", {"match_id": str(m.id)}) in await taches_en_attente(ctx)
    await echu(ctx, "demander_retour")
    pour_a = (await sortants(client))[-1]["body"]
    pour_b = (await sortants(client, SOPHIE))[-1]["body"]
    assert pour_a.startswith("Bonjour Camille ! Il y a quelques jours, je vous ai présenté "
                             "Sophie Lambert.")
    assert "je vous ai présenté Camille Durand" in pour_b
    async with ctx.sessions() as session:
        lignes = (await session.execute(select(Feedback))).scalars().all()
    assert {x.member_id for x in lignes} == {m.member_a_id, m.member_b_id}
    # Seule l'empreinte est gardée.
    assert {x.token_hash for x in lignes} == {retours.empreinte(_jeton(pour_a)),
                                              retours.empreinte(_jeton(pour_b))}
    assert _jeton(pour_a) not in {x.token_hash for x in lignes}

    await retours.demander(ctx, {"match_id": str(m.id)})      # rejouée : rien de plus
    assert (await sortants(client))[-1]["body"] == pour_a


async def test_la_page_et_la_reponse(ctx, client):
    await _presentes(ctx, client)
    await echu(ctx, "demander_retour")
    jeton = _jeton((await sortants(client))[-1]["body"])

    page = await client.get(f"/retour/{jeton}")
    assert page.status_code == 200 and "Votre rencontre avec Sophie Lambert" in page.text
    assert page.headers["referrer-policy"] == "no-referrer"
    assert "default-src 'none'" in page.headers["content-security-policy"]
    assert page.headers["cache-control"] == "no-store"

    incomplet = await client.post(f"/retour/{jeton}", content="note=5",
                                  headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert incomplet.status_code == 400 and "Dites-nous si elle a eu lieu." in incomplet.text

    r = await client.post(f"/retour/{jeton}", content="lieu=oui&note=5&commentaire=Tr%C3%A8s+utile",
                          headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert r.status_code == 200 and "Merci" in r.text
    async with ctx.sessions() as session:
        x = (await session.execute(select(Feedback).where(
            Feedback.token_hash == retours.empreinte(jeton)))).scalar_one()
    assert (x.happened, x.rating, x.comment) == (True, 5, "Très utile")
    assert x.answered_at is not None

    # Pas de note sans rencontre ; une réponse se corrige avec le même lien.
    await client.post(f"/retour/{jeton}", content="lieu=non&note=4",
                      headers={"Content-Type": "application/x-www-form-urlencoded"})
    async with ctx.sessions() as session:
        x = await session.get(Feedback, x.id)
    assert (x.happened, x.rating, x.comment) == (False, None, None)


async def test_lien_inconnu_ou_expire(ctx, client):
    await _presentes(ctx, client)
    await echu(ctx, "demander_retour")
    jeton = _jeton((await sortants(client))[-1]["body"])
    assert (await client.get("/retour/inconnu")).status_code == 404
    async with ctx.sessions() as session:
        await session.execute(update(Feedback).values(expires_at=maintenant() - timedelta(1)))
        await session.commit()
    assert (await client.get(f"/retour/{jeton}")).status_code == 404
    assert (await client.post(f"/retour/{jeton}", content="lieu=oui")).status_code == 404


async def _rencontre_notee(ctx, a_id, b_id, *, note_par_a: int | None, eu_lieu: bool = True,
                           il_y_a: int = 10) -> None:
    """Une présentation passée entre A et B, et le retour de A sur B."""
    async with ctx.sessions() as session:
        m = Match(id=uuid.uuid4(), code=uuid.uuid4().hex[:4].upper(), member_a_id=a_id,
                  member_b_id=b_id, status=MatchStatus.INTRODUCED, score=80, reason_a="-",
                  reason_b="-", preview_a="-", preview_b="-",
                  introduced_at=maintenant() - timedelta(days=il_y_a))
        session.add(m)
        await session.flush()
        session.add(Feedback(id=uuid.uuid4(), match_id=m.id, member_id=a_id,
                             token_hash=uuid.uuid4().hex, expires_at=maintenant(),
                             happened=eu_lieu, rating=note_par_a))
        await session.commit()


async def _cercle(ctx) -> dict[str, Member]:
    ids = await demo.semer(ctx)
    await demo.vecteurs(ctx, ids)
    async with ctx.sessions() as session:
        return {x.phone: x for x in (await session.execute(
            select(Member).where(Member.id.in_(ids)))).scalars()}


async def test_l_agregat_a_partir_de_deux_retours(ctx):
    brancher(ctx)
    c = await _cercle(ctx)
    sophie = c[SOPHIE].id
    await _rencontre_notee(ctx, c["32499000102"].id, sophie, note_par_a=4)
    async with ctx.sessions() as session:
        assert await retours.agregat(session, sophie) is None          # un seul avis
    await _rencontre_notee(ctx, c["32499000103"].id, sophie, note_par_a=5)
    await _rencontre_notee(ctx, c["32499000104"].id, sophie, note_par_a=None, eu_lieu=False)
    # Ce que Sophie dit des AUTRES ne compte pas pour elle.
    await _rencontre_notee(ctx, sophie, c["32499000105"].id, note_par_a=1)
    async with ctx.sessions() as session:
        agregat = await retours.agregat(session, sophie)
    assert agregat == retours.Agregat(2, 4.5)
    assert retours.ligne(agregat, "fr") == "2 rencontres via BeRing, jugées utiles (4,5/5)"
    assert retours.ligne(agregat, "en") == "2 meetings through BeRing, rated useful (4.5/5)"


async def test_qui_refuse_l_agregat_ne_compte_dans_aucune_moyenne(ctx):
    brancher(ctx)
    c = await _cercle(ctx)
    sophie, refuse = c[SOPHIE].id, c["32499000103"].id
    await _rencontre_notee(ctx, c["32499000102"].id, sophie, note_par_a=4)
    await _rencontre_notee(ctx, refuse, sophie, note_par_a=1)
    await _rencontre_notee(ctx, c["32499000104"].id, sophie, note_par_a=5)
    async with ctx.sessions() as session:
        # Un accord, puis un retrait : la DERNIÈRE décision compte.
        await membres.consentir(session, refuse, ConsentKind.AGGREGATED_FEEDBACK, accorde=True,
                                version="v", source="whatsapp")
        await membres.consentir(session, refuse, ConsentKind.AGGREGATED_FEEDBACK, accorde=False,
                                version="v", source="site")
        await session.commit()
        assert await retours.agregat(session, sophie) == retours.Agregat(2, 4.5)


async def test_l_agregat_sur_la_carte_et_au_classement(ctx, client):
    s = brancher(ctx)
    s.regle("classement", classer("levées de fonds seed"))
    c = await _cercle(ctx)
    for tel, note in (("32499000102", 4), ("32499000103", 5)):
        await _rencontre_notee(ctx, c[tel].id, c[SOPHIE].id, note_par_a=note)
    a = await adherent(ctx)
    await _chercher(ctx, await demande_ouverte(ctx, a.id, CFO))
    [classement] = s.appels("classement")
    assert ("Retours des membres rencontrés : 2 rencontres via BeRing, jugées utiles (4,5/5)"
            in classement.messages[0].content)
    [proposition] = await sortants(client)
    assert "• 2 rencontres via BeRing, jugées utiles (4,5/5)" in proposition["body"]
