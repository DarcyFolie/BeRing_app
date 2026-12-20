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

from bering.config import Settings, secret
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


def comptes_testeurs(settings: Settings) -> dict[str, tuple[str, str]]:
    """`simulator_testers` lu : identifiant → (numéro normalisé, prénom)."""
    comptes = {}
    for bloc in settings.simulator_testers.split(","):
        identifiant, _, reste = bloc.strip().partition(":")
        numero, _, prenom = reste.partition(":")
        if identifiant and numero and prenom:
            comptes[identifiant.strip()] = (telephone.normaliser(numero.strip()), prenom.strip())
    return comptes


@router.get("/moi")
async def moi(request: Request) -> dict[str, str] | None:
    """
    Le compte du testeur connecté au portail (`X-Testeur`, posé par Nginx d'après
    sa connexion). À son premier passage, il est inscrit comme par le site :
    le modèle d'accueil part, c'est le premier message qu'il voit.
    """
    from bering.services import inscription  # import circulaire sinon
    ctx = request.app.state.ctx
    compte = comptes_testeurs(ctx.settings).get(request.headers.get("X-Testeur", ""))
    if compte is None:
        return None
    numero, prenom = compte
    async with ctx.sessions() as session:
        connu = (await session.execute(select(Member.id).where(Member.phone == numero))
                 ).scalar_one_or_none()
    if connu is None:
        await inscription.inscrire(ctx, inscription.Inscrit(
            prenom=prenom, nom="", email="", numero=numero, langue="fr", version="essai"))
    return {"prenom": prenom, "numero": "+" + numero, "compte": request.headers["X-Testeur"]}


@router.get("/console", response_class=HTMLResponse)
async def console(request: Request) -> HTMLResponse:
    # L'image du robot vient du site (le sous-domaine du simulateur ne sert que lui).
    ctx = getattr(request.app.state, "ctx", None)
    site = ctx.settings.public_url.rstrip("/") if ctx else ""
    return HTMLResponse(CONSOLE.replace("__SITE__", site), headers={
        "Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow",
        "Referrer-Policy": "no-referrer"})


