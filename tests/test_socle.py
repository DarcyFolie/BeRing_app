"""Les briques pures : téléphone, langue, découpage, signature, lecture des notifications."""
from __future__ import annotations

import pytest

from bering.core import telephone
from bering.services import langue
from bering.services.envoi import decouper
from bering.whatsapp import evenements
from bering.whatsapp.client import signature_valide, signer
from bering.whatsapp.simulateur import notification_message, notification_statut


@pytest.mark.parametrize("brut", ["0470 12 34 56", "+32 470/12.34.56", "0032470123456",
                                  "32470123456", "+32470123456"])
def test_numero_belge_sous_toutes_ses_formes(brut):
    assert telephone.normaliser(brut) == "32470123456"


def test_numero_etranger_garde_son_indicatif():
    assert telephone.normaliser("+33 6 12 34 56 78") == "33612345678"


@pytest.mark.parametrize("brut", ["", "abc", "0470", "+32 1"])
def test_numero_invalide_refuse(brut):
    with pytest.raises(telephone.NumeroInvalide):
        telephone.normaliser(brut)


def test_numero_masque_dans_les_journaux():
    assert telephone.masquer("32470123456") == "+32…456"
    assert telephone.masquer(None) == "…"


@pytest.mark.parametrize("texte, attendu", [
    ("Bonjour, je cherche un CFO pour ma startup", "fr"),
    ("Hallo, ik zoek een boekhouder voor mijn bedrijf", "nl"),
    ("Hi, I'm looking for a lawyer for my company", "en"),
    ("On peut s'appeler cette semaine ?", "fr"),      # « on » est aussi anglais
    ("Can we talk on Monday?", "en"),
    # « en » et « de » sont aussi néerlandais : la phrase reste française (banc, 2026-12-15).
    ("Avocat en droit des sociétés basé à Bruxelles, spécialisé en structuration "
     "juridique et rédaction de pactes d'actionnaires.", "fr"),
    ("Un dirigeant du secteur de l'énergie en phase de préparation d'une levée de fonds "
     "en série A.", "fr"),
    ("Wij zoeken iemand voor de ontwikkeling van een product in de voeding", "nl"),
    ("De oprichter heeft ervaring in de energiesector en zoekt een partner", "nl"),
    ("👍", None),
    ("", None),
])
def test_langue_devinee(texte, attendu):
    assert langue.deviner(texte) == attendu


def test_decoupage_aux_paragraphes_puis_au_mot():
    texte = ("a" * 30 + "\n\n" + "b" * 30)
    assert decouper(texte, 40) == ["a" * 30, "b" * 30]
    morceaux = decouper("mot " * 50, 40)
    assert all(len(m) <= 40 for m in morceaux)
    assert " ".join(morceaux).split() == ["mot"] * 50
    assert decouper("x" * 100, 40) == ["x" * 40, "x" * 40, "x" * 20]


def test_signature_de_meta():
    corps = b'{"object":"whatsapp_business_account"}'
    entete = signer(corps, "secret")
    assert signature_valide(corps, entete, "secret")
    assert not signature_valide(corps, entete, "autre-secret")
    assert not signature_valide(corps + b" ", entete, "secret")       # un octet change tout
    assert not signature_valide(corps, None, "secret")
    assert not signature_valide(corps, entete.removeprefix("sha256="), "secret")
    assert not signature_valide(corps, entete, "")                    # pas de secret : refus


def test_lecture_d_un_message_texte():
    charge = notification_message("pnid", "32470123456", "Camille", "wamid.1", "Bonjour",
                                  horodatage=1_800_000_000)
    [ev] = evenements.lire(charge, "pnid")
    assert isinstance(ev, evenements.MessageEntrant)
    assert (ev.wamid, ev.telephone, ev.nom_profil, ev.genre, ev.texte) == (
        "wamid.1", "32470123456", "Camille", "text", "Bonjour")
    assert ev.horodatage.timestamp() == 1_800_000_000


def test_un_autre_numero_de_l_application_est_ignore():
    charge = notification_message("autre", "32470123456", None, "wamid.1", "Bonjour")
    assert evenements.lire(charge, "pnid") == []


def test_lecture_d_un_choix_et_d_un_statut_en_echec():
    charge = notification_message("pnid", "32470123456", None, "wamid.2", "")
    brut = charge["entry"][0]["changes"][0]["value"]["messages"][0]
    brut.update(type="interactive", interactive={
        "type": "button_reply", "button_reply": {"id": "oui_appel", "title": "Oui"}})
    brut["context"] = {"id": "wamid.question"}
    [ev] = evenements.lire(charge, "pnid")
    assert (ev.genre, ev.texte, ev.choix_id, ev.en_reponse_a) == (
        "interactive", "Oui", "oui_appel", "wamid.question")

    statut = notification_statut("pnid", "wamid.3", "failed", "32470123456")
    statut["entry"][0]["changes"][0]["value"]["statuses"][0]["errors"] = [
        {"code": 131026, "title": "Message undeliverable"}]
    [st] = evenements.lire(statut, "pnid")
    assert (st.statut, st.code_erreur, st.titre_erreur) == ("failed", 131026,
                                                            "Message undeliverable")


def test_notification_malformee_ne_casse_rien():
    assert evenements.lire({}, "pnid") == []
    assert evenements.lire({"entry": [{"changes": [{"field": "messages", "value": {
        "metadata": {"phone_number_id": "pnid"},
        "messages": [{"id": "w", "from": "pas-un-numero", "type": "text"}],
        "statuses": [{"id": "w", "status": "inconnu"}]}}]}]}, "pnid") == []
