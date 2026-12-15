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
  confirmation. Accueil EN TEXTE : six questions (rôle, secteur, région, projets, besoins, apports), une par
  tour, jamais deux fois — c'est l'alternative en texte à l'appel d'onboarding (§ 12.7).
- **Consentements** : les quatre accords donnés d'un clic, horodatés et versionnés ; rien ne se
  retient avant l'accord (sauf le message, pour y répondre ensuite).
- **Commandes admin** sur WhatsApp (`services/admin.py`, sans modèle, journalisées).
- **Mémoire** (`services/memoire.py`) : au-delà des 12 derniers messages, les échanges se
  plient dans un résumé par membre (Gemini, 15 lignes au plus, chiffré), repris à chaque tour.
- **Inscription par le site** (`POST /inscription`) : les quatre accords donnés sur le
  formulaire, l'équipe prévenue, un lien wa.me ; le modèle d'accueil (`WHATSAPP_TEMPLATE_WELCOME`)
  part s'il est approuvé. Le premier message du membre l'active sans redemander l'accord.
  Le site vitrine (`site/`, 8 déc. 2026) y est branché : même domaine que l'API en prod.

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

## Phase 3 — Appels vocaux ✅ côté code (9 déc. 2026, en local ; voix réelle à éprouver)

La moins chère des voies : une **salle d'appel sur le site** (`/appel/<code>`, un lien unique
envoyé sur WhatsApp, valable 7 jours), la voix par **Gemini Live sur Vertex à Saint-Ghislain**
(`europe-west1`). Ni Google Meet (une IA ne peut pas y parler), ni appel WhatsApp sortant
(facturé à la minute).

- **La page** : le logo en grand, qui vit avec les deux voix (indigo : le membre ; orange :
  BeRing), un bouton pour raccrocher, la transcription à la demande, les trois parties en repère.
- **Trois parties courtes**, une session Live chacune (une session longue refacture tout son
  contexte à chaque tour) : accueil informel (2 min), nouvelles récentes (5 min), ses questions
  et recommandations (3 min) ; 15 min au plus. Une consigne glisse 25 s avant la fin d'une
  partie ; elle change au tour suivant, de force 20 s plus tard. Une page rechargée reprend à
  la partie atteinte ; une ligne coupée par Google se rouvre une fois.
- **La mémoire de toute la plateforme** : la voix lit le profil, la mémoire résumée de WhatsApp,
  les comptes rendus des deux derniers appels, les derniers messages, les demandes en cours et
  les personnes déjà présentées. Elle PEUT demander des nouvelles d'une rencontre (la plus
  récente, de 3 à 90 jours, sans retour, dont aucun appel n'a encore pu parler), si cela vient
  naturellement : une fois, jamais en boucle.
- **Le compte rendu** (tâche `clore_appel`, rôle `fast`) : un résumé, que les tours WhatsApp et
  l'appel suivant relisent ; les faits du profil ; les retours sur les rencontres évoquées,
  rangés comme ceux du lien (`feedbacks.source = appel`) — la réponse du lien prime toujours.
- **Le membre le demande** sur WhatsApp (intention `appel`) ou l'équipe l'invite
  (`cli appel --tel …`). Le son n'est jamais enregistré : seulement la transcription.
- **Reste** : un premier appel réel sur Vertex (projet Google Cloud) ; relever le tarif de la
  voix (`llm/tarifs.py`, coût inconnu d'ici là) ; régler les durées après les premiers appels.
- **Plus tard** : le bouton « appeler » de WhatsApp (appel lancé par le membre, gratuit côté
  Meta), branché sur le même moteur — il faut un pont WebRTC, et un numéro de production.

## Phase 4 — Le système tourne seul ✅ (8 déc. 2026, en local)

Le planificateur est la file existante avec des dates (`file.ajouter(..., delai=…)`).

- **Retours** (§ 4.6) : 7 jours après une présentation, un lien personnel à chacun
  (`/retour/{jeton}`, 30 jours, sans compte) : la rencontre a-t-elle eu lieu, une note de 1 à
  5, un commentaire. L'agrégat (« 3 rencontres via BeRing, 4,3/5 ») n'apparaît qu'à partir de
  deux rencontres notées par l'autre, sur les cartes et dans la fiche anonyme du classement ;
  aucun commentaire n'est montré aux membres (§ 8), l'équipe les lit dans `fiche`.
- **Propositions proactives** (§ 4.7) : une ronde quotidienne revoit au plus 25 membres
  (demandeurs et hybrides, profil avec besoins, sans demande ni proposition en cours, pas revus
  depuis 7 jours) ; seul un score ≥ 80 part. Le plafond d'une mise en relation tous les 3 jours
  vaut **toutes sources confondues** : une proposition proactive compte comme une sollicitation.
- **Plafond des experts** (§ 9) : 4 sollicitations sur 30 jours au plus.
- **Effacement** (§ 8) : la commande d'équipe `effacer +32… confirmer`, après la demande par email.
- **Tranché par défaut** (réglable dans `.env`, à confirmer) : 7 jours avant le retour, lien
  valable 30 jours, revue proactive tous les 7 jours au plus et seuil 80, 4 sollicitations par
  expert sur 30 jours, 25 membres par ronde (constante `proactif.PAR_RONDE`).

## Phase 5 — Prêt pour les premiers membres

Appel régulier (proposé, jamais imposé : une invitation planifiée), sauvegardes sur minuteur et restauration
éprouvée. Site vitrine (`site/README.md`, « Avant la mise en ligne ») : email de contact,
repères de la confidentialité (société, durée, stockage chez Meta) et relecture, polices
hébergées sur le serveur, vidéo d'ambiance si on en tourne une.
