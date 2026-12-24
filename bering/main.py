"""
L'application FastAPI : `uvicorn bering.main:app`.

Le démarrage (lifespan) fait, dans l'ordre, tout ce qui peut échouer AVANT de
servir le premier message : configuration, résidence UE, chiffrement, base,
fournisseurs de modèles, client WhatsApp, admins, puis la file de tâches.
"""
from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from bering.config import Settings, get_settings
from bering.contexte import Contexte
from bering.core import chiffrement, environnement, journal
from bering.db import session as db
from bering.jobs.file import Travailleur
from bering.llm.service import LLMService, construire_fournisseurs, construire_voix
from bering.routers import appel, retour, sante, whatsapp
from bering.routers import inscription as page_inscription
from bering.services import (
    appels,
    besoins,
    courriel,
    envoi,
    inscription,
    liens,
    matching,
    membres,
    memoire,
    mises_en_relation,
    nouvelles,
    proactif,
    reception,
    retours,
    suggestion,
    taches,
    tour,
)
from bering.whatsapp import simulateur
from bering.whatsapp.client import ClientWhatsApp, ConfigWhatsApp

logger = logging.getLogger(__name__)

# Le site vitrine (`site/`). En prod, Nginx le sert ; en dev, l'API le sert à sa
# racine pour que le formulaire appelle /inscription à la même adresse, comme en prod.
SITE = Path(__file__).resolve().parents[1] / "site"


def construire_contexte(settings: Settings) -> Contexte:
    sessions = db.initialiser(settings.database_url)
    config_wa = ConfigWhatsApp.depuis(settings)
    ctx = Contexte(
        settings=settings,
        sessions=sessions,
        llm=LLMService(settings, sessions, construire_fournisseurs(settings),
                       construire_voix(settings)),
        whatsapp=ClientWhatsApp(config_wa) if config_wa else None,
        admins=frozenset(membres.numeros_admins(settings.admin_phones)),
    )
    gestionnaires = {
        reception.TACHE_TOUR: tour.jouer,
        envoi.TACHE_BOITE: envoi.jouer_boite,
        taches.CHERCHER: matching.chercher,
        taches.PLONGER: matching.plonger,
        taches.RELAYER_REFUS: mises_en_relation.relayer_refus,
        taches.EXPIRER_A: mises_en_relation.expirer_a,
        taches.RELANCER_B: mises_en_relation.relancer_b,
        taches.EXPIRER_B: mises_en_relation.expirer_b,
        taches.EXPIRER_DEMANDE: mises_en_relation.expirer_demande,
        taches.EXPLORER: matching.explorer,
        memoire.TACHE: memoire.resumer,
        inscription.TACHE: inscription.accueillir,
        courriel.TACHE: courriel.prevenir,
        retours.TACHE: retours.demander,
        proactif.RONDE: proactif.ronde,
        proactif.TACHE: proactif.chercher,
        nouvelles.RONDE: nouvelles.ronde,
        nouvelles.TACHE: nouvelles.demander,
        appels.TACHE_CLORE: appels.clore,
        liens.TACHE: liens.ronde,
        taches.SUGGERER: suggestion.suggerer,
        besoins.TACHE: besoins.qualifier,
    }
    ctx.travailleur = Travailleur(sessions, {
        genre: (lambda g: lambda payload: g(ctx, payload))(gestionnaire)
        for genre, gestionnaire in gestionnaires.items()})
    return ctx


class _SiteSansCache(StaticFiles):
    """Comme le Nginx de prod : le navigateur revérifie chaque fichier (ETag), jamais périmé."""

    def lookup_path(self, path: str):
        """`/rejoindre` sert `rejoindre.html`, comme en prod (`try_files`)."""
        trouve = super().lookup_path(path)
        if trouve[1] is None and "." not in path.rsplit("/", 1)[-1]:
            return super().lookup_path(f"{path}.html")
        return trouve

    def file_response(self, *args, **kwargs):
        reponse = super().file_response(*args, **kwargs)
        reponse.headers["Cache-Control"] = "no-cache"
        return reponse


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        journal.configurer(settings.log_level)
        environnement.verifier_au_demarrage(settings)
        chiffrement.verifier_au_demarrage()
        ctx = construire_contexte(settings)
        app.state.ctx = ctx
        async with ctx.sessions() as session:
            await membres.synchroniser_admins(session, set(ctx.admins))
            await proactif.semer(ctx, session)
            await nouvelles.semer(ctx, session)
            await liens.semer(ctx, session)
            await session.commit()
        canal = ("simulateur" if settings.whatsapp_simulator else "Meta") if ctx.whatsapp else "non configuré"
        logger.info("[démarrage] BeRing (%s) — WhatsApp : %s — modèles : %s",
                    settings.app_env, canal, ctx.llm.etat())
        assert ctx.travailleur is not None
        ctx.travailleur.demarrer()
        try:
            yield
        finally:
            await ctx.travailleur.arreter()
            await ctx.llm.fermer()
            if ctx.whatsapp:
                await ctx.whatsapp.fermer()
            await db.fermer()

    app = FastAPI(title="BeRing", lifespan=lifespan, docs_url=None, redoc_url=None,
                  openapi_url="/openapi.json" if settings.app_env == "dev" else None)
    app.include_router(sante.router)
    app.include_router(whatsapp.router)
    app.include_router(page_inscription.router)
    app.include_router(retour.router)
    app.include_router(appel.router)
    origines = [o.strip() for o in settings.site_origins.split(",") if o.strip()]
    if origines:
        # Le formulaire du site appelle /inscription depuis le navigateur du visiteur.
        app.add_middleware(CORSMiddleware, allow_origins=origines, allow_methods=["POST"],
                           allow_headers=["Content-Type"], max_age=600)
    if settings.whatsapp_simulator and settings.app_env in ("dev", "test", "staging"):
        # En staging (serveur d'essai), Nginx ne l'ouvre que sur un sous-domaine
        # protégé par mot de passe (deploy/portail/).
        app.include_router(simulateur.router)
    if settings.app_env == "dev" and SITE.is_dir():
        app.mount("/", _SiteSansCache(directory=SITE, html=True), name="site")  # en DERNIER : il prend tout
    return app


app = create_app()
