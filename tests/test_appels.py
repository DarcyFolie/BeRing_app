"""
Les appels vocaux (phase 3) : le lien, la salle, les trois parties, la mémoire
qui circule (dossier → voix, compte rendu → WhatsApp et appel suivant), les
retours dits de vive voix. Aucune vraie voix : une fausse ligne joue Gemini
Live, un faux navigateur joue la page.
"""
from __future__ import annotations

import asyncio
import uuid
from contextlib import asynccontextmanager
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import select

from bering.core.temps import maintenant
from bering.db.models import (
    Call,
    CallStatus,
    Feedback,
    Job,
    LlmCall,
    Match,
    MatchRequest,
    MatchStatus,
    Member,
    MemberStatus,
    MemberType,
    RequestStatus,
)
from bering.llm.service import LLMService
from bering.llm.types import Usage, VoixDemande, VoixEvenement, VoixIndisponible
from bering.prompts import appel as consignes
from bering.routers.appel import meme_origine
from bering.services import appels, effacement, profil, retours, taches
from tests.conftest import adherent, echu, taches_en_attente
from tests.faux import brancher

SOPHIE = "32470222333"
FINS = {consignes.signal(x, lg) for x in ("bientot", "fin") for lg in ("fr", "nl", "en")}


# ── Les doublures ─────────────────────────────────────────────────────────────

class FausseLigne:
    """Gemini Live, joué : BeRing répond à chaque consigne de la salle, le membre parle une fois."""

    def __init__(self, demande: VoixDemande):
        self.demande = demande
        self.textes: list[str] = []
        self.audios = 0
        self.file: asyncio.Queue[VoixEvenement | None] = asyncio.Queue()
        self.usage = Usage(input_tokens=10, output_tokens=5)
        self.coupee = False

    def _dit(self, phrase: str) -> None:
        for ev in (VoixEvenement("audio", audio=b"\x00\x01" * 10),
                   VoixEvenement("bering", texte=phrase), VoixEvenement("fin_tour")):
            self.file.put_nowait(ev)

    async def audio(self, pcm: bytes) -> None:
        self.audios += 1
        if self.audios == 1:
            self.file.put_nowait(VoixEvenement("membre", texte="Tout va bien, "))
            self.file.put_nowait(VoixEvenement("membre", texte="on a signé un client."))

    async def texte(self, texte: str) -> None:
        self.textes.append(texte)
        self._dit("Passons à la suite." if texte in FINS
                  else "Bonjour Camille !")

    async def evenements(self):
        while True:
            ev = await self.file.get()
            if ev is None:
                return
            yield ev


class Lignes:
    """La fabrique de lignes que reçoit la séance (à la place de `ctx.llm.voix`)."""

    def __init__(self, panne: bool = False):
        self.ouvertes: list[FausseLigne] = []
        self.panne = panne

    @asynccontextmanager
    async def __call__(self, demande: VoixDemande):
        if self.panne:
            raise VoixIndisponible("ouverture")
        ligne = FausseLigne(demande)
        self.ouvertes.append(ligne)
        yield ligne


class FauxNavigateur:
    """La page : envoie une trame de micro à chaque partie ; peut raccrocher ou partir."""

    def __init__(self, raccrocher_a: int | None = None, partir_a: int | None = None):
        self.entrant: asyncio.Queue[Any] = asyncio.Queue()
        self.json_recus: list[dict[str, Any]] = []
        self.octets_recus = 0
        self.raccrocher_a = raccrocher_a
        self.partir_a = partir_a

    async def recevoir(self):
        return await self.entrant.get()

    async def octets(self, donnees: bytes) -> None:
        self.octets_recus += 1

    async def json(self, donnees: dict[str, Any]) -> None:
        self.json_recus.append(donnees)
        if donnees.get("t") == "partie":
            n = donnees["n"]
            if n == self.raccrocher_a:
                self.entrant.put_nowait({"t": "raccrocher"})
            elif n == self.partir_a:
                self.entrant.put_nowait(None)
            else:
                self.entrant.put_nowait(b"\x00" * 1280)

    def parties(self) -> list[int]:
        return [x["n"] for x in self.json_recus if x.get("t") == "partie"]

    def fin(self) -> str | None:
        return next((x["raison"] for x in self.json_recus if x.get("t") == "fin"), None)


@pytest.fixture(autouse=True)
def parties_courtes(monkeypatch):
    monkeypatch.setattr(appels, "PREAVIS", 0.01)
    monkeypatch.setattr(appels, "GRACE", 2)
    appels.EN_LIGNE.clear()


async def _appel(ctx, membre_id: uuid.UUID) -> tuple[uuid.UUID, str]:
    async with ctx.sessions() as session:
        code = await appels.creer(ctx, session, membre_id)
        await session.commit()
        appel = await appels.par_code(session, code)
    return appel.id, code


async def _jouer(ctx, appel_id, nav, lignes) -> str:
    seance = appels.Seance(ctx, appel_id, nav, ouvrir=lignes)
    seance.durees = [0.05, 0.05, 0.05]
    return await asyncio.wait_for(seance.jouer(), timeout=10)


async def _charger(ctx, appel_id) -> Call:
    async with ctx.sessions() as session:
        return await session.get(Call, appel_id)


async def _presentes(ctx, a: Member, b: Member, il_y_a: timedelta) -> Match:
    async with ctx.sessions() as session:
        m = Match(id=uuid.uuid4(), code="K7Q2", member_a_id=a.id, member_b_id=b.id,
                  status=MatchStatus.INTRODUCED, score=90, reason_a="r", reason_b="r",
                  preview_a="p", preview_b="p", introduced_at=maintenant() - il_y_a)
        session.add(m)
        await session.commit()
    return m


