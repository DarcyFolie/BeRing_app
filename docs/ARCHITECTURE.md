# Architecture de BeRing

État : **phases 0, 1, 2 et 4** (socle, conversation, mise en relation, système autonome), en local. Ce document
dit comment un message circule, comment une mise en relation se décide, ce qui a été repris de
Bhoa, ce qui a été refait et pourquoi, et où passent les données.

## Le trajet d'un message

```
Membre (WhatsApp)
   │  1. Meta poste une notification SIGNÉE
   ▼
POST /whatsapp/webhook ─ vérifie la signature (octets bruts, HMAC-SHA256, secret de l'app)
   │  2. range le message (chiffré) + crée la tâche du tour, dans UNE transaction
   │  3. répond 200 (= « reçu », pas « traité »)
   ▼
jobs (PostgreSQL)  ── 1,5 s de regroupement : une rafale de messages = un tour
   │  4. le travailleur réclame la tâche (FOR UPDATE SKIP LOCKED, un tour à la fois par membre)
   ▼
services/tour.py → services/orchestrateur.py
   │  5. coches bleues + « en train d'écrire… »
   │  6. Tx 1, SANS modèle : l'accord (tant qu'il manque, rien d'autre) et les boutons cliqués
   │     analyse : Gemini (rôle fast), JSON contraint → intentions, faits, demande, réponse
   │  7. Tx 2 : les actions décidées par le CODE (profil, demande, oui/non à une proposition…)
   │     rédaction : Claude (rôle writer) avec la situation ; garde d'anonymat sur la sortie
   │  8. Tx 3 : la réponse est DÉPOSÉE dans la boîte d'envoi, avec ce qui suit (résumé, question)
   │  9. la boîte se vide : chaque ligne est réclamée, envoyée, marquée
   ▼
Graph API ──> Membre
   │ 10. Meta renvoie les statuts (envoyé, délivré, lu, échec) au webhook
   ▼
messages.status (ne recule jamais)
```

Une panne à n'importe quelle étape laisse une trace en base et un chemin de reprise :

