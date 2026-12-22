"""
Le tour, de bout en bout : un membre écrit sur « WhatsApp » (le simulateur),
BeRing répond, la livraison est suivie. D'abord l'accord ; puis l'orchestrateur.
Les flux de l'orchestrateur lui-même : `test_orchestrateur.py`.
"""
from __future__ import annotations

import time
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select, update

from bering.core.temps import maintenant
from bering.db.models import (
    Consent,
    Direction,
    Job,
    JobStatus,
    LlmCall,
    Member,
    MemberStatus,
    Message,
    MessageStatus,
)
from bering.services import appels, langue, profil, tour
from bering.services.reception import TACHE_TOUR
from bering.textes import t
from bering.whatsapp import simulateur
from bering.whatsapp.client import ErreurWhatsApp
from tests.conftest import (
    NUMERO,
    adherent,
    ecrire,
    fil,
    membre,
    nouveau_wamid,
    poster_signe,
    sortants,
    statuts_livres,
)
from tests.faux import brancher


async def test_un_message_envoye_et_recu(ctx, client):
    """Premier message : l'accord est demandé, avec deux boutons ; la livraison est suivie."""
    await ecrire(client, "Bonjour, je cherche quelqu'un qui connaît les subsides wallons")
    assert await ctx.travailleur.vider() == 1
    await statuts_livres()
    entrant, sortant = await fil(client)
    assert (entrant["direction"], entrant["status"]) == ("in", "traite")
    assert (sortant["direction"], sortant["status"], sortant["kind"]) == ("out", "lu", "interactive")
    assert sortant["body"].startswith("Bonjour Camille ! Ici BeRing, le cercle")
    assert [b["id"] for b in sortant["buttons"]] == ["accord:oui", "accord:non"]
    [envoi] = simulateur.ENVOYES
    assert envoi["to"] == NUMERO and envoi["corps"]["interactive"]["body"]["text"] == sortant["body"]


async def test_accord_puis_reponse_redigee(ctx, client):
    scenario = brancher(ctx)
    scenario.regle("reponse_membre", "Merci Camille ! Parlez-moi de votre rôle.")
    await ecrire(client, "Bonjour")
    await ecrire(client, "je cherche un CFO")
    assert await ctx.travailleur.vider() == 1          # une rafale, un tour
    await ecrire(client, "J'accepte", bouton="accord:oui")
    await ctx.travailleur.vider()
    await statuts_livres()
    *_, sortant, invitation = await fil(client)
    assert sortant["body"] == "Merci Camille ! Parlez-moi de votre rôle."
    # L'onboarding par appel (§ 4.2) est proposé ; le texte reste l'alternative.
    assert invitation["body"].startswith("Votre lien pour l'appel d'accueil : http")
    code = invitation["body"].split("/appel/", 1)[1].split()[0]

    async with ctx.sessions() as session:
        m = (await session.execute(select(Member))).scalar_one()
        accords = (await session.execute(select(func.count()).select_from(Consent))).scalar_one()
        purposes = list((await session.execute(select(LlmCall.purpose).order_by(LlmCall.id))).scalars())
    assert (m.status, accords, m.languages) == (MemberStatus.ACTIVE, 4, ["fr"])
    assert purposes == ["analyse_tour", "reponse_membre"]
    # L'analyse lit tout ce qu'il a écrit AVANT son accord.
    [analyse] = scenario.appels("analyse_tour")
    assert "Il vient de donner son accord" in analyse.system
    assert analyse.messages[0].content == "Bonjour\nje cherche un CFO"
    [redaction] = scenario.appels("reponse_membre")
    assert redaction.system.rstrip().endswith("Réponds en français, en vouvoyant.")
    assert "Il vient d'accepter les conditions" in redaction.system
    assert "appel d'accueil de dix minutes part juste après" in redaction.system
    # L'appel d'abord : aucune question de l'accueil en texte dans ce premier message.
    assert "suivante de l'accueil" not in redaction.system
    async with ctx.sessions() as session:
        assert not (await profil.obtenir(session, m.id)).asked_fields
    async with ctx.sessions() as session:
        appel = await appels.par_code(session, code)
    assert appel is not None and appel.member_id == m.id


async def test_accord_ecrit_plutot_que_clique(ctx, client):
    await ecrire(client, "Bonjour")
    await ctx.travailleur.vider()
    await ecrire(client, "Oui !")
    await ctx.travailleur.vider()
    async with ctx.sessions() as session:
        assert (await session.execute(select(Member.status))).scalar_one() == MemberStatus.ACTIVE
    *_, sortant = await fil(client)
    assert sortant["body"] == t("bienvenue", "fr")     # pas de modèle : le texte fixe


