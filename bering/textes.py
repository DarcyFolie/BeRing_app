"""
Les textes FIXES de BeRing, en français, néerlandais et anglais.

Fixes à dessein : ce qui engage (l'accord RGPD), ce qui doit être exact (une
fiche de contact, un code de proposition) et ce qui ne doit jamais trahir une
identité (la carte anonyme) ne passe pas par un modèle. Le modèle rédige la
conversation ; ces textes-ci, il ne les touche pas.

Vouvoiement en français, « u » en néerlandais (usage belge), comme dans les
consignes de langue des prompts.
"""
from __future__ import annotations

LANGUES = ("fr", "nl", "en")

# ── Les vocabulaires fermés du profil (filtrés en SQL, affichés sur les cartes) ──

SECTEURS: dict[str, dict[str, str]] = {
    "tech": {"fr": "tech et logiciel", "nl": "tech en software", "en": "tech and software"},
    "industrie": {"fr": "industrie", "nl": "industrie", "en": "manufacturing"},
    "commerce": {"fr": "commerce et distribution", "nl": "handel en distributie", "en": "retail and distribution"},
    "horeca": {"fr": "horeca et tourisme", "nl": "horeca en toerisme", "en": "hospitality and tourism"},
    "sante": {"fr": "santé", "nl": "gezondheid", "en": "healthcare"},
    "finance": {"fr": "finance et assurance", "nl": "financiën en verzekeringen", "en": "finance and insurance"},
    "immobilier": {"fr": "immobilier et construction", "nl": "vastgoed en bouw", "en": "real estate and construction"},
    "energie": {"fr": "énergie et environnement", "nl": "energie en milieu", "en": "energy and environment"},
    "agro": {"fr": "agroalimentaire", "nl": "voeding en landbouw", "en": "food and agriculture"},
    "logistique": {"fr": "transport et logistique", "nl": "transport en logistiek", "en": "transport and logistics"},
    "services": {"fr": "services aux entreprises", "nl": "zakelijke dienstverlening", "en": "business services"},
    "conseil": {"fr": "conseil", "nl": "consultancy", "en": "consulting"},
    "juridique": {"fr": "juridique", "nl": "juridisch", "en": "legal"},
    "education": {"fr": "éducation et formation", "nl": "onderwijs en opleiding", "en": "education and training"},
    "media": {"fr": "médias, culture et création", "nl": "media, cultuur en creatie", "en": "media, culture and creative"},
    "public": {"fr": "public et associatif", "nl": "publiek en non-profit", "en": "public and non-profit"},
    "autre": {"fr": "autre secteur", "nl": "andere sector", "en": "other sector"},
}

TAILLES: dict[str, dict[str, str]] = {
    "solo": {"fr": "indépendant", "nl": "zelfstandige", "en": "self-employed"},
    "2-10": {"fr": "2 à 10 personnes", "nl": "2 tot 10 mensen", "en": "2 to 10 people"},
    "11-50": {"fr": "11 à 50 personnes", "nl": "11 tot 50 mensen", "en": "11 to 50 people"},
    "51-250": {"fr": "51 à 250 personnes", "nl": "51 tot 250 mensen", "en": "51 to 250 people"},
    "250+": {"fr": "plus de 250 personnes", "nl": "meer dan 250 mensen", "en": "over 250 people"},
}

REGIONS: dict[str, dict[str, str]] = {
    "bruxelles": {"fr": "Bruxelles", "nl": "Brussel", "en": "Brussels"},
    "wallonie": {"fr": "Wallonie", "nl": "Wallonië", "en": "Wallonia"},
    "flandre": {"fr": "Flandre", "nl": "Vlaanderen", "en": "Flanders"},
    "hors_belgique": {"fr": "hors de Belgique", "nl": "buiten België", "en": "outside Belgium"},
}

STADES: dict[str, dict[str, str]] = {
    "idee": {"fr": "au stade de l'idée", "nl": "in de ideefase", "en": "at the idea stage"},
    "lancement": {"fr": "en lancement", "nl": "in de opstartfase", "en": "launching"},
    "croissance": {"fr": "en croissance", "nl": "in groei", "en": "growing"},
    "etablie": {"fr": "entreprise établie", "nl": "gevestigd bedrijf", "en": "established company"},
    "transmission": {"fr": "en transmission ou cession", "nl": "in overdracht", "en": "in transfer or sale"},
}

# Où la personne en est : cela décide de ce qu'on lui demande (`prompts/rubriques.py`).
SITUATIONS: dict[str, dict[str, str]] = {
    "dirigeant": {"fr": "dirige ou crée une entreprise", "nl": "leidt of start een bedrijf", "en": "runs or is starting a company"},
    "independant": {"fr": "travaille à son compte", "nl": "werkt als zelfstandige", "en": "self-employed"},
    "salarie": {"fr": "travaille dans une organisation", "nl": "werkt in een organisatie", "en": "works in an organisation"},
    "investisseur": {"fr": "investit", "nl": "investeert", "en": "invests"},
    "experience": {"fr": "ne travaille plus, avec une expérience à partager", "nl": "werkt niet meer, met ervaring om te delen", "en": "no longer working, with experience to share"},
    "transition": {"fr": "entre deux projets", "nl": "tussen twee projecten", "en": "between two projects"},
}

VOCABULAIRES = {"secteur": SECTEURS, "taille": TAILLES, "region": REGIONS, "stade": STADES,
                "situation": SITUATIONS}

