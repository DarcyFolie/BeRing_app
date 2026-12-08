/*
 * Les traductions du site. Le FRANÇAIS est la source : il est écrit dans le
 * HTML, et chaque nœud traduit porte une clé (`data-t`, `data-t-html`
 * ou `data-t-aria`). Ici, la même clé en néerlandais et en
 * anglais. Changer une phrase française = changer aussi ses deux traductions
 * (`tests/test_site.py` vérifie que chaque clé existe dans chaque langue).
 *
 * `MSG` : les phrases que seul le JavaScript affiche (erreurs, remerciement),
 * dans les trois langues. `BERING_FILM` : le script du film d'ouverture.
 */
window.BERING_I18N = {
  nl: {
    "meta.titre": "BeRing — De kring van ondernemers in België",
    "nav.passer": "Naar het formulier",
    "nav.comment": "Hoe het werkt",
    "nav.regles": "Onze regels",
    "nav.faq": "Vragen",
    "nav.langue": "Taal",
    "nav.rejoindre": "Aansluiten",

    "hero.kicker": "De kring van ondernemers in België",
    "hero.titre": "U zoekt iemand.<br>Ik ken <span class=\"script\">iemand.</span>",
    "hero.sous": "BeRing is een superconnector: een AI waarmee u praat via WhatsApp, die u leert kennen en u voorstelt aan de ondernemers, experts en investeerders die u echt kunnen helpen. Altijd met het akkoord van beiden.",
    "hero.cta": "Sluit u aan bij de kring",
    "hero.voir": "Zo werkt het",
    "hero.meta": "Gratis · Via WhatsApp · Français, Nederlands, English",
    "hero.suite": "Verder lezen",

    "film.enligne": "online",
    "film.message": "Bericht",
    "film.etape1": "U vraagt",
    "film.etape2": "BeRing zoekt",
    "film.etape3": "Beiden zeggen ja",
    "film.alt": "Demonstratie: een ondernemer zoekt via WhatsApp een deeltijdse CFO; BeRing stelt haar een anoniem profiel voor; ze aanvaardt; de CFO krijgt op haar beurt een anoniem overzicht en aanvaardt; BeRing stelt hen aan elkaar voor.",

    "comment.label": "Hoe het werkt",
    "comment.titre": "Een gesprek, geen adresboek.",
    "comment.e1.titre": "U praat met mij",
    "comment.e1.texte": "Via WhatsApp, zoals met iemand die iedereen kent: wat u doet, waar u op vastloopt, wie u zou helpen.",
    "comment.e2.titre": "Ik zoek in de kring",
    "comment.e2.texte": "Ik kijk wie u echt kan helpen, en of het gesprek ook de moeite waard is voor de ander. Niemand die past? Dan zeg ik het eerlijk.",
    "comment.e3.titre": "Beiden zeggen ja, ik stel u voor",
    "comment.e3.texte": "Ieder ziet de ander eerst anoniem. Namen en nummers worden pas uitgewisseld na het ja van beiden.",
    "comment.proactif": "En zonder dat u iets vraagt: als ik iemand zie die duidelijk bij u past, stel ik het u voor.",

    "regles.label": "Onze regels",
    "regles.titre": "Zeldzaam, maar raak.",
    "regles.r1.titre": "Hoogstens één kennismaking om de drie dagen.",
    "regles.r1.texte": "U wordt niet voortdurend aangesproken: elk voorstel telt.",
    "regles.r2.titre": "Niemand wordt genoemd vóór het dubbele ja.",
    "regles.r2.texte": "Geen naam, geen bedrijf, geen nummer zolang u allebei niet akkoord bent.",
    "regles.r3.titre": "Geen goed profiel, geen voorstel.",
    "regles.r3.texte": "Ik zeg u liever dat ik niemand heb, dan u aan zomaar iemand voor te stellen.",
    "regles.r4.titre": "Uw gegevens blijven in Europa.",
    "regles.r4.texte": "Opgeslagen in Zwitserland, geanalyseerd in de Europese Unie. Nooit doorverkocht, nooit gebruikt voor prospectie.",

    "qui.label": "Voor wie",
    "qui.titre": "Voor ondernemers, en voor wie hen helpt.",
    "qui.c1.titre": "Oprichters en kmo-leiders",
    "qui.c1.texte": "Een investeerder, een eerste klant, een vennoot, een expert: zeg wat u nodig hebt.",
    "qui.c2.titre": "Investeerders en ervaren leiders",
    "qui.c2.texte": "U zoekt evenveel als u brengt: projecten, partners, talent.",
    "qui.c3.titre": "Experts, mentors, adviseurs",
    "qui.c3.texte": "U hebt ervaring door te geven. Ik spreek u enkel aan voor wat echt telt.",

    "rej.label": "Aansluiten",
    "rej.titre": "Stap in de kring.",
    "rej.texte": "Laat uw gegevens achter: we zien elkaar op WhatsApp, in uw taal. Het is gratis, en u kunt pauzeren wanneer u wilt.",

    "form.prenom": "Voornaam",
    "form.nom": "Naam",
    "form.email": "E-mail",
    "form.tel": "Telefoon (WhatsApp)",
    "form.langue": "Uw taal",
    "form.accords": "Uw toestemming",
    "form.a1": "Ik ga ermee akkoord dat BeRing mij via WhatsApp contacteert.",
    "form.a2": "Ik ga ermee akkoord dat BeRing mijn profiel en onze gesprekken bewaart, berichten en gesprekken inbegrepen (opgenomen en uitgeschreven), om mij te begeleiden.",
    "form.a3": "Ik ga ermee akkoord dat anonieme informatie over mij aan andere leden wordt getoond wanneer BeRing een contact zoekt. Mijn identiteit wordt pas onthuld na mijn akkoord.",
    "form.a4": "Ik ga ermee akkoord dat mijn feedback na een ontmoeting geaggregeerd wordt gebruikt, zonder ooit geciteerd te worden.",
    "form.detail": "Alles staat in ons",
    "form.politique": "privacybeleid",
    "form.envoyer": "Sluit u aan bij de kring",

    "merci.label": "Genoteerd",
    "merci.lien": "Stuur om te beginnen een eerste bericht naar BeRing op WhatsApp.",
    "merci.sans": "BeRing stuurt u heel snel een bericht op WhatsApp.",
    "merci.ouvrir": "WhatsApp openen",

    "faq.label": "Vragen",
    "faq.titre": "Wat men ons vraagt.",
    "faq.q1": "Wat kost het?",
    "faq.r1": "Niets: BeRing is gratis voor zijn leden tijdens de lancering.",
    "faq.q2": "Waarom WhatsApp?",
    "faq.r2": "Omdat u er al bent. Geen app om te installeren, geen account om aan te maken, geen wachtwoord.",
    "faq.q3": "Wie ziet mijn gegevens?",
    "faq.r3": "Vóór een kennismaking ziet de ander enkel een anoniem overzicht. Uw naam en nummer worden pas doorgegeven na uw ja en het zijne. Het team van BeRing kan uw profiel lezen, om de voorstellen na te kijken.",
    "faq.q4": "Hoeveel kennismakingen zal ik krijgen?",
    "faq.r4": "Hoogstens één om de drie dagen, vaak minder: ik stel enkel voor wat echt de moeite waard is, voor u en voor de ander.",
    "faq.q5": "In welke talen?",
    "faq.r5": "Frans, Nederlands en Engels. Ik antwoord in de uwe.",
    "faq.q6": "Hoe pauzeer ik, of stap ik uit?",
    "faq.r6": "Schrijf « pauze » aan BeRing: u krijgt geen voorstellen meer. Wilt u uw gegevens laten wissen, zeg het hem: het team regelt het.",

    "pied.belgique": "Gemaakt in België.",
    "pied.confidentialite": "Privacy"
  },

  en: {
    "meta.titre": "BeRing — The circle of business leaders in Belgium",
    "nav.passer": "Skip to the form",
    "nav.comment": "How it works",
    "nav.regles": "Our rules",
    "nav.faq": "Questions",
    "nav.langue": "Language",
    "nav.rejoindre": "Join",

    "hero.kicker": "The circle of business leaders in Belgium",
    "hero.titre": "You're looking for someone.<br>I know <span class=\"script\">someone.</span>",
    "hero.sous": "BeRing is a superconnector: an AI you talk to on WhatsApp, which gets to know you and introduces you to the founders, experts and investors who can really help. Always with both sides' consent.",
    "hero.cta": "Join the circle",
    "hero.voir": "See how it works",
    "hero.meta": "Free · On WhatsApp · Français, Nederlands, English",
    "hero.suite": "Read on",

    "film.enligne": "online",
    "film.message": "Message",
    "film.etape1": "You ask",
    "film.etape2": "BeRing searches",
    "film.etape3": "Both say yes",
    "film.alt": "Demonstration: a founder asks for a part-time CFO on WhatsApp; BeRing suggests an anonymous profile; she accepts; the CFO in turn sees an anonymous preview and accepts; BeRing introduces them to each other.",

    "comment.label": "How it works",
    "comment.titre": "A conversation, not a directory.",
    "comment.e1.titre": "You talk to me",
    "comment.e1.texte": "On WhatsApp, the way you'd talk to someone who knows everyone: what you do, what's holding you back, who would help.",
    "comment.e2.titre": "I search the circle",
    "comment.e2.texte": "I look for who can really help you, and whether the conversation is worth it for them too. Nobody relevant? I'll tell you straight.",
    "comment.e3.titre": "You both say yes, I introduce you",
    "comment.e3.texte": "Each of you first sees the other anonymously. Names and numbers are only shared once you both say yes.",
    "comment.proactif": "And without you asking: when I spot someone who's an obvious fit for you, I'll suggest them.",

    "regles.label": "Our rules",
    "regles.titre": "Rare, but right.",
    "regles.r1.titre": "One introduction every three days, at most.",
    "regles.r1.texte": "You're not asked all the time: every suggestion counts.",
    "regles.r2.titre": "Nobody is named before the double yes.",
    "regles.r2.texte": "No name, no company, no number until both of you have agreed.",
    "regles.r3.titre": "No good match, no suggestion.",
    "regles.r3.texte": "I'd rather tell you I have nobody than introduce you to just anyone.",
    "regles.r4.titre": "Your data stays in Europe.",
    "regles.r4.texte": "Stored in Switzerland, analysed in the European Union. Never sold, never used for prospecting.",

    "qui.label": "Who it's for",
    "qui.titre": "For business leaders, and for those who help them.",
    "qui.c1.titre": "Founders and SME leaders",
    "qui.c1.texte": "An investor, a first customer, a partner, an expert: say what you need.",
    "qui.c2.titre": "Investors and seasoned executives",
    "qui.c2.texte": "You look as much as you give: projects, partners, talent.",
    "qui.c3.titre": "Experts, mentors, advisers",
    "qui.c3.texte": "You have experience to pass on. I only reach out for what really matters.",

    "rej.label": "Join",
    "rej.titre": "Step into the circle.",
    "rej.texte": "Leave your details: we'll meet on WhatsApp, in your language. It's free, and you can pause whenever you like.",

    "form.prenom": "First name",
    "form.nom": "Last name",
    "form.email": "Email",
    "form.tel": "Phone (WhatsApp)",
    "form.langue": "Your language",
    "form.accords": "Your consent",
    "form.a1": "I agree that BeRing may contact me on WhatsApp.",
    "form.a2": "I agree that BeRing keeps my profile and our conversations, messages and calls included (recorded and transcribed), to help me.",
    "form.a3": "I agree that anonymous information about me may be shown to other members when BeRing looks for an introduction. My identity is only revealed after I agree.",
    "form.a4": "I agree that my feedback after a meeting may be used in aggregate, never quoted.",
    "form.detail": "The details are in our",
    "form.politique": "privacy policy",
    "form.envoyer": "Join the circle",

    "merci.label": "Noted",
    "merci.lien": "To get started, send BeRing a first message on WhatsApp.",
    "merci.sans": "BeRing will message you on WhatsApp very soon.",
    "merci.ouvrir": "Open WhatsApp",

    "faq.label": "Questions",
    "faq.titre": "What people ask us.",
    "faq.q1": "How much does it cost?",
    "faq.r1": "Nothing: BeRing is free for its members during its launch.",
    "faq.q2": "Why WhatsApp?",
    "faq.r2": "Because you're already there. No app to install, no account to create, no password.",
    "faq.q3": "Who sees my information?",
    "faq.r3": "Before an introduction, the other person only sees an anonymous preview. Your name and number are only shared after your yes and theirs. The BeRing team can read your profile, to check suggestions.",
    "faq.q4": "How many introductions will I get?",
    "faq.r4": "One every three days at most, often fewer: I only suggest what's really worth it, for you and for the other person.",
    "faq.q5": "In which languages?",
    "faq.r5": "French, Dutch and English. I reply in yours.",
    "faq.q6": "How do I pause, or leave?",
    "faq.r6": "Write \"pause\" to BeRing: you'll stop receiving suggestions. To erase your data, just tell it: the team takes care of it.",

    "pied.belgique": "Made in Belgium.",
    "pied.confidentialite": "Privacy"
  }
};

