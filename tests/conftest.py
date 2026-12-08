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
TABLES = "members, consents, messages, jobs, llm_calls"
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


@pytest.fixture
async def ctx() -> Contexte:
    contexte = construire_contexte(reglages())
    async with contexte.sessions() as session:
        await session.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
        await session.commit()
    yield contexte
    await contexte.llm.fermer()
    if contexte.whatsapp:
        await contexte.whatsapp.fermer()
    await db.fermer()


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
