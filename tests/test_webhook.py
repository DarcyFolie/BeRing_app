"""Le webhook de WhatsApp : authentifié par la signature, idempotent, statuts qui ne reculent pas."""
from __future__ import annotations

import uuid

from sqlalchemy import func, select

from bering.db.models import Direction, Job, Member, Message, MessageStatus
from bering.whatsapp.simulateur import notification_message, notification_statut
from tests.conftest import NUMERO, membre, nouveau_wamid, poster_signe


async def _compte(ctx, modele) -> int:
    async with ctx.sessions() as session:
        return (await session.execute(select(func.count()).select_from(modele))).scalar_one()


async def test_verification_de_l_abonnement(client):
    ok = await client.get("/whatsapp/webhook", params={
        "hub.mode": "subscribe", "hub.verify_token": "t-verification", "hub.challenge": "1234"})
    assert (ok.status_code, ok.text) == (200, "1234")
    refus = await client.get("/whatsapp/webhook", params={
        "hub.mode": "subscribe", "hub.verify_token": "faux", "hub.challenge": "1234"})
    assert refus.status_code == 403


async def test_notification_non_signee_refusee(ctx, client):
    charge = notification_message("t-numero", NUMERO, "Camille", nouveau_wamid(), "Bonjour")
    assert (await client.post("/whatsapp/webhook", json=charge)).status_code == 401
    assert (await poster_signe(client, charge, secret_app="mauvais")).status_code == 401
    assert await _compte(ctx, Message) == 0


async def test_message_range_avant_la_reponse_et_tour_en_file(ctx, client):
    charge = notification_message("t-numero", NUMERO, "Camille", nouveau_wamid(), "Bonjour")
    assert (await poster_signe(client, charge)).status_code == 200
    async with ctx.sessions() as session:
        m = (await session.execute(select(Member))).scalar_one()
        message = (await session.execute(select(Message))).scalar_one()
        job = (await session.execute(select(Job))).scalar_one()
    assert (m.phone, m.wa_profile_name, m.source) == (NUMERO, "Camille", "whatsapp")
    assert m.last_inbound_at is not None
    assert (message.body, message.status) == ("Bonjour", MessageStatus.RECEIVED)
    assert job.payload == {"member_id": str(m.id)}


async def test_notification_rejouee_par_meta_ignoree(ctx, client):
    charge = notification_message("t-numero", NUMERO, None, nouveau_wamid(), "Bonjour")
    for _ in range(3):
        assert (await poster_signe(client, charge)).status_code == 200
    assert await _compte(ctx, Message) == 1
    assert await _compte(ctx, Job) == 1


async def test_rafale_un_seul_tour(ctx, client):
    for texte in ("Bonjour", "je cherche", "un CFO"):
        await poster_signe(client, notification_message("t-numero", NUMERO, None,
                                                        nouveau_wamid(), texte))
    assert await _compte(ctx, Message) == 3
    assert await _compte(ctx, Job) == 1


async def test_notification_pour_un_autre_numero_ignoree(ctx, client):
    charge = notification_message("autre-numero", NUMERO, None, nouveau_wamid(), "Bonjour")
    assert (await poster_signe(client, charge)).status_code == 200
    assert await _compte(ctx, Member) == 0


async def _sortant(ctx, wamid: str) -> uuid.UUID:
    m = await membre(ctx)
    async with ctx.sessions() as session:
        message = Message(id=uuid.uuid4(), member_id=m.id, direction=Direction.OUT,
                          kind="text", body="Bonjour", status=MessageStatus.SENT,
                          wa_message_id=wamid)
        session.add(message)
        await session.commit()
    return message.id


async def _statut_de(ctx, message_id) -> Message:
    async with ctx.sessions() as session:
        return await session.get(Message, message_id)


async def test_un_statut_ne_recule_jamais(ctx, client):
    wamid = nouveau_wamid()
    message_id = await _sortant(ctx, wamid)
    for statut in ("read", "delivered", "sent"):     # notifications croisées
        await poster_signe(client, notification_statut("t-numero", wamid, statut, NUMERO))
    assert (await _statut_de(ctx, message_id)).status == MessageStatus.READ


async def test_echec_de_livraison_garde_le_code(ctx, client):
    wamid = nouveau_wamid()
    message_id = await _sortant(ctx, wamid)
    charge = notification_statut("t-numero", wamid, "failed", NUMERO)
    charge["entry"][0]["changes"][0]["value"]["statuses"][0]["errors"] = [
        {"code": 131026, "title": "Message undeliverable"}]
    await poster_signe(client, charge)
    message = await _statut_de(ctx, message_id)
    assert (message.status, message.error_code) == (MessageStatus.UNDELIVERED, 131026)


async def test_corps_trop_lourd_refuse(client):
    reponse = await client.post("/whatsapp/webhook", content=b"x" * 1_000_001,
                                headers={"X-Hub-Signature-256": "sha256=00"})
    assert reponse.status_code == 413


async def test_sante(client):
    reponse = await client.get("/health")
    assert reponse.json() == {"status": "ok", "base": True}