# Les rubriques de la mémoire détaillée, telles que le membre les lit dans son résumé.
RUBRIQUES: dict[str, dict[str, str]] = {
    "parcours": {"fr": "Parcours", "nl": "Loopbaan", "en": "Background"},
    "organisations": {"fr": "Organisations", "nl": "Organisaties", "en": "Organisations"},
    "expertises": {"fr": "Expertises", "nl": "Expertise", "en": "Expertise"},
    "secteurs_connus": {"fr": "Secteurs et marchés connus", "nl": "Gekende sectoren en markten", "en": "Sectors and markets known"},
    "realisations": {"fr": "Réalisations", "nl": "Verwezenlijkingen", "en": "Achievements"},
    "reseau": {"fr": "Réseau", "nl": "Netwerk", "en": "Network"},
    "activite": {"fr": "Activité", "nl": "Activiteit", "en": "Business"},
    "equipe": {"fr": "Équipe", "nl": "Team", "en": "Team"},
    "defis": {"fr": "Défis", "nl": "Uitdagingen", "en": "Challenges"},
    "criteres": {"fr": "Critères d'investissement", "nl": "Investeringscriteria", "en": "Investment criteria"},
    "transmission": {"fr": "Envie de transmettre", "nl": "Wat u wilt doorgeven", "en": "What you'd like to pass on"},
    "disponibilite": {"fr": "Disponibilité", "nl": "Beschikbaarheid", "en": "Availability"},
    "motivations": {"fr": "Motivations", "nl": "Drijfveren", "en": "Motivations"},
    "preferences": {"fr": "Préférences", "nl": "Voorkeuren", "en": "Preferences"},
    "autre": {"fr": "À savoir aussi", "nl": "Ook goed om te weten", "en": "Also good to know"},
}


def libelle(vocabulaire: str, cle: str | None, langue: str) -> str | None:
    if not cle:
        return None
    valeurs = VOCABULAIRES[vocabulaire].get(cle)
    return valeurs.get(langue, valeurs["fr"]) if valeurs else None


# ── Les textes ───────────────────────────────────────────────────────────────

