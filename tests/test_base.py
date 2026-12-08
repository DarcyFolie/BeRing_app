"""La base : migrations sans écart, statuts tenus par la base, chiffrement au repos."""
from __future__ import annotations

import re
import subprocess
import uuid

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select, text

from bering.config import Settings
from bering.core import chiffrement
from bering.db.models import (
    Base,
    ConsentKind,
    Direction,
    Message,
    MessageStatus,
    contraintes_de_statut,
)
from bering.services import membres
from tests.conftest import RACINE, URL, membre


def test_migrations_sans_ecart_avec_le_modele():
    """Une révision `--autogenerate` sur une base à jour doit sortir VIDE."""
    fait = subprocess.run(["alembic", "-x", f"url={URL}", "check"], cwd=RACINE,
                          capture_output=True, text=True)
    assert fait.returncode == 0, fait.stdout + fait.stderr


async def test_statuts_permis_par_la_base_egaux_a_ceux_du_code(ctx):
    """
    Alembic ne compare pas les CHECK des statuts : un statut ajouté au code
    sans révision échouerait à la première écriture. On compare ici.
    """
    async with ctx.sessions() as session:
        lignes = (await session.execute(text(
            "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint WHERE contype = 'c'"
        ))).all()
    en_base = {nom: frozenset(re.findall(r"'([^']*)'::", definition))
               for nom, definition in lignes}
    attendues = contraintes_de_statut(Base.metadata)
    assert attendues, "aucune contrainte de statut trouvée : le test ne vérifie plus rien"
    for nom, (_table, valeurs) in attendues.items():
        assert en_base.get(nom) == valeurs, f"{nom} : base {en_base.get(nom)} ≠ code {valeurs}"


async def test_un_statut_inconnu_est_refuse_par_la_base(ctx):
    m = await membre(ctx)
    async with ctx.sessions() as session:
        with pytest.raises(Exception, match="ck_messages_message_status"):
            await session.execute(text(
                "INSERT INTO messages (id, member_id, channel, direction, kind, status) "
                "VALUES (:id, :m, 'whatsapp', 'in', 'text', 'traitee')"),
                {"id": uuid.uuid4(), "m": m.id})


async def test_donnees_personnelles_chiffrees_au_repos(ctx):
    m = await membre(ctx, first_name="Camille", email="camille@exemple.be")
    async with ctx.sessions() as session:
        session.add(Message(id=uuid.uuid4(), member_id=m.id, direction=Direction.IN,
                            kind="text", body="Je cherche un CFO", payload={"choix": "oui"},
                            status=MessageStatus.RECEIVED))
        await session.commit()
        brut = (await session.execute(text(
            "SELECT m.first_name, m.email, x.body, x.payload FROM members m "
            "JOIN messages x ON x.member_id = m.id"))).one()
        relu = (await session.execute(select(Message))).scalar_one()
    for valeur in brut:
        assert valeur.startswith("gAAAAA")            # un jeton Fernet, pas du texte
    assert "Camille" not in "".join(brut) and "CFO" not in "".join(brut)
    assert (relu.body, relu.payload) == ("Je cherche un CFO", {"choix": "oui"})


def test_rotation_de_cle(monkeypatch):
    ancienne, nouvelle = Fernet.generate_key().decode(), Fernet.generate_key().decode()

    def avec(**cles):
        monkeypatch.setattr(chiffrement, "get_settings", lambda: Settings(_env_file=None, **cles))
        chiffrement._suite.cache_clear()

    try:
        avec(encryption_key=ancienne)
        jeton = chiffrement.chiffrer("secret")
        avec(encryption_key=nouvelle, encryption_previous_keys=ancienne)
        assert chiffrement.dechiffrer(jeton) == "secret"          # l'ancien se relit
        assert Fernet(nouvelle).decrypt(chiffrement.chiffrer("x").encode()) == b"x"
        avec(encryption_key=nouvelle)
        with pytest.raises(chiffrement.ChiffrementIndisponible):  # clé changée sans l'ancienne
            chiffrement.dechiffrer(jeton)
    finally:
        monkeypatch.undo()
        chiffrement._suite.cache_clear()


def test_pas_de_cle_en_production(monkeypatch):
    monkeypatch.setattr(chiffrement, "get_settings",
                        lambda: Settings(_env_file=None, app_env="prod", encryption_key=None))
    chiffrement._suite.cache_clear()
    try:
        with pytest.raises(chiffrement.ChiffrementIndisponible):
            chiffrement.chiffrer("x")
    finally:
        monkeypatch.undo()
        chiffrement._suite.cache_clear()


async def test_registre_des_consentements_garde_la_derniere_decision(ctx):
    m = await membre(ctx)
    async with ctx.sessions() as session:
        assert not await membres.consentement_actuel(session, m.id, ConsentKind.WHATSAPP_CONTACT)
        for accorde in (True, False, True):
            await membres.consentir(session, m.id, ConsentKind.WHATSAPP_CONTACT,
                                    accorde=accorde, version="v1", source="test")
        await session.commit()
        assert await membres.consentement_actuel(session, m.id, ConsentKind.WHATSAPP_CONTACT)
        await membres.consentir(session, m.id, ConsentKind.WHATSAPP_CONTACT,
                                accorde=False, version="v1", source="whatsapp")
        await session.commit()
        assert not await membres.consentement_actuel(session, m.id, ConsentKind.WHATSAPP_CONTACT)


async def test_admins_suivent_la_configuration(ctx):
    a = await membre(ctx, "32470000001")
    b = await membre(ctx, "32470000002")
    async with ctx.sessions() as session:
        await membres.synchroniser_admins(session, {a.phone})
        await session.commit()
        await membres.synchroniser_admins(session, {b.phone})
        await session.commit()
        drapeaux = dict((await session.execute(text(
            "SELECT phone, is_admin FROM members"))).all())
    assert drapeaux == {a.phone: False, b.phone: True}
