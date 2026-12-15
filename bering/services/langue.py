"""
Deviner la langue d'un message court (fr, nl, en), sans appel au modèle.

Sert à répondre dans la bonne langue quand le modèle n'est pas là (repli) et à
poser une première langue préférée. Volontairement simple : des mots-outils
fréquents. Sur un « ok » ou un émoji, on ne devine rien (`None`) plutôt que de
se tromper avec aplomb.
"""
from __future__ import annotations

import re

LANGUES = ("fr", "nl", "en")

_MOTS = {
    "fr": {"je", "tu", "vous", "nous", "le", "la", "les", "un", "une", "des", "est", "et",
           "pour", "avec", "bonjour", "merci", "cherche", "suis", "pas", "que", "qui", "mon",
           "ma", "mes", "dans", "sur", "salut", "oui", "non", "votre", "c'est", "j'ai",
           # des mots que le néerlandais n'a pas (« je » et « en » sont aux deux)
           "fait", "veux", "bien", "mais", "aussi", "très", "du", "au", "aux", "ce", "il",
           "elle", "ne", "plus", "peux", "besoin", "quelqu'un", "entreprise", "société", "moi",
           "mettez", "pouvez", "voudrais", "aimerais", "notre", "nos", "chez", "sans", "tout",
           "rien",
           # « on » est aussi anglais : la tournure orale française doit l'emporter
           "on", "peut", "cette", "ces", "semaine", "ça", "quand", "comment", "demain",
           "parler", "appeler", "faire",
           # « de » et « en » sont aux deux : sans eux, une phrase française qui en
           # est pleine passait pour du néerlandais
           "de", "à", "son", "sa", "ses", "leur", "est-ce"},
    "nl": {"ik", "je", "jij", "u", "wij", "we", "de", "het", "een", "is", "en", "voor",
           "met", "hallo", "dag", "bedankt", "dank", "zoek", "ben", "niet", "dat", "die",
           "mijn", "in", "op", "ja", "nee", "uw", "goedemorgen", "graag", "heb"},
    "en": {"i", "you", "we", "the", "a", "an", "is", "and", "for", "with", "hello", "hi",
           "thanks", "thank", "looking", "am", "not", "that", "who", "my", "in", "on",
           "yes", "no", "your", "i'm", "have", "need"},
}
_MOT = re.compile(r"[a-zà-ÿ']+")
# Les élisions (« d'une », « l'entreprise », « qu'il ») n'existent qu'en français.
_ELISION = re.compile(r"^(?:d|l|qu|n|s|j|c|m|t)'[a-zà-ÿ]")


def deviner(texte: str | None) -> str | None:
    mots = _MOT.findall((texte or "").lower())
    if not mots:
        return None
    scores = {langue: sum(m in vocab for m in mots) for langue, vocab in _MOTS.items()}
    scores["fr"] += sum(1 for m in mots if _ELISION.match(m) and m not in _MOTS["fr"])
    meilleure = max(scores, key=lambda langue: scores[langue])
    ordonnes = sorted(scores.values(), reverse=True)
    # Il faut au moins un indice, et qu'il départage.
    if ordonnes[0] == 0 or ordonnes[0] == ordonnes[1]:
        return None
    return meilleure
