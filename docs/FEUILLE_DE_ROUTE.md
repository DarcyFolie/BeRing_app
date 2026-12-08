# Feuille de route

Reprend le plan de la spécification (§ 11) et dit, pour chaque phase, ce qu'elle construit sur
le socle et ce qu'elle doit trancher avant de commencer.

## Phase 0 — Socle ✅ (8 déc. 2026, en local)

Un message envoyé et reçu : webhook signé, rangement idempotent, file de tâches, tour,
réponse rédigée (Claude) ou texte fixe, statuts de livraison suivis. Chiffrement au repos,
garde de résidence UE, comptage des appels, simulateur, 100+ tests, déploiement préparé.

**Reste pour la clore avec Meta** : l'aller-retour avec le numéro de test (`docs/WHATSAPP.md`,
liste à cocher), ce qui demande une adresse HTTPS publique → le déploiement sur le VPS.

## Phase 1 — Conversation de bout en bout en texte

- **Orchestrateur** : classe chaque tour (rôle `fast`, sortie JSON contrainte) — accueil,
  information de profil, demande, question, correction, commande admin, hors sujet — puis
  choisit l'action. Remplace `tour._rediger`.
- **Profil** : table `member_profiles` (résumé, besoins, apports, entreprise, rôle, secteur,
  taille, région, stade) ; un fait DÉCLARÉ s'écrit directement, une interprétation se propose
  au membre (règle de Bhoa) ; jamais d'écrasement d'un champ corrigé à la main.
- **Mémoire** : résumés de conversation par membre (version réduite de la mémoire
  hiérarchique de Bhoa) ; le prompt reçoit le profil + le résumé + les derniers messages.
- **Consentements à l'accueil** : les trois accords de la spec, horodatés et versionnés
  (`consents` existe déjà).
- **Commandes admin** par WhatsApp (numéros `ADMIN_PHONES`, drapeau `is_admin` déjà tenu).
- **Formulaire du site** → `POST /inscription` → membre `prospect` + accord → modèle
  `bienvenue_inscription`.
- À trancher : alternative en texte à l'appel d'onboarding (spec § 12.7).

## Phase 2 — Première vraie mise en relation

- `requests`, `matches`, `admin_actions` (modèle de la spec § 7.6).
- Embeddings des profils (pgvector est activé ; choisir un modèle d'embedding en UE).
- Matching : filtres → recherche sémantique → classement et raison par le modèle.
- Double opt-in avec présentation **anonymisée** ; validation admin activable.
- **Pseudonymisation** des tiers dans les prompts (reprendre `confidentialite/` de Bhoa).
- À trancher : délai de réponse de B, B voit-il A anonymement (§ 12.3, 12.4).

## Phase 3 — Onboarding vocal

- WhatsApp Calling API (appel lancé par le membre) → pont WebRTC → modèle vocal temps réel
  en UE (Gemini Live sur Vertex ; reprendre `residence.ligne_live` et `coulisses` de Bhoa).
- Transcription → extraction structurée → profil ; première recherche en direct.
- FR, NL, EN. À trancher : durée (§ 12.1), conservation des enregistrements.

## Phase 4 — Le système tourne seul

Le planificateur est la file existante avec des dates (`file.ajouter(..., delai=…)`) :
relances d'opt-in, feedback après la rencontre (lien à jeton), expiration des demandes,
propositions proactives, **plafond d'une mise en relation tous les 3 jours**, plafond par expert.

## Phase 5 — Prêt pour les premiers membres

Appel hebdomadaire (proposé, jamais imposé), site vitrine final et vidéo (dépôt séparé),
sauvegardes sur minuteur et restauration éprouvée, politique de confidentialité (mentionner
Meta comme canal).