# ── Le lien ───────────────────────────────────────────────────────────────────

async def test_le_lien_ne_garde_que_l_empreinte_et_le_dernier_seul_sert(ctx):
    m = await adherent(ctx, first_name="Camille")
    premier, code1 = await _appel(ctx, m.id)
    second, code2 = await _appel(ctx, m.id)
    async with ctx.sessions() as session:
        lignes = (await session.execute(select(Call))).scalars().all()
        assert {x.code_hash for x in lignes} == {appels.empreinte(code1), appels.empreinte(code2)}
        assert await appels.par_code(session, code1) is None          # remplacé
        assert (await appels.par_code(session, code2)).id == second
        assert await appels.par_code(session, "nimporte") is None
    assert appels.lien(ctx, code2) == f"http://localhost:8010/appel/{code2}"


async def test_un_lien_echu_ou_un_membre_efface_ne_sert_plus(ctx):
    m = await adherent(ctx)
    appel_id, code = await _appel(ctx, m.id)
    async with ctx.sessions() as session:
        (await session.get(Call, appel_id)).expires_at = maintenant() - timedelta(minutes=1)
        await session.commit()
        assert await appels.par_code(session, code) is None
    appel_id, code = await _appel(ctx, m.id)
    async with ctx.sessions() as session:
        membre = await session.get(Member, m.id)
        await effacement.effacer(session, membre)
        await session.commit()
        assert await appels.par_code(session, code) is None
        assert (await session.execute(select(Call))).scalars().all() == []    # effacés


async def test_l_invitation_part_sur_whatsapp_dans_sa_langue(ctx, client):
    m = await adherent(ctx, langue="nl", first_name="Jan")
    adresse = await appels.inviter(ctx, m.id)
    from tests.conftest import sortants
    dernier = (await sortants(client))[-1]["body"]
    assert dernier.startswith("Hallo Jan! Een kort gesprek met mij")
    assert adresse in dernier


# ── La salle ──────────────────────────────────────────────────────────────────

async def test_la_salle_parle_la_langue_de_la_conversation(ctx, client):
    """Rangé en néerlandais (cas de Tom, 2026-12-21), il demande l'appel en anglais."""
    from tests.conftest import ecrire, sortants
    from tests.faux import analyse
    scenario = brancher(ctx)
    scenario.regle("analyse_tour", analyse("appel"))
    scenario.regle("reponse_membre", "With pleasure, here is the link.")
    await adherent(ctx, langue="nl", first_name="Tom")
    await ecrire(client, "Hello, can we have a call?")
    await ctx.travailleur.vider()
    lien = (await sortants(client))[-1]["body"]
    assert lien.startswith("Here is your link for the call: http")
    code = lien.split("/appel/", 1)[1].split()[0]
    r = await client.get(f"/appel/{code}")
    assert '<html lang="en">' in r.text and "Start the call" in r.text
    async with ctx.sessions() as session:
        appel = await appels.par_code(session, code)
        assert (await appels.dossier(session, appel)).langue == "en"


async def test_la_salle_s_ouvre_avec_son_code_et_dans_la_langue_du_membre(ctx, client):
    m = await adherent(ctx, langue="en", first_name="Camille", last_name="Lambert")
    _, code = await _appel(ctx, m.id)
    r = await client.get(f"/appel/{code}")
    assert r.status_code == 200
    assert '<html lang="en">' in r.text and "Start the call" in r.text and "Hang up" in r.text
    assert 'src="/assets/bering-robot.jpg"' in r.text
    assert "script-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["referrer-policy"] == "no-referrer"
    assert "microphone=(self)" in r.headers["permissions-policy"]
    # Comme un vrai appel : vos initiales quand la caméra est coupée, les boutons d'un appel.
    assert 'id="initiales">CL<' in r.text
    for bouton in ('id="micro"', 'id="camera"', 'id="bulle"', 'id="raccrocher"'):
        assert bouton in r.text
    # Aucun script en ligne : seulement le bloc de textes (JSON, jamais exécuté).
    assert r.text.count("<script") == 2 and 'type="application/json"' in r.text

    mauvais = await client.get("/appel/inconnu")
    assert mauvais.status_code == 404 and "plus valide" in mauvais.text


def test_la_ligne_n_accepte_que_la_page_de_notre_adresse():
    def ws(origine):
        return SimpleNamespace(headers={"host": "bering.be", **({"origin": origine} if origine
                                                                  else {})})
    assert meme_origine(ws("https://bering.be"))
    assert not meme_origine(ws("https://ailleurs.example"))
    assert not meme_origine(ws(None))


# ── L'appel ───────────────────────────────────────────────────────────────────

async def test_trois_parties_dans_l_ordre_puis_le_compte_rendu_est_planifie(ctx):
    m = await adherent(ctx, first_name="Camille")
    appel_id, _ = await _appel(ctx, m.id)
    nav, lignes = FauxNavigateur(), Lignes()
    assert await _jouer(ctx, appel_id, nav, lignes) == "termine"

    assert nav.parties() == [1, 2, 3] and nav.fin() == "termine"
    assert [x.demande.purpose for x in lignes.ouvertes] == [
        "appel_partie_1", "appel_partie_2", "appel_partie_3"]
    # Chaque partie a SA consigne ; la langue en dernier. Premier appel : l'onboarding.
    for n, ligne in enumerate(lignes.ouvertes, start=1):
        assert consignes.PARTIES_PREMIER[n] in ligne.demande.system
        assert ligne.demande.system.endswith(consignes.CONSIGNE_LANGUE_ORALE["fr"])
        assert ligne.textes[0] == consignes.signal("lancer", "fr", n)
    assert lignes.ouvertes[-1].textes[-1] == consignes.signal("fin", "fr")
    # La partie 2 sait ce qui s'est dit dans la 1.
    assert "on a signé un client." in lignes.ouvertes[1].demande.system
    assert nav.octets_recus >= 3

    appel = await _charger(ctx, appel_id)
    assert appel.status == CallStatus.DONE and appel.ended_at is not None and appel.part == 3
    assert {"partie": 1, "qui": "membre", "texte": "Tout va bien, on a signé un client."} \
        in appel.transcript
    assert {"partie": 1, "qui": "bering", "texte": "Bonjour Camille !"} in appel.transcript
    assert (appels.TACHE_CLORE, {"call_id": str(appel_id)}) in await taches_en_attente(ctx)