async def test_oui_avant_toute_question_n_est_pas_un_accord(ctx, client):
    await ecrire(client, "oui")
    await ctx.travailleur.vider()
    async with ctx.sessions() as session:
        assert (await session.execute(select(Member.status))).scalar_one() == MemberStatus.PROSPECT
    [sortant] = await sortants(client)
    assert sortant["kind"] == "interactive"


async def test_accord_refuse_puis_redemande(ctx, client):
    await ecrire(client, "Bonjour")
    await ctx.travailleur.vider()
    await ecrire(client, "Non merci", bouton="accord:non")
    await ctx.travailleur.vider()
    await ecrire(client, "En fait, je veux bien")
    await ctx.travailleur.vider()
    corps = [m["body"] for m in await sortants(client)]
    assert corps[1] == t("accord_refuse", "fr")
    assert corps[2] == t("accord_rappel", "fr")
    async with ctx.sessions() as session:
        [refus] = (await session.execute(select(Consent))).scalars().all()
    assert refus.granted is False


async def test_reponse_en_neerlandais(ctx, client):
    await ecrire(client, "Hallo, ik zoek een boekhouder voor mijn bedrijf", nom=None)
    await ctx.travailleur.vider()
    [sortant] = await sortants(client)
    assert sortant["body"].startswith("Hallo! Hier BeRing")
    assert [b["titre"] for b in sortant["buttons"]] == ["Akkoord", "Nee, bedankt"]
    async with ctx.sessions() as session:
        assert (await session.execute(select(Member.preferred_language))).scalar_one() == "nl"


async def test_on_repond_dans_la_langue_du_message(ctx, client):
    """Inscrit en français ; il écrit en néerlandais : la réponse, puis la suite, en néerlandais."""
    await adherent(ctx)
    await ecrire(client, "Hallo, ik zoek een boekhouder voor mijn bedrijf")
    await ctx.travailleur.vider()
    await ecrire(client, "ok")              # rien à deviner : la dernière langue parlée
    await ctx.travailleur.vider()
    reponses = [m["body"] for m in await sortants(client)]
    assert reponses == [t("indisponible", "nl"), t("indisponible", "nl")]
    async with ctx.sessions() as session:
        assert (await session.execute(select(Member.preferred_language))).scalar_one() == "nl"


async def test_la_langue_du_debut_est_gardee_sauf_demande(ctx, client):
    """WhatsApp est strict : une phrase dans une autre langue ne change rien ; la demander, si."""
    await adherent(ctx)
    for message, attendue in (
            ("hello", "en"),                                             # provisoire
            ("Bonjour, je cherche un comptable pour mon entreprise", "fr"),   # la langue est fixée
            ("Thanks, I need the contact for my company", "fr"),
            ("Can we speak in English?", "en"),
            ("Merci, je suis dans le secteur de la santé", "en")):
        await ecrire(client, message)
        await ctx.travailleur.vider()
        assert (await sortants(client))[-1]["body"] == t("indisponible", attendue), message
        async with ctx.sessions() as session:
            assert (await session.execute(select(Member.preferred_language))
                    ).scalar_one() == attendue, message


@pytest.mark.parametrize(("texte", "attendue"), [
    ("On peut continuer en néerlandais ?", "nl"), ("Tu peux me parler en français stp", "fr"),
    ("Kunnen we Engels spreken? Schrijf in het Engels aub", "en"), ("Please reply in Dutch", "nl"),
    ("Je cherche quelqu'un pour parler anglais avec mes clients", None),
    ("I'm looking for someone who speaks French", None), ("Je parle français et anglais", None),
    ("Bonjour", None)])
def test_demander_une_langue(texte, attendue):
    assert langue.demandee(texte) == attendue


async def test_message_vocal(ctx, client):
    await adherent(ctx)
    simulateur._ENTRANTS[NUMERO] = time.time()
    charge = simulateur.notification_message("t-numero", NUMERO, None, nouveau_wamid(), "")
    brut = charge["entry"][0]["changes"][0]["value"]["messages"][0]
    del brut["text"]
    brut.update(type="audio", audio={"id": "media-1", "mime_type": "audio/ogg"})
    await poster_signe(client, charge)
    await ctx.travailleur.vider()
    *_, sortant = await fil(client)
    assert sortant["body"] == t("non_lisible", "fr")


async def test_message_trop_ancien_sans_reponse_d_office(ctx, client):
    simulateur._ENTRANTS[NUMERO] = time.time()
    il_y_a_sept_heures = int(time.time()) - 7 * 3600
    await poster_signe(client, simulateur.notification_message(
        "t-numero", NUMERO, None, nouveau_wamid(), "Bonjour", horodatage=il_y_a_sept_heures))
    await ctx.travailleur.vider()
    [entrant] = await fil(client)
    assert entrant["status"] == "ignore"