TEXTES: dict[str, dict[str, str]] = {
    "accord": {
        "fr": "Bonjour{nom} ! Ici BeRing, le cercle qui met en relation les dirigeants de "
              "Belgique — toujours avec l'accord des deux.\n\nPour vous accompagner, je garde "
              "votre profil et nos échanges, et je vous écris ici quand j'ai quelqu'un pour "
              "vous. Quand je cherche une mise en relation, je ne "
              "partage que des informations ANONYMES ; votre identité n'est révélée qu'après "
              "votre accord et celui de l'autre personne. Les retours après rencontre ne "
              "servent que de manière agrégée.{lien}\n\nÊtes-vous d'accord ?",
        "nl": "Hallo{nom}! Hier BeRing, de kring die ondernemers in België met elkaar in "
              "contact brengt — altijd met het akkoord van beiden.\n\nOm u te begeleiden, "
              "bewaar ik uw profiel en onze gesprekken, en stuur ik u hier een bericht als ik "
              "iemand voor u heb. Bij het zoeken naar een contact deel ik "
              "enkel ANONIEME informatie; uw identiteit wordt pas onthuld na uw akkoord én dat "
              "van de andere persoon. Feedback na een ontmoeting wordt enkel geaggregeerd "
              "gebruikt.{lien}\n\nGaat u akkoord?",
        "en": "Hello{nom}! BeRing here, the circle that connects business leaders in Belgium "
              "— always with both sides' consent.\n\nTo help you, I keep your profile and our "
              "conversations, and I message you here when I have someone for you. When I look for an introduction, I only share ANONYMOUS "
              "information; your identity is revealed only after you and the other person "
              "both agree. Feedback after meetings is only used in aggregate.{lien}\n\n"
              "Do you agree?",
    },
    "lien_confidentialite": {
        "fr": "\n\nLe détail : {url}", "nl": "\n\nMeer details: {url}", "en": "\n\nDetails: {url}",
    },
    "bouton_accord_oui": {"fr": "J'accepte", "nl": "Akkoord", "en": "I agree"},
    "bouton_accord_non": {"fr": "Non merci", "nl": "Nee, bedankt", "en": "No thanks"},
    "accord_rappel": {
        "fr": "Pour que je puisse vous aider, j'ai d'abord besoin de votre accord.",
        "nl": "Om u te kunnen helpen, heb ik eerst uw akkoord nodig.",
        "en": "Before I can help, I need your agreement.",
    },
    "accord_refuse": {
        "fr": "C'est noté : je ne garde rien de plus. Si vous changez d'avis, écrivez-moi "
              "simplement, je vous reposerai la question.",
        "nl": "Genoteerd: ik bewaar verder niets. Verandert u van gedachten, stuur me gewoon "
              "een bericht.",
        "en": "Noted: I won't keep anything further. If you change your mind, just message me.",
    },
    "resume_profil": {
        "fr": "Voici ce que j'ai retenu de vous :\n\n{lignes}\n\nC'est juste ? Si quelque chose "
              "cloche, corrigez-moi simplement en répondant.",
        "nl": "Dit heb ik over u onthouden:\n\n{lignes}\n\nKlopt dit? Zo niet, verbeter me "
              "gewoon in een antwoord.",
        "en": "Here is what I've noted about you:\n\n{lignes}\n\nIs this right? If anything is "
              "off, just correct me in a reply.",
    },
    "bouton_profil_ok": {"fr": "C'est juste", "nl": "Dat klopt", "en": "That's right"},
    "profil_confirme": {
        "fr": "Merci, votre profil est prêt ! Dès que je repère dans le cercle quelqu'un de "
              "pertinent pour vous, je viens vers vous de moi-même. Et vous pouvez m'écrire ici "
              "à tout moment.",
        "nl": "Bedankt, uw profiel is klaar! Zodra ik in de kring iemand zie die relevant is "
              "voor u, kom ik zelf naar u toe. En u kunt me hier altijd een bericht sturen.",
        "en": "Thank you, your profile is ready! As soon as I spot someone relevant to you in "
              "the circle, I'll come to you myself. And you can message me here at any time.",
    },
    # La fin de l'accueil : sa première demande, s'il en a une.
    "profil_recherche": {
        "fr": "Cherchez-vous un profil en particulier en ce moment ?",
        "nl": "Zoekt u op dit moment een bepaald profiel?",
        "en": "Are you looking for a particular profile at the moment?",
    },
    "proposition_a": {
        "fr": "J'ai peut-être quelqu'un pour vous 👇\n\n{carte}\n\nPourquoi : {raison}\n\n"
              "Une question sur son parcours, son entreprise ou ses projets ? Demandez-moi, "
              "je vous en dis plus avant que vous décidiez.\n\n"
              "Souhaitez-vous que je vous présente ? (réf. {code})",
        "nl": "Ik heb misschien iemand voor u 👇\n\n{carte}\n\nWaarom: {raison}\n\n"
              "Een vraag over het traject, het bedrijf of de projecten van deze persoon? "
              "Vraag het me, ik vertel u meer voordat u beslist.\n\n"
              "Wilt u dat ik u voorstel? (ref. {code})",
        "en": "I may have someone for you 👇\n\n{carte}\n\nWhy: {raison}\n\n"
              "Any question about their background, company or projects? Ask me, I'll "
              "tell you more before you decide.\n\n"
              "Would you like me to introduce you? (ref. {code})",
    },
    "proposition_proche": {
        "fr": "Je n'ai pas encore exactement le profil que vous cherchez. Voici la personne la "
              "plus proche dans le cercle 👇\n\n{carte}\n\nPourquoi : {raison}\n\n"
              "Une question sur son parcours, son entreprise ou ses projets ? Demandez-moi, "
              "je vous en dis plus avant que vous décidiez.\n\n"
              "Souhaitez-vous que je vous présente ? Dans tous les "
              "cas, je garde votre demande ouverte. (réf. {code})",
        "nl": "Ik heb nog niet precies het profiel dat u zoekt. Dit is de persoon die er in de "
              "kring het dichtst bij komt 👇\n\n{carte}\n\nWaarom: {raison}\n\n"
              "Een vraag over het traject, het bedrijf of de projecten van deze persoon? "
              "Vraag het me, ik vertel u meer voordat u beslist.\n\n"
              "Wilt u dat ik u voorstel? Hoe dan ook houd ik uw "
              "vraag open. (ref. {code})",
        "en": "I don't have exactly the profile you're looking for yet. Here is the closest "
              "person in the circle 👇\n\n{carte}\n\nWhy: {raison}\n\n"
              "Any question about their background, company or projects? Ask me, I'll "
              "tell you more before you decide.\n\n"
              "Would you like me to introduce you? Either way, I'm "
              "keeping your request open. (ref. {code})",
    },
    "proposition_proactive": {
        "fr": "Je pensais à vous 👇\n\n{carte}\n\nPourquoi : {raison}\n\n"
              "Une question sur son parcours, son entreprise ou ses projets ? Demandez-moi, "
              "je vous en dis plus avant que vous décidiez.\n\n"
              "Souhaitez-vous que je vous présente ? (réf. {code})",
        "nl": "Ik dacht aan u 👇\n\n{carte}\n\nWaarom: {raison}\n\n"
              "Een vraag over het traject, het bedrijf of de projecten van deze persoon? "
              "Vraag het me, ik vertel u meer voordat u beslist.\n\n"
              "Wilt u dat ik u voorstel? (ref. {code})",
        "en": "I thought of you 👇\n\n{carte}\n\nWhy: {raison}\n\n"
              "Any question about their background, company or projects? Ask me, I'll "
              "tell you more before you decide.\n\n"
              "Would you like me to introduce you? (ref. {code})",
    },
    "proposition_angle": {
        "fr": "Je n'ai pas encore le profil que vous cherchez. Mais quelqu'un dans le cercle "
              "pourrait vous aider autrement 👇\n\n{carte}\n\nPourquoi : {raison}\n\n"
              "Une question sur son parcours, son entreprise ou ses projets ? Demandez-moi, "
              "je vous en dis plus avant que vous décidiez.\n\n"
              "Est-ce que cet échange vous aiderait ? Si non, je continue de chercher le profil "
              "que vous vouliez. (réf. {code})",
        "nl": "Ik heb nog niet het profiel dat u zoekt. Maar iemand in de kring kan u misschien "
              "op een andere manier helpen 👇\n\n{carte}\n\nWaarom: {raison}\n\n"
              "Een vraag over het traject, het bedrijf of de projecten van deze persoon? "
              "Vraag het me, ik vertel u meer voordat u beslist.\n\n"
              "Zou dit gesprek u helpen? Zo niet, dan zoek ik verder naar het profiel dat u "
              "wilde. (ref. {code})",
        "en": "I don't have the profile you're looking for yet. But someone in the circle could "
              "help you in a different way 👇\n\n{carte}\n\nWhy: {raison}\n\n"
              "Any question about their background, company or projects? Ask me, I'll "
              "tell you more before you decide.\n\n"
              "Would this conversation help you? If not, I'll keep looking for the profile you "
              "wanted. (ref. {code})",
    },
    "bouton_a_oui": {"fr": "Oui, présentez-nous", "nl": "Ja, stel ons voor", "en": "Yes, introduce us"},
    "bouton_a_non": {"fr": "Non merci", "nl": "Nee, bedankt", "en": "No thanks"},
    "a_accepte": {
        "fr": "Parfait. Je contacte la personne et je reviens vers vous dès qu'elle a répondu.",
        "nl": "Perfect. Ik contacteer de persoon en kom bij u terug zodra die geantwoord heeft.",
        "en": "Great. I'll reach out to them and get back to you as soon as they reply.",
    },
    "a_refuse": {
        "fr": "Bien noté. Qu'est-ce qui ne convenait pas ? Votre réponse m'aide à mieux chercher.",
        "nl": "Genoteerd. Wat paste er niet? Uw antwoord helpt me beter te zoeken.",
        "en": "Noted. What wasn't right? Your answer helps me search better.",
    },
    "proposition_b": {
        "fr": "Bonjour{nom} ! Une rencontre du cercle BeRing qui pourrait vous intéresser "
              "👇\n\n{carte}\n\nCe que vous y gagnez : {raison}\n\nUne question sur ce que vit cette personne ? "
              "Demandez-moi. Accepteriez-vous un "
              "échange ? Vous restez anonyme tant que vous n'avez pas dit oui. (réf. {code})",
        "nl": "Hallo{nom}! Een kennismaking uit de BeRing-kring die u kan interesseren 👇\n\n"
              "{carte}\n\nWat het u oplevert: {raison}\n\nEen vraag over waar deze persoon mee bezig is? Vraag het "
              "me. Staat u open voor een gesprek? U blijft anoniem "
              "zolang u geen ja zegt. (ref. {code})",
        "en": "Hello{nom}! An introduction from the BeRing circle that could interest "
              "you 👇\n\n{carte}\n\nWhat's in it for you: {raison}\n\nAny question about what they're facing? Ask me. "
              "Would you be open to a chat? "
              "You stay anonymous until you say yes. (ref. {code})",
    },
    "bouton_b_oui": {"fr": "Oui, avec plaisir", "nl": "Ja, graag", "en": "Yes, happy to"},
    "bouton_b_non": {"fr": "Pas cette fois", "nl": "Deze keer niet", "en": "Not this time"},
    "relance_b": {
        "fr": "Petit rappel : quelqu'un aimerait échanger avec vous (réf. {code}). Êtes-vous partant ?",
        "nl": "Kleine herinnering: iemand wil graag met u praten (ref. {code}). Doet u mee?",
        "en": "A quick reminder: someone would like to talk with you (ref. {code}). Are you in?",
    },
    "b_refuse": {
        "fr": "Bien compris, merci pour votre réponse. Puis-je vous demander pourquoi ? "
              "(facultatif — cela m'aide à mieux cibler)",
        "nl": "Begrepen, bedankt voor uw antwoord. Mag ik vragen waarom? (vrijblijvend — het "
              "helpt me beter te richten)",
        "en": "Understood, thanks for your reply. May I ask why? (optional — it helps me "
              "target better)",
    },
    "merci_raison": {
        "fr": "Merci, c'est précieux. Je le transmets avec tact.",
        "nl": "Bedankt, dat is waardevol. Ik geef het tactvol door.",
        "en": "Thank you, that's helpful. I'll pass it on tactfully.",
    },
    "presentation": {
        "fr": "Bonne nouvelle : l'échange est accepté des deux côtés 🎉\n\n{fiche}\n\n{raison}\n\n"
              "Je lui ai aussi transmis vos coordonnées. À vous de jouer !",
        "nl": "Goed nieuws: het gesprek is aan beide kanten aanvaard 🎉\n\n{fiche}\n\n{raison}\n\n"
              "Ik heb uw gegevens ook doorgegeven. Aan u!",
        "en": "Good news: both sides have agreed to connect 🎉\n\n{fiche}\n\n{raison}\n\n"
              "I've shared your details with them too. Over to you!",
    },
    "refus_b_pour_a": {
        "fr": "La personne que je vous avais proposée n'est pas disponible pour cet échange.{raison} "
              "Je continue de chercher pour vous.",
        "nl": "De persoon die ik had voorgesteld is niet beschikbaar voor dit gesprek.{raison} "
              "Ik zoek verder voor u.",
        "en": "The person I suggested isn't available for this conversation.{raison} "
              "I'll keep looking for you.",
    },
    "expiration_b_pour_a": {
        "fr": "Pas de réponse de la personne dans les temps : je comprends que ce n'est pas le "
              "bon moment pour elle. Je continue de chercher pour vous.",
        "nl": "Geen antwoord van de persoon binnen de termijn: blijkbaar is het nu geen goed "
              "moment. Ik zoek verder voor u.",
        "en": "No reply from them in time: it seems it isn't the right moment for them. "
              "I'll keep looking for you.",
    },
    "refus_admin_pour_a": {
        "fr": "Après vérification, je ne pense pas que ce soit la meilleure personne pour vous. "
              "Je continue de chercher.",
        "nl": "Na controle denk ik niet dat dit de beste persoon voor u is. Ik zoek verder.",
        "en": "On reflection, I don't think this is the best person for you. I'll keep looking.",
    },
    "pas_de_match": {
        "fr": "Je n'ai pas encore la bonne personne pour cette demande. Je préfère vous le dire "
              "franchement plutôt que de vous proposer un profil approximatif. Je la garde "
              "ouverte et je reviens vers vous dès qu'un bon profil nous rejoint.{renvoi}",
        "nl": "Ik heb nog niet de juiste persoon voor deze vraag. Ik zeg het u liever eerlijk "
              "dan u een benaderend profiel voor te stellen. Ik houd ze open en kom bij u terug "
              "zodra er een goed profiel bijkomt.{renvoi}",
        "en": "I don't have the right person for this request yet. I'd rather tell you honestly "
              "than suggest a so-so profile. I'll keep it open and come back to you as soon as a "
              "good profile joins.{renvoi}",
    },
    "pistes_annonce": {
        "fr": "Je regarde ce que le cercle peut vous apporter, je vous montre les pistes juste "
              "après.",
        "nl": "Ik bekijk wat de kring u kan bieden; ik toon u zo meteen de mogelijkheden.",
        "en": "Let me look at what the circle can offer you; I'll show you the options right "
              "after.",
    },
    "pistes": {
        "fr": "Voici les pistes que je vois dans le cercle pour vous 👇\n\n{lignes}\n\n"
              "Laquelle vous intéresse le plus ? Je vous en dirai plus sur celle-là.",
        "nl": "Dit zijn de mogelijkheden die ik in de kring voor u zie 👇\n\n{lignes}\n\n"
              "Welke interesseert u het meest? Dan vertel ik u daar meer over.",
        "en": "Here are the options I see in the circle for you 👇\n\n{lignes}\n\n"
              "Which one interests you most? I'll tell you more about it.",
    },
    "pistes_aucune": {
        "fr": "Pour bien chercher, dites-m'en un peu plus : quel type de personne vous aiderait "
              "le plus en ce moment — un client, un partenaire, un expert, un investisseur ?",
        "nl": "Om goed te zoeken, vertel me iets meer: welk soort persoon zou u nu het meest "
              "helpen — een klant, een partner, een expert, een investeerder?",
        "en": "To search well, tell me a bit more: what kind of person would help you most right "
              "now — a client, a partner, an expert, an investor?",
    },
    "lien_client": {"fr": "Un client potentiel", "nl": "Een potentiële klant",
                    "en": "A potential client"},
    "lien_partenaire": {"fr": "Un partenaire", "nl": "Een partner", "en": "A partner"},
    "lien_fournisseur": {"fr": "Un fournisseur", "nl": "Een leverancier", "en": "A supplier"},
    "lien_expert": {"fr": "Un expert", "nl": "Een expert", "en": "An expert"},
    "lien_investisseur": {"fr": "Un investisseur", "nl": "Een investeerder",
                          "en": "An investor"},
    "lien_accompagnement": {"fr": "Un programme d'accompagnement",
                            "nl": "Een begeleidingsprogramma", "en": "A support programme"},
    "lien_pair": {"fr": "Un pair", "nl": "Een collega-ondernemer", "en": "A peer"},
    # Les sources externes (services/renvois.py) : à la suite de `pas_de_match`, seules
    # (la proposition n'a pas abouti), ou avant une proposition quand cela presse.
    "renvoi": {
        "fr": "\n\nEn attendant, voici où chercher en dehors de BeRing :\n\n{lignes}",
        "nl": "\n\nIntussen kunt u ook buiten BeRing zoeken:\n\n{lignes}",
        "en": "\n\nIn the meantime, here is where to look outside BeRing:\n\n{lignes}",
    },
    "renvoi_seul": {
        "fr": "Je n'ai pas d'autre profil à vous proposer dans le cercle pour l'instant, et je "
              "garde votre demande ouverte. En attendant, voici où chercher en dehors de "
              "BeRing :\n\n{lignes}",
        "nl": "Ik heb voorlopig geen ander profiel voor u in de kring, en ik houd uw vraag open. "
              "Intussen kunt u ook buiten BeRing zoeken:\n\n{lignes}",
        "en": "I have no other profile to suggest in the circle for now, and I'm keeping your "
              "request open. In the meantime, here is where to look outside BeRing:\n\n{lignes}",
    },
    "renvoi_immediat": {
        "fr": "Pour ne pas vous faire attendre, voici déjà où vous adresser en dehors de "
              "BeRing :\n\n{lignes}",
        "nl": "Om u niet te laten wachten: hier kunt u nu al terecht, buiten BeRing:\n\n{lignes}",
        "en": "So you don't have to wait, here is where you can already turn, outside "
              "BeRing:\n\n{lignes}",
    },
    "demande_expiree": {
        "fr": "Votre demande est restée sans bon profil depuis {jours} jours : je la clos. "
              "Écrivez-moi si elle est toujours d'actualité, je relance la recherche.",
        "nl": "Uw vraag bleef {jours} dagen zonder goed profiel: ik sluit ze af. Laat het me "
              "weten als ze nog actueel is, dan zoek ik opnieuw.",
        "en": "Your request has had no good match for {jours} days, so I'm closing it. Message "
              "me if it's still relevant and I'll search again.",
    },
    "pause": {
        "fr": "C'est noté : je mets mes propositions en pause. Écrivez « reprendre » quand vous le souhaitez.",
        "nl": "Genoteerd: ik pauzeer mijn voorstellen. Schrijf « hervatten » wanneer u wilt.",
        "en": "Noted: I'm pausing my suggestions. Write \"resume\" whenever you like.",
    },
    "reprise": {
        "fr": "Avec plaisir, je reprends mes recherches pour vous.",
        "nl": "Graag, ik hervat mijn zoektocht voor u.",
        "en": "Happy to — I'm resuming my search for you.",
    },
    "suppression": {
        "fr": "Pour supprimer vos données, il suffit d'écrire à {email} : l'équipe s'en occupe "
              "et vous confirme la suppression.",
        "nl": "Om uw gegevens te laten verwijderen, mailt u naar {email}: het team regelt het "
              "en bevestigt de verwijdering.",
        "en": "To delete your data, just email {email}: the team will handle it and confirm "
              "the deletion.",
    },
    "demande_massive": {
        "fr": "Je ne fais pas de mises en relation en nombre : chaque présentation est choisie, "
              "une à la fois. Dites-moi plutôt la personne qui vous aiderait le plus en ce moment.",
        "nl": "Ik maak geen contacten in bulk: elke kennismaking is gekozen, één per keer. "
              "Vertel me liever wie u nu het meest zou helpen.",
        "en": "I don't do introductions in bulk: each one is hand-picked, one at a time. Tell "
              "me instead who would help you most right now.",
    },
    "annule_pour_b": {
        "fr": "La personne n'a finalement plus besoin de cet échange (réf. {code}). Merci pour "
              "votre disponibilité !",
        "nl": "De persoon heeft dit gesprek uiteindelijk niet meer nodig (ref. {code}). Bedankt "
              "voor uw beschikbaarheid!",
        "en": "The person no longer needs this conversation after all (ref. {code}). Thank you "
              "for being available!",
    },
    "retour_demande": {
        "fr": "Bonjour{nom} ! Il y a quelques jours, je vous ai présenté {autre}. La rencontre "
              "a-t-elle eu lieu ? Dites-le-moi en trente secondes : {lien}",
        "nl": "Hallo{nom}! Enkele dagen geleden heb ik u voorgesteld aan {autre}. Heeft de "
              "ontmoeting plaatsgevonden? Laat het me in dertig seconden weten: {lien}",
        "en": "Hello{nom}! A few days ago I introduced you to {autre}. Did the meeting take "
              "place? Tell me in thirty seconds: {lien}",
    },
    "nouvelles": {
        "fr": "Bonjour{nom} ! Quoi de neuf de votre côté cette semaine ? Des avancées, des "
              "changements, un point qui coince ?",
        "nl": "Hallo{nom}! Wat is er nieuw bij u deze week? Vooruitgang, veranderingen, iets "
              "dat vastloopt?",
        "en": "Hello{nom}! What's new on your side this week? Progress, changes, anything "
              "stuck?",
    },
    # La suggestion de la semaine : le texte de repli, et les réponses.
    "suggestion": {
        "fr": "Après ce que vous m'avez raconté, je peux lancer cette recherche dans le cercle : "
              "« {recherche} ». Je m'en occupe ?",
        "nl": "Na wat u me vertelde, kan ik in de kring deze zoektocht starten: \"{recherche}\". "
              "Zal ik dat doen?",
        "en": "Given what you told me, I can run this search in the circle: \"{recherche}\". "
              "Shall I?",
    },
    "bouton_suggestion_oui": {"fr": "Oui, cherchez", "nl": "Ja, zoek maar", "en": "Yes, search"},
    "bouton_suggestion_non": {"fr": "Pas maintenant", "nl": "Nu niet", "en": "Not now"},
    "suggestion_refusee": {
        "fr": "Bien noté. Si un autre besoin apparaît, écrivez-le-moi ici.",
        "nl": "Genoteerd. Komt er een andere vraag op, schrijf ze me hier.",
        "en": "Noted. If another need comes up, just write to me here.",
    },
    "suggestion_traitee": {
        "fr": "Cette suggestion n'est plus en attente. Dites-moi simplement qui vous cherchez.",
        "nl": "Dit voorstel staat niet meer open. Zeg me gewoon wie u zoekt.",
        "en": "That suggestion is no longer pending. Just tell me who you're looking for.",
    },
    "nouvelles_appel": {
        "fr": "Si vous préférez en parler de vive voix, je peux vous envoyer un lien pour un "
              "petit appel : demandez-le-moi.",
        "nl": "Praat u er liever over? Ik kan u een link sturen voor een kort gesprek: vraag "
              "het me gewoon.",
        "en": "If you'd rather talk it through, I can send you a link for a short call: just "
              "ask.",
    },
    "appel_invitation": {
        "fr": "Bonjour{nom} ! Un petit appel avec moi, quand cela vous arrange ? Une dizaine de "
              "minutes pour prendre de vos nouvelles et voir qui pourrait vous aider. Cliquez "
              "quand vous êtes prêt(e) (le lien est valable {jours} jours) : {lien}",
        "nl": "Hallo{nom}! Een kort gesprek met mij, wanneer het u uitkomt? Een tiental minuten "
              "om bij te praten en te zien wie u verder kan helpen. Klik wanneer u klaar bent "
              "(de link is {jours} dagen geldig): {lien}",
        "en": "Hello{nom}! A short call with me, whenever suits you? About ten minutes to catch "
              "up and see who could help you. Click when you're ready (the link is valid for "
              "{jours} days): {lien}",
    },
    # Le membre a DEMANDÉ l'appel : pas de « quand cela vous arrange ? », le lien tout de suite.
    "appel_accueil": {
        "fr": "Votre lien pour l'appel d'accueil : {lien}\n\nCliquez sur « Commencer l'appel » et "
              "autorisez le micro. Une dizaine de minutes ; le lien reste valable {jours} jours. "
              "Vous préférez écrire ? Répondez simplement ici.",
        "nl": "Uw link voor het kennismakingsgesprek: {lien}\n\nKlik op « Gesprek starten » en "
              "sta de microfoon toe. Een tiental minuten; de link blijft {jours} dagen geldig. "
              "Liever schrijven? Antwoord gewoon hier.",
        "en": "Your link for the welcome call: {lien}\n\nTap \"Start the call\" and allow the "
              "microphone. About ten minutes; the link stays valid for {jours} days. Prefer to "
              "write? Just reply here.",
    },
    "appel_lien": {
        "fr": "Voici votre lien pour l'appel : {lien}\n\nCliquez dessus quand vous êtes prêt(e), "
              "puis « Commencer l'appel » et autorisez le micro. Une dizaine de minutes ; le lien "
              "reste valable {jours} jours.",
        "nl": "Hier is uw link voor het gesprek: {lien}\n\nKlik erop wanneer u klaar bent, dan op "
              "« Gesprek starten », en sta de microfoon toe. Een tiental minuten; de link blijft "
              "{jours} dagen geldig.",
        "en": "Here is your link for the call: {lien}\n\nOpen it when you're ready, tap \"Start "
              "the call\" and allow the microphone. About ten minutes; the link stays valid for "
              "{jours} days.",
    },
    "retours_agreges": {
        "fr": "{n} rencontres via BeRing, jugées utiles ({moyenne}/5)",
        "nl": "{n} ontmoetingen via BeRing, nuttig bevonden ({moyenne}/5)",
        "en": "{n} meetings through BeRing, rated useful ({moyenne}/5)",
    },
    "premier_mot_site": {
        "fr": "Bonjour BeRing !",
        "nl": "Hallo BeRing!",
        "en": "Hello BeRing!",
    },
    # Les MODÈLES Meta : leur texte EXACT, tel qu'il est soumis à Meta
    # (docs/WHATSAPP.md) et tel que le membre le lit. Il est rangé dans le fil
    # comme corps du message : jamais un libellé interne. {prenom} = {{1}}.
    "modele_accueil": {
        "fr": "Bonjour {prenom} 👋 Bienvenue chez BeRing !\n\n"
              "BeRing met en relation des dirigeants, des entrepreneurs et des personnes "
              "d'expérience en Belgique. Dites-moi ce que vous cherchez (un client, un "
              "investisseur, un expert, un associé…) ou ce que vous aimeriez partager, et je "
              "trouve dans le cercle la bonne personne. Et quand je repère quelqu'un de "
              "pertinent pour vous, je viens vers vous de moi-même. Personne n'est présenté "
              "sans l'accord des deux.\n\n"
              "Tout se passe ici, sur WhatsApp, et par de courts appels avec moi.\n\n"
              "👉 Pour activer votre accès, répondez simplement à ce message.",
        "nl": "Hallo {prenom} 👋 Welkom bij BeRing!\n\n"
              "BeRing brengt bedrijfsleiders, ondernemers en mensen met ervaring in België met "
              "elkaar in contact. Vertel me wat u zoekt (een klant, een investeerder, een "
              "expert, een vennoot…) of wat u graag wilt delen, en ik vind in de kring de "
              "juiste persoon. En als ik iemand zie die relevant is voor u, kom ik zelf naar u "
              "toe. Niemand wordt voorgesteld zonder het akkoord van beiden.\n\n"
              "Alles verloopt hier, via WhatsApp, en via korte gesprekken met mij.\n\n"
              "👉 Antwoord gewoon op dit bericht om uw toegang te activeren.",
        "en": "Hello {prenom} 👋 Welcome to BeRing!\n\n"
              "BeRing connects business leaders, entrepreneurs and people with experience in "
              "Belgium. Tell me what you're looking for (a client, an investor, an expert, a "
              "partner…) or what you'd like to share, and I'll find the right person in the "
              "circle. And when I spot someone relevant to you, I'll come to you myself. Nobody "
              "is introduced without both people's agreement.\n\n"
              "Everything happens here, on WhatsApp, and in short calls with me.\n\n"
              "👉 To activate your access, simply reply to this message.",
    },
    "modele_nouvelles": {
        "fr": "J'ai du nouveau pour vous sur BeRing. Répondez à ce message pour le recevoir.",
        "nl": "Ik heb nieuws voor u op BeRing. Antwoord op dit bericht om het te ontvangen.",
        "en": "I have news for you on BeRing. Reply to this message to receive it.",
    },
    "acces_active": {
        "fr": "Votre accès est activé, bienvenue ! Le plus simple pour faire connaissance : un "
              "court appel avec moi. Je vous envoie le lien.",
        "nl": "Uw toegang is geactiveerd, welkom! Om kennis te maken is een kort gesprek met mij "
              "het eenvoudigst. Ik stuur u de link.",
        "en": "Your access is activated, welcome! The easiest way to get to know each other is a "
              "short call with me. I'm sending you the link.",
    },
    "bienvenue": {
        "fr": "Merci ! Pour bien vous connaître : que faites-vous, ou qu'avez-vous fait "
              "jusqu'ici ?",
        "nl": "Bedankt! Om u goed te leren kennen: wat doet u, of wat hebt u tot nu toe "
              "gedaan?",
        "en": "Thank you! To get to know you: what do you do, or what have you done so "
              "far?",
    },
    "q_role": {
        "fr": "Parlez-moi de vous : que faites-vous, ou qu'avez-vous fait jusqu'ici ?",
        "nl": "Vertel eens over uzelf: wat doet u, of wat hebt u tot nu toe gedaan?",
        "en": "Tell me about yourself: what do you do, or what have you done so far?",
    },
    "q_sector": {
        "fr": "Quel secteur connaissez-vous le mieux ?",
        "nl": "Welke sector kent u het best?",
        "en": "Which sector do you know best?",
    },
    "q_region": {
        "fr": "Où êtes-vous basé : Bruxelles, Wallonie, Flandre ?",
        "nl": "Waar bent u gevestigd: Brussel, Vlaanderen, Wallonië?",
        "en": "Where are you based: Brussels, Flanders, Wallonia?",
    },
    "q_projects": {
        "fr": "Qu'est-ce qui vous occupe en ce moment : un projet, une envie, un défi ?",
        "nl": "Waar bent u momenteel mee bezig: een project, een idee, een uitdaging?",
        "en": "What's keeping you busy right now: a project, an idea, a challenge?",
    },
    "q_needs": {
        "fr": "Et qui aimeriez-vous rencontrer : quelqu'un qui vous aide à avancer, ou "
              "quelqu'un à qui vous seriez utile ?",
        "nl": "En wie zou u graag ontmoeten: iemand die u vooruithelpt, of iemand voor wie u "
              "iets kunt betekenen?",
        "en": "And who would you like to meet: someone who helps you move forward, or someone "
              "you could help?",
    },
    "q_offers": {
        "fr": "Et vous, qu'aimeriez-vous apporter aux autres membres : une expertise, un "
              "réseau, une expérience ?",
        "nl": "En wat zou u zelf aan andere leden kunnen bieden: expertise, een netwerk, "
              "ervaring?",
        "en": "And what could you offer other members: expertise, a network, experience?",
    },
    "recherche_lancee": {
        "fr": "Bien noté. Je regarde qui, dans le cercle, pourrait vous aider, et je reviens "
              "vers vous ici.",
        "nl": "Genoteerd. Ik bekijk wie in de kring u kan helpen en kom hier bij u terug.",
        "en": "Noted. I'll look at who in the circle could help and get back to you here.",
    },
    "demande_annulee": {
        "fr": "C'est noté, j'arrête cette recherche.",
        "nl": "Genoteerd, ik stop deze zoektocht.",
        "en": "Noted, I'm stopping this search.",
    },
    "trop_de_demandes": {
        "fr": "Vous avez déjà trois demandes en cours : je me concentre sur elles. Dites-moi "
              "si l'une d'elles n'est plus d'actualité.",
        "nl": "U hebt al drie lopende vragen: ik concentreer me daarop. Laat het me weten als "
              "er een niet meer actueel is.",
        "en": "You already have three requests in progress, so I'm focusing on those. Let me "
              "know if one is no longer relevant.",
    },
    "merci_raison_a": {
        "fr": "Merci, j'en tiens compte pour la suite de ma recherche.",
        "nl": "Bedankt, ik houd er rekening mee bij het verder zoeken.",
        "en": "Thank you, I'll take that into account as I keep looking.",
    },
    "deja_traite": {
        "fr": "Cette proposition n'attend plus de réponse (réf. {code}).",
        "nl": "Dit voorstel wacht niet meer op een antwoord (ref. {code}).",
        "en": "This proposal no longer needs an answer (ref. {code}).",
    },
    "attente_equipe": {
        "fr": "Votre accord est bien noté (réf. {code}) : l'équipe vérifie la proposition, "
              "puis je contacte la personne.",
        "nl": "Uw akkoord is genoteerd (ref. {code}): het team controleert het voorstel, "
              "daarna contacteer ik de persoon.",
        "en": "Your agreement is noted (ref. {code}): the team is checking the proposal, then "
              "I'll reach out to the person.",
    },
    "pas_plus": {
        "fr": "Je ne peux pas en dire plus tant que vous n'avez pas tous les deux accepté "
              "l'échange.",
        "nl": "Meer kan ik niet zeggen zolang u allebei het gesprek niet aanvaard hebt.",
        "en": "I can't say more until you've both agreed to connect.",
    },
    "suppression_equipe": {
        "fr": "C'est noté : l'équipe vous recontacte pour supprimer vos données.",
        "nl": "Genoteerd: het team neemt contact met u op om uw gegevens te verwijderen.",
        "en": "Noted: the team will contact you to delete your data.",
    },
    "indisponible": {
        "fr": "Merci pour votre message. Je reviens vers vous très vite ici.",
        "nl": "Bedankt voor uw bericht. Ik kom hier heel snel bij u terug.",
        "en": "Thank you for your message. I'll get back to you here very soon.",
    },
    "repli": {
        "fr": "Merci, c'est bien noté.", "nl": "Bedankt, goed genoteerd.", "en": "Thanks, noted.",
    },
    "non_lisible": {
        "fr": "Je ne lis encore que les messages écrits. Pouvez-vous me l'écrire ?",
        "nl": "Ik lees voorlopig alleen geschreven berichten. Kunt u het mij schrijven?",
        "en": "For now I can only read written messages. Could you type it for me?",
    },
}

