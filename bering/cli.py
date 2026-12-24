"""
Les commandes de l'équipe : `python -m bering.cli <commande>` (dans le conteneur).

  llm-check                 un appel minuscule à chaque rôle : clé, région, modèle OK ?
  demo-membres              le cercle FICTIF de démonstration (dev et essai, jamais en prod), avec ses vecteurs
  membre-ajouter            ajoute un membre à la main (la base de départ), avec son accord
  envoyer                   un message libre (fenêtre de 24 h ouverte seulement)
  modele                    un modèle de message Meta (ex. hello_world) : premier contact
  usage                     jetons et coûts connus, par fournisseur et modèle
  file                      l'état de la file de tâches
  verifier-liens            les liens du répertoire externe répondent-ils ?
"""
from __future__ import annotations

import argparse
import asyncio
import sys
import time
from datetime import timedelta

from sqlalchemy import func, select

from bering import demo
from bering.config import get_settings
from bering.core import journal, telephone
from bering.core.temps import maintenant
from bering.db.models import DIMENSIONS, ConsentKind, Job, JobStatus, LlmCall, Member
from bering.llm.types import (
    EmbedRequest,
    LLMMessage,
    LLMRequest,
    Role,
    VoixDemande,
    VoixIndisponible,
)
from bering.main import construire_contexte
from bering.repertoire import SOURCES
from bering.services import appels, envoi, liens, membres
from bering.whatsapp.client import ErreurWhatsApp

VERSION_CONSENTEMENT_ADMIN = "admin-oral-2026-12"


async def llm_check(ctx, _args) -> int:
    code = 0
    for role in (Role.WRITER, Role.FAST):
        nom, modele = ctx.llm.route(role)
        r = await ctx.llm.complete(role, LLMRequest(
            system="Tu réponds par un seul mot.",
            messages=[LLMMessage("user", "Réponds exactement : OK")],
            purpose="verification", max_output_tokens=2000, effort="low" if nom == "claude" else None))
        etat = "OK " if r.ok else "ÉCHEC"
        detail = (f"« {r.text[:40]} »" if r.ok else r.error_kind)
        print(f"{etat} {role.value:<7} {r.provider}:{r.model:<22} {r.latency_ms:>6} ms  "
              f"entrée {r.usage.input_tokens}, sortie {r.usage.output_tokens}  {detail}")
        code |= 0 if r.ok else 1
    v = await ctx.llm.embed(EmbedRequest(["Un CFO à temps partiel"], purpose="verification",
                                         dimensions=DIMENSIONS))
    detail = f"{len(v.vectors[0])} dimensions" if v.ok else v.error_kind
    print(f"{'OK ' if v.ok else 'ÉCHEC'} {'embed':<7} {v.provider}:{v.model:<22} "
          f"{v.latency_ms:>6} ms  entrée {v.usage.input_tokens}  {detail}")
    return code | (0 if v.ok else 1) | await _voix_check(ctx)


async def _voix_check(ctx) -> int:
    """La voix des appels : ouvrir une ligne, faire dire un mot, la fermer (quelques centimes au plus)."""
    if not ctx.llm.voix_disponible:
        print("—    voix    non configurée (projet Google Cloud et Vertex requis)")
        return 0
    debut = time.monotonic()
    octets = 0
    try:
        async with ctx.llm.voix(VoixDemande(system="Tu réponds par un seul mot.",
                                            purpose="verification")) as ligne:
            await ligne.texte("Dis : OK")

            async def ecouter() -> None:
                nonlocal octets
                async for ev in ligne.evenements():
                    octets += len(ev.audio)
                    if ev.genre == "fin_tour":
                        return
            await asyncio.wait_for(ecouter(), timeout=30)
    except (VoixIndisponible, TimeoutError) as exc:
        print(f"ÉCHEC voix    {ctx.settings.live_model} ({ctx.settings.live_location}) : "
              f"{getattr(exc, 'genre', 'délai')}")
        return 1
    ms = int((time.monotonic() - debut) * 1000)
    print(f"{'OK ' if octets else 'ÉCHEC'} voix    {ctx.settings.live_model} "
          f"({ctx.settings.live_location}) {ms:>6} ms  {octets} octets de son")
    return 0 if octets else 1