/* Les phrases du JavaScript, dans les trois langues. */
window.BERING_MSG = {
  fr: {
    "envoi": "Un instant…",
    "prenom": "Votre prénom, s'il vous plaît.",
    "email": "Cette adresse e-mail ne semble pas valide.",
    "tel": "Ce numéro ne semble pas valide : indiquez-le avec l'indicatif, par exemple +32 470 12 34 56.",
    "accords": "Les quatre accords sont nécessaires pour que BeRing puisse vous accompagner.",
    "plafond": "Trop d'essais depuis cette connexion. Réessayez dans une heure.",
    "reseau": "Impossible de joindre BeRing pour l'instant. Réessayez dans un moment.",
    "serveur": "Quelque chose n'a pas fonctionné. Vérifiez vos informations et réessayez.",
    "merci": "Bienvenue, {prenom}."
  },
  nl: {
    "envoi": "Even geduld…",
    "prenom": "Uw voornaam, alstublieft.",
    "email": "Dit e-mailadres lijkt niet geldig.",
    "tel": "Dit nummer lijkt niet geldig: vermeld het met landcode, bijvoorbeeld +32 470 12 34 56.",
    "accords": "De vier toestemmingen zijn nodig opdat BeRing u kan begeleiden.",
    "plafond": "Te veel pogingen vanaf deze verbinding. Probeer het over een uur opnieuw.",
    "reseau": "BeRing is op dit moment niet bereikbaar. Probeer het straks opnieuw.",
    "serveur": "Er ging iets mis. Controleer uw gegevens en probeer opnieuw.",
    "merci": "Welkom, {prenom}."
  },
  en: {
    "envoi": "One moment…",
    "prenom": "Your first name, please.",
    "email": "This email address doesn't look valid.",
    "tel": "This number doesn't look valid: include the country code, for example +32 470 12 34 56.",
    "accords": "All four consents are needed for BeRing to help you.",
    "plafond": "Too many attempts from this connection. Please try again in an hour.",
    "reseau": "BeRing can't be reached right now. Please try again in a moment.",
    "serveur": "Something went wrong. Check your details and try again.",
    "merci": "Welcome, {prenom}."
  }
};

