"""
Lire le PREMIER objet JSON clos d'une sortie de modèle (repris de Bhoa).

Même quand la sortie est contrainte par un schéma, on lit par ici : un modèle
de rechange, ou un fournisseur qui ignore la contrainte, peut rendre de la
prose autour. Aller de la première accolade à la DERNIÈRE capture deux objets
d'un coup, et le décodage échoue en silence ; `raw_decode` s'arrête au premier
objet complet.
"""
from __future__ import annotations

import json
from typing import Any

from bering.llm.quarantaine import nettoyer_structure


def premier_objet(brut: str) -> dict[str, Any] | None:
    if not brut:
        return None
    decodeur = json.JSONDecoder()
    depart = 0
    while True:
        i = brut.find("{", depart)
        if i == -1:
            return None
        try:
            valeur, _ = decodeur.raw_decode(brut[i:])
        except ValueError:
            depart = i + 1
            continue
        if isinstance(valeur, dict):
            return nettoyer_structure(valeur)
        depart = i + 1