async def demo_membres(ctx, _args) -> int:
    ids = await demo.semer(ctx)
    print(f"{len(ids)} membres fictifs prêts (+32 499 00 01 01 à 29).")
    faits = await demo.vecteurs(ctx, ids)
    print(f"Vecteurs calculés : {faits}/{len(ids)}"
          + ("" if faits else " (aucun fournisseur de vecteurs : l'ordre sémantique manquera)."))
    return 0


async def membre_ajouter(ctx, args) -> int:
    numero = telephone.normaliser(args.tel)
    async with ctx.sessions() as session:
        membre = await membres.trouver_ou_creer(session, numero, source="admin",
                                                admins=set(ctx.admins))
        if args.prenom:
            membre.first_name = args.prenom
        if args.nom:
            membre.last_name = args.nom
        if args.langue:
            membre.preferred_language = args.langue
            membre.languages = sorted(set(membre.languages or []) | {args.langue})
        if args.accord:
            await membres.consentir(session, membre.id, ConsentKind.WHATSAPP_CONTACT,
                                    accorde=True, version=VERSION_CONSENTEMENT_ADMIN, source="admin")
        await session.commit()
    print(f"Membre {membre.id} ({telephone.masquer(numero)})"
          + (" — accord WhatsApp enregistré." if args.accord else " — SANS accord WhatsApp."))
    return 0


async def _membre_id(ctx, tel: str):
    numero = telephone.normaliser(tel)
    async with ctx.sessions() as session:
        membre = (await session.execute(select(Member).where(Member.phone == numero))).scalar_one_or_none()
    if membre is None:
        raise SystemExit(f"Aucun membre pour {telephone.masquer(numero)} (membre-ajouter d'abord).")
    return membre.id


async def envoyer(ctx, args) -> int:
    rendu = await envoi.envoyer_texte(ctx, await _membre_id(ctx, args.tel), args.texte)
    print("Envoyé :", ", ".join(rendu.wamids))
    return 0


async def modele(ctx, args) -> int:
    rendu = await envoi.envoyer_modele(ctx, await _membre_id(ctx, args.tel), args.nom, args.langue)
    print("Modèle envoyé :", ", ".join(rendu.wamids))
    return 0


async def appel(ctx, args) -> int:
    """Un lien d'appel pour ce membre : envoyé sur WhatsApp, ou seulement affiché."""
    membre_id = await _membre_id(ctx, args.tel)
    if args.lien_seul:
        async with ctx.sessions() as session:
            code = await appels.creer(ctx, session, membre_id)
            await session.commit()
        print("Lien d'appel (non envoyé) :", appels.lien(ctx, code))
        return 0
    print("Invitation déposée (elle part si la fenêtre de 24 h est ouverte) :",
          await appels.inviter(ctx, membre_id))
    return 0


async def usage(ctx, args) -> int:
    depuis = maintenant() - timedelta(days=args.jours)
    async with ctx.sessions() as session:
        lignes = (await session.execute(
            select(LlmCall.provider, LlmCall.model, func.count(), func.sum(LlmCall.input_tokens),
                   func.sum(LlmCall.cached_input_tokens), func.sum(LlmCall.output_tokens),
                   func.sum(LlmCall.cost_usd_micro), func.count(LlmCall.cost_usd_micro),
                   func.count().filter(~LlmCall.ok))
            .where(LlmCall.created_at >= depuis)
            .group_by(LlmCall.provider, LlmCall.model)
            .order_by(LlmCall.provider, LlmCall.model))).all()
    print(f"Appels aux modèles depuis {args.jours} jour(s) :")
    for fournisseur, nom, n, entree, cache, sortie, cout, n_cout, echecs in lignes:
        prix = (f"{cout / 1e6:.4f} $" if n_cout == n else
                f"{(cout or 0) / 1e6:.4f} $ (tarif inconnu pour {n - n_cout} appel(s))")
        print(f"  {fournisseur}:{nom:<22} {n:>5} appels ({echecs or 0} échecs)  entrée {entree or 0} "
              f"(+{cache or 0} en cache)  sortie {sortie or 0}  {prix}")
    if not lignes:
        print("  aucun.")
    return 0


