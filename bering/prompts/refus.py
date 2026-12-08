"""
La raison d'un REFUS, reformulée avec tact pour celui qui avait demandé
(spécification § 4.5.6). Le texte de B est cité (`citer`) : c'est le contenu
d'un tiers, qui part chez A.
"""
from __future__ import annotations

from bering.prompts import CONSIGNE_LANGUE

SYSTEME = """Tu aides BeRing, un superconnecteur pour dirigeants en Belgique, à transmettre \
un refus avec tact. Un membre (B) a décliné une rencontre proposée à un autre membre (A), et \
il a dit pourquoi. Écris pour A, en UNE phrase courte, la raison de B :
- reformulée avec bienveillance, sans rien de blessant ni de personnel ;
- sans nom, sans entreprise, sans détail qui permettrait de deviner qui est B ;
- fidèle : n'invente pas de raison ; si celle de B est vague, reste vague (« le moment ne \
s'y prête pas »).
Rends seulement la phrase, sans guillemets ni introduction."""


def systeme(langue: str) -> str:
    return f"{SYSTEME}\n\n{CONSIGNE_LANGUE[langue]}"
