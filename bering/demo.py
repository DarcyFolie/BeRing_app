"""
Un cercle de démonstration : dix-sept membres FICTIFS (numéros +32 499 00 01 xx,
qui n'existent pas), en français, néerlandais et anglais, de secteurs et de
régions variés. Ils servent au simulateur (`python -m bering.cli demo-membres`),
aux tests et au banc des prompts (`tests/bench_prompts.py`).

Jamais en production : `semer` refuse hors du dev et du test.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from bering.contexte import Contexte
from bering.core.temps import maintenant
from bering.db.models import ConsentKind, MemberStatus, MemberType, ProfileSource
from bering.services import membres, profil

VERSION_ACCORD_DEMO = "demo-2026-12"


@dataclass(frozen=True)
class Fictif:
    phone: str
    prenom: str
    nom: str
    langues: tuple[str, ...]
    role: str
    entreprise: str
    secteur: str
    region: str
    taille: str
    stade: str
    apports: tuple[str, ...]
    besoins: tuple[str, ...] = ()
    type_: MemberType = MemberType.SEEKER
    projets: str = ""
    extra: dict = field(default_factory=dict)


CERCLE: tuple[Fictif, ...] = (
    Fictif("32499000101", "Sophie", "Lambert", ("fr", "en"), "CFO à temps partiel",
           "Lambert Finance", "finance", "wallonie", "solo", "etablie",
           ("levées de fonds seed et série A", "modèles financiers pour startups",
            "relations avec les banques belges"), ("nouveaux clients startups",)),
    Fictif("32499000102", "Pieter", "Janssens", ("nl", "en"), "CTO van een SaaS-scale-up",
           "Cloudwerk", "tech", "flandre", "51-250", "croissance",
           ("cloudarchitectuur", "ontwikkelaars aanwerven", "een techteam laten groeien"),
           ("commerciële partners in Wallonië",)),
    Fictif("32499000103", "Marc", "Dubois", ("fr",), "avocat en droit des sociétés",
           "Dubois & Associés", "juridique", "bruxelles", "11-50", "etablie",
           ("pactes d'actionnaires", "structuration juridique de startups",
            "cessions d'entreprises")),
    Fictif("32499000104", "Els", "Peeters", ("nl", "fr"), "CEO van een metaalbedrijf",
           "Peeters Metaal", "industrie", "flandre", "51-250", "etablie",
           ("industrialisatie", "aankoop en supply chain", "familiale bedrijfsoverdracht"),
           ("productie digitaliseren",)),
    Fictif("32499000105", "Jean-Marc", "Leroy", ("fr", "en"),
           "ancien directeur général d'un groupe agroalimentaire, retraité",
           "Groupe Leroy", "agro", "wallonie", "250+", "etablie",
           ("mentorat de dirigeants", "export vers la France",
            "gouvernance et conseil d'administration"), type_=MemberType.EXPERT),
    Fictif("32499000106", "Amina", "Benali", ("fr", "en"), "fondatrice d'une marque de "
           "cosmétiques en ligne", "Atlas Beauty", "commerce", "bruxelles", "2-10", "croissance",
           ("e-commerce et Shopify", "acquisition sur les réseaux sociaux"),
           ("logistique e-commerce", "financement de la croissance")),
    Fictif("32499000107", "Tom", "Verbeke", ("nl", "en"), "logistiek directeur",
           "Verbeke Logistics", "logistique", "flandre", "51-250", "etablie",
           ("opslag en e-fulfilment", "transport in de Benelux")),
    Fictif("32499000108", "Claire", "Martin", ("fr", "en"), "fondatrice d'une medtech",
           "Cardiosense", "sante", "wallonie", "11-50", "lancement",
           ("marquage CE de dispositifs médicaux", "essais cliniques"),
           ("investisseurs spécialisés en santé",)),
    Fictif("32499000109", "David", "Cohen", ("en", "fr"), "business angel and former founder",
           "Cohen Ventures", "finance", "bruxelles", "solo", "etablie",
           ("seed investment in B2B SaaS", "go-to-market for SaaS", "fundraising pitch coaching"),
           ("deal flow",), type_=MemberType.HYBRID),
    Fictif("32499000110", "Lies", "Claes", ("nl", "fr", "en"), "HR-consultant, rekrutering "
           "van kaderleden", "Claes Talent", "services", "bruxelles", "2-10", "etablie",
           ("rekrutering van financiële en commerciële profielen", "verloningsbeleid")),
    Fictif("32499000111", "Nicolas", "Renard", ("fr",), "fondateur d'une entreprise "
           "d'installations photovoltaïques", "Soleo", "energie", "wallonie", "11-50",
           "croissance", ("transition énergétique des PME", "primes énergie en Wallonie"),
           ("commerciaux B2B",)),
    Fictif("32499000112", "Sarah", "Wouters", ("nl", "en"), "zaakvoerder van een "
           "marketingbureau", "Merkwaarde", "media", "flandre", "11-50", "etablie",
           ("merkstrategie", "B2B-marketing", "LinkedIn")),
    Fictif("32499000113", "Olivier", "Simon", ("fr", "en"), "expert en cybersécurité",
           "Bastion IT", "tech", "bruxelles", "2-10", "croissance",
           ("cybersécurité des PME", "mise en conformité NIS2", "audits de sécurité")),
    Fictif("32499000114", "Hannah", "Schmidt", ("en",), "EU funding consultant",
           "Schmidt Grants", "conseil", "bruxelles", "solo", "etablie",
           ("Horizon Europe grant applications", "EU funding strategy for SMEs")),
    Fictif("32499000115", "Luc", "Mertens", ("fr", "nl"), "promoteur immobilier",
           "Mertens Promotion", "immobilier", "bruxelles", "11-50", "etablie",
           ("immobilier commercial", "recherche de bureaux et d'entrepôts")),
    Fictif("32499000116", "Isabelle", "Fontaine", ("fr",), "restauratrice, trois "
           "établissements", "Maison Fontaine", "horeca", "wallonie", "11-50", "croissance",
           ("ouvrir un deuxième établissement", "gestion d'équipe en horeca"),
           ("expert-comptable spécialisé horeca",)),
    Fictif("32499000117", "Koen", "De Smet", ("nl",), "oprichter van een food-startup",
           "Smaakmakers", "agro", "flandre", "2-10", "lancement",
           ("VLAIO-subsidies", "productontwikkeling in de voeding")),
)


async def semer(ctx: Contexte, cercle: tuple[Fictif, ...] = CERCLE) -> list[uuid.UUID]:
    """
    Crée (ou remet à jour) les membres fictifs, ACTIFS, avec leurs accords et
    leur profil posé par l'équipe (rien d'automatique ne l'écrase). Rend leurs
    identifiants. Les vecteurs se calculent à part (`vecteurs`).
    """
    if ctx.settings.app_env not in ("dev", "test"):
        raise RuntimeError("Le cercle de démonstration n'existe qu'en dev et en test.")
    ids: list[uuid.UUID] = []
    async with ctx.sessions() as session:
        for f in cercle:
            m = await membres.trouver_ou_creer(session, f.phone, source="demo")
            m.first_name, m.last_name = f.prenom, f.nom
            m.preferred_language, m.languages = f.langues[0], sorted(f.langues)
            m.status, m.member_type = MemberStatus.ACTIVE, f.type_
            if not await membres.consentement_actuel(session, m.id,
                                                     ConsentKind.ANONYMIZED_SHARING):
                for genre in ConsentKind:
                    await membres.consentir(session, m.id, genre, accorde=True,
                                            version=VERSION_ACCORD_DEMO, source="demo")
            p = await profil.obtenir(session, m.id)
            profil.appliquer(p, m, {
                "role": f.role, "entreprise": f.entreprise, "secteur": f.secteur,
                "taille": f.taille, "region": f.region, "stade": f.stade,
                "projets": f.projets, "apports": list(f.apports), "besoins": list(f.besoins),
            }, ProfileSource.ADMIN)
            p.summary_sent_at = p.confirmed_at = maintenant()
            ids.append(m.id)
        await session.commit()
    return ids


async def vecteurs(ctx: Contexte, ids: list[uuid.UUID]) -> int:
    """Les vecteurs de chaque profil. Rend le nombre calculé (0 sans fournisseur)."""
    faits = 0
    for membre_id in ids:
        if await profil.plonger(ctx, membre_id):
            faits += 1
    return faits