async def etat_file(ctx, _args) -> int:
    async with ctx.sessions() as session:
        lignes = (await session.execute(
            select(Job.kind, Job.status, func.count()).group_by(Job.kind, Job.status))).all()
        mortes = (await session.execute(
            select(Job.id, Job.kind, Job.last_error).where(Job.status == JobStatus.DEAD)
            .order_by(Job.id.desc()).limit(10))).all()
    for kind, statut, n in lignes:
        print(f"  {kind:<20} {statut.value:<11} {n}")
    for id_, kind, erreur in mortes:
        print(f"  ABANDONNÉE #{id_} {kind} : {(erreur or '')[:160]}")
    return 0


async def verifier_liens(_ctx, _args) -> int:
    morts = await liens.verifier()
    for cle, erreur in morts.items():
        print(f"ÉCHEC {SOURCES[cle].nom} ({erreur}) : {SOURCES[cle].url}")
    print(f"{len(SOURCES) - len(morts)}/{len(SOURCES)} liens répondent.")
    return 1 if morts else 0


def analyser(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="python -m bering.cli")
    sous = p.add_subparsers(dest="commande", required=True)
    sous.add_parser("llm-check")
    sous.add_parser("demo-membres")
    m = sous.add_parser("membre-ajouter")
    m.add_argument("--tel", required=True)
    m.add_argument("--prenom")
    m.add_argument("--nom")
    m.add_argument("--langue", choices=["fr", "nl", "en"])
    m.add_argument("--accord", action="store_true",
                   help="la personne a accepté d'être contactée sur WhatsApp")
    e = sous.add_parser("envoyer")
    e.add_argument("--tel", required=True)
    e.add_argument("--texte", required=True)
    t = sous.add_parser("modele")
    t.add_argument("--tel", required=True)
    t.add_argument("--nom", default="hello_world")
    t.add_argument("--langue", default="en_US")
    a = sous.add_parser("appel", help="inviter un membre à un appel vocal")
    a.add_argument("--tel", required=True)
    a.add_argument("--lien-seul", action="store_true",
                   help="créer le lien sans l'envoyer (l'afficher seulement)")
    u = sous.add_parser("usage")
    u.add_argument("--jours", type=int, default=30)
    sous.add_parser("file")
    sous.add_parser("verifier-liens")
    return p.parse_args(argv)


COMMANDES = {"llm-check": llm_check, "demo-membres": demo_membres, "membre-ajouter": membre_ajouter, "envoyer": envoyer,
             "modele": modele, "appel": appel, "usage": usage, "file": etat_file,
             "verifier-liens": verifier_liens}


async def principal(argv: list[str]) -> int:
    args = analyser(argv)
    settings = get_settings()
    journal.configurer("WARNING")
    ctx = construire_contexte(settings)
    try:
        return await COMMANDES[args.commande](ctx, args)
    except (envoi.EnvoiImpossible, telephone.NumeroInvalide) as exc:
        print(f"Impossible : {exc}", file=sys.stderr)
        return 2
    except ErreurWhatsApp as exc:
        print(f"Refus de Meta (code {exc.code}) : {exc}", file=sys.stderr)
        return 3
    finally:
        await ctx.llm.fermer()
        if ctx.whatsapp:
            await ctx.whatsapp.fermer()


if __name__ == "__main__":
    sys.exit(asyncio.run(principal(sys.argv[1:])))