async def test_apres_l_onboarding_les_appels_prennent_des_nouvelles(ctx):
    m = await adherent(ctx, first_name="Camille")
    async with ctx.sessions() as session:
        session.add(Call(id=uuid.uuid4(), member_id=m.id, code_hash="x" * 64,
                         status=CallStatus.DONE, summary="- Fait connaissance.",
                         expires_at=maintenant(), ended_at=maintenant() - timedelta(days=7)))
        await session.commit()
    appel_id, _ = await _appel(ctx, m.id)
    lignes = Lignes()
    assert await _jouer(ctx, appel_id, FauxNavigateur(), lignes) == "termine"
    for n, ligne in enumerate(lignes.ouvertes, start=1):
        assert consignes.PARTIES[n].split("{")[0] in ligne.demande.system
        assert consignes.PARTIES_PREMIER[n] not in ligne.demande.system
        assert ligne.textes[0] == consignes.signal("lancer", "fr", n)


class LigneBilingue(FausseLigne):
    """Le membre dit une phrase en néerlandais ; BeRing répond en `reponse`."""

    def __init__(self, demande: VoixDemande, reponse: str):
        super().__init__(demande)
        self.reponse = reponse

    async def audio(self, pcm: bytes) -> None:
        self.audios += 1
        if self.audios == 1:
            self.file.put_nowait(VoixEvenement("membre", texte="Ik zoek een goede boekhouder voor "
                                                               "mijn bedrijf"))
            self._dit(self.reponse)


@pytest.mark.parametrize(("reponse", "langue"), [
    ("Ik heb het genoteerd, voor uw bedrijf in het Nederlands.", "nl"),
    ("C'est noté, je cherche un comptable pour vous.", "fr")])       # BeRing n'a pas suivi : doute
async def test_la_partie_suivante_garde_la_langue_ou_la_conversation_a_bascule(
        ctx, reponse, langue):
    m = await adherent(ctx)
    appel_id, _ = await _appel(ctx, m.id)

    class Bilingues(Lignes):
        @asynccontextmanager
        async def __call__(self, demande: VoixDemande):
            ligne = LigneBilingue(demande, reponse)
            self.ouvertes.append(ligne)
            yield ligne

    lignes = Bilingues()
    await _jouer(ctx, appel_id, FauxNavigateur(), lignes)
    assert lignes.ouvertes[0].demande.system.endswith(consignes.CONSIGNE_LANGUE_ORALE["fr"])
    assert lignes.ouvertes[1].demande.system.endswith(consignes.CONSIGNE_LANGUE_ORALE[langue])
    # Parler une autre langue un moment ne change pas celle de WhatsApp.
    async with ctx.sessions() as session:
        assert (await session.get(Member, m.id)).preferred_language == "fr"


async def test_la_langue_choisie_avant_l_appel_est_celle_de_la_voix(ctx):
    """Choisie dans la salle d'attente ; pendant l'appel, la page n'en change plus."""
    m = await adherent(ctx)
    appel_id, _ = await _appel(ctx, m.id)

    class Muettes(Lignes):               # le membre ne dit rien : seul son choix compte
        @asynccontextmanager
        async def __call__(self, demande: VoixDemande):
            ligne = FausseLigne(demande)
            ligne.audios = 1
            self.ouvertes.append(ligne)
            yield ligne

    nav, lignes = FauxNavigateur(), Muettes()
    nav.entrant.put_nowait({"t": "langue", "langue": "en"})
    seance = appels.Seance(ctx, appel_id, nav, ouvrir=lignes, langue="nl")
    seance.durees = [0.05, 0.05, 0.05]
    assert await asyncio.wait_for(seance.jouer(), timeout=10) == "termine"
    premiere, deuxieme = lignes.ouvertes[0], lignes.ouvertes[1]
    assert premiere.demande.system.endswith(consignes.CONSIGNE_LANGUE_ORALE["nl"])
    assert premiere.textes[0] == consignes.signal("lancer", "nl", 1)
    assert deuxieme.demande.system.endswith(consignes.CONSIGNE_LANGUE_ORALE["nl"])
    async with ctx.sessions() as session:                            # un choix explicite se garde
        assert (await session.get(Member, m.id)).preferred_language == "nl"


def test_rien_a_lire_a_voix_haute():
    """
    Ni note entre crochets ni « régie » dans ce que la voix reçoit : elle les
    imitait et les prononçait (sonde du 2026-12-22, 6 sessions sur 6).
    """
    textes = [consignes.systeme(n, "", "", lg, premier=premier)
              for n in (1, 2, 3) for lg in ("fr", "nl", "en") for premier in (True, False)]
    for lg in ("fr", "nl", "en"):
        textes += [consignes.signal(x, lg) for x in ("reprendre", "bientot", "fin")]
        textes += [consignes.signal("lancer", lg, n) for n in (1, 2, 3)]
    for texte in textes:
        assert "[" not in texte and "La salle :" not in texte and "on te dit" not in texte


