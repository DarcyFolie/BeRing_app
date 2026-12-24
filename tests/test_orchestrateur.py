"""
L'orchestrateur d'un membre qui a déjà donné son accord : profil, accueil,
demandes, pause, suppression, garde d'anonymat. Le modèle est un scénario
(`tests/faux.py`) : on vérifie ce que le CODE fait de ce que le modèle dit.
"""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select

from bering.core.temps import maintenant
from bering.db.models import (
    Match,
    MatchRequest,
    MatchStatus,
    Member,
    MemberProfile,
    MemberStatus,
    MemberType,
    RequestStatus,
)
from bering.repertoire import PAR_NUMERO, SOURCES
from bering.services import envoi, profil
from bering.textes import t
from tests.conftest import (
    ADMIN,
    adherent,
    demande_ouverte,
    ecrire,
    equipe,
    sortants,
    taches_en_attente,
    taches_faites,
)
from tests.faux import analyse, brancher


async def _profil(ctx) -> MemberProfile:
    async with ctx.sessions() as session:
        return (await session.execute(select(MemberProfile))).scalar_one()


async def _tour(ctx, client, texte: str, **options) -> None:
    await ecrire(client, texte, **options)
    await ctx.travailleur.vider()


async def test_profil_retenu_puis_question_suivante(ctx, client):
    s = brancher(ctx)
    await adherent(ctx)
    s.regle("analyse_tour", analyse("info_profil", faits={
        "role": "CFO", "entreprise": "Finexa", "secteur": "finance"}))
    await _tour(ctx, client, "Je suis CFO chez Finexa, dans la finance")
    p = await _profil(ctx)
    assert (p.role, p.company, p.sector) == ("CFO", "Finexa", "finance")
    assert p.field_sources == {"role": "ia", "company": "ia", "sector": "ia"}
    assert p.asked_fields == ["region"]
    [redaction] = s.appels("reponse_membre")
    assert "où il est basé (Bruxelles, Wallonie, Flandre)" in redaction.system
    assert "Tu viens de retenir de lui : rôle, entreprise, secteur." in redaction.system
    assert ("plonger", {"member_id": str(p.member_id)}) in await taches_en_attente(ctx)


async def test_categorie_inventee_jamais_rangee(ctx, client):
    s = brancher(ctx)
    await adherent(ctx)
    s.regle("analyse_tour", analyse("info_profil", faits={"secteur": "aéronautique",
                                                          "region": "inconnu"}))
    await _tour(ctx, client, "Je travaille dans l'aéronautique")
    p = await _profil(ctx)
    assert (p.sector, p.region) == (None, None)


async def test_question_restee_sans_reponse_pas_reposee_puis_resume(ctx, client):
    s = brancher(ctx)
    await adherent(ctx)
    s.regle("analyse_tour", analyse("info_profil", faits={"role": "fondatrice"}))
    await _tour(ctx, client, "Je suis fondatrice")
    s.regle("analyse_tour", analyse("salutation"))
    for _ in range(5):
        await _tour(ctx, client, "Merci")
    p = await _profil(ctx)
    assert p.asked_fields == ["sector", "region", "projects", "needs", "offers"]
    assert p.summary_sent_at is not None          # tout a été demandé une fois : le résumé part
    *_, redaction, resume = await sortants(client)
    assert redaction["body"] == "Réponse rédigée."
    assert resume["body"].startswith("Voici ce que j'ai retenu de vous")
    assert "• Rôle : fondatrice" in resume["body"]
    assert [b["id"] for b in resume["buttons"]] == ["profil:ok"]

    await _tour(ctx, client, "C'est juste", bouton="profil:ok")
    assert (await _profil(ctx)).confirmed_at is not None
    # La fin de l'accueil : BeRing viendra de lui-même, et demande s'il cherche quelqu'un.
    assert (await sortants(client))[-1]["body"] == (
        t("profil_confirme", "fr") + "\n\n" + t("profil_recherche", "fr"))


