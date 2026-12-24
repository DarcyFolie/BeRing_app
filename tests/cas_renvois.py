"""
Les 20 demandes du « Répertoire de renvois » (24 décembre 2026) : persona, région,
besoin, sources attendues (la première est la bonne, la seconde un plus). Lues par
`test_renvois.py` (le répertoire sait répondre) et par le banc LIVE (le modèle choisit bien).
"""
from __future__ import annotations

from dataclasses import dataclass

from bering.repertoire import PERSONAS

S, C, INV, E, A = PERSONAS


@dataclass(frozen=True)
class CasRenvoi:
    numero: int
    demande: str
    persona: str
    region: str
    attendus: tuple[str, ...]


CAS = [CasRenvoi(i, *x) for i, x in enumerate((
    ("Je lève 300 k€ en pré-seed, je ne connais aucun investisseur", S, "bruxelles", ("beangels", "finance_bxl")),
    ("J'ai une start-up tech à Namur et je veux un programme pour accélérer", S, "wallonie", ("startit", "istart")),
    ("J'ai juste une idée, je suis encore à la fac", S, "bruxelles", ("startlab", "hub_info")),
    ("Ma première boîte a fait faillite, je ne sais pas par où recommencer", S, "wallonie", ("pulse", "1890")),
    ("Il me faut un pacte d'associés solide", S, "wallonie", ("avocats",)),
    ("On a inventé un capteur, comment éviter qu'on nous copie ?", S, "wallonie", ("brevets", "ignity")),
    ("Je gère 25 personnes et je n'ai personne à qui parler de mes doutes", C, "wallonie", ("entre_chefs", "reseau_wal")),
    ("Je veux vendre ma boîte d'ici 3 ans", C, "wallonie", ("we_transmission", "itaa")),
    ("Je n'arrive plus à payer l'ONSS", C, "bruxelles", ("ced", "avocats")),
    ("Mon directeur financier part dans deux semaines", C, "bruxelles", ("federgon", "malt")),
    ("Je veux mettre de l'IA dans mon atelier, avec une aide si possible", C, "wallonie", ("digital_wal", "1890")),
    ("Je veux vendre en Allemagne", C, "wallonie", ("awex",)),
    ("Je cherche un administrateur indépendant pour challenger ma stratégie", C, "bruxelles", ("guberna", "women_board")),
    ("J'ai 25 k€ à placer dans des start-ups, je débute", INV, "bruxelles", ("beangels", "spreds")),
    ("Je cherche une PME à racheter", INV, "wallonie", ("we_transmission", "avocats")),
    ("Il me manque un co-investisseur pour boucler un tour", INV, "bruxelles", ("finance_bxl", "private_capital")),
    ("Je suis consultante RH et je me sens isolée", E, "wallonie", ("hrpro",)),
    ("Je me lance en freelance marketing, il me faut des missions", E, "bruxelles", ("malt", "bam")),
    ("J'ai vendu ma boîte et je veux aider de jeunes entrepreneurs", A, "bruxelles", ("reseau_bxl", "pulse")),
    ("Je veux mon premier mandat d'administrateur", A, "wallonie", ("guberna",)),
), start=1)]
