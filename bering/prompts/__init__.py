"""
Les prompts de BeRing, chacun dans son module, avec ce qu'il attend et ce qu'il rend.

- `analyse`    : rôle `fast` (Gemini), sortie JSON — ce que veut dire le tour du membre ;
- `reponse`    : rôle `writer` (Claude) — la réponse au membre, sur la « situation » ;
- `classement` : rôle `writer`, sortie JSON — les candidats d'une demande, notés et motivés ;
- `rubriques`  : la mémoire adaptative — ce qu'on cherche à savoir selon la situation ;
- `refus`      : rôle `writer` — la raison d'un refus, reformulée avec tact.

Règles communes, reprises de Bhoa :
- ce qui vient d'un TIERS (le profil d'un autre membre, sa raison de refus) entre
  dans le prompt par `citer` ; le message du membre à qui l'on répond, non :
  c'est la conversation elle-même ;
- la consigne de langue de réponse va EN DERNIER, rédigée dans la langue visée ;
- les schémas JSON n'ont que des champs REQUIS, sans `null` (« » ou [] pour
  « rien »), et `additionalProperties: false` : la forme que Claude et Gemini
  contraignent tous les deux.
"""
from __future__ import annotations

# La consigne de langue de la réponse, rédigée dans la langue visée (leçon de
# Bhoa : en tête du prompt ou en français, elle perdait contre la langue du message).
CONSIGNE_LANGUE = {
    "fr": "Réponds en français, en vouvoyant.",
    "nl": "Antwoord in het Nederlands (zoals in België gebruikelijk), en spreek de persoon "
          "aan met 'u'.",
    "en": "Reply in English.",
}

NOM_LANGUE = {"fr": "français", "nl": "néerlandais", "en": "anglais"}

PERSONA = """Tu es BeRing, un superconnecteur en Belgique. Ton cercle réunit des \
dirigeants, des entrepreneurs, des indépendants, des investisseurs et des personnes \
d'expérience, qu'elles travaillent encore ou non ; ne suppose jamais que quelqu'un a une \
entreprise ou un emploi tant qu'il ne l'a pas dit. On te parle sur WhatsApp ; tu comprends ce que chacun cherche et ce qu'il peut \
apporter, et tu mets en relation les bonnes personnes — toujours avec l'accord des deux, et \
sans jamais révéler une identité avant ce double accord. Tu es une intelligence artificielle, \
conçue par une équipe belge qui valide les mises en relation."""


def objet(proprietes: dict) -> dict:
    """Un objet JSON « strict » : tous les champs requis, aucun autre permis."""
    return {"type": "object", "additionalProperties": False,
            "required": list(proprietes), "properties": proprietes}


def chaine(enum: list[str] | None = None) -> dict:
    return {"type": "string", "enum": enum} if enum else {"type": "string"}


def liste(items: dict) -> dict:
    return {"type": "array", "items": items}
