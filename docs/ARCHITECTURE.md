# Architecture de BeRing

État : **phase 0** (socle). Ce document dit comment un message circule, ce qui a été repris de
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
services/tour.py
   │  5. coches bleues + « en train d'écrire… »
   │  6. rédige UNE réponse (LLMService, rôle writer) — ou texte fixe si le modèle manque
   │  7. journalise la réponse (« à envoyer »), valide, PUIS appelle Meta
   ▼
Graph API ──> Membre
   │  8. Meta renvoie les statuts (envoyé, délivré, lu, échec) au webhook
   ▼
messages.status (ne recule jamais)
```

Une panne à n'importe quelle étape laisse une trace en base et un chemin de reprise :

| Panne | Ce qui se passe |
|---|---|
| Le backend tombe avant de répondre 200 | Meta rejoue la notification ; l'index unique sur `wa_message_id` la rend idempotente |
| Le processus tombe pendant un tour | Le bail de la tâche expire (10 min), elle repart ; ses messages « en cours » sont repris, sauf si la réponse était déjà partie |
| Meta est en panne passagère | Le client réessaie (1 s, 3 s) ce qui n'est SÛREMENT pas parti ; puis la tâche recule (5 s × 2ⁿ) et les messages retournent à la file |
| La réponse de Meta se perd en route | Pas de nouvel essai (doublon possible) : la ligne reste « à envoyer » avec la raison |
| Refus définitif (hors 24 h, injoignable, jeton révoqué) | Ni réessai ni boucle : messages « en échec », code de Meta gardé |
| Le modèle est en panne ou absent | Texte fixe dans la langue du membre ; l'échec est compté |
| Une tâche fait tomber le processus à chaque essai | Abandonnée après `max_attempts` (sinon elle tournerait sans fin) |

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

## Ce que BeRing n'a pas encore (et quand)

- Profil structuré, orchestrateur d'intentions, commandes admin : **phase 1**.
- Embeddings (pgvector est déjà activé), matching, demandes, double opt-in : **phase 2**.
- Pseudonymisation des tiers dans les prompts (repris de `confidentialite/` de Bhoa) : **phase 2**,
  dès que le profil d'un membre entre dans le prompt d'un autre.
- Planificateur (relances, feedbacks, plafond de 3 jours) : **phase 4**, sur la file existante.