| Panne | Ce qui se passe |
|---|---|
| Le backend tombe avant de répondre 200 | Meta rejoue la notification ; l'index unique sur `wa_message_id` la rend idempotente |
| Le processus tombe pendant un tour | Le bail de la tâche expire (10 min), elle repart ; ses messages « en cours » sont repris, sauf si la réponse était déjà partie |
| Meta est en panne passagère | Le client réessaie (1 s, 3 s) ce qui n'est SÛREMENT pas parti ; puis ce qui reste retourne à la boîte et une tâche `boite` la renvoie avec recul. La décision (demande, proposition) n'est JAMAIS rejouée |
| Le membre est hors de la fenêtre de 24 h | Le message attend dans la boîte ; le modèle « nouvelles » (s'il est approuvé) l'invite à répondre, une fois par jour au plus ; la boîte part à son message suivant |
| La réponse de Meta se perd en route | Pas de nouvel essai (doublon possible) : la ligne reste « à envoyer » avec la raison |
| Refus définitif (hors 24 h, injoignable, jeton révoqué) | Ni réessai ni boucle : messages « en échec », code de Meta gardé |
| Le modèle est en panne ou absent | Texte fixe dans la langue du membre ; l'échec est compté |
| Une tâche fait tomber le processus à chaque essai | Abandonnée après `max_attempts` (sinon elle tournerait sans fin) |

## La mise en relation

```
demande (A) ──> chercher (tâche, une à la fois : clé « matching »)
   1. filtres SQL STRICTS : actif, pas admin, une langue en commun, jamais présentés,
      B pas déjà réservé ni sollicité depuis 3 jours, accord « partage anonymisé » en cours,
      profil minimal (secteur, région, apports)
   2. ordre par vecteurs : apports de B ↔ demande de A (pgvector, cosinus) ; sans vecteurs,
      le classement tourne quand même
   3. classement par Claude sur des fiches ANONYMES étiquetées C1…Cn : score 0-100, raison et
      aperçu pour chaque côté, dans la langue de chacun ; garde d'anonymat sur chaque texte
   4. meilleur score ≥ 70 → proposition à A ; sinon on le dit franchement (une piste, peut-être)
```

Les filtres du point 1 tiennent aussi les plafonds : un membre n'est **sollicité** qu'une fois
tous les 3 jours, toutes sources confondues (proposé en B, ou proposé en A sans l'avoir
demandé) ; un expert, 4 fois sur 30 jours au plus.

**Sans demande** (§ 4.7) : une ronde quotidienne revoit les membres dont le profil dit des
besoins ; la même recherche tourne avec ces besoins pour texte, le classement sait que A n'a
rien demandé, et seul un score ≥ 80 part (« Je pensais à vous… »). Rien d'évident : on se tait.

**Après la présentation** (§ 4.6) : 7 jours plus tard, chacun reçoit un lien personnel
(`/retour/{jeton}`) ; l'agrégat des notes données par l'autre (deux rencontres au moins)
s'ajoute aux cartes et aux fiches anonymes du classement, jamais un commentaire.

Le double accord, chaque état tenu par une tâche datée :

| État | Qui doit répondre | Sans réponse |
|---|---|---|
| `propose_a` | A (oui / non, boutons ou texte) | expire après 7 jours, la demande reste ouverte |
| `attente_admin` | l'équipe (`✅ CODE` / `❌ CODE raison`), si la validation est active | — |
| `propose_b` | B, qui voit A ANONYMEMENT | relance à 36 h, expire à 72 h, la recherche reprend |
| `presente` | — | les deux reçoivent la fiche de contact de l'autre |

Un refus de B : on lui demande pourquoi (facultatif) ; sa raison, reformulée avec tact par
Claude et passée à la garde d'anonymat, est relayée à A (12 h au plus), puis la recherche
reprend sans lui. Un refus de A : sa raison s'ajoute à la demande (« profil écarté : … »), le
vecteur de la demande se recalcule, la recherche reprend.

**Anonymat.** Avant le double accord, rien de ce qui part vers l'autre côté ne contient un nom,
une entreprise ou un numéro : le modèle de classement ne les reçoit pas (`fiche_anonyme`), et
chaque raison, aperçu, réponse rédigée ou raison de refus passe `profil.fuite` contre les
identifiants de l'autre. Ce choix remplace la pseudonymisation de Bhoa (`confidentialite/`) :
ici le tiers n'a pas à être nommé pour être choisi.

## Ce qui vient de Bhoa, et ce qui change

BeRing reprend ce que Bhoa a appris à ses dépens — souvent en production. Il ne reprend pas
ce qui servait le cockpit (RAG documentaire, ERP, tableaux de bord, abonnements).

| Brique | Dans Bhoa | Dans BeRing | Pourquoi |
|---|---|---|---|
| Accès à la base | SQLAlchemy synchrone, fils d'exécution | SQLAlchemy 2 **asynchrone** (asyncpg) | BeRing passe son temps à attendre Meta et les modèles |
| Clés, horodatages | chaînes, flottants `time.time()` | UUID natifs, `timestamptz` UTC | comparaisons et index justes, fuseaux sans ambiguïté |
| Statuts | chaînes libres | VARCHAR + CHECK nommé | une faute de frappe échoue à l'écriture, pas dans un rapport |
| Chiffrement au repos | Fernet, clé par entreprise | Fernet + **rotation** (`ENCRYPTION_PREVIOUS_KEYS`) | pas d'entreprises ici ; changer de clé sans tout perdre |
| Résidence UE | ajoutée après un audit (oct. 2026) | **dès la première ligne**, bloquante en prod | une promesse aux membres se tient par le code |
| Échec d'un modèle | rend « » (ou un ⚠️) | `LLMResult(ok=False, error_kind=…)` typé | l'appelant ne peut pas confondre une panne et une réponse vide |
| Comptage des appels | `usage_service` | `llm_calls`, dans la seule porte (`LLMService`) | impossible d'appeler un modèle sans être compté (test de structure) |
| Fournisseur | Gemini ou Mistral par entreprise | rôles : `writer` = Claude, `fast` = Gemini ; Mistral prêt | la meilleure plume pour ce que lisent les membres |
| Secours | Gemini 3.5 Flash, disjoncteur | même secours (Gemini → Gemini), jamais d'un fournisseur à l'autre | chaque fournisseur porte sa propre promesse sur les données |
| Quarantaine | `citer`, jetons, nettoyage | repris tel quel (`llm/quarantaine.py`) | contenu de tiers ≠ consignes |
| Sortie JSON | `premier_objet` | repris, + schéma contraint par le fournisseur | |
| WhatsApp | client synchrone, codes d'erreur classés | asynchrone ; « réponse perdue » jamais réessayée ; fenêtre 24 h et accord tenus dans `services/envoi.py` | ces deux règles de Meta ne doivent dépendre de personne |
| Travail de fond | tâches dans le processus | **file en base** (dédoublonnage, une tâche par membre à la fois, reprise) | rien ne se perd au redémarrage ; le planificateur de la phase 4 n'est qu'une tâche datée |
| Démarrage | vérifications éparses | `core/environnement.py` refuse une configuration fausse | une erreur de config se voit au déploiement, pas au premier membre |
| Développement WhatsApp | sans simulateur | **simulateur** : faux Meta qui signe, applique la règle des 24 h, renvoie les statuts | on développe tout le canal sans compte Business |
| RLS (lignes par propriétaire) | oui (comptes dirigeants) | non, à ce stade | aucun accès direct d'un membre à la base : tout passe par le canal, dont le numéro désigne le membre |

## Où vont les données

| Donnée | Où | Garantie |
|---|---|---|
| Base (membres, messages, consentements) | PostgreSQL sur le VPS Infomaniak (Suisse) | chiffrement au repos des champs personnels ; sauvegarde chiffrée (`age`) |
| Texte envoyé aux modèles | Vertex AI en région `eu` (Claude, Gemini) ; Mistral (`api.mistral.ai`) | garde de résidence stricte en prod |
| Messages WhatsApp | Meta (Cloud API) | **hors de notre garde** : c'est le canal que le membre a choisi ; à dire dans la politique de confidentialité |

La Suisse n'est pas dans l'UE, mais bénéficie d'une décision d'adéquation de la Commission
européenne : c'est le même choix que Bhoa (« stockage en Suisse, IA dans l'UE »).