async def test_profil_confirme_ne_redemande_pas_ce_qu_il_cherche(ctx, client):
    """Une demande déjà en cours : on ne lui demande pas s'il cherche quelqu'un."""
    brancher(ctx)
    m = await adherent(ctx)
    async with ctx.sessions() as session:
        session.add(MatchRequest(id=uuid.uuid4(), member_id=m.id, status=RequestStatus.OPEN,
                                 body="Cherche un CFO", clarifications=0, source="whatsapp",
                                 expires_at=maintenant() + timedelta(days=30)))
        await session.commit()
    await _tour(ctx, client, "C'est juste", bouton="profil:ok")
    assert (await sortants(client))[-1]["body"] == t("profil_confirme", "fr")


async def test_un_mot_de_reaction_une_fois_sur_trois(ctx, client):
    s = brancher(ctx)
    await adherent(ctx)
    s.regle("analyse_tour", analyse("info_profil", faits={"role": "CTO"}))
    for _ in range(4):
        await _tour(ctx, client, "Voilà")
    droit = ["Va DROIT à la question" in x.system for x in s.appels("reponse_membre")]
    assert droit == [True, True, False, True]


async def test_correction_du_membre_jamais_ecrasee_par_l_ia(ctx, client):
    s = brancher(ctx)
    await adherent(ctx)
    s.regle("analyse_tour", analyse("correction_profil", faits={"region": "flandre"}))
    await _tour(ctx, client, "Non, je suis à Gand")
    s.regle("analyse_tour", analyse("info_profil", faits={"region": "wallonie"}))
    await _tour(ctx, client, "On a aussi un dépôt à Namur")
    p = await _profil(ctx)
    assert (p.region, p.field_sources["region"]) == ("flandre", "membre")


async def test_apports_deduits_s_ajoutent_corriges_remplacent(ctx, client):
    s = brancher(ctx)
    await adherent(ctx)
    s.regle("analyse_tour", analyse("info_profil", faits={"apports": ["levées de fonds"]}))
    await _tour(ctx, client, "J'ai fait deux levées")
    s.regle("analyse_tour", analyse("info_profil", faits={"apports": ["recrutement"]}))
    await _tour(ctx, client, "Et j'ai recruté 40 personnes")
    assert (await _profil(ctx)).offers == ["levées de fonds", "recrutement"]
    s.regle("analyse_tour", analyse("correction_profil", faits={"apports": ["recrutement"]}))
    await _tour(ctx, client, "En fait, oubliez les levées")
    assert (await _profil(ctx)).offers == ["recrutement"]


async def _demandes(ctx) -> list[MatchRequest]:
    async with ctx.sessions() as session:
        return list((await session.execute(
            select(MatchRequest).order_by(MatchRequest.created_at))).scalars())


def _floue(texte: str, question: str) -> dict:
    return analyse("demande", demande={"texte": texte, "assez_precise": False,
                                       "question": question})


async def test_demande_floue_deux_precisions_au_plus(ctx, client):
    s = brancher(ctx)
    await adherent(ctx)
    s.regle("analyse_tour", _floue("Cherche quelqu'un pour la finance", "Pour quoi faire ?"))
    await _tour(ctx, client, "Je cherche quelqu'un pour la finance")
    [d] = await _demandes(ctx)
    assert (d.status, d.clarifications) == (RequestStatus.DRAFT, 1)
    # Vague la première fois : pas de question, les pistes du cercle (ici : aucune).
    redaction = s.appels("reponse_membre")[-1].system
    assert "Ne pose aucune question" in redaction and "Pour quoi faire" not in redaction
    assert "question suivante de l'accueil" not in redaction
    assert (await sortants(client))[-1]["body"] == t("pistes_aucune", "fr")

    s.regle("analyse_tour", analyse("precision_demande", demande={
        "texte": "Cherche quelqu'un pour une levée", "assez_precise": False,
        "question": "Quel montant ?"}))
    await _tour(ctx, client, "Pour une levée")
    assert "Pose-lui cette question sur sa demande : « Quel montant ? »" in \
        s.appels("reponse_membre")[-1].system
    s.regle("analyse_tour", analyse("precision_demande", demande={
        "texte": "Cherche quelqu'un pour une levée, montant à voir", "assez_precise": False,
        "question": "Quel calendrier ?"}))
    await _tour(ctx, client, "Je ne sais pas encore")
    [d] = await _demandes(ctx)
    # Les pistes puis une question : la troisième n'est pas posée, la recherche part.
    assert (d.status, d.clarifications, d.body) == (
        RequestStatus.OPEN, 2, "Cherche quelqu'un pour une levée, montant à voir")
    assert ("expirer_demande", {"request_id": str(d.id)}) in await taches_en_attente(ctx)
    assert "la recherche est lancée" in s.appels("reponse_membre")[-1].system
    # La recherche est partie aussitôt ; personne dans le cercle : il le sait, franchement.
    assert [len(s.appels("classement")), (await sortants(client))[-1]["body"]] == [
        0, t("pas_de_match", "fr", renvoi="")]