async def test_la_page_porte_les_trois_langues(ctx, client):
    """Tout texte marqué dans la page existe dans les trois langues (salle.js le relit)."""
    import json
    import re

    from bering.routers.appel import TEXTES
    assert len({frozenset(x) for x in TEXTES.values()}) == 1
    m = await adherent(ctx)
    _, code = await _appel(ctx, m.id)
    page = (await client.get(f"/appel/{code}")).text
    assert page.count('<select class="langue"') == 1 and '<option value="fr" selected>' in page
    cles = set(re.findall(r'data-(?:t|titre)="([^"]+)"', page))
    assert {"entrer", "pret", "raccrocher", "langue"} <= cles <= set(TEXTES["fr"])
    donnees = json.loads(page.split('type="application/json">', 1)[1].split("</script>", 1)[0]
                         .replace("<\\/", "</"))
    assert donnees["langue"] == "fr" and donnees["textes"] == TEXTES


async def test_raccrocher_termine_tout_de_suite(ctx):
    m = await adherent(ctx)
    appel_id, _ = await _appel(ctx, m.id)
    nav = FauxNavigateur(raccrocher_a=2)
    assert await _jouer(ctx, appel_id, nav, Lignes()) == "raccroche"
    assert nav.parties() == [1, 2]
    assert (await _charger(ctx, appel_id)).status == CallStatus.DONE


class LigneQuiPrendConge(FausseLigne):
    """La personne dit au revoir dès l'accueil ; BeRing la salue."""

    adieu = "Parfait, merci beaucoup pour cet échange. Bonne journée !"

    async def audio(self, pcm: bytes) -> None:
        self.audios += 1
        if self.audios == 1:
            for ev in (VoixEvenement("membre", texte=self.adieu),
                       VoixEvenement("audio", audio=b"\x00\x01"),
                       VoixEvenement("bering", texte="Bonne journée à vous !"),
                       VoixEvenement("fin_tour")):
                self.file.put_nowait(ev)


class LignesQuiPrennentConge(Lignes):
    def __init__(self, adieu: str):
        super().__init__()
        self.adieu = adieu

    @asynccontextmanager
    async def __call__(self, demande: VoixDemande):
        ligne = LigneQuiPrendConge(demande)
        ligne.adieu = self.adieu
        self.ouvertes.append(ligne)
        yield ligne


async def test_elle_dit_au_revoir_la_salle_raccroche_sans_relancer(ctx):
    m = await adherent(ctx)
    appel_id, _ = await _appel(ctx, m.id)
    nav = FauxNavigateur()
    seance = appels.Seance(ctx, appel_id, nav,
                           ouvrir=LignesQuiPrennentConge(LigneQuiPrendConge.adieu))
    seance.durees = [60, 60, 60]          # le minuteur n'y est pour rien
    assert await asyncio.wait_for(seance.jouer(), timeout=5) == "termine"
    # BeRing l'a saluée, puis plus rien : pas de partie 2 qui relance.
    assert nav.parties() == [1] and nav.fin() == "termine"
    # La page sait que le message est fini avant d'apprendre la fin : le dernier s'affiche.
    assert [x["t"] for x in nav.json_recus][-3:] == ["texte", "tour", "fin"]
    appel = await _charger(ctx, appel_id)
    assert appel.status == CallStatus.DONE
    assert appel.transcript[-1] == {"partie": 1, "qui": "bering", "texte": "Bonne journée à vous !"}
    assert (appels.TACHE_CLORE, {"call_id": str(appel_id)}) in await taches_en_attente(ctx)


class LigneQuiQuestionne(FausseLigne):
    """À la fin d'une partie, BeRing fait sa transition par une QUESTION."""

    async def texte(self, texte: str) -> None:
        self.textes.append(texte)
        self._dit("Et côté entreprise, quoi de neuf ?" if texte == consignes.signal("bientot", "fr")
                  else "Bonjour Camille !")


class LignesQuiQuestionnent(Lignes):
    @asynccontextmanager
    async def __call__(self, demande: VoixDemande):
        ligne = LigneQuiQuestionne(demande)
        self.ouvertes.append(ligne)
        yield ligne


async def test_la_partie_suivante_ecoute_la_reponse_a_la_question_de_transition(ctx):
    m = await adherent(ctx)
    appel_id, _ = await _appel(ctx, m.id)
    lignes = LignesQuiQuestionnent()
    assert await _jouer(ctx, appel_id, FauxNavigateur(), lignes) == "termine"
    # La partie 1 a fini sur une question : la partie 2 ne relance pas, elle écoute.
    assert consignes.signal("lancer", "fr", 1) in lignes.ouvertes[0].textes
    assert consignes.signal("lancer", "fr", 2) not in lignes.ouvertes[1].textes
    assert "Et côté entreprise, quoi de neuf ?" in lignes.ouvertes[1].demande.system


class LigneScriptee(FausseLigne):
    """Au premier son : une phrase du membre, une réponse de BeRing ; puis plus rien."""

    membre, reponse = "D'accord.", ""

    async def audio(self, pcm: bytes) -> None:
        self.audios += 1
        if self.audios == 1:
            self.file.put_nowait(VoixEvenement("membre", texte=self.membre))
            self._dit(self.reponse)


class LignesScriptees(Lignes):
    def __init__(self, membre: str, reponse: str):
        super().__init__()
        self.mots = (membre, reponse)

    @asynccontextmanager
    async def __call__(self, demande: VoixDemande):
        ligne = LigneScriptee(demande)
        ligne.membre, ligne.reponse = self.mots
        self.ouvertes.append(ligne)
        yield ligne


