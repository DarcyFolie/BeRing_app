"""
Les tests tournent DANS le conteneur, sur la base `bering_test` (jamais celle du dev) :

    docker compose exec backend python -m pytest

Aucun test n'appelle un vrai modèle ni Meta : les fournisseurs ne sont pas
configurés (repli sur les textes fixes), ou remplacés par un faux ; WhatsApp
passe par le simulateur, à travers l'application elle-même (transport ASGI).
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import time
import uuid
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import text

from bering.config import Settings
from bering.contexte import Contexte
from bering.core.temps import maintenant
from bering.db import session as db
from bering.db.models import Member
from bering.main import construire_contexte, create_app
from bering.services import membres, reception
from bering.whatsapp import simulateur
from bering.whatsapp.client import ClientWhatsApp, signer

RACINE = Path(__file__).resolve().parents[1]
URL = os.environ.get("TEST_DATABASE_URL", "")
TABLES = ("members, consents, messages, jobs, llm_calls, member_profiles, requests, matches, calls, "
          "admin_actions, app_settings, feedbacks")
NUMERO = "32470123456"


def reglages(**surcharges: Any) -> Settings:
    """Des réglages de test complets : rien ne dépend du `.env` du développeur."""
    valeurs: dict[str, Any] = dict(
        _env_file=None, app_env="test", database_url=URL, test_database_url=URL,
        eu_strict=None, admin_phones="",
        google_cloud_project="", google_genai_use_vertexai=True, google_api_key=None,
        gemini_location="eu", claude_backend="vertex", claude_vertex_region="eu",
        anthropic_api_key=None, mistral_api_key=None,
        mistral_api_url="https://api.mistral.ai/v1",
        llm_role_writer="claude", llm_role_fast="gemini",
        whatsapp_access_token="t-jeton", whatsapp_phone_number_id="t-numero",
        whatsapp_app_secret="t-secret", whatsapp_verify_token="t-verification",
        whatsapp_graph_url="http://bering/dev/wa/graph", whatsapp_simulator=True,
        public_url="http://localhost:8010",
    )
    valeurs.update(surcharges)
    return Settings(**valeurs)


@pytest.fixture(scope="session", autouse=True)
def base_de_test() -> None:
    """Remet la base de test à zéro par les migrations : descendre, puis remonter."""
    if not URL or not URL.rsplit("/", 1)[-1].endswith("_test"):
        pytest.exit("TEST_DATABASE_URL doit viser une base de test (…/bering_test).", 2)
    for sens in (["downgrade", "base"], ["upgrade", "head"]):
        fait = subprocess.run(["alembic", "-x", f"url={URL}", *sens], cwd=RACINE,
                              capture_output=True, text=True)
        if fait.returncode != 0:
            pytest.exit(f"alembic {' '.join(sens)} a échoué :\n{fait.stderr}", 2)


@asynccontextmanager
async def contexte_de_test(settings: Settings):
    """Un contexte sur une base de test VIDÉE ; fermé à la sortie."""
    contexte = construire_contexte(settings)
    async with contexte.sessions() as session:
        await session.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
        await session.commit()
    try:
        yield contexte
    finally:
        await contexte.llm.fermer()
        if contexte.whatsapp:
            await contexte.whatsapp.fermer()
        await db.fermer()


@pytest.fixture
async def ctx() -> Contexte:
    async with contexte_de_test(reglages()) as contexte:
        yield contexte


@pytest.fixture
async def app(ctx: Contexte, monkeypatch: pytest.MonkeyPatch):
    """
    L'application, branchée sur le simulateur À TRAVERS elle-même : les envois
    de BeRing vont à `/dev/wa/graph`, les notifications du simulateur au vrai
    webhook. Sans lifespan : la file se vide à la main (`ctx.travailleur.vider()`).
    """
    application = create_app(ctx.settings)
    application.state.ctx = ctx
    transport = httpx.ASGITransport(app=application)
    application.state.simulateur_transport = transport
    assert ctx.whatsapp is not None
    await ctx.whatsapp.fermer()
    ctx.whatsapp = ClientWhatsApp(ctx.whatsapp.config, http=httpx.AsyncClient(transport=transport))
    monkeypatch.setattr(reception, "REGROUPEMENT", timedelta(0))
    monkeypatch.setattr(simulateur, "DELAIS_STATUTS",
                        ((0, "sent"), (0, "delivered"), (0, "read")))
    simulateur.ENVOYES.clear()
    simulateur._ENTRANTS.clear()
    yield application
    await statuts_livres()


async def statuts_livres() -> None:
    """Attend que le simulateur ait posté tous ses statuts (envoyé, délivré, lu)."""
    while simulateur._TACHES:
        await asyncio.gather(*list(simulateur._TACHES), return_exceptions=True)
        await asyncio.sleep(0)      # déjà finies, `gather` ne rend pas la main : boucle sans fin


@pytest.fixture
async def client(app) -> httpx.AsyncClient:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                 base_url="http://bering") as c:
        yield c


async def poster_signe(client: httpx.AsyncClient, charge: dict[str, Any],
                       secret_app: str = "t-secret") -> httpx.Response:
    corps = json.dumps(charge).encode()
    return await client.post("/whatsapp/webhook", content=corps, headers={
        "Content-Type": "application/json", "X-Hub-Signature-256": signer(corps, secret_app)})


async def membre(ctx: Contexte, numero: str = NUMERO, *, dans_la_fenetre: bool = True,
                 **champs: Any) -> Member:
    """Un membre en base ; « dans la fenêtre » = il nous a écrit il y a une minute."""
    async with ctx.sessions() as session:
        m = await membres.trouver_ou_creer(session, numero, source="test")
        if dans_la_fenetre:
            m.last_inbound_at = maintenant() - timedelta(minutes=1)
            simulateur._ENTRANTS[numero] = time.time()
        for cle, valeur in champs.items():
            setattr(m, cle, valeur)
        await session.commit()
        return m


def nouveau_wamid() -> str:
    return "wamid.TEST." + uuid.uuid4().hex


async def adherent(ctx: Contexte, numero: str = NUMERO, *, langue: str = "fr",
                   **champs: Any) -> Member:
    """Un membre qui a déjà donné son accord (actif, demandeur), dans la fenêtre de 24 h."""
    from bering.db.models import ConsentKind, MemberStatus, MemberType
    valeurs = {"preferred_language": langue, "languages": [langue],
               "status": MemberStatus.ACTIVE, "member_type": MemberType.SEEKER} | champs
    m = await membre(ctx, numero, **valeurs)
    async with ctx.sessions() as session:
        for genre in ConsentKind:
            await membres.consentir(session, m.id, genre, accorde=True, version="test",
                                    source="test")
        await session.commit()
    return m


def ouvrir_fenetre(numero: str) -> None:
    """Le membre vient d'écrire, côté « Meta » (le simulateur) ; la base l'apprend à son message."""
    simulateur._ENTRANTS[numero] = time.time()


async def ecrire(client: httpx.AsyncClient, texte: str, *, tel: str = NUMERO,
                 nom: str | None = "Camille", bouton: str | None = None,
                 cite: str | None = None) -> None:
    """Le membre écrit (ou clique un bouton) sur « WhatsApp »."""
    reponse = await client.post("/dev/wa/inbound", json={
        "phone": f"+{tel}", "name": nom, "text": texte, "button_id": bouton, "reply_to": cite})
    assert reponse.status_code == 200, reponse.text


async def fil(client: httpx.AsyncClient, tel: str = NUMERO) -> list[dict[str, Any]]:
    return (await client.get("/dev/wa/thread", params={"phone": f"+{tel}"})).json()


async def sortants(client: httpx.AsyncClient, tel: str = NUMERO) -> list[dict[str, Any]]:
    return [m for m in await fil(client, tel) if m["direction"] == "out"]


ADMIN = "32470999999"


async def fenetre(ctx: Contexte, numero: str) -> None:
    """Le membre (déjà en base) nous a écrit il y a une minute : on peut lui écrire."""
    from sqlalchemy import update as maj
    async with ctx.sessions() as session:
        await session.execute(maj(Member).where(Member.phone == numero)
                              .values(last_inbound_at=maintenant() - timedelta(minutes=1)))
        await session.commit()
    simulateur._ENTRANTS[numero] = time.time()


async def equipe(ctx: Contexte, numero: str = ADMIN) -> Member:
    """Un admin, dans la fenêtre (il a écrit récemment)."""
    ctx.admins = frozenset({numero})
    return await membre(ctx, numero, is_admin=True, first_name="Alex")


async def echu(ctx: Contexte, *genres: str) -> int:
    """Avance à maintenant les tâches en attente (de ces genres), puis vide la file."""
    from sqlalchemy import update as maj

    from bering.db.models import Job, JobStatus
    async with ctx.sessions() as session:
        requete = maj(Job).where(Job.status == JobStatus.QUEUED).values(run_at=maintenant())
        if genres:
            requete = requete.where(Job.kind.in_(genres))
        await session.execute(requete)
        await session.commit()
    return await ctx.travailleur.vider()


async def taches_en_attente(ctx: Contexte) -> list[tuple[str, dict]]:
    from sqlalchemy import select as sel

    from bering.db.models import Job, JobStatus
    async with ctx.sessions() as session:
        return [(j.kind, j.payload) for j in (await session.execute(
            sel(Job).where(Job.status == JobStatus.QUEUED).order_by(Job.id))).scalars()]


async def demande_ouverte(ctx: Contexte, membre_id: uuid.UUID, texte: str):
    from bering.db.models import MatchRequest, RequestStatus
    async with ctx.sessions() as session:
        d = MatchRequest(id=uuid.uuid4(), member_id=membre_id, status=RequestStatus.OPEN,
                         body=texte, source="test")
        session.add(d)
        await session.commit()
        return d


async def taches_faites(ctx: Contexte, genre: str) -> list[dict]:
    from sqlalchemy import select as sel

    from bering.db.models import Job, JobStatus
    async with ctx.sessions() as session:
        return [j.payload for j in (await session.execute(
            sel(Job).where(Job.status == JobStatus.DONE, Job.kind == genre)
            .order_by(Job.id))).scalars()]
