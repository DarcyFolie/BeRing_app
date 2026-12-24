"""
Le RÉPERTOIRE des sources externes : où orienter un membre quand personne dans
le cercle ne convient (« Répertoire de renvois BeRing », 24 décembre 2026).

Une source, c'est un nom et un lien. Une LIGNE dit pour quel persona et quel
besoin on y envoie, avec sa priorité (1 d'abord), la condition d'accès (dite au
membre, dans sa langue) et le « pas si » qui l'écarte (lu par le modèle).

Le modèle ne choisit que des NUMÉROS de lignes (`services/renvois.py`) : noms,
liens et conditions viennent toujours d'ici, il ne peut donc pas en inventer.
Les liens sont vérifiés chaque semaine (`services/liens.py`).
"""
from __future__ import annotations

from dataclasses import dataclass

BXL, WAL, VLA = "bruxelles", "wallonie", "flandre"
BELGIQUE = frozenset({BXL, WAL, VLA})
FRANCOPHONE = frozenset({BXL, WAL})
PERSONAS = ("startuper", "chef d'entreprise", "investisseur", "expert", "advisor")


@dataclass(frozen=True)
class Source:
    nom: str
    url: str
    regions: frozenset[str]
    langue: str | None = None       # le site n'existe que dans cette langue


@dataclass(frozen=True)
class Ligne:
    persona: str
    besoin: str
    source: str                     # la clé dans SOURCES
    priorite: int
    condition: dict[str, str]       # fr, nl, en
    pas_si: str


def _s(nom: str, url: str, *regions: str, langue: str | None = None) -> Source:
    return Source(nom, url, frozenset(regions) or BELGIQUE, langue)


SOURCES: dict[str, Source] = {
    "beangels": _s("BeAngels", "https://www.beangels.eu"),
    "ban": _s("BAN Flanders", "https://www.ban.be", VLA),
    "syndicate": _s("Syndicate One", "https://www.syndicate.one"),
    "we": _s("Wallonie Entreprendre", "https://www.wallonie-entreprendre.be", WAL),
    "finance_bxl": _s("finance&invest.brussels", "https://www.finance.brussels", BXL),
    "spreds": _s("Spreds", "https://www.spreds.com"),
    "startit": _s("Start it @CBC", "https://startit-x.com/en/accelerate/start-it-cbc", WAL),
    "istart": _s("imec.istart", "https://www.imecistart.com"),
    "ignity": _s("IGNITY", "https://www.ignity.be/fr", WAL),
    "startlab": _s("StartLab.Brussels", "https://www.startlab.brussels", BXL),
    "reseau_bxl": _s("Réseau Entreprendre Bruxelles", "https://reseauentreprendrebruxelles.org/", BXL),
    "reseau_wal": _s("Réseau Entreprendre Wallonie", "https://www.reseau-entreprendre.org/wallonie", WAL),
    "pulse": _s("Pulse Foundation", "https://www.pulsefoundation.be"),
    "hub_info": _s("hub.info (ex 1819)", "https://info.hub.brussels/en", BXL),
    "1890": _s("1890", "https://www.1890.be", WAL),
    "vlaio": _s("VLAIO", "https://www.vlaio.be/nl", VLA, langue="nl"),
    "avocats": _s("Avocats.be", "https://avocats.be/trouver-une-avocate", BXL, WAL),
    "itaa": _s("ITAA", "https://search.itaa.be/fr-fr"),
    "brevets": _s("Registre des mandataires en brevets",
                  "https://bpp.economie.fgov.be/bpp-portal/Register/patent/attorneys"),
    "malt": _s("Malt", "https://www.malt.com/en-be/"),
    "diane": _s("Diane (UCM)", "https://www.ucm.be/diane", BXL, WAL),
    "sustain": _s("sustAIn.brussels", "https://sustain.brussels", BXL),
    "entre_chefs": _s("Entre Chefs PME", "https://entrechefspme.com/belgique/", BXL, WAL),
    "apm": _s("APM", "https://www.apm.fr", BXL, WAL),
    "eo": _s("EO Belgium", "https://www.eonetwork.org/belgium"),
    "cercle_lac": _s("Cercle du Lac", "https://www.cercledulac.be", WAL),
    "b19": _s("B19", "https://www.b19.be"),
    "guberna": _s("GUBERNA", "https://www.guberna.be/en/act/my-organisation-looking-board-members"),
    "women_board": _s("Women on Board", "https://www.womenonboard.be"),
    "emcc": _s("EMCC Belgium", "https://www.emccbelgium.org"),
    "private_capital": _s("Private Capital Belgium", "https://privatecapital.be/members/"),
    "we_transmission": _s("WE Transmission", "https://transmission.wallonie-entreprendre.be/", WAL),
    "ced": _s("CEd Relance (Beci)", "https://www.beci.be/aidesetexpertise/ced", BXL),
    "federgon": _s("Federgon", "https://federgon.be/fr/secteurs/interim-management"),
    "awex": _s("AWEX", "https://www.walloniaexportinvestment.be/fr/", WAL),
    "hub_monde": _s("hub.brussels, réseau international",
                    "https://hub.brussels/en/international-network/", BXL),
    "digital_wal": _s("Digital Wallonia IA", "https://www.digitalwallonia.be/ia", WAL),
    "hrpro": _s("HRPro", "https://hrpro-academy.be"),
    "bam": _s("BAM", "https://www.marketing.be"),
    "toolbox": _s("ToolBox", "https://www.toolbox.be/fr"),
}