@pytest.mark.parametrize(("reponse", "enchaine"), [
    ("Très bien. Faisons connaissance.", True),
    ("Merci Camille. Nous allons passer à la dernière partie.", True),
    ("Heel goed. Laten we verdergaan.", True),
    ("Great. Let's move on.", True),
    ("Avant de passer à la suite, qu'est-ce qui vous a surpris ?", False),
    ("Et comment avez-vous fait ?", False),
])
async def test_annoncer_la_suite_enchaine_sans_attendre(ctx, reponse, enchaine):
    """La montre est loin : c'est l'annonce de BeRing qui fait avancer, pas un « OK »."""
    m = await adherent(ctx)
    appel_id, _ = await _appel(ctx, m.id)
    nav = FauxNavigateur()
    seance = appels.Seance(ctx, appel_id, nav, ouvrir=LignesScriptees("D'accord.", reponse))
    seance.durees = [60, 60, 60]
    tache = asyncio.create_task(seance.jouer())
    await asyncio.sleep(0.6)
    assert nav.parties() == ([1, 2, 3] if enchaine else [1])
    # Le temps que l'accueil n'a pas pris est rendu à la conversation.
    assert (seance._report > 50) is enchaine
    nav.entrant.put_nowait({"t": "raccrocher"})
    assert await asyncio.wait_for(tache, timeout=5) == "raccroche"


async def test_on_ne_raccroche_pas_sur_une_question(ctx):
    m = await adherent(ctx)
    appel_id, _ = await _appel(ctx, m.id)
    nav = FauxNavigateur()
    seance = appels.Seance(ctx, appel_id, nav, ouvrir=LignesScriptees(
        "J'ai passé une bonne journée.", "Tant mieux ! Qu'avez-vous fait ?"))
    seance.durees = [60, 60, 60]
    tache = asyncio.create_task(seance.jouer())
    await asyncio.sleep(0.4)
    assert nav.fin() is None
    nav.entrant.put_nowait({"t": "raccrocher"})
    await asyncio.wait_for(tache, timeout=5)


async def test_un_merci_n_est_pas_un_au_revoir(ctx):
    m = await adherent(ctx)
    appel_id, _ = await _appel(ctx, m.id)
    nav = FauxNavigateur()
    seance = appels.Seance(ctx, appel_id, nav,
                           ouvrir=LignesQuiPrennentConge("Oui, ça me va. Merci pour tout."))
    seance.durees = [0.05, 0.05, 0.05]
    assert await asyncio.wait_for(seance.jouer(), timeout=10) == "termine"
    assert nav.parties() == [1, 2, 3]


@pytest.mark.parametrize(("texte", "adieu"), [
    ("Parfait, merci beaucoup. Bonne journée.", True),
    ("Je dois y aller, désolé.", True),
    ("Au revoir !", True),
    ("Allez, à bientôt", True),
    ("Bedankt, tot ziens!", True),
    ("Ik moet ophangen, fijne dag nog.", True),
    ("Thanks, have a nice day!", True),
    ("Okay, bye", True),
    ("Oui, ça me va. Merci pour tout.", False),
    ("Je cherche un avocat d'affaires.", False),
    ("On a signé deux nouveaux clients.", False),
    ("Byebye ne compte pas, by the way", False),
    # L'essai du 2026-12-22 : la salle a raccroché en plein appel.
    ("OK. Tu peux passer à la prochaine partie.", False),
    ("Merci, à la prochaine !", True),
])
def test_les_formules_d_au_revoir(texte, adieu):
    assert appels.dit_au_revoir(texte) is adieu


class NavigateurQuiEcrit(FauxNavigateur):
    """La page : à la partie 1, la personne ÉCRIT (trop longuement, puis trop vite)."""

    async def json(self, donnees: dict[str, Any]) -> None:
        if donnees.get("t") == "partie" and donnees["n"] == 1:
            self.entrant.put_nowait({"t": "ecrit", "texte": "  Je suis dans le train. " + "x" * 900})
            self.entrant.put_nowait({"t": "ecrit", "texte": "encore"})      # trop vite : ignoré
        await super().json(donnees)


async def test_un_message_ecrit_pendant_l_appel_arrive_a_la_voix_et_a_la_transcription(ctx):
    m = await adherent(ctx)
    appel_id, _ = await _appel(ctx, m.id)
    nav, lignes = NavigateurQuiEcrit(), Lignes()
    assert await _jouer(ctx, appel_id, nav, lignes) == "termine"

    ecrits = [x for x in nav.json_recus if x.get("ecrit")]
    assert len(ecrits) == 1 and ecrits[0]["qui"] == "membre"
    texte = ecrits[0]["texte"]
    assert texte.startswith("Je suis dans le train.") and len(texte) == appels.MAX_ECRIT
    assert texte in lignes.ouvertes[0].textes
    appel = await _charger(ctx, appel_id)
    assert {"partie": 1, "qui": "membre", "texte": texte} in appel.transcript


async def test_une_page_partie_peut_revenir_ou_l_appel_en_etait(ctx):
    m = await adherent(ctx)
    appel_id, code = await _appel(ctx, m.id)
    assert await _jouer(ctx, appel_id, FauxNavigateur(partir_a=2), Lignes()) == "ferme"
    appel = await _charger(ctx, appel_id)
    assert appel.status == CallStatus.LIVE and appel.part == 2
    assert (appels.TACHE_CLORE, {"call_id": str(appel_id)}) in await taches_en_attente(ctx)
    async with ctx.sessions() as session:
        assert await appels.par_code(session, code) is not None       # le lien sert encore

    nav, lignes = FauxNavigateur(), Lignes()
    assert await _jouer(ctx, appel_id, nav, lignes) == "termine"
    assert nav.parties() == [2, 3]
    assert lignes.ouvertes[0].textes[0] == consignes.signal("reprendre", "fr")
    assert "Tout va bien" in lignes.ouvertes[0].demande.system     # la partie 1 n'est pas perdue
    assert (await _charger(ctx, appel_id)).status == CallStatus.DONE