async def test_demande_sans_modele_redacteur_texte_fixe(ctx, client):
    s = brancher(ctx)
    await adherent(ctx)
    s.pannes.add("reponse_membre")
    s.regle("analyse_tour", analyse("demande", demande={
        "texte": "Cherche un avocat en droit des sociétés", "assez_precise": True}))
    await _tour(ctx, client, "Je cherche un avocat d'affaires")
    assert [m["body"] for m in await sortants(client)] == [
        t("recherche_lancee", "fr"), t("pas_de_match", "fr", renvoi="")]


async def test_demande_massive_refusee(ctx, client):
    s = brancher(ctx)
    await adherent(ctx)
    s.regle("analyse_tour", analyse("demande", demande={
        "texte": "Cherche 50 clients", "assez_precise": True, "massive": True}))
    await _tour(ctx, client, "Trouvez-moi 50 clients")
    assert await _demandes(ctx) == []
    assert [m["body"] for m in await sortants(client)] == [t("demande_massive", "fr")]
    assert not s.appels("reponse_membre")


async def test_un_expert_demande_comme_tout_le_monde(ctx, client):
    """Le cercle d'abord, puis les sources externes ; et son besoin compte pour l'équipe."""
    s = brancher(ctx)
    s.regle("renvoi", {"region": "wallonie", "lignes": [
        next(n for n, x in PAR_NUMERO.items() if (x.persona, x.source) == ("expert", "avocats"))]})
    await adherent(ctx, member_type=MemberType.EXPERT)
    s.regle("analyse_tour", analyse("demande", demande={
        "texte": "Cherche un avocat", "assez_precise": True}))
    await _tour(ctx, client, "Je cherche un avocat")
    [d] = await _demandes(ctx)
    assert (d.status, d.referrals) == (RequestStatus.OPEN, ["avocats"]) and d.uncovered_at
    assert SOURCES["avocats"].url in (await sortants(client))[-1]["body"]


async def test_trois_demandes_en_cours_au_plus(ctx, client):
    s = brancher(ctx)
    m = await adherent(ctx)
    for i in range(3):
        await demande_ouverte(ctx, m.id, f"Demande {i}")
    s.regle("analyse_tour", analyse("demande", demande={"texte": "Encore une",
                                                         "assez_precise": True}))
    await _tour(ctx, client, "Et aussi un designer")
    assert len(await _demandes(ctx)) == 3
    assert (await sortants(client))[-1]["body"] == t("trop_de_demandes", "fr")


async def test_pause_puis_reprise_relance_les_demandes(ctx, client):
    s = brancher(ctx)
    m = await adherent(ctx)
    d = await demande_ouverte(ctx, m.id, "Cherche un CFO")
    s.regle("analyse_tour", analyse("pause"))
    await _tour(ctx, client, "Mettez-moi en pause")
    s.regle("analyse_tour", analyse("reprise"))
    async with ctx.sessions() as session:
        assert (await session.get(Member, m.id)).status == MemberStatus.PAUSED
    await _tour(ctx, client, "Je reprends")
    async with ctx.sessions() as session:
        assert (await session.get(Member, m.id)).status == MemberStatus.ACTIVE
    assert [x["body"] for x in await sortants(client)] == [t("pause", "fr"), t("reprise", "fr")]
    assert await taches_faites(ctx, "chercher") == [{"request_id": str(d.id), "premiere": False}]


async def test_suppression_l_equipe_est_prevenue(ctx, client):
    s = brancher(ctx)
    await equipe(ctx)
    await adherent(ctx, first_name="Camille")
    s.regle("analyse_tour", analyse("suppression"))
    await _tour(ctx, client, "Supprimez mes données")
    assert (await sortants(client))[-1]["body"] == t("suppression_equipe", "fr")
    [alerte] = await sortants(client, ADMIN)
    assert alerte["body"].startswith("Demande de suppression des données : Camille (+32470123456)")


