# Feuille de route

Reprend le plan de la spécification (§ 11) et dit, pour chaque phase, ce qu'elle construit sur
le socle et ce qu'elle doit trancher avant de commencer.

## Phase 0 — Socle ✅ (8 déc. 2026, en local)

Un message envoyé et reçu : webhook signé, rangement idempotent, file de tâches, tour,
réponse rédigée (Claude) ou texte fixe, statuts de livraison suivis. Chiffrement au repos,
garde de résidence UE, comptage des appels, simulateur, 100+ tests, déploiement préparé.

**Reste pour la clore avec Meta** : l'aller-retour avec le numéro de test (`docs/WHATSAPP.md`,
liste à cocher), ce qui demande une adresse HTTPS publique → le déploiement sur le VPS.

## Phase 1 — Conversation de bout en bout en texte ✅ (8 déc. 2026, en local)

- **Orchestrateur** (`services/orchestrateur.py`) : l'accord et les boutons sans modèle ;
  analyse de chaque tour par Gemini (JSON contraint : 16 intentions, faits, demande, réponse à
  une proposition) ; les actions décidées par le code ; réponse rédigée par Claude.
- **Profil** (`member_profiles`) : sources `ia` < `membre` < `admin` ; un fait déclaré s'écrit,
  une déduction s'ajoute, une correction remplace ; le résumé est montré au membre pour
  confirmation. Accueil EN TEXTE : quatre questions (rôle, secteur, région, apports), une par
  tour, jamais deux fois — c'est l'alternative en texte à l'appel d'onboarding (§ 12.7).
- **Consentements** : les quatre accords donnés d'un clic, horodatés et versionnés ; rien ne se
  retient avant l'accord (sauf le message, pour y répondre ensuite).
- **Commandes admin** sur WhatsApp (`services/admin.py`, sans modèle, journalisées).
- **Reste** : résumés de conversation par membre (aujourd'hui : profil + situation + derniers
  échanges) ; `POST /inscription` depuis le formulaire du site.

## Phase 2 — Première vraie mise en relation ✅ (8 déc. 2026, en local)

- `requests`, `matches`, `admin_actions`, `app_settings` ; vecteurs `gemini-embedding-001`
  (Vertex UE, 768 dimensions) pour les apports, les besoins et chaque demande.
- Matching : filtres stricts → vecteurs → classement par Claude sur fiches anonymes → seuil 70.
- Double opt-in avec présentation anonymisée dans les deux sens, validation de l'équipe
  activable (`validation on|off`), refus avec raison relayée avec tact, recherche relancée.
- La **pseudonymisation** de Bhoa n'est pas reprise : le classement ne reçoit aucun nom ni
  aucune entreprise, et une garde d'anonymat écarte tout texte qui en contiendrait.
- **Tranché par défaut** (réglable dans `.env`, à confirmer) : B voit A anonymement ; B a 72 h,
  relancé à 36 h ; A a 7 jours ; une demande reste ouverte 42 jours ; une sollicitation par
  membre tous les 3 jours au plus (§ 12.3, 12.4).
- **Reste** : faire tourner le banc LIVE (`tests/bench_prompts.py`) sur Vertex, et la preuve
  avec un vrai numéro Meta (phase 0).

## Phase 3 — Onboarding vocal

- WhatsApp Calling API (appel lancé par le membre) → pont WebRTC → modèle vocal temps réel
  en UE (Gemini Live sur Vertex ; reprendre `residence.ligne_live` et `coulisses` de Bhoa).
- Transcription → extraction structurée → profil ; première recherche en direct.
- FR, NL, EN. À trancher : durée (§ 12.1), conservation des enregistrements.

## Phase 4 — Le système tourne seul

Le planificateur est la file existante avec des dates (`file.ajouter(..., delai=…)`). Déjà
là depuis la phase 2 : relances et expirations de l'opt-in, expiration des demandes, plafond
d'une sollicitation tous les 3 jours. Reste : feedback après la rencontre (lien à jeton),
propositions proactives, plafond par expert.

## Phase 5 — Prêt pour les premiers membres

Appel hebdomadaire (proposé, jamais imposé), site vitrine final et vidéo (dépôt séparé),
sauvegardes sur minuteur et restauration éprouvée, politique de confidentialité (mentionner
Meta comme canal).