async def test_sans_voix_le_lien_resservira(ctx):
    m = await adherent(ctx)
    appel_id, _ = await _appel(ctx, m.id)
    nav = FauxNavigateur()
    assert await _jouer(ctx, appel_id, nav, Lignes(panne=True)) == "indisponible"
    assert nav.fin() == "indisponible"
    assert (await _charger(ctx, appel_id)).status == CallStatus.PLANNED


class LignesQuiCalent(Lignes):
    """Google refuse UNE fois l'ouverture de la partie 2 (ConnectionResetError, essai réel)."""

    @asynccontextmanager
    async def __call__(self, demande: VoixDemande):
        if demande.purpose == "appel_partie_2" and not getattr(self, "deja", False):
            self.deja = True
            raise VoixIndisponible("ouverture")
        async with super().__call__(demande) as ligne:
            yield ligne


async def test_une_ouverture_refusee_se_retente(ctx, monkeypatch):
    monkeypatch.setattr(appels, "PAUSE_OUVERTURE", 0.01)
    m = await adherent(ctx)
    appel_id, _ = await _appel(ctx, m.id)
    nav, lignes = FauxNavigateur(), LignesQuiCalent()
    assert await _jouer(ctx, appel_id, nav, lignes) == "termine"
    assert nav.parties() == [1, 2, 3]
    assert [x.demande.purpose for x in lignes.ouvertes] == [
        "appel_partie_1", "appel_partie_2", "appel_partie_3"]


async def test_une_seule_page_a_la_fois(ctx):
    m = await adherent(ctx)
    appel_id, _ = await _appel(ctx, m.id)
    appels.EN_LIGNE.add(appel_id)
    nav = FauxNavigateur()
    assert await _jouer(ctx, appel_id, nav, Lignes()) == "deja_en_ligne"
    assert nav.fin() == "deja_en_ligne"


async def test_les_trames_trop_grosses_ne_passent_pas(ctx):
    m = await adherent(ctx)
    appel_id, _ = await _appel(ctx, m.id)
    nav, lignes = FauxNavigateur(), Lignes()
    nav.entrant.put_nowait(b"\x00" * (appels.MAX_TRAME_OCTETS + 1))
    await _jouer(ctx, appel_id, nav, lignes)
    assert sum(x.audios for x in lignes.ouvertes) == 3     # une par partie, la grosse écartée


# ── La mémoire ────────────────────────────────────────────────────────────────

async def test_le_dossier_rassemble_la_memoire_de_toute_la_plateforme(ctx):
    camille = await adherent(ctx, first_name="Camille", last_name="Durand")
    sophie = await adherent(ctx, SOPHIE, first_name="Sophie", last_name="Lambert")
    async with ctx.sessions() as session:
        p = await profil.obtenir(session, camille.id)
        p.memory = "- Prépare une levée seed pour Verdure."
        p.projects = "Verdure, une coopérative de paniers bio fondée en 2021."
        pb = await profil.obtenir(session, sophie.id)
        pb.role, pb.company = "CFO à temps partiel", "Lambert Finance"
        session.add(Call(id=uuid.uuid4(), member_id=camille.id, code_hash="x" * 64,
                         status=CallStatus.DONE, expires_at=maintenant(),
                         ended_at=maintenant() - timedelta(days=30),
                         summary="- Cherchait un CFO pour la levée."))
        await session.commit()
    await _presentes(ctx, camille, sophie, timedelta(days=10))

    appel_id, _ = await _appel(ctx, camille.id)
    async with ctx.sessions() as session:
        d = await appels.dossier(session, await session.get(Call, appel_id))
    for attendu in ("Camille Durand", "levée seed pour Verdure", "coopérative de paniers bio",
                    "Cherchait un CFO", "réf. K7Q2 — Sophie Lambert, CFO à temps partiel, "
                    "Lambert Finance", "pas encore de nouvelles de cette rencontre"):
        assert attendu in d.texte
    assert "PREMIER appel" not in d.texte
    # La rencontre a 10 jours, sans retour, et aucun appel depuis : on PEUT en parler.
    assert "Sophie Lambert" in d.rencontre and "naturellement" in d.rencontre
    assert d.presentees == {"K7Q2": (await _match(ctx)).id}

    nav, lignes = FauxNavigateur(), Lignes()
    await _jouer(ctx, appel_id, nav, lignes)
    assert "Sophie Lambert" in lignes.ouvertes[1].demande.system      # partie 2 seulement
    assert "si elle a pu échanger" not in lignes.ouvertes[0].demande.system


async def _match(ctx) -> Match:
    async with ctx.sessions() as session:
        return (await session.execute(select(Match))).scalar_one()