async def test_expert_probable_signale_une_seule_fois(ctx, client):
    s = brancher(ctx)
    await equipe(ctx)
    await adherent(ctx)
    s.regle("analyse_tour", analyse("info_profil", faits={"role": "ancien DG, retraité"},
                                    expert_probable=True))
    await _tour(ctx, client, "Je suis retraité et j'aimerais aider")
    await _tour(ctx, client, "Vraiment, j'ai du temps")
    [alerte] = await sortants(client, ADMIN)
    assert "Expert probable" in alerte["body"] and "type +32470123456 expert" in alerte["body"]


async def test_analyse_en_panne_texte_fixe_rien_de_retenu(ctx, client):
    s = brancher(ctx)
    await adherent(ctx)
    s.pannes.add("analyse_tour")
    await _tour(ctx, client, "Je cherche un CFO")
    assert [m["body"] for m in await sortants(client)] == [t("indisponible", "fr")]
    assert await _demandes(ctx) == []


async def test_voir_son_profil(ctx, client):
    s = brancher(ctx)
    await adherent(ctx)
    s.regle("analyse_tour", analyse("info_profil", "voir_profil", faits={"role": "CEO"}))
    await _tour(ctx, client, "Je suis CEO. Que savez-vous de moi ?")
    reponse, resume = await sortants(client)
    assert reponse["body"] == "Réponse rédigée."
    assert "• Rôle : CEO" in resume["body"] and resume["buttons"][0]["id"] == "profil:ok"
    s.regle("analyse_tour", analyse("voir_profil"))
    await _tour(ctx, client, "Et donc ?")
    assert (await sortants(client))[-1]["body"].startswith("Voici ce que j'ai retenu")
    assert len(s.appels("reponse_membre")) == 1     # le résumé seul suffit


async def _proposition_en_cours(ctx, a: Member) -> Match:
    """Une proposition à A d'un membre B nommé, dont l'entreprise est connue."""
    from tests.conftest import adherent as creer
    b = await creer(ctx, "32499000199", first_name="Marc", last_name="Dubois")
    async with ctx.sessions() as session:
        pb = await profil.obtenir(session, b.id)
        pb.company, pb.role = "Dubois & Associés", "avocat"
        x = Match(id=uuid.uuid4(), code="K7M2", member_a_id=a.id, member_b_id=b.id,
                  status=MatchStatus.PROPOSED_A, score=85, reason_a="Il connaît les pactes.",
                  reason_b="Un dossier qui vous plaira.", preview_a="Une fondatrice.",
                  preview_b="Un avocat d'affaires.", proposed_a_at=maintenant())
        session.add(x)
        await session.commit()
    return x


async def test_reponse_qui_trahirait_une_identite_est_ecartee(ctx, client):
    s = brancher(ctx)
    a = await adherent(ctx)
    await _proposition_en_cours(ctx, a)
    s.regle("analyse_tour", analyse("question_proposition"))
    s.regle("reponse_membre", "Il s'agit de Maître Dubois, du cabinet Dubois & Associés.")
    await _tour(ctx, client, "C'est qui exactement ?")
    assert [m["body"] for m in await sortants(client)] == [t("pas_plus", "fr")]
    # La fiche anonyme est bien donnée au rédacteur, en quarantaine, sans le nom.
    [redaction] = s.appels("reponse_membre")
    assert "Un avocat d'affaires." in redaction.system and "DONNEES_EXTERNES" in redaction.system
    assert "Dubois" not in redaction.system


async def test_annuler_sa_demande(ctx, client):
    s = brancher(ctx)
    m = await adherent(ctx)
    await demande_ouverte(ctx, m.id, "Cherche un CFO")
    s.regle("analyse_tour", analyse("annuler_demande"))
    s.pannes.add("reponse_membre")
    await _tour(ctx, client, "Je n'en ai plus besoin")
    [d] = await _demandes(ctx)
    assert d.status == RequestStatus.CANCELLED
    assert (await sortants(client))[-1]["body"] == t("demande_annulee", "fr")