/*
 * Le film d'ouverture : une demande, une proposition anonyme, le double oui.
 * Les messages de BeRing reprennent ses vrais textes (`bering/textes.py` :
 * recherche_lancee, proposition_a, a_accepte, proposition_b, presentation),
 * raccourcis pour tenir dans un téléphone. Les personnes sont fictives.
 */
window.BERING_FILM = {
  fr: {
    "accueil_a": "Bonjour Camille 👋 Qui aimeriez-vous rencontrer en ce moment ?",
    "hier": "Hier",
    "accueil_b": "Merci Sophie, votre profil est à jour. Je vous écris dès que quelqu'un du cercle pourrait profiter de votre expérience.",
    "demande": "Je cherche un CFO à temps partiel pour préparer notre levée seed.",
    "recherche": "Bien noté. Je regarde qui, dans le cercle, pourrait vous aider, et je reviens vers vous ici.",
    "lendemain": "Le lendemain",
    "proposition_a": "J'ai peut-être quelqu'un pour vous 👇\n• Une CFO indépendante, spécialiste des levées seed\n• Finance et assurance · Wallonie\n\nPourquoi : elle a mené plusieurs levées seed de startups belges.\n\nSouhaitez-vous que je vous présente ?",
    "a_oui": "Oui, présentez-nous",
    "a_non": "Non merci",
    "a_accepte": "Parfait. Je contacte la personne et je reviens vers vous dès qu'elle a répondu.",
    "proposition_b": "Bonjour Sophie ! Quelqu'un du cercle BeRing pourrait vraiment profiter de votre expérience 👇\n• Une fondatrice SaaS qui prépare sa levée seed\n• Tech et logiciel · Bruxelles\n\nAccepteriez-vous un échange ? Vous restez anonyme tant que vous n'avez pas dit oui.",
    "b_oui": "Oui, avec plaisir",
    "b_non": "Pas cette fois",
    "presentation": "Bonne nouvelle : l'échange est accepté des deux côtés 🎉",
    "contact_b": "CFO à temps partiel",
    "contact_a": "Fondatrice, SaaS B2B",
    "fin": "Deux oui. Une rencontre."
  },
  nl: {
    "accueil_a": "Hallo Camille 👋 Wie zou u op dit moment graag ontmoeten?",
    "hier": "Gisteren",
    "accueil_b": "Bedankt Sophie, uw profiel is bijgewerkt. Ik stuur u een bericht zodra iemand uit de kring baat heeft bij uw ervaring.",
    "demande": "Ik zoek een deeltijdse CFO om onze seed-ronde voor te bereiden.",
    "recherche": "Genoteerd. Ik bekijk wie in de kring u kan helpen en kom hier bij u terug.",
    "lendemain": "De volgende dag",
    "proposition_a": "Ik heb misschien iemand voor u 👇\n• Een onafhankelijke CFO, gespecialiseerd in seed-rondes\n• Financiën en verzekeringen · Wallonië\n\nWaarom: ze begeleidde al meerdere seed-rondes van Belgische startups.\n\nWilt u dat ik u voorstel?",
    "a_oui": "Ja, stel ons voor",
    "a_non": "Nee, bedankt",
    "a_accepte": "Perfect. Ik contacteer de persoon en kom bij u terug zodra die geantwoord heeft.",
    "proposition_b": "Hallo Sophie! Iemand uit de BeRing-kring zou veel hebben aan uw ervaring 👇\n• Een SaaS-oprichtster die haar seed-ronde voorbereidt\n• Tech en software · Brussel\n\nStaat u open voor een gesprek? U blijft anoniem zolang u geen ja zegt.",
    "b_oui": "Ja, graag",
    "b_non": "Deze keer niet",
    "presentation": "Goed nieuws: het gesprek is aan beide kanten aanvaard 🎉",
    "contact_b": "Deeltijdse CFO",
    "contact_a": "Oprichtster, B2B-SaaS",
    "fin": "Twee keer ja. Eén ontmoeting."
  },
  en: {
    "accueil_a": "Hello Camille 👋 Who would you like to meet right now?",
    "hier": "Yesterday",
    "accueil_b": "Thank you Sophie, your profile is up to date. I'll message you as soon as someone in the circle could benefit from your experience.",
    "demande": "I'm looking for a part-time CFO to prepare our seed round.",
    "recherche": "Noted. I'll look at who in the circle could help and get back to you here.",
    "lendemain": "The next day",
    "proposition_a": "I may have someone for you 👇\n• An independent CFO who specialises in seed rounds\n• Finance and insurance · Wallonia\n\nWhy: she has led several seed rounds for Belgian startups.\n\nWould you like me to introduce you?",
    "a_oui": "Yes, introduce us",
    "a_non": "No thanks",
    "a_accepte": "Great. I'll reach out to them and get back to you as soon as they reply.",
    "proposition_b": "Hello Sophie! Someone in the BeRing circle could really benefit from your experience 👇\n• A SaaS founder preparing her seed round\n• Tech and software · Brussels\n\nWould you be open to a conversation? You stay anonymous until you say yes.",
    "b_oui": "Yes, happy to",
    "b_non": "Not this time",
    "presentation": "Good news: both sides have agreed to connect 🎉",
    "contact_b": "Part-time CFO",
    "contact_a": "Founder, B2B SaaS",
    "fin": "Two yeses. One meeting."
  }
};
