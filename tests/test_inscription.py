"""L'inscription par le site : un prospect, ses accords, l'équipe prévenue, le premier message."""
from __future__ import annotations

import httpx
import pytest
from sqlalchemy import func, select

from bering.db.models import Consent, ConsentKind, Member, MemberStatus, MemberType
from bering.main import create_app
from bering.routers import inscription as page
from bering.services import inscription
from bering.textes import TEXTES, t
from bering.whatsapp import simulateur
from tests.conftest import ADMIN, NUMERO, adherent, ecrire, equipe, reglages, sortants
from tests.faux import brancher

FORMULAIRE = {"prenom": "Camille", "nom": "Durand", "email": "Camille@Verdure.be",
              "telephone": "+32 470 12 34 56", "langue": "fr",
              "accords": {g.value: True for g in inscription.ACCORDS + inscription.FACULTATIFS},
              "version_accords": "2026-12"}


@pytest.fixture(autouse=True)
def _plafond_remis_a_zero():
    page._ESSAIS.clear()


async def _membres(ctx) -> list[Member]:
    async with ctx.sessions() as session:
        return list((await session.execute(select(Member).where(~Member.is_admin))).scalars())


async def test_un_prospect_ses_accords_et_l_equipe_prevenue(ctx, client, monkeypatch):
    await equipe(ctx)
    monkeypatch.setattr(ctx.settings, "whatsapp_business_number", "+32 2 555 00 00")
    r = await client.post("/inscription", json=FORMULAIRE)
    assert r.status_code == 200
    assert r.json() == {"ok": True,
                        "whatsapp": "https://wa.me/3225550000?text=Bonjour%20BeRing%20%21"}
    await ctx.travailleur.vider()

    [m] = await _membres(ctx)
    assert (m.phone, m.status, m.first_name, m.last_name, m.email, m.preferred_language) == (
        NUMERO, MemberStatus.PROSPECT, "Camille", "Durand", "camille@verdure.be", "fr")
    async with ctx.sessions() as session:
        accords = (await session.execute(select(Consent).where(Consent.member_id == m.id))
                   ).scalars().all()
    assert {(a.kind, a.granted, a.source, a.text_version) for a in accords} == {
        (g, True, "site", "site-2026-12") for g in inscription.ACCORDS + inscription.FACULTATIFS}
    [alerte] = await sortants(client, ADMIN)
    assert alerte["body"] == ("Nouvelle inscription par le site : Camille Durand "
                              "(+32470123456), FR.")
    assert await sortants(client) == []        # sans modèle d'accueil : il écrira le premier


async def test_le_modele_d_accueil_part_une_fois(ctx, client, monkeypatch):
    monkeypatch.setattr(ctx.settings, "whatsapp_template_welcome", "bering_bienvenue")
    for _ in range(2):
        assert (await client.post("/inscription", json=FORMULAIRE)).status_code == 200
        await ctx.travailleur.vider()
    [accueil] = await sortants(client)
    # Le fil range le texte EXACT du modèle, tel que le membre le lit.
    assert accueil["body"] == t("modele_accueil", "fr", prenom="Camille")
    assert "répondez simplement à ce message" in accueil["body"]
    [envoye] = [e for e in simulateur.ENVOYES if e["to"] == NUMERO]
    modele = envoye["corps"]["template"]
    assert (modele["name"], modele["components"][0]["parameters"][0]["text"]) == (
        "bering_bienvenue", "Camille")


async def test_il_ecrit_il_est_accueilli_sans_seconde_demande(ctx, client):
    s = brancher(ctx)
    await client.post("/inscription", json=FORMULAIRE)
    await ctx.travailleur.vider()
    await ecrire(client, "Bonjour !")
    await ctx.travailleur.vider()
    messages = await sortants(client)
    assert not any(b["id"].startswith("accord:") for x in messages for b in x["buttons"] or [])
    [redaction] = s.appels("reponse_membre")
    assert "inscrit sur le site" in redaction.system
    [m] = await _membres(ctx)
    assert (m.status, m.member_type) == (MemberStatus.ACTIVE, MemberType.SEEKER)


async def test_deja_membre_rien_ne_change(ctx, client):
    await equipe(ctx)
    await adherent(ctx, first_name="Camille-Anne")
    r = await client.post("/inscription", json=FORMULAIRE)
    assert r.status_code == 200 and r.json()["ok"] is True       # même réponse
    await ctx.travailleur.vider()
    [m] = await _membres(ctx)
    assert (m.first_name, m.status) == ("Camille-Anne", MemberStatus.ACTIVE)
    async with ctx.sessions() as session:
        sources = (await session.execute(select(func.count()).select_from(Consent)
                                         .where(Consent.source == "site"))).scalar_one()
    assert sources == 0
    assert await sortants(client, ADMIN) == []