def _c(fr: str, nl: str, en: str) -> dict[str, str]:
    return {"fr": fr, "nl": nl, "en": en}


# Les conditions dites plus d'une fois.
_WE = _c("entreprise wallonne ; prêt, garantie ou capital",
         "Waals bedrijf; lening, waarborg of kapitaal",
         "Walloon company; loan, guarantee or equity")
_RE_BXL = _c("projet déjà lancé, accompagnement gratuit",
             "project al gestart, gratis begeleiding",
             "project already launched, free support")
_AVOCATS = _c("recherche libre par matière, barreau ou commune",
              "vrij zoeken op rechtsgebied, balie of gemeente",
              "open search by field, bar or municipality")
_ITAA = _c("registre public, recherche libre", "openbaar register, vrij te raadplegen",
           "public register, open search")
_BREVETS = _c("registre officiel, recherche libre", "officieel register, vrij te raadplegen",
              "official register, open search")
_MALT = _c("missions freelance payées", "betaalde freelance-opdrachten", "paid freelance work")
_DIANE = _c("réseau de femmes entrepreneures", "netwerk van vrouwelijke ondernemers",
            "network of women entrepreneurs")
_SUSTAIN = _c("entreprise bruxelloise, entretien de 30 minutes",
              "Brussels bedrijf, gesprek van 30 minuten",
              "Brussels company, 30-minute interview")
_P_BXL = _c("projet ou entreprise à Bruxelles", "project of bedrijf in Brussel",
            "project or company in Brussels")
_P_WAL = _c("projet ou entreprise en Wallonie", "project of bedrijf in Wallonië",
            "project or company in Wallonia")
_P_VLA = _c("projet ou entreprise en Flandre, site en néerlandais",
            "project of bedrijf in Vlaanderen", "project or company in Flanders, site in Dutch")
_LAC = _c("de 790 à 1 390 € HTVA par an, sans parrain",
          "790 tot 1.390 € excl. btw per jaar, zonder peter",
          "€790 to €1,390 excl. VAT per year, no sponsor needed")
_B19 = _c("600 € par an", "600 € per jaar", "€600 per year")
_FONDS = _c("liste publique des fonds membres", "openbare lijst van de aangesloten fondsen",
            "public list of member funds")
_ANGES = _c("investissement direct, club de 15 à 20 investisseurs ou fonds passif",
            "rechtstreeks investeren, club van 15 tot 20 investeerders of passief fonds",
            "direct investment, club of 15 to 20 investors, or passive fund")
_BAN = _c("temps et expertise attendus, code de conduite",
          "tijd en expertise verwacht, gedragscode",
          "time and expertise expected, code of conduct")
