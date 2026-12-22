"""
La MÉMOIRE ADAPTATIVE d'un membre : ce qu'il faut savoir de lui dépend de sa
SITUATION. On ne demande pas la taille de son entreprise à quelqu'un qui ne
travaille plus, ni ses critères d'investissement à un artisan.

- `RUBRIQUES` : tout ce qui PEUT se ranger (`member_profiles.details`), quelle que
  soit la situation : rien d'utile ne se perd parce que ce n'était pas prévu ;
- `GUIDES` : pour chaque situation, ce qu'il faut chercher à savoir, donc ce que
  l'on creuse, à l'écrit comme pendant l'appel.

Partagé par l'analyse d'un tour, l'appel et son compte rendu.
"""
from __future__ import annotations

from bering.prompts import chaine, liste, objet
from bering.textes import RUBRIQUES as LIBELLES
from bering.textes import SITUATIONS

RUBRIQUES = {
    "parcours": "les grandes étapes de sa vie professionnelle (fonctions, durées, tournants)",
    "organisations": "les NOMS d'entreprises ou d'organisations par où la personne est passée, "
                     "le nom SEUL à chaque élément (« Solvay »), et nulle part ailleurs",
    "expertises": "ce qu'elle sait vraiment faire, le plus précisément possible",
    "secteurs_connus": "les secteurs et marchés, pays compris, qu'elle connaît de l'intérieur",
    "realisations": "ce qu'elle a mené à bien, avec les ordres de grandeur qu'elle donne",
    "reseau": "les milieux et types de contacts qu'elle peut ouvrir, sans nom de personne",
    "activite": "ce que fait son entreprise ou son activité : offre, clients, marché",
    "equipe": "son équipe, ses associés, les compétences qui manquent",
    "defis": "ce qui coince ou la préoccupe professionnellement",
    "criteres": "pour qui investit ou reprend : montants, stade, secteurs, type d'implication",
    "transmission": "ce qu'elle aimerait transmettre ou faire, à qui, sous quelle forme "
                    "(mentorat, conseil, mandat d'administrateur, coup de main ponctuel)",
    "disponibilite": "le temps et le rythme qu'elle peut donner, à distance ou sur place",
    "motivations": "ce qui l'anime, ce qui l'a amenée ici",
    "preferences": "avec qui et comment elle aime échanger, ce qu'elle ne veut pas",
    "autre": "tout autre fait qui pourrait servir à une mise en relation",
}

GUIDES = {
    "dirigeant": ("activite", "parcours", "expertises", "realisations", "equipe", "defis",
                  "reseau"),
    "independant": ("activite", "expertises", "parcours", "realisations", "defis", "reseau"),
    "salarie": ("expertises", "parcours", "secteurs_connus", "realisations", "reseau",
                "motivations"),
    "investisseur": ("criteres", "secteurs_connus", "parcours", "realisations", "reseau",
                     "disponibilite"),
    "experience": ("parcours", "expertises", "secteurs_connus", "realisations", "reseau",
                   "transmission", "disponibilite"),
    "transition": ("parcours", "expertises", "motivations", "secteurs_connus", "reseau",
                   "disponibilite"),
}

# Les champs ajoutés aux « faits » des deux schémas (analyse, compte rendu).
CHAMPS_SCHEMA = {
    "situation": chaine(["inconnu", *SITUATIONS]),
    "details": liste(objet({"rubrique": chaine(list(RUBRIQUES)), "fait": chaine()})),
}

CONSIGNE_SITUATION = f"""situation : où la personne en est professionnellement, « inconnu » si \
ce n'est pas clair. Valeurs : {", ".join(f"{k} ({v['fr']})" for k, v in SITUATIONS.items())}. \
Quelqu'un qui a vendu ou quitté son entreprise et ne travaille plus : experience, même s'il \
donne des coups de main bénévoles.
Une personne qui ne travaille plus : role dit ce qu'elle a été (« ancien directeur \
industriel », « ancienne patronne d'une PME de menuiserie »), secteur est celui où elle a fait \
carrière ; entreprise, taille et stade décrivent une entreprise ACTUELLE : « » et « inconnu » \
si elle n'en a plus. Les noms d'avant vont dans details, rubrique organisations."""

CONSIGNE_DETAILS = """details : TOUT ce que la personne dit d'elle qui pourrait servir un jour à \
la présenter à quelqu'un ou à lui présenter quelqu'un, un fait par élément, rangé dans sa \
rubrique. Garde le concret (durées, pays, tailles, chiffres, métiers) : « 12 ans à la tête d'une \
usine de 300 personnes », pas « grande expérience ». Vingt mots au plus par fait, écrits \
dans la langue que parle la personne, quelle que soit celle de cette consigne. [] si elle ne \
dit rien de nouveau. Jamais de nom de personne, de santé, de vie familiale, d'opinion, de \
religion ni de finances privées ; jamais de nom d'entreprise hors de la rubrique organisations.
Les rubriques :
""" + "\n".join(f"- {k} : {v}." for k, v in RUBRIQUES.items())


def guide(situation: str | None = None) -> str:
    """Ce qu'il faut chercher à savoir : pour CETTE situation, ou pour chacune si on l'ignore."""
    def ligne(s: str) -> str:
        # « Défis » tout court faisait demander des « défis techniques », sans usage ici.
        themes = ", ".join("qui ou quoi lui manque pour avancer" if r == "defis"
                           else LIBELLES[r]["fr"].lower() for r in GUIDES[s])
        return f"- {SITUATIONS[s]['fr']} : {themes}"
    return "\n".join(ligne(s) for s in ([situation] if situation in GUIDES else GUIDES))
