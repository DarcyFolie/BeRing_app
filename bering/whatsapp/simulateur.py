"""
Le faux Meta du développement : on parle à BeRing comme sur WhatsApp, sans
compte Business, sans numéro, sans tunnel.

Il joue les DEUX rôles de Meta, en passant par les vrais chemins de BeRing :
- **le téléphone du membre** : `POST /dev/wa/inbound` fabrique la notification
  que Meta enverrait, la SIGNE avec le secret de l'application et la poste au
  vrai webhook (`/whatsapp/webhook`) — signature, rangement, file, tour : tout
  est exercé ;
- **la Graph API** : `WHATSAPP_GRAPH_URL` pointe ici en dev ; les envois de
  BeRing y arrivent, reçoivent un `wamid`, et les statuts « envoyé », « délivré »,
  « lu » repartent vers le webhook comme chez Meta. Il applique aussi la règle
  des 24 h (code 131047) et refuse un mauvais jeton (code 190).

`GET /dev/wa/console` ouvre une page de discussion. Monté seulement si
`WHATSAPP_SIMULATOR=true` en dev ou en test (refusé au démarrage ailleurs).

Leçon de Bhoa, dite ici aussi : ce simulateur rend ce que NOUS croyons que la
Graph API rend. Le premier essai avec un vrai numéro Meta reste à faire
(docs/WHATSAPP.md).
"""
from __future__ import annotations

import asyncio
import json
import secrets
import time
from collections import deque
from typing import Any

import httpx
from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel
from sqlalchemy import select

from bering.config import secret
from bering.core import telephone
from bering.db.models import Member, Message
from bering.whatsapp.client import HORS_FENETRE, JETON_INVALIDE, signer

router = APIRouter(prefix="/dev/wa")

FENETRE_S = 24 * 3600
# Ce que BeRing a envoyé (pour les tests et le débogage) ; borné.
ENVOYES: deque[dict[str, Any]] = deque(maxlen=500)
# Dernier message de chaque numéro, pour la règle des 24 h.
_ENTRANTS: dict[str, float] = {}
_TACHES: set[asyncio.Task] = set()
# Ce que fait le téléphone du membre après réception : (attente en s, statut).
DELAIS_STATUTS: tuple[tuple[float, str], ...] = ((0.2, "sent"), (0.4, "delivered"), (1.0, "read"))


# ── Les notifications, telles que Meta les forme ──────────────────────────────

def notification_message(pnid: str, numero: str, nom: str | None, wamid: str, texte: str,
                         horodatage: int | None = None, *, bouton: str | None = None,
                         cite: str | None = None) -> dict[str, Any]:
    """Un message reçu ; `bouton` = l'identifiant du bouton cliqué (`texte` en est le titre)."""
    message: dict[str, Any] = {"from": numero, "id": wamid,
                               "timestamp": str(horodatage or int(time.time()))}
    if bouton:
        message |= {"type": "interactive", "interactive": {
            "type": "button_reply", "button_reply": {"id": bouton, "title": texte}}}
    else:
        message |= {"type": "text", "text": {"body": texte}}
    if cite:
        message["context"] = {"from": "32000000000", "id": cite}
    return {"object": "whatsapp_business_account", "entry": [{"id": "WABA-SIM", "changes": [{
        "field": "messages",
        "value": {
            "messaging_product": "whatsapp",
            "metadata": {"display_phone_number": "32000000000", "phone_number_id": pnid},
            "contacts": [{"profile": {"name": nom or ""}, "wa_id": numero}],
            "messages": [message],
        }}]}]}


def notification_statut(pnid: str, wamid: str, statut: str, numero: str) -> dict[str, Any]:
    return {"object": "whatsapp_business_account", "entry": [{"id": "WABA-SIM", "changes": [{
        "field": "messages",
        "value": {
            "messaging_product": "whatsapp",
            "metadata": {"display_phone_number": "32000000000", "phone_number_id": pnid},
            "statuses": [{"id": wamid, "status": statut, "timestamp": str(int(time.time())),
                          "recipient_id": numero}],
        }}]}]}


def _http(app: FastAPI) -> tuple[httpx.AsyncClient, str]:
    """Le client qui poste au webhook : en test, le transport ASGI de l'app."""
    transport = getattr(app.state, "simulateur_transport", None)
    if transport is not None:
        return httpx.AsyncClient(transport=transport, base_url="http://bering"), "/whatsapp/webhook"
    return httpx.AsyncClient(timeout=10), app.state.ctx.settings.whatsapp_simulator_webhook_url


