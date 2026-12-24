# Spécification produit — Superconnecteur belge (pivot Bhoa)

> Document de référence pour le développement avec Claude Code.
> Statut : v0.1 — 8 décembre 2026. Les sections « À décider » listent ce qui reste ouvert.

---

## 1. Vision

**Problème.** Les dirigeants de PME et de startups sont isolés : ils ne savent pas qui pourrait les aider (investisseur, expert, client, fournisseur, partenaire, mentor), et le networking classique est lent et aléatoire.

**Solution.** Un superconnecteur IA, centré sur la Belgique, avec lequel on parle comme avec une personne, sur WhatsApp et par appel vocal. Il apprend à connaître chaque membre, puis :
- répond aux demandes du type « je cherche quelqu'un qui… » ;
- propose de lui-même des mises en relation pertinentes ;
- ne met deux personnes en contact qu'après un **double opt-in**.

**Positionnement.**
- Comme Boardy, mais **expert de la Belgique**.
- Qualité plutôt que volume : ce n'est **pas** un outil de prospection de masse.
- Ton et image de **club d'élite**, accessible sur sélection.

**Croissance d'abord.** C'est gratuit pour les membres au départ. Le club, les événements physiques, les invitations (modèle OnePlus) et la monétisation (abonnement) viendront plus tard : **hors périmètre du MVP**.

---

## 2. Principes d'expérience utilisateur

1. **Zéro friction.** Tout se passe sur WhatsApp et par appel. Il n'y a pas de plateforme ni de compte utilisateur, juste un site vitrine.
2. **Effet « wow » dès l'onboarding.** On fait une première recherche en direct pendant l'appel pour montrer la valeur tout de suite.
3. **Une vraie conversation.** Pas de formulaire ni de menu. L'IA pose des questions de clarification quand il manque une info, sans excès.
4. **On donne l'impression de vraiment connaître la personne.** Les appels et les messages sont personnalisés et font référence à ce qu'elle a dit avant.
5. **Honnêteté.** On ne propose jamais un mauvais match pour remplir le vide.
6. **Rareté.** Au maximum une mise en relation tous les 3 jours par membre.
7. **Multilingue.** Français, néerlandais et anglais dès le départ, selon les langues déclarées par la personne.

---

## 3. Types de membres

| Type | Exemples | Fait des demandes | Est proposé à d'autres | Appel hebdo |
|---|---|---|---|---|
| **Demandeur** | Fondateur, dirigeant de PME | Oui | Oui | Oui (proposé, jamais obligatoire) |
| **Hybride** | Investisseur, dirigeant expérimenté | Oui | Oui | Oui (proposé) |
| **Expert** | Retraité, mentor, conseiller | Oui | Oui | **Non** (onboarding uniquement) |

- C'est **l'équipe qui attribue le statut Expert**. Si le système pense avoir identifié un expert, il envoie une notification à un admin, qui valide.
- Un expert peut recevoir un peu plus d'informations sur le demandeur qu'un membre classique.

---

## 4. Parcours utilisateur

### 4.1 Acquisition (deux chemins)