@pytest.mark.parametrize("il_y_a, retour, appel_depuis, attendu", [
    (timedelta(days=1), False, False, False),     # trop frais
    (timedelta(days=200), False, False, False),   # trop ancien
    (timedelta(days=10), True, False, False),     # déjà un retour
    (timedelta(days=10), False, True, False),     # un appel a déjà eu l'occasion d'en parler
    (timedelta(days=10), False, False, True),
])
async def test_la_rencontre_n_est_evoquee_qu_une_fois_et_au_bon_moment(
        ctx, il_y_a, retour, appel_depuis, attendu):
    camille = await adherent(ctx, first_name="Camille")
    sophie = await adherent(ctx, SOPHIE, first_name="Sophie")
    m = await _presentes(ctx, camille, sophie, il_y_a)
    async with ctx.sessions() as session:
        if retour:
            f = Feedback(id=uuid.uuid4(), match_id=m.id, member_id=camille.id,
                         token_hash="y" * 64, expires_at=maintenant())
            retours.enregistrer(f, eu_lieu=True, note=4, commentaire="")
            session.add(f)
        if appel_depuis:
            session.add(Call(id=uuid.uuid4(), member_id=camille.id, code_hash="z" * 64,
                             status=CallStatus.DONE, expires_at=maintenant(),
                             ended_at=maintenant() - timedelta(days=2), summary="- Rien."))
        await session.commit()
    appel_id, _ = await _appel(ctx, camille.id)
    async with ctx.sessions() as session:
        d = await appels.dossier(session, await session.get(Call, appel_id))
    assert bool(d.rencontre) is attendu


async def test_le_compte_rendu_nourrit_le_profil_les_retours_et_whatsapp(ctx, client):
    scenario = brancher(ctx)
    camille = await adherent(ctx, first_name="Camille")
    sophie = await adherent(ctx, SOPHIE, first_name="Sophie")
    m = await _presentes(ctx, camille, sophie, timedelta(days=10))
    appel_id, _ = await _appel(ctx, camille.id)
    await _jouer(ctx, appel_id, FauxNavigateur(), Lignes())
    scenario.regle("compte_rendu_appel", {
        "resume": "- A signé un premier client grande distribution.\n- Cherche un DAF.",
        "faits": {"prenom": "", "nom": "Dubois", "role": "CEO", "entreprise": "Verdure",
                  "secteur": "inconnu", "taille": "inconnu", "region": "inconnu",
                  "stade": "inconnu", "projets": "", "besoins": ["un DAF à temps partiel"],
                  "apports": [], "langues": ["fr", "nl"]},
        # Demandé de vive voix : deux fois la même, puis une troisième (au-delà du plafond).
        "demandes": ["Je cherche un DAF à temps partiel", "je cherche un DAF à temps partiel ",
                     "Je cherche un avocat"],
        "rencontres": [{"ref": "K7Q2", "eu_lieu": "oui", "note": 5,
                        "commentaire": "Très utile pour la levée."},
                       {"ref": "INVENTE", "eu_lieu": "oui", "note": 1, "commentaire": ""}],
    })
    await echu(ctx, appels.TACHE_CLORE)

    [demande] = scenario.appels("compte_rendu_appel")
    assert "on a signé un client." in demande.messages[0].content
    assert "K7Q2" in demande.system
    appel = await _charger(ctx, appel_id)
    assert appel.summary.startswith("- A signé un premier client") and appel.summarized_at
    async with ctx.sessions() as session:
        p = await profil.obtenir(session, camille.id)
        assert (p.role, p.company) == ("CEO", "Verdure")
        assert "un DAF à temps partiel" in p.needs
        moi = await session.get(Member, camille.id)
        assert (moi.first_name, moi.last_name) == ("Camille", "Dubois")
        assert set(moi.languages) == {"fr", "nl"}
        assert p.summary_sent_at is not None
    # Après l'onboarding par appel, le résumé du profil part sur WhatsApp, à confirmer (§ 4.3).
    from tests.conftest import sortants
    [resume] = [x for x in await sortants(client) if x["body"].startswith("Voici ce que j'ai")]
    assert "Verdure" in resume["body"]
    assert [b["id"] for b in resume["buttons"]] == ["profil:ok"]
    async with ctx.sessions() as session:
        [f] = (await session.execute(select(Feedback))).scalars().all()
    assert (f.member_id, f.happened, f.rating, f.source) == (camille.id, True, 5, "appel")
    # Ce qu'elle a demandé pendant l'appel devient une demande ouverte, et la recherche part :
    # la voix lui a promis de chercher.
    async with ctx.sessions() as session:
        [d] = (await session.execute(select(MatchRequest))).scalars().all()
    assert (d.body, d.status, d.source) == ("Je cherche un DAF à temps partiel",
                                            RequestStatus.OPEN, "appel")
    async with ctx.sessions() as session:
        recherches = [j.payload for j in (await session.execute(
            select(Job).where(Job.kind == taches.CHERCHER))).scalars()]
    assert recherches == [{"request_id": str(d.id), "premiere": True}]

    # Le lien de retour, plus tard, ne redemande pas à Camille ce qu'elle a déjà dit.
    await retours.demander(ctx, {"match_id": str(m.id)})
    async with ctx.sessions() as session:
        par_membre = {x.member_id: x for x in (await session.execute(select(Feedback))).scalars()}
    assert set(par_membre) == {camille.id, sophie.id} and par_membre[camille.id].source == "appel"

    # Le prochain tour WhatsApp se souvient de l'appel.
    from tests.conftest import ecrire
    await ecrire(client, "Bonjour !")
    await ctx.travailleur.vider()
    analyse = scenario.appels("analyse_tour")[-1]
    assert "dernier appel vocal" in analyse.system and "premier client grande" in analyse.system

    await echu(ctx, appels.TACHE_CLORE)            # rejouée : rien de plus
    assert len(scenario.appels("compte_rendu_appel")) == 1


