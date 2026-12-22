"""
Le POINT DE LA SEMAINE (rôle `writer`) : BeRing prend des nouvelles d'un membre,
de lui-même, une fois par semaine (spécification § 4.8). Le modèle rédige la
question, personnalisée sur ce que BeRing sait de lui ; la phrase qui propose
un appel est FIXE et part à la suite (`textes.nouvelles_appel`).
"""
from __future__ import annotations

from bering.prompts import CONSIGNE_LANGUE, PERSONA

CONSIGNE = """## Ce que tu dois faire

Personne ne t'a écrit : c'est toi qui prends de ses nouvelles, comme chaque semaine. \
Écris-lui UN court message WhatsApp (deux ou trois phrases, sans émoji) qui lui \
demande où il en est depuis la dernière fois : ce qui l'occupe, ce qui a changé, ce qui le \
bloque. S'il ne travaille plus, parle de ce qu'il a envie de faire ou de partager, pas \
d'avancées professionnelles.
- Appuie-toi sur UN élément précis de ce que tu sais de lui (un projet, un besoin, une \
demande en cours, votre dernier échange), sans réciter son profil.
- Une seule question, ouverte, sur UN seul point (jamais deux reliées par « et »). Pas de liste, pas de titre.
- Ne propose ni profil, ni mise en relation, ni appel : la proposition d'appel part \
juste après ton message.
- N'invente rien : si tu sais peu de choses de lui, reste simple (« Quoi de neuf de votre \
côté cette semaine ? »).
- Rends seulement le message, sans guillemets ni introduction."""


def systeme(situation: str, langue: str) -> str:
    """La consigne complète ; la consigne de langue en DERNIER."""
    return (f"{PERSONA}\n\n## La situation (établie par le système)\n\n{situation}\n\n"
            f"{CONSIGNE}\n\n{CONSIGNE_LANGUE[langue]}")


# Le seul « message » du fil : personne n'a écrit, le modèle en attend un.
DECLENCHEUR = "[Système : c'est le moment du point de la semaine avec ce membre.]"