# La page de discussion : un téléphone WhatsApp, pour l'équipe. Chacun donne une
# fois son prénom et son numéro (gardés dans CE navigateur), puis écrit à
# BeRing. Les liens (appel, retour) s'ouvrent ; les boutons se cliquent.
CONSOLE = r"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><title>BeRing</title>
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover, interactive-widget=resizes-content">
<meta name="robots" content="noindex, nofollow">
<meta name="theme-color" content="#008069">
<style>
  :root { --vert:#008069; --bulle-moi:#d9fdd3; --fond:#efeae2; --encre:#111b21; --gris:#667781;
          --lien:#027eb5; }
  * { box-sizing: border-box; }
  html, body { height: 100%; margin: 0; }
  body { font: 15px/1.4 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
         color: var(--encre); background: #d1d7db; }
  .tel { height: 100dvh; max-width: 720px; margin: 0 auto; display: flex; flex-direction: column;
         background: var(--fond); box-shadow: 0 0 24px rgba(0,0,0,.12); }
  header { background: var(--vert); color: #fff; display: flex; align-items: center; gap: 10px;
           padding: calc(8px + env(safe-area-inset-top)) 10px 8px 14px; }
  header img { width: 40px; height: 40px; border-radius: 50%; background: #fff; object-fit: cover; }
  header .qui { flex: 1; min-width: 0; }
  header .nom { font-weight: 600; font-size: 16px; }
  header .etat { font-size: 12.5px; opacity: .85; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  header button { background: none; border: 0; color: #fff; font-size: 22px; padding: 6px 8px; cursor: pointer; }
  #fil { flex: 1; overflow-y: auto; padding: 10px 4% 8px; -webkit-overflow-scrolling: touch;
         background-image: radial-gradient(rgba(0,0,0,.035) 1px, transparent 1px); background-size: 18px 18px; }
  .jour { text-align: center; margin: 10px 0; }
  .jour span { background: #fff; color: var(--gris); font-size: 12px; padding: 4px 10px; border-radius: 8px;
               box-shadow: 0 1px .5px rgba(0,0,0,.13); }
  .ligne { display: flex; margin: 2px 0; }
  .ligne.in { justify-content: flex-end; }
  .bulle { max-width: min(82%, 520px); padding: 6px 8px 4px 9px; border-radius: 8px; background: #fff;
           box-shadow: 0 1px .5px rgba(0,0,0,.13); white-space: pre-wrap; overflow-wrap: anywhere; }
  .in .bulle { background: var(--bulle-moi); }
  .meta { float: right; font-size: 11px; color: var(--gris); margin: 6px 0 -2px 10px; }
  .meta .lu { color: #53bdeb; }
  .bulle a { color: var(--lien); }
  .modele { font-size: 11px; color: var(--gris); display: block; margin-bottom: 2px; }
  .boutons { display: flex; flex-direction: column; gap: 4px; margin-top: 4px; max-width: min(82%, 520px); }
  .boutons button { background: #fff; border: 0; border-radius: 8px; padding: 9px; color: var(--lien);
                    font: inherit; font-weight: 500; cursor: pointer; box-shadow: 0 1px .5px rgba(0,0,0,.13); }
  .boutons button:disabled { color: var(--gris); cursor: default; }
  .ecrit .bulle { color: var(--gris); font-style: italic; }
  footer { display: flex; gap: 6px; align-items: flex-end; padding: 6px 6px calc(6px + env(safe-area-inset-bottom)); }
  footer textarea { flex: 1; resize: none; border: 0; border-radius: 22px; padding: 10px 16px; font: inherit;
                    font-size: 16px; max-height: 140px; outline: none; background: #fff; }
  footer button { width: 46px; height: 46px; border-radius: 50%; border: 0; background: var(--vert); color: #fff;
                  font-size: 20px; cursor: pointer; flex: none; }
  footer button:disabled { opacity: .5; }
  .vide { text-align: center; color: var(--gris); font-size: 13px; margin: 24px 16px; }
  .vide span { background: #fdf4c5; padding: 6px 10px; border-radius: 8px; display: inline-block; }
  dialog { border: 0; border-radius: 14px; padding: 22px; width: min(92vw, 380px); }
  dialog::backdrop { background: rgba(0,0,0,.45); }
  dialog h2 { margin: 0 0 6px; font-size: 19px; }
  dialog p { margin: 0 0 14px; color: var(--gris); font-size: 14px; }
  dialog label { display: block; font-size: 13px; color: var(--gris); margin: 10px 0 4px; }
  dialog input, dialog select { width: 100%; padding: 10px 12px; border: 1px solid #d1d7db; border-radius: 8px;
                                font: inherit; font-size: 16px; }
  dialog .actions { display: flex; gap: 8px; justify-content: flex-end; margin-top: 18px; }
  dialog .actions button { border: 0; border-radius: 20px; padding: 10px 18px; font: inherit; font-weight: 600;
                           cursor: pointer; background: var(--vert); color: #fff; }
  dialog .actions .second { background: #e9edef; color: var(--encre); }
  .erreur { color: #c0392b; font-size: 13px; min-height: 1em; margin-top: 8px; }
</style></head>
<body>
<div class="tel">
  <header>
    <img src="__SITE__/assets/bering-robot-tete.jpg" alt="">
    <div class="qui"><div class="nom">BeRing</div><div class="etat" id="etat">en ligne</div></div>
    <button id="menu" title="Qui suis-je ?" aria-label="Changer d'identité">&#8942;</button>
  </header>
  <main id="fil" aria-live="polite"></main>
  <footer>
    <textarea id="txt" rows="1" placeholder="Message" autocomplete="off"></textarea>
    <button id="envoyer" aria-label="Envoyer">&#10148;</button>
  </footer>
</div>

<dialog id="moi">
  <form method="dialog" id="form-moi">
    <h2>Qui écrit ?</h2>
    <p>Comme sur WhatsApp : BeRing vous reconnaît à votre numéro. Gardé dans ce navigateur seulement.</p>
    <label for="prenom">Prénom</label><input id="prenom" autocomplete="given-name" required>
    <label for="numero">Numéro</label><input id="numero" type="tel" autocomplete="tel" placeholder="+32 470 12 34 56" required>
    <label for="membres">Ou reprendre un membre connu</label>
    <select id="membres"><option value="">—</option></select>
    <div class="erreur" id="erreur"></div>
    <div class="actions"><button type="button" class="second" id="annuler">Annuler</button><button>Continuer</button></div>
  </form>
</dialog>

<script>
const $ = id => document.getElementById(id);
const fil = $('fil'), champ = $('txt');
let moi = JSON.parse(localStorage.getItem('bering-sim') || 'null');
let signature = '', envoiEnCours = false;
const coches = {envoye: '✓', delivre: '✓✓', lu: '✓✓', a_envoyer: '⏱', non_delivre: '!'};

// Le texte, comme WhatsApp l'affiche : liens cliquables, *gras*, _italique_.
function riche(texte, parent) {
  const motif = /(https?:\/\/[^\s<>"']+)|\*([^*\n]+)\*|_([^_\n]+)_/g;
  let i = 0, m;
  while ((m = motif.exec(texte))) {
    parent.append(texte.slice(i, m.index));
    if (m[1]) {
      let url = m[1], reste = '';
      while (/[.,;:!?)]$/.test(url)) { reste = url.slice(-1) + reste; url = url.slice(0, -1); }
      const a = document.createElement('a');
      a.href = url; a.textContent = url; a.target = '_blank'; a.rel = 'noopener';
      parent.append(a, reste);
    } else {
      const e = document.createElement(m[2] ? 'strong' : 'em');
      e.textContent = m[2] || m[3];
      parent.append(e);
    }
    i = m.index + m[0].length;
  }
  parent.append(texte.slice(i));
}

function heure(d) { return d.toLocaleTimeString('fr-BE', {hour: '2-digit', minute: '2-digit'}); }
function jour(d) {
  const auj = new Date(), hier = new Date(Date.now() - 864e5);
  if (d.toDateString() === auj.toDateString()) return "Aujourd'hui";
  if (d.toDateString() === hier.toDateString()) return 'Hier';
  return d.toLocaleDateString('fr-BE', {weekday: 'long', day: 'numeric', month: 'long'});
}

function dessiner(messages) {
  const enBas = fil.scrollHeight - fil.scrollTop - fil.clientHeight < 120;
  const noeuds = [];
  let dernierJour = '';
  if (!messages.length) {
    const p = document.createElement('p'); p.className = 'vide';
    const s = document.createElement('span');
    s.textContent = 'Écrivez à BeRing comme sur WhatsApp. Un simple « Bonjour » suffit pour commencer.';
    p.append(s); noeuds.push(p);
  }
  messages.forEach((m, n) => {
    const d = new Date(m.at), j = jour(d);
    if (j !== dernierJour) {
      dernierJour = j;
      const sep = document.createElement('div'); sep.className = 'jour';
      const s = document.createElement('span'); s.textContent = j; sep.append(s); noeuds.push(sep);
    }
    const ligne = document.createElement('div'); ligne.className = 'ligne ' + m.direction;
    const b = document.createElement('div'); b.className = 'bulle';
    if (m.kind === 'template') {
      const t = document.createElement('span'); t.className = 'modele'; t.textContent = 'Message modèle';
      b.append(t);
    }
    riche(m.body || '[' + m.kind + ']', b);
    const meta = document.createElement('span'); meta.className = 'meta';
    meta.append(heure(d));
    if (m.direction === 'in') {
      const c = document.createElement('span'); c.className = 'lu'; c.textContent = ' ✓✓'; meta.append(c);
    }
    b.append(meta); ligne.append(b);
    if (m.buttons && m.buttons.length) {
      const col = document.createElement('div'); col.style.display = 'flex'; col.style.flexDirection = 'column';
      col.style.maxWidth = '100%'; col.append(b);
      const zone = document.createElement('div'); zone.className = 'boutons';
      // Un bouton ne sert qu'une fois : après une réponse, il se grise.
      const repondu = messages.slice(n + 1).some(x => x.direction === 'in');
      for (const bt of m.buttons) {
        const e = document.createElement('button'); e.textContent = bt.titre; e.disabled = repondu;
        e.onclick = () => envoyer(bt.titre, bt.id);
        zone.append(e);
      }
      col.append(zone); ligne.replaceChildren(col);
    }
    noeuds.push(ligne);
  });
  // BeRing « écrit » : le dernier message est le vôtre, et il est récent.
  const dernier = messages[messages.length - 1];
  const ecrit = dernier && dernier.direction === 'in' && Date.now() - new Date(dernier.at) < 120e3;
  $('etat').textContent = ecrit ? 'écrit…' : 'en ligne';
  if (ecrit) {
    const l = document.createElement('div'); l.className = 'ligne out ecrit';
    const b = document.createElement('div'); b.className = 'bulle'; b.textContent = '• • •';
    l.append(b); noeuds.push(l);
  }
  fil.replaceChildren(...noeuds);
  if (enBas) fil.scrollTop = fil.scrollHeight;
}

async function rafraichir(forcer) {
  if (!moi) return;
  try {
    const r = await fetch('/dev/wa/thread?phone=' + encodeURIComponent(moi.numero), {cache: 'no-store'});
    if (!r.ok) return;
    const messages = await r.json();
    const sig = JSON.stringify(messages) + (messages.length ? Math.floor((Date.now() - new Date(messages[messages.length - 1].at)) / 120e3) : '');
    if (sig === signature && !forcer) return;
    signature = sig;
    dessiner(messages);
  } catch (e) { /* réseau : on réessaie au prochain tour */ }
}

async function envoyer(texte, bouton) {
  if (!moi || envoiEnCours) return;
  envoiEnCours = true; $('envoyer').disabled = true;
  try {
    const r = await fetch('/dev/wa/inbound', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({phone: moi.numero, name: moi.prenom, text: texte, button_id: bouton || null})});
    if (!r.ok) alert("Le message n'est pas parti (" + r.status + ').');
  } finally {
    envoiEnCours = false; $('envoyer').disabled = false;
    fil.scrollTop = fil.scrollHeight;
    rafraichir(true);
  }
}

function partir() {
  const texte = champ.value.trim();
  if (!texte) return;
  champ.value = ''; ajuster();
  envoyer(texte);
}
function ajuster() { champ.style.height = 'auto'; champ.style.height = Math.min(champ.scrollHeight, 140) + 'px'; }
champ.addEventListener('input', ajuster);
champ.addEventListener('keydown', e => {
  // Entrée envoie sur ordinateur ; sur téléphone, le bouton.
  if (e.key === 'Enter' && !e.shiftKey && !matchMedia('(pointer: coarse)').matches) { e.preventDefault(); partir(); }
});
$('envoyer').onclick = partir;

async function ouvrirMoi() {
  $('prenom').value = moi ? moi.prenom : '';
  $('numero').value = moi ? moi.numero : '';
  $('erreur').textContent = '';
  $('annuler').hidden = !moi;
  try {
    const r = await fetch('/dev/wa/members', {cache: 'no-store'});
    if (r.ok) $('membres').replaceChildren(new Option('—', ''), ...(await r.json()).map(m =>
      new Option((m.name || '?') + ' · +' + m.phone + (m.admin ? ' · admin' : ''), JSON.stringify(m))));
  } catch (e) {}
  $('moi').showModal();
}
$('membres').onchange = e => {
  if (!e.target.value) return;
  const m = JSON.parse(e.target.value);
  $('numero').value = '+' + m.phone;
  $('prenom').value = (m.name || '').split(' ')[0];
};
$('annuler').onclick = () => $('moi').close();
$('form-moi').addEventListener('submit', e => {
  const prenom = $('prenom').value.trim(), numero = $('numero').value.trim();
  if (!prenom || (numero.match(/\d/g) || []).length < 8) {
    e.preventDefault(); $('erreur').textContent = 'Un prénom et un numéro complet, avec l’indicatif.'; return;
  }
  moi = {prenom, numero};
  localStorage.setItem('bering-sim', JSON.stringify(moi));
  signature = ''; fil.replaceChildren();
  rafraichir(true);
});
$('menu').onclick = ouvrirMoi;

setInterval(rafraichir, 1500);
document.addEventListener('visibilitychange', () => { if (!document.hidden) rafraichir(true); });
// Un testeur du portail a SON compte : appliqué une fois par navigateur, il peut
// ensuite passer à un autre membre par le menu.
(async () => {
  try {
    const r = await fetch('/dev/wa/moi', {cache: 'no-store'});
    const c = r.ok ? await r.json() : null;
    if (c && localStorage.getItem('bering-compte') !== c.compte) {
      moi = {prenom: c.prenom, numero: c.numero};
      localStorage.setItem('bering-sim', JSON.stringify(moi));
      localStorage.setItem('bering-compte', c.compte);
    }
  } catch (e) {}
  if (moi) rafraichir(true); else ouvrirMoi();
})();
</script></body></html>
"""