async def test_l_accord_facultatif_peut_etre_refuse_et_le_refus_est_range(ctx, client):
    sans = {g.value: True for g in inscription.ACCORDS}            # retours_agreges absent
    r = await client.post("/inscription", json=FORMULAIRE | {"accords": sans})
    assert r.status_code == 200
    [m] = await _membres(ctx)
    async with ctx.sessions() as session:
        accords = (await session.execute(select(Consent).where(Consent.member_id == m.id))
                   ).scalars().all()
    assert {(a.kind, a.granted) for a in accords} == (
        {(g, True) for g in inscription.ACCORDS} | {(ConsentKind.AGGREGATED_FEEDBACK, False)})


@pytest.mark.parametrize("change", [
    {"accords": {**FORMULAIRE["accords"], "partage_anonymise": False}},
    {"accords": {"profil_et_appels": True}},
    {"telephone": "12"},
    {"email": "camille.verdure.be"},
    {"prenom": ""},
    {"langue": "de"},
])
async def test_formulaire_invalide(ctx, client, change):
    r = await client.post("/inscription", json=FORMULAIRE | change)
    assert r.status_code == 422
    assert await _membres(ctx) == []


async def test_champ_piege(ctx, client):
    r = await client.post("/inscription", json=FORMULAIRE | {"site_web": "http://promo.example"})
    assert r.status_code == 200
    assert await _membres(ctx) == []


async def test_plafond_par_adresse(ctx, client):
    for i in range(page.PLAFOND):
        tel = f"+32 470 00 00 0{i}"
        assert (await client.post("/inscription", json=FORMULAIRE | {"telephone": tel})
                ).status_code == 200
    assert (await client.post("/inscription", json=FORMULAIRE)).status_code == 429


async def test_cors_limite_aux_origines_du_site():
    application = create_app(reglages(site_origins="https://bering.be"))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=application),
                                 base_url="http://bering") as c:
        entetes = {"Access-Control-Request-Method": "POST",
                   "Access-Control-Request-Headers": "content-type"}
        ok = await c.options("/inscription", headers={"Origin": "https://bering.be", **entetes})
        autre = await c.options("/inscription",
                                headers={"Origin": "https://ailleurs.example", **entetes})
    assert ok.headers.get("access-control-allow-origin") == "https://bering.be"
    assert "access-control-allow-origin" not in autre.headers


async def test_un_testeur_du_portail_a_son_compte_et_recoit_le_premier_message(
        ctx, client, monkeypatch):
    monkeypatch.setattr(ctx.settings, "whatsapp_template_welcome", "bering_bienvenue")
    monkeypatch.setattr(ctx.settings, "simulator_testers", f"lheo:+{NUMERO}:Lhéo")
    assert (await client.get("/dev/wa/moi")).json() is None                 # pas connecté
    assert (await client.get("/dev/wa/moi", headers={"X-Testeur": "autre"})).json() is None
    for _ in range(2):                                         # revenir ne réinscrit pas
        r = await client.get("/dev/wa/moi", headers={"X-Testeur": "lheo"})
        assert r.json() == {"prenom": "Lhéo", "numero": f"+{NUMERO}", "compte": "lheo"}
        await ctx.travailleur.vider()
    [m] = await _membres(ctx)
    assert (m.phone, m.status, m.first_name) == (NUMERO, MemberStatus.PROSPECT, "Lhéo")
    async with ctx.sessions() as session:
        accords = {a.kind for a in (await session.execute(
            select(Consent).where(Consent.member_id == m.id, Consent.granted))).scalars()}
    assert set(inscription.ACCORDS) <= accords
    [accueil] = await sortants(client)
    assert accueil["body"].startswith("Bonjour Lhéo 👋 Bienvenue chez BeRing !")


def test_aucun_texte_montre_au_membre_ne_porte_un_libelle_interne():
    """« [modèle d'accueil] », « [welcome template] » : jamais dans ce qu'un membre lit."""
    import re
    from pathlib import Path
    libelle = re.compile(r"\[[^\]{}]+\]")
    for cle, langues in TEXTES.items():
        for langue, texte in langues.items():
            assert not libelle.search(texte), (cle, langue)
    # Un modèle part avec son texte exact : aucun résumé fabriqué entre crochets.
    for fichier in Path("bering/services").glob("*.py"):
        assert 'resume=f"[' not in fichier.read_text(), fichier