async def poster(app: FastAPI, charge: dict[str, Any]) -> httpx.Response:
    """Poste une notification SIGNÉE au webhook, comme Meta."""
    config = app.state.ctx.whatsapp.config
    corps = json.dumps(charge).encode()
    client, url = _http(app)
    async with client:
        return await client.post(url, content=corps, headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": signer(corps, config.app_secret)})


async def _statuts_differes(app: FastAPI, wamid: str, numero: str) -> None:
    pnid = app.state.ctx.whatsapp.config.phone_number_id
    for delai, statut in DELAIS_STATUTS:
        await asyncio.sleep(delai)
        await poster(app, notification_statut(pnid, wamid, statut, numero))


# ── La Graph API ──────────────────────────────────────────────────────────────

def _refus(code: int, message: str, statut: int = 400) -> JSONResponse:
    return JSONResponse({"error": {"message": message, "type": "OAuthException", "code": code}},
                        status_code=statut)


@router.post("/graph/{version}/{pnid}/messages")
async def graph_messages(version: str, pnid: str, request: Request) -> JSONResponse:
    # Ce que « Meta » sait : le jeton et le numéro de la CONFIGURATION, pas
    # ceux que le client présente (un jeton révoqué doit être refusé).
    settings = request.app.state.ctx.settings
    if request.headers.get("Authorization") != f"Bearer {secret(settings.whatsapp_access_token)}":
        return _refus(JETON_INVALIDE, "Invalid OAuth access token.", 401)
    if pnid != settings.whatsapp_phone_number_id.strip():
        return _refus(100, "Unsupported post request.")
    corps = await request.json()
    if corps.get("status") == "read":
        return JSONResponse({"success": True})

    numero = str(corps.get("to") or "")
    if corps.get("type") != "template":
        dernier = _ENTRANTS.get(numero)
        if dernier is None or time.time() - dernier > FENETRE_S:
            return _refus(HORS_FENETRE, "Re-engagement message")
    wamid = "wamid.SIM." + secrets.token_hex(12)
    ENVOYES.append({"wamid": wamid, "to": numero, "corps": corps})
    tache = asyncio.create_task(_statuts_differes(request.app, wamid, numero))
    _TACHES.add(tache)
    tache.add_done_callback(_TACHES.discard)
    return JSONResponse({"messaging_product": "whatsapp",
                         "contacts": [{"input": numero, "wa_id": numero}],
                         "messages": [{"id": wamid}]})


# ── Le téléphone du membre ────────────────────────────────────────────────────

class Entrant(BaseModel):
    phone: str
    name: str | None = None
    text: str
    # Un bouton cliqué (son identifiant ; `text` est son titre), un message cité.
    button_id: str | None = None
    reply_to: str | None = None


@router.post("/inbound")
async def inbound(entrant: Entrant, request: Request) -> dict[str, str]:
    try:
        numero = telephone.normaliser(entrant.phone)
    except telephone.NumeroInvalide as exc:
        raise HTTPException(status_code=422, detail="numéro invalide") from exc
    _ENTRANTS[numero] = time.time()
    wamid = "wamid.SIM.IN." + secrets.token_hex(12)
    pnid = request.app.state.ctx.whatsapp.config.phone_number_id
    rep = await poster(request.app, notification_message(pnid, numero, entrant.name, wamid,
                                                         entrant.text, bouton=entrant.button_id,
                                                         cite=entrant.reply_to))
    if rep.status_code != 200:
        raise HTTPException(status_code=502, detail=f"le webhook a répondu {rep.status_code}")
    return {"wamid": wamid, "phone": numero}


@router.get("/thread")
async def fil(phone: str, request: Request) -> list[dict[str, Any]]:
    try:
        numero = telephone.normaliser(phone)
    except telephone.NumeroInvalide as exc:
        raise HTTPException(status_code=422, detail="numéro invalide") from exc
    async with request.app.state.ctx.sessions() as session:
        lignes = (await session.execute(
            select(Message).join(Member).where(Member.phone == numero)
            .order_by(Message.created_at))).scalars()
        return [{"direction": m.direction.value, "kind": m.kind, "body": m.body,
                 "status": m.status.value, "at": m.created_at.isoformat(),
                 "wamid": m.wa_message_id,
                 "buttons": (m.payload or {}).get("boutons", []) if m.kind == "interactive"
                 and m.direction.value == "out" else []} for m in lignes]


@router.get("/members")
async def liste_membres(request: Request) -> list[dict[str, Any]]:
    """Les membres connus, pour passer de l'un à l'autre dans la console."""
    async with request.app.state.ctx.sessions() as session:
        lignes = (await session.execute(select(Member).order_by(Member.created_at))).scalars()
        return [{"phone": m.phone, "name": " ".join(x for x in (m.first_name, m.last_name) if x)
                 or m.wa_profile_name or "", "admin": m.is_admin, "status": m.status.value}
                for m in lignes]


@router.get("/console", response_class=HTMLResponse)
async def console() -> str:
    return CONSOLE


CONSOLE = """<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><title>BeRing — simulateur WhatsApp</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  body { font-family: system-ui, sans-serif; margin: 0; background: #efeae2; color: #111; }
  header { background: #075e54; color: #fff; padding: .8rem 1rem; display: flex; gap: .6rem;
           align-items: center; flex-wrap: wrap; }
  header strong { margin-right: auto; font-size: 1rem; }
  header input { padding: .35rem .5rem; border-radius: .4rem; border: 0; font-size: .9rem; }
  main { max-width: 46rem; margin: 0 auto; padding: 1rem 1rem 6rem; }
  .bulle { max-width: 75%; padding: .5rem .7rem; border-radius: .6rem; margin: .35rem 0;
           white-space: pre-wrap; box-shadow: 0 1px 1px rgba(0,0,0,.1); font-size: .95rem; }
  .in { background: #dcf8c6; margin-left: auto; }
  .out { background: #fff; }
  .meta { display: block; font-size: .7rem; color: #667; text-align: right; margin-top: .2rem; }
  .lu { color: #34b7f1; }
  form { position: fixed; bottom: 0; left: 0; right: 0; display: flex; gap: .5rem;
         padding: .7rem; background: #f0f0f0; }
  form input { flex: 1; padding: .6rem .8rem; border-radius: 1.2rem; border: 1px solid #ccc;
               font-size: 1rem; }
  form button { border: 0; border-radius: 1.2rem; padding: 0 1.1rem; background: #075e54;
                color: #fff; font-size: 1rem; }
  .vide { color: #667; text-align: center; margin-top: 3rem; font-size: .9rem; }
  .boutons { display: flex; gap: .3rem; flex-wrap: wrap; margin-top: .4rem; }
  .boutons button { border: 1px solid #075e54; background: #fff; color: #075e54;
                    border-radius: 1rem; padding: .25rem .7rem; font-size: .85rem; cursor: pointer; }
  header select { padding: .3rem; border-radius: .4rem; border: 0; font-size: .85rem; max-width: 14rem; }
</style></head>
<body>
<header><strong>BeRing · simulateur</strong>
  <label>Numéro <input id="tel" value="+32 470 12 34 56" size="16"></label>
  <label>Nom <input id="nom" value="Camille" size="10"></label>
  <select id="membres" title="Changer de membre"><option value="">membres…</option></select>
</header>
<main id="fil"><p class="vide">Écrivez comme si vous étiez un membre sur WhatsApp.</p></main>
<form id="f"><input id="txt" placeholder="Message" autocomplete="off" autofocus>
  <button>Envoyer</button></form>
<script>
const fil = document.getElementById('fil');
const coches = {a_envoyer: '…', envoye: '✓', delivre: '✓✓', lu: '✓✓', non_delivre: '✗ non délivré'};
async function rafraichir() {
  const tel = document.getElementById('tel').value;
  const r = await fetch('/dev/wa/thread?phone=' + encodeURIComponent(tel));
  if (!r.ok) return;
  const messages = await r.json();
  if (!messages.length) return;
  fil.replaceChildren(...messages.map(m => {
    const d = document.createElement('div');
    d.className = 'bulle ' + m.direction;
    d.textContent = m.body || ('[' + m.kind + ']');
    const meta = document.createElement('span');
    meta.className = 'meta' + (m.status === 'lu' ? ' lu' : '');
    meta.textContent = new Date(m.at).toLocaleTimeString() +
      (m.direction === 'out' ? ' ' + (coches[m.status] || m.status) : '');
    if (m.buttons && m.buttons.length) {
      const zone = document.createElement('div');
      zone.className = 'boutons';
      for (const b of m.buttons) {
        const bt = document.createElement('button');
        bt.textContent = b.titre;
        bt.onclick = () => envoyer(b.titre, b.id);
        zone.appendChild(bt);
      }
      d.appendChild(zone);
    }
    d.appendChild(meta);
    return d;
  }));
  window.scrollTo(0, document.body.scrollHeight);
}
async function envoyer(texte, bouton) {
  await fetch('/dev/wa/inbound', {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({phone: document.getElementById('tel').value,
                          name: document.getElementById('nom').value, text: texte,
                          button_id: bouton || null})});
  rafraichir();
}
document.getElementById('f').addEventListener('submit', async e => {
  e.preventDefault();
  const champ = document.getElementById('txt');
  const texte = champ.value.trim();
  if (!texte) return;
  champ.value = '';
  envoyer(texte);
});
async function membres() {
  const r = await fetch('/dev/wa/members');
  if (!r.ok) return;
  const choix = document.getElementById('membres');
  const actuel = choix.value;
  choix.replaceChildren(new Option('membres…', ''), ...(await r.json()).map(m =>
    new Option((m.admin ? '★ ' : '') + (m.name || '?') + ' · +' + m.phone + ' · ' + m.status,
               JSON.stringify(m))));
  choix.value = actuel;
}
document.getElementById('membres').addEventListener('change', e => {
  if (!e.target.value) return;
  const m = JSON.parse(e.target.value);
  document.getElementById('tel').value = '+' + m.phone;
  document.getElementById('nom').value = m.name;
  fil.replaceChildren();
  rafraichir();
});
setInterval(rafraichir, 1000);
setInterval(membres, 5000);
rafraichir();
membres();
</script></body></html>
"""
