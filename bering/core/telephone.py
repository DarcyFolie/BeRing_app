"""
Les numéros de téléphone : une seule forme rangée, et jamais en clair au journal.

La forme rangée est celle de WhatsApp (`wa_id`) : E.164 SANS le « + », chiffres
seuls — « 32470123456 ». C'est ce que Meta envoie dans ses notifications et ce
qu'il attend en destinataire ; ranger autre chose obligerait à convertir à
chaque frontière, et une conversion oubliée crée un deuxième membre pour la
même personne.

Le numéro est en CLAIR en base, comme dans Bhoa : c'est par lui que le webhook
retrouve le membre, et un numéro a trop peu d'entropie pour qu'une empreinte le
protège (il se retrouve par force brute en minutes). Il ne va en revanche
jamais en clair dans les journaux : `masquer`.
"""
from __future__ import annotations

import phonenumbers

REGION_PAR_DEFAUT = "BE"


class NumeroInvalide(ValueError):
    pass


def normaliser(brut: str, region: str = REGION_PAR_DEFAUT) -> str:
    """
    « 0470 12 34 56 », « +32 470/12.34.56 », « 0032470123456 » → « 32470123456 ».

    Un numéro sans indicatif est lu comme belge. Lève `NumeroInvalide` si ce
    n'est pas un numéro valide : mieux vaut refuser une saisie que créer un
    membre injoignable.
    """
    texte = (brut or "").strip()
    if not texte:
        raise NumeroInvalide("numéro vide")
    if texte.startswith("00"):
        texte = "+" + texte[2:]
    elif texte.isdigit() and not texte.startswith("0") and len(texte) > 9:
        # Déjà au format wa_id (indicatif sans « + ») : ce que Meta envoie.
        texte = "+" + texte
    try:
        numero = phonenumbers.parse(texte, region)
    except phonenumbers.NumberParseException as exc:
        raise NumeroInvalide(str(exc)) from exc
    if not phonenumbers.is_valid_number(numero):
        raise NumeroInvalide("numéro invalide")
    return phonenumbers.format_number(numero, phonenumbers.PhoneNumberFormat.E164)[1:]


def masquer(numero: str | None) -> str:
    """« 32470123456 » → « +32…456 » : assez pour recouper, pas pour appeler."""
    chiffres = "".join(c for c in (numero or "") if c.isdigit())
    if len(chiffres) < 6:
        return "…"
    return f"+{chiffres[:2]}…{chiffres[-3:]}"
