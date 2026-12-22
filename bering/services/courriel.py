"""
Le mail à l'équipe quand quelqu'un demande une invitation sur le site.

Tout ce qu'il faut pour réagir sans ouvrir autre chose : qui, comment le
joindre, ce qu'il a accepté, et ce qui se passe ensuite. « Répondre » écrit à
la personne. Rien ne part sans `TEAM_EMAILS` et un compte SMTP ; l'alerte
WhatsApp de l'équipe, elle, part toujours.

La tâche ne porte que l'identifiant du membre ; ni adresse ni contenu dans les
journaux.
"""
from __future__ import annotations

import asyncio
import logging
import smtplib
import ssl
import uuid
from email.message import EmailMessage
from email.utils import formataddr
from html import escape
from typing import Any

from sqlalchemy import select

from bering.config import Settings, secret
from bering.contexte import Contexte
from bering.core.temps import BRUXELLES
from bering.db.models import Consent, ConsentKind, Member, MemberStatus
from bering.services import membres

logger = logging.getLogger(__name__)

TACHE = "mail_inscription"
DELAI_S = 20
LANGUES = {"fr": "français", "nl": "néerlandais", "en": "anglais"}
ACCORDS = {
    ConsentKind.WHATSAPP_CONTACT: "Être contacté sur WhatsApp",
    ConsentKind.PROFILE_AND_CALLS: "Profil et échanges gardés",
    ConsentKind.ANONYMIZED_SHARING: "Aperçu anonyme montré aux membres",
    ConsentKind.AGGREGATED_FEEDBACK: "Notes comptées dans les moyennes (facultatif)",
}


# Ce que la page « Rejoindre » annonce (« Et ensuite ? »).
PROMESSE = ("Le site lui a annoncé un message sur WhatsApp, puis 20 minutes avec l'équipe avant "
            "son invitation. ")


class EnvoiEchoue(RuntimeError):
    """Un échec SMTP, sans adresse ni contenu : la file le journalise et réessaie."""


def destinataires(s: Settings) -> list[str]:
    return [x.strip() for x in s.team_emails.split(",") if x.strip()]


def configure(s: Settings) -> bool:
    return bool(destinataires(s) and s.smtp_host and s.smtp_user and secret(s.smtp_password))


def _suite(s: Settings) -> str:
    """Ce qui se passe maintenant : dit VRAI selon la configuration."""
    if s.whatsapp_simulator:
        return (PROMESSE + "À vous de la contacter : c'est le serveur d'essai, BeRing ne lui "
                "envoie aucun vrai message WhatsApp.")
    if s.whatsapp_template_welcome.strip():
        return (PROMESSE + "BeRing lui envoie son message de bienvenue sur WhatsApp ; à vous de "
                "lui proposer un moment pour l'échange.")
    return (PROMESSE + "Le site l'invite à écrire à BeRing sur WhatsApp. Sans nouvelles d'ici un jour ou "
            "deux, contactez-la.")