async def test_panne_passagere_l_envoi_est_rejoue_pas_la_decision(ctx, client, monkeypatch):
    """La décision est prise une fois ; seul l'ENVOI est rejoué, sans doublon au fil."""
    scenario = brancher(ctx)
    await adherent(ctx)
    vrai = ctx.whatsapp.envoyer_texte

    async def en_panne(*_args, **_kwargs):
        raise ErreurWhatsApp("HTTP 503", statut=503, passagere=True)

    monkeypatch.setattr(ctx.whatsapp, "envoyer_texte", en_panne)
    await ecrire(client, "Bonjour")
    await ctx.travailleur.vider()
    async with ctx.sessions() as session:
        job = (await session.execute(select(Job).where(Job.kind == TACHE_TOUR))).scalar_one()
    assert (job.status, job.attempts) == (JobStatus.QUEUED, 1)
    assert [(m["direction"], m["status"]) for m in await fil(client)] == [
        ("in", "traite"), ("out", "a_envoyer")]

    monkeypatch.setattr(ctx.whatsapp, "envoyer_texte", vrai)
    async with ctx.sessions() as session:
        await session.execute(update(Job).values(run_at=maintenant()))
        await session.commit()
    await ctx.travailleur.vider()
    await statuts_livres()
    assert [(m["direction"], m["status"]) for m in await fil(client)] == [
        ("in", "traite"), ("out", "lu")]
    assert len(scenario.appels("analyse_tour")) == 1     # pas de seconde décision


async def test_fenetre_fermee_chez_meta_le_message_attend(ctx, client):
    """Meta dit « hors fenêtre » : la réponse reste dans la boîte, et part au message suivant."""
    await adherent(ctx)
    await ecrire(client, "Bonjour")
    simulateur._ENTRANTS.clear()            # Meta ne voit plus la fenêtre ouverte
    await ctx.travailleur.vider()
    assert [(m["direction"], m["status"]) for m in await fil(client)] == [
        ("in", "traite"), ("out", "a_envoyer")]
    async with ctx.sessions() as session:
        assert (await session.execute(select(Job.status).where(Job.kind == TACHE_TOUR))
                ).scalar_one() == JobStatus.DONE

    await ecrire(client, "Vous êtes là ?")
    await ctx.travailleur.vider()
    await statuts_livres()
    assert [(m["direction"], m["status"]) for m in await fil(client)] == [
        ("in", "traite"), ("out", "lu"), ("in", "traite"), ("out", "lu")]


async def test_refus_definitif_de_meta(ctx, client, monkeypatch):
    await adherent(ctx)

    async def injoignable(*_args, **_kwargs):
        raise ErreurWhatsApp("HTTP 400", code=131026, statut=400)

    monkeypatch.setattr(ctx.whatsapp, "envoyer_texte", injoignable)
    await ecrire(client, "Bonjour")
    await ctx.travailleur.vider()
    entrant, sortant = await fil(client)
    assert (entrant["status"], sortant["status"]) == ("traite", "non_delivre")
    async with ctx.sessions() as session:
        assert (await session.execute(select(Job.status).where(Job.kind == TACHE_TOUR))
                ).scalar_one() == JobStatus.DONE


async def _orphelin(ctx) -> Member:
    """Un message resté « en cours » : le tour qui le traitait est tombé en route."""
    m = await membre(ctx)
    async with ctx.sessions() as session:
        session.add(Message(id=uuid.uuid4(), member_id=m.id, direction=Direction.IN,
                            kind="text", body="Bonjour", status=MessageStatus.PROCESSING,
                            wa_message_id=nouveau_wamid(),
                            wa_timestamp=maintenant() - timedelta(minutes=1)))
        await session.commit()
    return m


async def test_tour_tombe_en_route_repris(ctx, client):
    m = await _orphelin(ctx)
    await tour.jouer(ctx, {"member_id": str(m.id)})
    entrant, sortant = await fil(client)
    assert (entrant["status"], sortant["direction"]) == ("traite", "out")


async def test_orphelin_deja_repondu_pas_de_doublon(ctx, client):
    m = await _orphelin(ctx)
    async with ctx.sessions() as session:
        session.add(Message(id=uuid.uuid4(), member_id=m.id, direction=Direction.OUT,
                            kind="text", body="Bonjour !", status=MessageStatus.SENT,
                            wa_message_id=nouveau_wamid()))
        await session.commit()
    await tour.jouer(ctx, {"member_id": str(m.id)})
    assert [(x["direction"], x["status"]) for x in await fil(client)] == [
        ("in", "traite"), ("out", "envoye")]
    assert not simulateur.ENVOYES
