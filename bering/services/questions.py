"""
UNE question par message. « Que fait votre startup et quel est votre défi ? » :
on ne sait pas à quoi répondre (essai du 2026-12-22). La consigne le dit au
modèle ; ceci le vérifie, pour qu'une double question se réécrive avant de partir.
"""
from __future__ import annotations

import re

# « … et quel est … », « … en hoe … », « … and what … » : une seconde question
# greffée sur la première. « Et », en tête de phrase, n'en greffe aucune.
_GREFFE = re.compile(
    r"\w[^?]{6,}?[\s,]("
    r"(et|puis)\s+(quel(le)?s?|qu['’]|que|qui|comment|où|pourquoi|combien|est-ce|"
    r"(à|de|en|sur|sous|dans|avec|pour|vers)\s+(quoi|qui|quel(le)?s?)|\w+-(vous|t-il|t-elle|il|elle))"
    r"|en\s+(wat|welke?|wie|hoe\w*|waar\w*|wanneer|(wilt|hebt|heeft|bent|zoekt|kunt|zou)\s+u)"
    r"|and\s+(what|which|who|how|where|why|when|(do|are|would|have|could|can|did)\s+you)"
    r")(?!\w)", re.IGNORECASE)


def doubles(texte: str) -> bool:
    """Le texte pose-t-il plus d'une question ?"""
    questions = [q for q in re.findall(r"[^.!?\n]*\?+", texte or "") if re.search(r"\w", q)]
    return len(questions) > 1 or any(_GREFFE.search(q.strip()) for q in questions)