# Les libellés du résumé de profil et de la fiche.
CHAMPS: dict[str, dict[str, str]] = {
    "role": {"fr": "Rôle", "nl": "Rol", "en": "Role"},
    "situation": {"fr": "Situation", "nl": "Situatie", "en": "Situation"},
    "entreprise": {"fr": "Entreprise", "nl": "Bedrijf", "en": "Company"},
    "secteur": {"fr": "Secteur", "nl": "Sector", "en": "Sector"},
    "taille": {"fr": "Taille", "nl": "Grootte", "en": "Size"},
    "region": {"fr": "Région", "nl": "Regio", "en": "Region"},
    "stade": {"fr": "Stade", "nl": "Fase", "en": "Stage"},
    "projets": {"fr": "En ce moment", "nl": "Op dit moment", "en": "Right now"},
    "besoins": {"fr": "Ce que vous cherchez", "nl": "Wat u zoekt", "en": "What you're looking for"},
    "apports": {"fr": "Ce que vous pouvez apporter", "nl": "Wat u kunt bijdragen", "en": "What you can offer"},
    "langues": {"fr": "Langues", "nl": "Talen", "en": "Languages"},
    "apporte": {"fr": "Peut apporter", "nl": "Kan bijdragen", "en": "Can offer"},
    "cherche": {"fr": "Cherche", "nl": "Zoekt", "en": "Looking for"},
}


def t(cle: str, langue: str | None, **valeurs: str) -> str:
    """Le texte `cle` dans la langue du membre (français à défaut), complété."""
    textes = TEXTES[cle]
    modele = textes.get(langue or "fr") or textes["fr"]
    return modele.format(**valeurs) if valeurs else modele


def champ(cle: str, langue: str | None) -> str:
    return CHAMPS[cle].get(langue or "fr") or CHAMPS[cle]["fr"]