async def test_pas_de_question_d_accueil_quand_il_creuse_une_proposition(ctx, client):
    s = brancher(ctx)
    await adherent(ctx)
    s.regle("analyse_tour", analyse("question_proposition"))
    await _tour(ctx, client, "Elle a déjà fait des levées dans la tech ?")
    assert (await _profil(ctx)).asked_fields in (None, [])
    [redaction] = s.appels("reponse_membre")
    assert "question suivante de l'accueil" not in redaction.system


# ── La mémoire adaptative : la situation, les détails, les relances ───────────

def _retraite(**plus) -> dict:
    return {"role": "ancien directeur d'usine", "situation": "experience",
            "details": [{"rubrique": "parcours", "fait": "12 ans à la tête d'une usine de 300 personnes"},
                        {"rubrique": "organisations", "fait": "Solvay (1995-2010)"},
                        {"rubrique": "reseau", "fait": "proche des anciens cadres de Solvay"},
                        {"rubrique": "inventee", "fait": "ne se range pas"}]} | plus


async def test_creuser_puis_passer_a_la_suite(ctx, client):
    """Deux relances au plus sur un sujet, puis la question suivante, adaptée à la situation."""
    s = brancher(ctx)
    await adherent(ctx)
    s.regle("analyse_tour", analyse("info_profil", faits=_retraite(),
                                    approfondir="Qu'avez-vous transformé dans cette usine ?"))
    await _tour(ctx, client, "J'ai dirigé une usine, je ne travaille plus")
    assert (await _profil(ctx)).asked_fields == ["role+1"]
    assert "Qu'avez-vous transformé dans cette usine ?" in s.appels("reponse_membre")[-1].system
    await _tour(ctx, client, "On a tout automatisé")
    await _tour(ctx, client, "En cinq ans")
    assert (await _profil(ctx)).asked_fields == ["role+1", "role+2", "sector"]

    # Assez d'informations : pas de relance. Et d'abord ce qu'il aimerait partager.
    s.regle("analyse_tour", analyse("info_profil", faits={"secteur": "industrie"}))
    await _tour(ctx, client, "La chimie")
    assert (await _profil(ctx)).asked_fields[-1] == "offers"
    assert "partager de son expérience" in s.appels("reponse_membre")[-1].system


async def test_pas_de_relance_s_il_ne_raconte_rien(ctx, client):
    s = brancher(ctx)
    await adherent(ctx)
    s.regle("analyse_tour", analyse("salutation", approfondir="Et votre usine ?"))
    await _tour(ctx, client, "Bonjour")
    assert (await _profil(ctx)).asked_fields == ["role"]


async def test_les_details_s_ajoutent_et_ne_trahissent_pas(ctx, client):
    s = brancher(ctx)
    m = await adherent(ctx)
    s.regle("analyse_tour", analyse("info_profil", faits=_retraite()))
    await _tour(ctx, client, "J'ai dirigé une usine")
    s.regle("analyse_tour", analyse("info_profil", faits=_retraite(details=[
        {"rubrique": "parcours", "fait": "trois ans au Brésil"}])))
    await _tour(ctx, client, "Et trois ans au Brésil")
    p = await _profil(ctx)
    assert p.situation == "experience" and "inventee" not in p.details
    assert p.details["parcours"] == ["12 ans à la tête d'une usine de 300 personnes",
                                     "trois ans au Brésil"]
    # Le membre voit tout ; l'autre, rien qui le nomme.
    assert "Organisations : Solvay" in profil.resume(p, m, "fr")
    fiche = profil.fiche_anonyme(p)
    assert "trois ans au Brésil" in fiche and "Solvay" not in fiche
    assert profil.fuite("Un ancien de Solvay.", profil.identifiants(m, p))

    s.regle("analyse_tour", analyse("correction_profil", faits={"details": [
        {"rubrique": "parcours", "fait": "dix ans à la tête d'une usine"}]}))
    await _tour(ctx, client, "Non, dix ans")
    assert (await _profil(ctx)).details["parcours"] == ["dix ans à la tête d'une usine"]


def test_un_long_resume_se_coupe_entre_deux_lignes():
    lignes = [f"• Rubrique {i} : {'un fait assez long, ' * 6}fin {i}" for i in range(14)]
    morceaux = envoi.decouper("\n".join(lignes), 1024)
    assert len(morceaux) > 1
    assert "\n".join(morceaux).split("\n") == lignes