**Claude et la résidence.** Par l'API d'Anthropic, le traitement n'a pas de garantie de
région (`inference_geo` ne propose que « us » ou « global ») : en mode strict, le démarrage
refuse `CLAUDE_BACKEND=anthropic`. La voie conforme est Claude **sur Vertex AI** en région UE.
Une clé de l'API d'Anthropic reste utilisable en développement (mode non strict).

## La voix (phase 3)

Plan retenu, à éprouver au début de la phase 3 :

1. **WhatsApp Business Calling API** : appel lancé par le membre (bouton dans un message) ; la
   signalisation arrive par le webhook (champ `calls`, offre SDP), le média en WebRTC.
2. **Pont WebRTC ↔ modèle vocal temps réel** dans le backend (Python, `aiortc`), même processus
   ou service voisin.
3. **Modèle vocal** : Gemini Live sur Vertex, région UE — Bhoa a la logique de région
   (`residence.ligne_live`) et le filtre des notes glissées au modèle (`coulisses`), à reprendre.
4. Après l'appel : transcription → extraction structurée (rôle `fast`) → profil et mémoire.

## La mémoire d'un membre

Un tour montre au modèle les 12 derniers messages tels quels. Au-delà, la tâche `resumer`
(10 minutes après le tour, une seule en attente par membre) plie les plus anciens dans
`member_profiles.memory` : 15 lignes au plus, sans numéro ni email, par le rôle `fast`. Le
résumé est cité (`citer`) dans la situation de chaque tour. Une panne du modèle laisse la
mémoire telle quelle et la tâche est rejouée ; deux résumés concurrents ne s'écrasent pas
(`memory_until` vérifié avant d'écrire).

## Ce que BeRing n'a pas encore (et quand)

- Le banc LIVE des prompts n'a pas encore tourné sur Vertex : projet Google Cloud à brancher
  (`docs/GOOGLE_CLOUD.md`).
- Le site vitrine (`site/`) avant sa mise en ligne : email de contact, repères de la
  confidentialité, polices hébergées sur le serveur (`site/README.md`).
- Voix : **phase 3**. Appel hebdomadaire : **phase 5**.