_INTERIM = _c("contacter les bureaux d'interim management de la liste",
              "contact opnemen met de bureaus voor interim-management op de lijst",
              "contact the interim management firms on the list")
_GUBERNA = _c("affiliation individuelle à 410 € HTVA par an",
              "individueel lidmaatschap van 410 € excl. btw per jaar",
              "individual membership at €410 excl. VAT per year")
_TOOLBOX = _c("30 € par an, au moins 1 jour par mois", "30 € per jaar, minstens 1 dag per maand",
              "€30 per year, at least 1 day a month")
_COACH = _c("formation, supervision et engagement éthique",
            "opleiding, supervisie en ethisch engagement",
            "training, supervision and ethical commitment")

_HORS_BXL = "le projet ou l'entreprise est hors de Bruxelles"
_HORS_WAL = "le projet ou l'entreprise est hors de Wallonie"
_HORS_VLA = "le projet ou l'entreprise est hors de Flandre, ou il ne lit pas le néerlandais"
_NL = "il cherche un avocat néerlandophone"
_AVIS = "il veut un avis sur la qualité du comptable"
_NOM_LOGO = "il veut protéger un nom ou un logo"
_FEMME = "la personne n'a pas dit elle-même être une femme"
_PAYE = "il veut être payé"

S, C, INV, E, A = PERSONAS

