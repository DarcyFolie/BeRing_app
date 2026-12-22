"""Une demande d'invitation : le mail à l'équipe, complet, à toutes les adresses."""
from __future__ import annotations

import smtplib

import pytest
from pydantic import SecretStr

from bering.routers import inscription as page
from bering.services import courriel
from tests.test_inscription import FORMULAIRE


class FauxSMTP:
    partis: list = []
    panne: Exception | None = None

    def __init__(self, hote, port, timeout):
        self.etapes = [(hote, port)]

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def starttls(self, context):
        self.etapes.append("tls")

    def login(self, qui, mot):
        assert self.etapes[-1] == "tls", "jamais le mot de passe en clair"

    def send_message(self, msg):
        if FauxSMTP.panne:
            raise FauxSMTP.panne
        FauxSMTP.partis.append(msg)
        return {}


@pytest.fixture(autouse=True)
def _smtp(monkeypatch):
    page._ESSAIS.clear()
    FauxSMTP.partis, FauxSMTP.panne = [], None
    monkeypatch.setattr(courriel.smtplib, "SMTP", FauxSMTP)


@pytest.fixture
def boite(ctx, monkeypatch):
    for cle, valeur in {"team_emails": "a@equipe.test, b@equipe.test", "smtp_host": "smtp.test",
                        "smtp_user": "bering@equipe.test",
                        "smtp_password": SecretStr("x")}.items():
        monkeypatch.setattr(ctx.settings, cle, valeur)


async def _demander(ctx, client, **plus):
    assert (await client.post("/inscription", json=FORMULAIRE | plus)).status_code == 200
    await ctx.travailleur.vider()


async def test_le_mail_dit_tout_a_toute_l_equipe(ctx, client, boite):
    accords = FORMULAIRE["accords"] | {"retours_agreges": False}
    await _demander(ctx, client, accords=accords)
    [msg] = FauxSMTP.partis
    assert msg["To"] == "a@equipe.test, b@equipe.test"
    assert msg["Reply-To"] == "camille@verdure.be"
    assert msg["Subject"] == "Nouvelle demande d'invitation BeRing : Camille Durand"
    for genre in ("plain", "html"):
        texte = msg.get_body((genre,)).get_content()
        for attendu in ("Camille Durand", "+32470123456", "https://wa.me/32470123456",
                        "camille@verdure.be", "français", "heure de Bruxelles", "20 minutes",
                        "aucun vrai message" if genre == "plain" else "vrai message"):
            assert attendu in texte, (genre, attendu)
    plat = msg.get_body(("plain",)).get_content()
    assert plat.count(" : oui") == 3 and plat.count(" : non") == 1


async def test_un_nom_piege_ne_casse_ni_l_objet_ni_le_html(ctx, client, boite):
    await _demander(ctx, client, prenom="<b>Eve</b>\r\nBcc: x@y.z")
    [msg] = FauxSMTP.partis
    assert msg["Bcc"] is None and "\n" not in msg["Subject"]
    assert "<b>Eve" not in msg.get_body(("html",)).get_content()


async def test_sans_compte_smtp_l_inscription_passe_quand_meme(ctx, client):
    await _demander(ctx, client)
    assert FauxSMTP.partis == []


async def test_une_panne_se_reessaie_sans_rien_divulguer(ctx, client, boite):
    FauxSMTP.panne = smtplib.SMTPAuthenticationError(535, b"bering@equipe.test refuse")
    msg = courriel.EmailMessage()
    with pytest.raises(courriel.EnvoiEchoue) as exc:
        await courriel.expedier(ctx.settings, msg)
    assert str(exc.value) == "mail non parti : SMTPAuthenticationError 535"