def composer(s: Settings, m: Member, accords: dict[ConsentKind, bool]) -> EmailMessage:
    # Une ligne par valeur : un retour à la ligne n'entre ni dans l'objet ni dans un en-tête.
    nom = " ".join(membres.nom_complet(m).split())
    quand = m.updated_at.astimezone(BRUXELLES)
    lignes = [
        ("Nom", nom, None),
        ("Téléphone (WhatsApp)", f"+{m.phone}", f"https://wa.me/{m.phone}"),
        ("E-mail", m.email or "non donné", f"mailto:{m.email}" if m.email else None),
        ("Langue", LANGUES.get(m.preferred_language or "", "inconnue"), None),
        ("Reçue le", f"{quand:%d/%m/%Y à %H:%M} (heure de Bruxelles)", None),
    ]
    oui = [(ACCORDS[g], "oui" if accords.get(g) else "non") for g in ACCORDS]
    suite = _suite(s)
    pied = ("Ce mail contient des données personnelles : ne le transférez pas, et supprimez-le si "
            "la personne demande l'effacement de ses données.")

    msg = EmailMessage()
    msg["Subject"] = f"Nouvelle demande d'invitation BeRing : {nom}"
    msg["From"] = formataddr(("BeRing", s.smtp_user))
    msg["To"] = ", ".join(destinataires(s))
    if m.email:
        msg["Reply-To"] = m.email
    msg.set_content("\n".join([
        f"{nom} demande à rejoindre BeRing (formulaire du site).", "",
        *(f"{k} : {v}" for k, v, _ in lignes), "",
        f"Lui écrire sur WhatsApp : https://wa.me/{m.phone}", "",
        "ET MAINTENANT", suite, "",
        "SES ACCORDS", *(f"- {k} : {v}" for k, v in oui), "", pied]))

    def cellule(v: str, url: str | None) -> str:
        return f'<a href="{escape(url)}" style="color:#4338CA">{escape(v)}</a>' if url else escape(v)

    rangs = "".join(
        f'<tr><td style="padding:6px 16px 6px 0;color:#5F6368;vertical-align:top">{escape(k)}</td>'
        f'<td style="padding:6px 0;font-weight:600">{cellule(v, u)}</td></tr>' for k, v, u in lignes)
    liste = "".join(f"<li>{escape(k)} : <b>{v}</b></li>" for k, v in oui)
    msg.add_alternative(
        '<div style="font-family:Arial,sans-serif;font-size:15px;line-height:1.5;color:#1F1F1F;'
        'max-width:560px">'
        f'<h2 style="font-size:19px;margin:0 0 12px">{escape(nom)} demande à rejoindre BeRing</h2>'
        f'<table style="border-collapse:collapse;font-size:15px">{rangs}</table>'
        f'<p style="margin:18px 0"><a href="https://wa.me/{m.phone}" style="background:#4338CA;'
        'color:#fff;padding:10px 18px;border-radius:8px;text-decoration:none">'
        'Lui écrire sur WhatsApp</a></p>'
        f'<p><b>Et maintenant</b><br>{escape(suite)}</p>'
        f'<p style="margin-bottom:4px"><b>Ses accords</b></p>'
        f'<ul style="margin:0;padding-left:20px">{liste}</ul>'
        f'<p style="color:#5F6368;font-size:13px;margin-top:20px">{escape(pied)}</p></div>',
        subtype="html")
    return msg


def _envoyer(s: Settings, msg: EmailMessage) -> int:
    """Bloquant (joué dans un fil). Rend le nombre d'adresses refusées."""
    with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=DELAI_S) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        smtp.login(s.smtp_user, secret(s.smtp_password) or "")
        return len(smtp.send_message(msg))


async def expedier(s: Settings, msg: EmailMessage) -> None:
    try:
        refuses = await asyncio.to_thread(_envoyer, s, msg)
    except (smtplib.SMTPException, OSError) as exc:
        code = getattr(exc, "smtp_code", "")
        raise EnvoiEchoue(f"mail non parti : {type(exc).__name__} {code}".strip()) from None
    if refuses:
        logger.warning("[courriel] %d adresse(s) de l'équipe refusée(s).", refuses)


async def prevenir(ctx: Contexte, payload: dict[str, Any]) -> None:
    """Gestionnaire de `mail_inscription`."""
    if not configure(ctx.settings):
        logger.warning("[courriel] TEAM_EMAILS ou SMTP_* manquant : aucun mail à l'équipe.")
        return
    async with ctx.sessions() as session:
        m = await session.get(Member, uuid.UUID(payload["member_id"]))
        if m is None or m.status == MemberStatus.DELETED:
            return
        accords = {c.kind: c.granted for c in (await session.execute(
            select(Consent).where(Consent.member_id == m.id).order_by(Consent.recorded_at)))
            .scalars()}
        msg = composer(ctx.settings, m, accords)
        await session.commit()
    await expedier(ctx.settings, msg)
    logger.info("[courriel] Demande d'invitation envoyée à l'équipe (membre %s).", m.id)