async def test_un_expert_ouvre_aussi_une_demande_par_un_appel(ctx):
    scenario = brancher(ctx)
    scenario.regle("compte_rendu_appel", {"resume": "- Ok.", "faits": {}, "rencontres": [],
                                          "demandes": ["Je cherche un investisseur"]})
    m = await adherent(ctx)
    async with ctx.sessions() as session:
        (await session.get(Member, m.id)).member_type = MemberType.EXPERT
        await session.commit()
    appel_id, _ = await _appel(ctx, m.id)
    await _jouer(ctx, appel_id, FauxNavigateur(), Lignes())
    await echu(ctx, appels.TACHE_CLORE)
    async with ctx.sessions() as session:
        [d] = (await session.execute(select(MatchRequest))).scalars().all()
    assert (d.body, d.source) == ("Je cherche un investisseur", "appel")


async def test_un_appel_quitte_est_clos_apres_le_delai(ctx):
    scenario = brancher(ctx)
    scenario.regle("compte_rendu_appel", {"resume": "- Court.", "faits": {}, "rencontres": []})
    m = await adherent(ctx)
    appel_id, _ = await _appel(ctx, m.id)
    await _jouer(ctx, appel_id, FauxNavigateur(partir_a=2), Lignes())
    await echu(ctx, appels.TACHE_CLORE)
    appel = await _charger(ctx, appel_id)
    assert appel.status == CallStatus.DONE and appel.summary == "- Court."


async def test_sans_modele_la_transcription_reste_et_rien_ne_boucle(ctx):
    m = await adherent(ctx)
    appel_id, _ = await _appel(ctx, m.id)
    await _jouer(ctx, appel_id, FauxNavigateur(), Lignes())
    await echu(ctx, appels.TACHE_CLORE)     # modèles non configurés : échec durable
    appel = await _charger(ctx, appel_id)
    assert appel.summary is None and appel.transcript
    assert (appels.TACHE_CLORE, {"call_id": str(appel_id)}) not in await taches_en_attente(ctx)


# ── Le compteur ───────────────────────────────────────────────────────────────

class FausseVoix:
    modele = "faux-live"

    @asynccontextmanager
    async def ouvrir(self, demande):
        yield FausseLigne(demande)

    async def fermer(self):
        pass


async def test_chaque_ligne_vocale_est_comptee(ctx):
    m = await adherent(ctx)
    ctx.llm = LLMService(ctx.settings, ctx.sessions, {}, FausseVoix())
    async with ctx.llm.voix(VoixDemande(system="s", purpose="appel_partie_1", member_id=m.id)):
        pass
    sans = LLMService(ctx.settings, ctx.sessions, {})
    with pytest.raises(VoixIndisponible):
        async with sans.voix(VoixDemande(system="s", purpose="appel_partie_2")):
            pass
    async with ctx.sessions() as session:
        lignes = (await session.execute(select(LlmCall).order_by(LlmCall.id))).scalars().all()
    assert [(x.role, x.purpose, x.ok, x.error_kind, x.input_tokens) for x in lignes] == [
        ("voix", "appel_partie_1", True, None, 10),
        ("voix", "appel_partie_2", False, "non_configure", 0)]
    assert lignes[0].cost_usd_micro is None          # tarif non relevé : inconnu, pas deviné


async def test_un_membre_supprime_n_a_plus_de_salle(ctx):
    m = await adherent(ctx)
    _, code = await _appel(ctx, m.id)
    async with ctx.sessions() as session:
        (await session.get(Member, m.id)).status = MemberStatus.DELETED
        await session.commit()
        assert await appels.par_code(session, code) is None


async def test_la_reponse_du_lien_prime_sur_ce_que_l_appel_a_compris(ctx):
    scenario = brancher(ctx)
    camille = await adherent(ctx, first_name="Camille")
    sophie = await adherent(ctx, SOPHIE, first_name="Sophie")
    m = await _presentes(ctx, camille, sophie, timedelta(days=10))
    async with ctx.sessions() as session:
        f = Feedback(id=uuid.uuid4(), match_id=m.id, member_id=camille.id,
                     token_hash="y" * 64, expires_at=maintenant())
        retours.enregistrer(f, eu_lieu=False, note=None, commentaire="")
        session.add(f)
        await session.commit()
    appel_id, _ = await _appel(ctx, camille.id)
    await _jouer(ctx, appel_id, FauxNavigateur(), Lignes())
    scenario.regle("compte_rendu_appel", {
        "resume": "- Ok.", "faits": {},
        "rencontres": [{"ref": "K7Q2", "eu_lieu": "oui", "note": 5, "commentaire": ""}]})
    await echu(ctx, appels.TACHE_CLORE)
    async with ctx.sessions() as session:
        [f] = (await session.execute(select(Feedback))).scalars().all()
    assert (f.happened, f.rating, f.source) == (False, None, "lien")


async def test_sur_whatsapp_il_demande_un_appel_et_recoit_le_lien(ctx, client):
    from tests.conftest import ecrire, sortants
    from tests.faux import analyse
    scenario = brancher(ctx)
    scenario.regle("analyse_tour", analyse("appel"))
    scenario.regle("reponse_membre", "Avec plaisir, je vous envoie le lien.")
    m = await adherent(ctx, first_name="Camille")
    await ecrire(client, "On peut s'appeler cette semaine ?")
    await ctx.travailleur.vider()
    textes = [x["body"] for x in await sortants(client)]
    assert textes[-2] == "Avec plaisir, je vous envoie le lien."
    # Il l'a demandé : le lien tout de suite, sans « quand cela vous arrange ? ».
    assert textes[-1].startswith("Voici votre lien pour l'appel : http")
    assert "autorisez le micro" in textes[-1]
    code = textes[-1].split("/appel/", 1)[1].split()[0]
    async with ctx.sessions() as session:
        appel = await appels.par_code(session, code)
    assert appel is not None and appel.member_id == m.id
    assert "lien de la salle d'appel part juste après" in scenario.appels("reponse_membre")[-1].system