| Chemin | Étapes |
|---|---|
| **A : site vitrine** | Le visiteur arrive sur le site (vidéo très soignée, ambiance club d'élite), laisse son nom, son email et son téléphone, puis reçoit un message WhatsApp |
| **B : email direct** | Email personnalisé, envoyé à des personnes choisies par l'équipe, avec un lien WhatsApp direct et, en option, le lien du site |

Au départ, la base est constituée **à la main**, à partir du réseau des fondateurs.

### 4.2 Premier contact WhatsApp

- Message d'accueil personnalisé, dans la langue de la personne.
- Invitation à l'appel d'onboarding, avec un **bouton d'appel WhatsApp** : c'est l'utilisateur qui appelle (voir §7.2).
- Alternative en texte si la personne ne veut pas appeler (à confirmer).

### 4.3 Onboarding (appel vocal avec l'IA)

Objectif : comprendre la personne et son entreprise, puis créer l'effet « wow ».

Informations à collecter :

- Prénom, nom, rôle.
- **Nom de l'entreprise**, secteur, taille, région.
- Stade d'avancement (idée, lancement, croissance, entreprise établie…).
- Projets en cours, problèmes et besoins actuels.
- Ce que la personne peut apporter aux autres (expertise, réseau, expérience).
- **Langues parlées** (FR / NL / EN).
- Consentements RGPD (voir §8).

Déroulé :

1. Accueil chaleureux, et explication du fonctionnement : WhatsApp + appels courts réguliers.
2. Questions de découverte, adaptées au fil des réponses (ce n'est pas un questionnaire fixe).
3. **Première recherche en direct** : l'IA identifie un besoin et propose un premier profil, ou une piste.
4. Fin de l'appel : on explique qu'il suffit d'écrire sur WhatsApp pour faire une demande.

Après l'appel, un **résumé du profil** est envoyé sur WhatsApp. La personne peut le corriger en répondant simplement.

### 4.4 Demande à l'initiative du membre (WhatsApp)

1. Le membre écrit, par exemple : « Je cherche un CFO à temps partiel qui connaît les levées de fonds seed ».
2. L'IA pose des questions de clarification si besoin, **2 au maximum** en règle générale.
3. L'IA recherche un profil dans la base (voir §6).
4. **Si un bon match existe**, l'IA présente un profil anonymisé :
   - secteur, rôle, taille de l'entreprise, région ;
   - **raison du match** ;
   - le membre peut poser des questions sur ce profil (parcours, retours agrégés des rencontres précédentes), sans que l'identité soit révélée.
5. **S'il n'y a pas de bon match** :
   - l'IA le dit franchement ;
   - elle propose si possible une **piste voisine** à laquelle la personne n'aurait pas pensé ;
   - la demande reste **ouverte** : le membre est recontacté dès qu'un bon profil arrive (voir §6.3).
6. Le membre accepte ou refuse la proposition.

### 4.5 Double opt-in

1. Le membre A accepte la proposition.
2. *(MVP : validation par un admin, voir §5.)*
3. Le membre B reçoit sur WhatsApp :
   - une présentation du profil de A (anonymisé ou non, à décider) ;
   - la raison pour laquelle cette rencontre l'intéresse, **lui** ;
   - la possibilité de poser des questions.
4. B a un délai pour répondre (quelques jours, pas des mois ; durée exacte à décider), avec une relance.
5. **Si B accepte** : on envoie à chacun le numéro et un court profil de l'autre.
6. **Si B refuse** : l'IA lui demande pourquoi, transmet la raison à A **reformulée avec tact**, et propose si possible un autre profil.
7. **Pas de réponse** à la fin du délai : traité comme un refus doux.

MVP : on échange simplement les numéros. Le groupe WhatsApp à 3 (où l'IA fait les présentations) est **à tester en développement**.

### 4.6 Après la rencontre

- Quelques jours après la mise en relation, le membre reçoit un **feedback par lien** : formulaire ultra court et rapide, envoyé par WhatsApp ou par email.
- Contenu : la rencontre a-t-elle eu lieu ? Était-elle utile (note) ? Un commentaire libre (optionnel).
- Le feedback sert à :
  - enrichir les profils des deux personnes ;
  - améliorer le matching ;
  - alimenter des retours **agrégés** affichés aux futurs demandeurs.

### 4.7 Proactivité

- Quand le système identifie un match pertinent sans qu'on lui ait rien demandé, il envoie une proposition (même déroulé que §4.4 à §4.5).
- **Plafond : une mise en relation tous les 3 jours par membre**, toutes sources confondues.

### 4.8 Appel hebdomadaire (demandeurs et hybrides)

- L'IA propose un appel chaque semaine. Jamais obligatoire.
- Appel court, sympathique et engageant, **très personnalisé** : on reprend ce qui a été dit la dernière fois.
- But : mettre à jour les projets en cours et repérer les nouveaux problèmes et besoins.
- Les experts ne reçoivent **pas** d'appel hebdomadaire.
- **Suggestion de la semaine** : après un appel ou une réponse au point de la semaine, BeRing montre UNE chose utile, tirée de ce que le membre vient de dire : une personne si elle tombe juste, sinon une recherche à lancer d'un bouton, sinon rien. Pas pour les experts.

### 4.9 Actions définitives

- Pas d'espace utilisateur : la **suppression des données** et les autres actions définitives se demandent **par email**.

---

## 5. Back-office admin

Au début, les humains gardent la main, **sans outil lourd** :

- **Validation des matchs par WhatsApp** : l'admin reçoit la proposition avec les deux profils résumés et la raison du match. Il répond ✅, ❌ ou en texte libre (par exemple « plutôt X »).
- Notification à l'admin quand le système pense avoir identifié un **expert**.
- Commandes admin dans WhatsApp : ajouter un membre, changer son type, mettre en pause.
- **Besoins non couverts** (`besoins`) : les profils demandés que le cercle n'a pas, les plus demandés d'abord : la liste des personnes à inviter en priorité. Aucun nom de membre.
- La validation manuelle doit être **un paramètre activable ou désactivable** (global, puis par type de match), pour passer en automatique plus tard.
- Tout est enregistré : propositions, décisions de l'admin, réponses, feedbacks.

---

## 6. Matching

### 6.1 Données utilisées

- Profil structuré : rôle, secteur, taille, région, stade, langues, type de membre.
- Besoins actuels, et ce que la personne peut apporter.
- Historique des conversations et des appels (mémoire résumée).
- Historique des mises en relation et des feedbacks.

### 6.2 Logique (proposition)

1. **Filtrage** strict : langue commune, type compatible, quota non dépassé, pas déjà mis en relation, personne pas en pause.
2. **Recherche sémantique** : embeddings sur les besoins et les apports.
3. **Classement par LLM** avec une **raison du match** en clair : elle sert à l'admin, à A et à B.
4. **Quatre niveaux**, du meilleur au dernier recours : le profil exact ; le plus proche (le bon type, une précision manque) ; un autre angle (un autre type de personne, qui fait avancer le même problème) ; deux sources externes au plus, prises dans le répertoire vérifié (`bering/repertoire.py`).
5. **Sources externes** : jamais d'office. Seulement si personne ne convient, si la proposition n'a pas abouti, ou tout de suite pour une urgence ou un métier réglementé. La demande reste ouverte.

### 6.3 Demandes ouvertes

- Chaque demande sans match est stockée avec son statut `ouverte`.
- Chaque nouveau membre, et chaque profil mis à jour, est comparé aux demandes ouvertes.
- La demande expire après X semaines (à décider). Le membre est prévenu.

---

## 7. Canaux et technique

### 7.1 WhatsApp (messages)

- WhatsApp Business Cloud API (Meta), directement ou via un BSP (360dialog, Twilio, Vonage, Telnyx…).
- Attention aux règles de Meta : la fenêtre de 24 h, puis des **templates approuvés** pour les messages proactifs (propositions, relances, invitation à l'appel).

### 7.2 Appels vocaux

- **WhatsApp Business Calling API** : appels sur Internet, et une IA vocale peut y répondre.
- Privilégier les **appels lancés par l'utilisateur** (bouton d'appel dans un message). C'est gratuit et il n'y a pas de quota.
- Les appels lancés par l'entreprise demandent une permission de l'utilisateur, et le nombre de demandes de permission est limité en production. Ne pas construire l'appel hebdo là-dessus.
- Agent vocal : un pipeline temps réel (reconnaissance vocale → LLM → synthèse vocale), ou une plateforme d'agents vocaux. Il doit gérer **FR, NL et EN**.
- Après chaque appel : transcription → extraction structurée → mise à jour du profil et de la mémoire.

### 7.3 Site vitrine

- Une seule page, avec une vidéo d'ambiance « club d'élite » et une explication courte.
- Formulaire : nom, email, téléphone, langue, et les consentements.
- À l'envoi, le premier message WhatsApp part automatiquement.

### 7.4 Formulaire de feedback

- Une page web légère, accessible par un lien unique (avec un jeton), sans connexion.
- Utilisable sur mobile en moins de 30 secondes.

### 7.5 Architecture backend (proposition)

| Composant | Rôle |
|---|---|
| API / webhooks | Réception des messages WhatsApp, des événements d'appel, du formulaire du site et des feedbacks |
| Orchestrateur conversationnel | Comprend l'intention du message (demande, question sur un profil, réponse à une proposition, correction du profil, commande admin…) et choisit l'action |
| Mémoire membre | Profil structuré + résumés de conversation (réutiliser l'expérience de la mémoire hiérarchique de Bhoa) |
| Moteur de matching | Filtrage, recherche sémantique, classement par LLM et raisons du match |
| Planificateur | Relances, délais d'opt-in, appels hebdo, envoi des feedbacks, expiration des demandes, plafond de 3 jours |
| Agent vocal | Onboarding + appels hebdomadaires |
| Admin | Validation et commandes par WhatsApp |
| Base de données | PostgreSQL + pgvector (proposition) |

### 7.6 Modèle de données (première version)

- `member` : id, nom, téléphone, email, entreprise, rôle, secteur, taille, région, stade, langues[], type (demandeur, hybride, expert), statut (actif, pause, supprimé), consentements, date de création.
- `member_profile` : résumé, besoins[], apports[], embeddings, date de mise à jour.
- `conversation_message` : membre, canal, sens, contenu, horodatage.
- `call` : membre, type (onboarding, hebdo), transcription, résumé, extraits.
- `request` : demandeur, texte, critères structurés, statut (ouverte, proposée, satisfaite, expirée).
- `match` : demande (ou proactif), A, B, raison, score, statut (en attente admin, proposé à A, accepté par A, proposé à B, accepté, refusé, expiré), raison du refus, horodatages.
- `feedback` : match, membre, rencontre ayant eu lieu (oui/non), note, commentaire.
- `admin_action` : match, admin, décision, commentaire.

---

## 8. RGPD et confiance

- Consentement explicite à l'inscription pour :
  - le traitement des données de profil et des appels (enregistrement et transcription) ;
  - le partage d'informations **anonymisées** avec d'autres membres pendant le matching ;
  - l'utilisation des **feedbacks de manière agrégée** (par exemple « 4 rencontres, très bien notées »). Pas de citations nominatives.
- Aucune identité n'est révélée avant le double opt-in.
- Suppression complète des données sur demande par email.
- Hébergement des données en UE.
- Pas de revente de données. Pas d'usage pour de la prospection.

---

## 9. Garde-fous anti-spam

- Au maximum **une mise en relation tous les 3 jours** par membre.
- Un plafond de sollicitations par expert (à fixer).
- Pas de demandes de masse : l'IA refuse poliment les demandes du type « trouve-moi 50 clients ».
- Le membre peut mettre ses propositions en pause en le disant simplement.

---

## 10. Périmètre du MVP

**Inclus**

- Site vitrine + formulaire.
- WhatsApp : accueil, demandes, questions sur un profil, opt-in, résumé du profil et corrections.
- Appel vocal d'onboarding (FR, NL, EN), avec première recherche en direct.
- Matching + demandes ouvertes.
- Validation par l'admin via WhatsApp (activable ou désactivable).
- Double opt-in et échange des numéros.
- Feedback par lien.
- Propositions proactives avec le plafond de 3 jours.
- Appel hebdomadaire proposé aux demandeurs et hybrides.

**Hors MVP**

- Club, invitations, événements physiques.
- Monétisation.
- Groupe WhatsApp à 3 (prototype en développement seulement).
- Toute plateforme ou espace utilisateur.

---

## 11. Plan d'implémentation suggéré

| Phase | Contenu | Résultat attendu |
|---|---|---|
| 0 | Mise en place du projet, base de données, numéro WhatsApp Business, sandbox Meta | Un message envoyé et reçu |
| 1 | Orchestrateur WhatsApp : accueil, profil créé par texte, commandes admin | Conversation de bout en bout en texte |
| 2 | Matching + demandes + opt-in + validation par l'admin | Première vraie mise en relation |
| 3 | Agent vocal d'onboarding (appel lancé par l'utilisateur) + extraction du profil | Onboarding vocal avec effet « wow » |
| 4 | Planificateur : relances, feedbacks, propositions proactives, plafond, demandes ouvertes | Le système tourne sans intervention |
| 5 | Appel hebdomadaire + site vitrine final + vidéo | Prêt pour les premiers membres |

---

## 12. À décider

1. Durée de l'appel d'onboarding et de l'appel hebdomadaire (proposition : environ 10 minutes, puis environ 5 minutes).
2. Ce qui se passe si la personne ne répond jamais à l'appel hebdo : espacer les appels, passer au texte ?
3. Délai de réponse pour l'opt-in de B, et nombre de relances.
4. B voit-il A de manière anonyme avant d'accepter, comme A voit B ?
5. Plafond de sollicitations pour un expert.
6. Durée de vie d'une demande ouverte.
7. Alternative en texte pour l'onboarding si la personne refuse l'appel ?
8. Nom du produit et identité visuelle (vidéo).
9. Fournisseur WhatsApp (Meta en direct ou un BSP) et pile technique de l'agent vocal.