LIGNES: tuple[Ligne, ...] = tuple(Ligne(*x) for x in (
    # ── Startuper ──
    (S, "lever des fonds", "beangels", 1,
     _c("levée d'au moins 100 000 €, base ou stratégie en Belgique",
        "ronde van minstens 100.000 €, basis of strategie in België",
        "round of at least €100,000, base or strategy in Belgium"),
     "le besoin est inférieur à 100 000 €"),
    (S, "lever des fonds", "ban", 2,
     _c("besoin entre 25 000 et 1 000 000 €", "behoefte tussen 25.000 en 1.000.000 €",
        "need between €25,000 and €1,000,000"),
     "commerce de détail, horeca ou promotion immobilière"),
    (S, "lever des fonds", "syndicate", 2,
     _c("start-up tech belge, ticket moyen de 500 000 €",
        "Belgische tech-start-up, gemiddeld ticket van 500.000 €",
        "Belgian tech start-up, average ticket of €500,000"), "le projet n'est pas tech"),
    (S, "lever des fonds", "we", 2, _WE, _HORS_WAL),
    (S, "lever des fonds", "finance_bxl", 2,
     _c("entreprise bruxelloise, en complément d'autres financeurs",
        "Brussels bedrijf, als aanvulling op andere financiers",
        "Brussels company, alongside other funders"),
     "il a dit n'avoir aucun autre financeur et ne pas en chercher"),
    (S, "lever des fonds", "spreds", 3,
     _c("dossier à soumettre en ligne, critères à confirmer",
        "dossier online in te dienen, criteria te bevestigen",
        "application submitted online, criteria to be confirmed"),
     "la levée doit rester confidentielle"),
    (S, "se faire accélérer", "startit", 1,
     _c("start-up wallonne, 12 mois financés à 100 %, sans prise de capital",
        "Waalse start-up, 12 maanden volledig gefinancierd, zonder kapitaalinname",
        "Walloon start-up, 12 months fully funded, no equity taken"),
     "la start-up n'est pas wallonne"),
    (S, "se faire accélérer", "istart", 1,
     _c("start-up tech, test de maturité avant la candidature",
        "tech-start-up, maturiteitstest vóór de kandidatuur",
        "tech start-up, maturity test before applying"), "le projet n'a pas de technologie propre"),
    (S, "se faire accélérer", "ignity", 2,
     _c("start-up techno ou entreprise innovante", "tech-start-up of innovatief bedrijf",
        "tech start-up or innovative company"), "le projet n'est pas technologique"),
    (S, "tester une première idée", "startlab", 1,
     _c("premier projet, candidature pendant les périodes ouvertes",
        "eerste project, kandidatuur tijdens de open periodes",
        "first project, apply during open periods"), "l'entreprise est déjà en croissance"),
    (S, "trouver un mentor", "reseau_bxl", 1, _RE_BXL, "le projet n'est pas encore lancé"),
    (S, "trouver un mentor", "reseau_wal", 1,
     _c("entreprise de moins de 3 ans, 2 ans gratuits",
        "bedrijf jonger dan 3 jaar, 2 jaar gratis", "company under 3 years old, 2 years free"),
     "il cherche une réponse ponctuelle"),
    (S, "rebondir après un arrêt", "pulse", 1,
     _c("entreprise terminée, programme Revival gratuit",
        "bedrijf stopgezet, gratis Revival-programma",
        "business closed, free Revival programme"), "l'entreprise est encore active"),
    (S, "poser ses premières questions", "hub_info", 1, _P_BXL, _HORS_BXL),
    (S, "poser ses premières questions", "1890", 1, _P_WAL, _HORS_WAL),
    (S, "poser ses premières questions", "vlaio", 1, _P_VLA, _HORS_VLA),
    (S, "trouver un avocat", "avocats", 1, _AVOCATS, _NL),
    (S, "trouver un comptable", "itaa", 1, _ITAA, _AVIS),
    (S, "protéger une invention", "brevets", 1, _BREVETS, _NOM_LOGO),
    (S, "trouver un renfort", "malt", 2, _MALT, "il cherche un associé"),
    (S, "échanger entre entrepreneures", "diane", 2, _DIANE, _FEMME),
    (S, "lancer un projet IA", "sustain", 2, _SUSTAIN, _HORS_BXL),
    # ── Chef d'entreprise ──
    (C, "rompre la solitude", "entre_chefs", 1,
     _c("propriétaire ou repreneur, au moins 10 employés",
        "eigenaar of overnemer, minstens 10 werknemers",
        "owner or buyer of the business, at least 10 employees"),
     "moins de 10 employés, ou dirigeant non propriétaire"),
    (C, "rompre la solitude", "apm", 2,
     _c("entrée par cooptation, clubs de 20 à 25 dirigeants",
        "toetreding via coöptatie, clubs van 20 tot 25 bedrijfsleiders",
        "entry by co-option, clubs of 20 to 25 leaders"), "il a besoin d'une réponse rapide"),
    (C, "rompre la solitude", "eo", 2,
     _c("fondateur ou propriétaire, au moins 1 M USD de chiffre d'affaires",
        "oprichter of eigenaar, minstens 1 miljoen USD omzet",
        "founder or owner, at least USD 1M in revenue"),
     "le chiffre d'affaires est sous 1 M USD"),
    (C, "trouver un mentor", "reseau_bxl", 1, _RE_BXL, "il cherche un consultant payé"),
    (C, "trouver un mentor", "reseau_wal", 1,
     _c("programmes développement, reprise ou croissance",
        "programma's voor ontwikkeling, overname of groei",
        "development, takeover or growth programmes"), "il cherche un consultant payé"),
    (C, "accélérer une scale-up", "pulse", 2,
     _c("scale-up tech, premier million dépassé, sans prise de capital",
        "tech-scale-up, eerste miljoen voorbij, zonder kapitaalinname",
        "tech scale-up past its first million, no equity taken"), "l'entreprise n'est pas tech"),
    (C, "élargir son réseau", "cercle_lac", 2, _LAC, "il est loin du Brabant wallon"),
    (C, "élargir son réseau", "b19", 2, _B19, "il cherche un expert précis"),
    (C, "échanger entre entrepreneures", "diane", 1, _DIANE, _FEMME),
    (C, "trouver un administrateur", "guberna", 1,
     _c("annonce à envoyer en PDF, diffusion gratuite",
        "vacature in pdf te bezorgen, gratis verspreiding",
        "send your notice as a PDF, free distribution"),
     "il cherche un consultant et non un administrateur"),
    (C, "trouver un administrateur", "women_board", 2,
     _c("administratrices, passer par la page des mandats",
        "vrouwelijke bestuurders, via de pagina met mandaten",
        "women directors, through the mandates page"), "le profil cherché n'est pas une femme"),
    (C, "trouver un coach", "emcc", 1,
     _c("coachs formés et supervisés, annuaire libre",
        "opgeleide coaches met supervisie, vrij te raadplegen gids",
        "trained and supervised coaches, open directory"), "il cherche un expert métier"),
    (C, "financer sa croissance", "we", 1, _WE, _HORS_WAL),
    (C, "financer sa croissance", "finance_bxl", 1,
     _c("PME bruxelloise, jusqu'à 5 M€ en co-investissement",
        "Brusselse kmo, tot 5 miljoen € in co-investering",
        "Brussels SME, up to €5M in co-investment"), _HORS_BXL),
    (C, "financer sa croissance", "private_capital", 3, _FONDS, "il veut garder tout son capital"),
    (C, "céder ou reprendre", "we_transmission", 1,
     _c("annonces en ligne et experts à disposition",
        "online advertenties en experts ter beschikking",
        "online listings and experts on hand"), _HORS_WAL),
    (C, "sortir d'une crise", "ced", 1,
     _c("gratuit, siège à Bruxelles et TVA active", "gratis, zetel in Brussel en actief btw-nummer",
        "free, registered office in Brussels and active VAT number"), _HORS_BXL),
    (C, "remplacer un manager", "federgon", 1,
     _c("liste des bureaux d'interim management", "lijst van bureaus voor interim-management",
        "list of interim management firms"), "il cherche un recrutement fixe"),
    (C, "exporter", "awex", 1,
     _c("entreprise wallonne", "Waals bedrijf", "Walloon company"), _HORS_WAL),
    (C, "exporter", "hub_monde", 1,
     _c("entreprise bruxelloise, 90 représentants dans le monde",
        "Brussels bedrijf, 90 vertegenwoordigers wereldwijd",
        "Brussels company, 90 representatives worldwide"), _HORS_BXL),
    (C, "trouver un avocat", "avocats", 1, _AVOCATS, _NL),
    (C, "trouver un comptable", "itaa", 1, _ITAA, _AVIS),
    (C, "protéger une invention", "brevets", 2, _BREVETS, _NOM_LOGO),
    (C, "trouver un renfort", "malt", 2, _MALT, "il cherche un recrutement fixe"),
    (C, "lancer un projet IA", "digital_wal", 1,
     _c("PME implantée en Wallonie, aides Start IA et Tremplin IA",
        "kmo gevestigd in Wallonië, steun Start IA en Tremplin IA",
        "SME based in Wallonia, Start IA and Tremplin IA grants"),
     "l'entreprise n'est pas une PME wallonne"),
    (C, "lancer un projet IA", "sustain", 1, _SUSTAIN, _HORS_BXL),
    (C, "trouver un subside", "vlaio", 1, _P_VLA, _HORS_VLA),
    (C, "trouver un subside", "1890", 2, _P_WAL, _HORS_WAL),
    (C, "trouver un subside", "hub_info", 2, _P_BXL, _HORS_BXL),
    # ── Investisseur ──
    (INV, "trouver des start-ups", "beangels", 1, _ANGES, "il vise des entreprises matures"),
    (INV, "trouver des start-ups", "ban", 1, _BAN, "il veut rester passif"),
    (INV, "trouver des start-ups", "spreds", 2,
     _c("investissement en ligne, minimum à vérifier par campagne",
        "online investeren, minimum per campagne na te gaan",
        "online investment, check the minimum for each campaign"),
     "il veut un siège au conseil"),
    (INV, "trouver des start-ups", "syndicate", 3,
     _c("prise de contact directe, pas de formulaire investisseur",
        "rechtstreeks contact, geen formulier voor investeerders",
        "contact them directly, no investor form"), "il débute avec un petit ticket"),
    (INV, "rencontrer des fonds", "private_capital", 2, _FONDS,
     "il veut investir seul un petit montant"),
    (INV, "racheter une société", "we_transmission", 1,
     _c("annonces en ligne, inscription comme acquéreur",
        "online advertenties, inschrijving als overnemer",
        "online listings, register as a buyer"), "il veut une participation minoritaire"),
    (INV, "co-investir", "finance_bxl", 2,
     _c("dossier d'une entreprise bruxelloise", "dossier van een Brussels bedrijf",
        "deal in a Brussels company"), "le dossier est hors de Bruxelles"),
    (INV, "co-investir", "we", 2,
     _c("dossier d'une entreprise wallonne", "dossier van een Waals bedrijf",
        "deal in a Walloon company"), "le dossier est hors de Wallonie"),
    (INV, "sécuriser un deal", "avocats", 1, _AVOCATS, _NL),
    (INV, "siéger dans un conseil", "guberna", 2, _GUBERNA, "il ne veut pas de mandat"),
    # ── Expert ──
    (E, "trouver des missions", "malt", 1,
     _c("statut d'indépendant, profil en ligne", "zelfstandigenstatuut, online profiel",
        "self-employed status, online profile"), "il est salarié sans statut d'indépendant"),
    (E, "trouver des missions", "federgon", 2, _INTERIM, "il ne vise pas de poste de direction"),
    (E, "échanger entre pairs", "hrpro", 1,
     _c("professionnels RH, adhésion gratuite", "hr-professionals, gratis lidmaatschap",
        "HR professionals, free membership"), "il n'est pas dans les RH"),
    (E, "échanger entre pairs", "bam", 1,
     _c("professionnels du marketing, formule solo possible",
        "marketingprofessionals, soloformule mogelijk",
        "marketing professionals, solo plan available"), "il n'est pas dans le marketing"),
    (E, "se faire reconnaître comme coach", "emcc", 1, _COACH, "il n'est ni coach ni mentor"),
    (E, "donner du temps", "toolbox", 1, _TOOLBOX, "il veut vendre ses services aux ASBL"),
    (E, "élargir son réseau", "cercle_lac", 3, _LAC, "il est loin du Brabant wallon"),
    (E, "élargir son réseau", "b19", 3, _B19, "il cherche des pairs du même métier"),
    (E, "se lancer comme indépendant", "hub_info", 1, _P_BXL, _HORS_BXL),
    (E, "se lancer comme indépendant", "1890", 1, _P_WAL, _HORS_WAL),
    (E, "trouver un avocat", "avocats", 2, _AVOCATS, _NL),
    # ── Advisor ──
    (A, "décrocher un mandat", "guberna", 1, _GUBERNA, "il veut seulement faire du mentorat"),
    (A, "décrocher un mandat", "women_board", 1,
     _c("cadres expérimentées visant un conseil", "ervaren vrouwelijke kaderleden die een "
        "bestuursmandaat ambiëren", "experienced women executives aiming for a board"), _FEMME),
    (A, "devenir mentor", "reseau_bxl", 1,
     _c("entrepreneurs prêts à partager leur expérience",
        "ondernemers die hun ervaring willen delen",
        "entrepreneurs ready to share their experience"), _PAYE),
    (A, "devenir mentor", "reseau_wal", 1,
     _c("chefs d'entreprise prêts à partager leur expérience",
        "bedrijfsleiders die hun ervaring willen delen",
        "business leaders ready to share their experience"), _PAYE),
    (A, "devenir mentor", "pulse", 2,
     _c("bénévole, modalités à demander", "vrijwillig, voorwaarden na te vragen",
        "voluntary, ask for details"), _PAYE),
    (A, "aider des ASBL", "toolbox", 2, _TOOLBOX, "il veut vendre ses services aux ASBL"),
    (A, "se faire reconnaître comme mentor", "emcc", 2, _COACH, "il ne veut pas se former"),
    (A, "accompagner en investissant", "beangels", 2, _ANGES, "il ne veut pas engager son argent"),
    (A, "accompagner en investissant", "ban", 2, _BAN, "il ne veut pas engager son argent"),
    (A, "prendre une mission opérationnelle", "federgon", 3, _INTERIM,
     "il veut rester en rôle de conseil"),
))

# Le numéro que voit le modèle (« R12 »).
PAR_NUMERO: dict[str, Ligne] = {f"R{i}": x for i, x in enumerate(LIGNES, start=1)}
