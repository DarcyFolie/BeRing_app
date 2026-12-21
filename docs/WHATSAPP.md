# Brancher un vrai numéro WhatsApp

Le code est prêt (webhook signé, envois, statuts, fenêtre de 24 h, modèles). Le **simulateur**
prouve la chaîne en local ; cette page dit comment passer à Meta, en deux temps :

1. **Tout de suite, sans numéro de TVA** : l'application Meta et son **numéro de test gratuit**,
   qui peut écrire à cinq numéros vérifiés (les nôtres). C'est le « bac à sable » de la phase 0.
2. **Plus tard, avec la vérification de l'entreprise** : un vrai numéro BeRing, un nom affiché,
   des limites d'envoi relevées, les appels.

> Les écrans de Meta changent souvent. Les étapes ci-dessous disent QUOI obtenir ; si un libellé
> a bougé, chercher l'équivalent dans la documentation de la Cloud API.

**Choix retenu : Meta en direct (Cloud API), sans intermédiaire (BSP).** Un sous-traitant de
moins pour le RGPD, pas de marge sur les messages, et l'API d'appels est disponible en direct.

## Ce qu'il faut récupérer

| Variable | Où la trouver |
|---|---|
| `WHATSAPP_PHONE_NUMBER_ID` | App → WhatsApp → Configuration de l'API : « ID du numéro de téléphone » (pas le numéro lui-même) |
| `WHATSAPP_ACCESS_TOKEN` | Pour essayer : le jeton temporaire (24 h) de la même page. Pour durer : un jeton d'**utilisateur système** (ci-dessous) |
| `WHATSAPP_APP_SECRET` | App → Paramètres → Général → Clé secrète |
| `WHATSAPP_VERIFY_TOKEN` | Choisi par nous (`openssl rand -hex 16`), recopié chez Meta à la déclaration du webhook |
| `WHATSAPP_BUSINESS_NUMBER` | Le numéro affiché (information, pour les messages et la doc) |

Et dans `.env` (ou `.env.prod`) : `WHATSAPP_SIMULATOR=false`,
`WHATSAPP_GRAPH_URL=https://graph.facebook.com`.

## Étape 1 — L'application et le numéro de test

1. developers.facebook.com → **Créer une application** → cas d'usage « Business » / WhatsApp.
   Meta crée un compte WhatsApp Business de test et un **numéro de test**.
2. WhatsApp → Configuration de l'API → **destinataires** : ajouter son propre numéro
   (code de vérification par WhatsApp). Jusqu'à cinq.
3. Premier envoi, depuis notre code (le modèle `hello_world` est pré-approuvé) :

   ```bash
   docker compose exec backend python -m bering.cli membre-ajouter --tel "+32 4.." --prenom Alex --accord
   docker compose exec backend python -m bering.cli modele --tel "+32 4.."
   ```

   Le message « Hello World » arrive sur le téléphone. **Moitié « envoyé » de la phase 0 : faite.**

   **Piège constaté le 8 décembre 2026 :**
   - Sans moyen de paiement valide sur le compte WhatsApp Business, Meta accepte l'envoi (il rend un `wamid`) puis l'échoue en silence. Le statut `failed` porte le code 131031 « Business Account locked ».
   - Ce blocage touche même les modèles partis du numéro de test.
   - La cause se lit dans `GET /<WABA_ID>?fields=health_status` : erreur 141006, « error with the payment method ».
   - Meta annonce que le blocage ne touche que les conversations ouvertes par l'entreprise. En réalité, il touche aussi la réponse LIBRE à un membre qui vient d'écrire, dans la fenêtre de 24 h : elle échoue avec le même code 131031 (essayé le 8 décembre). Rien ne sort tant qu'il n'y a pas de moyen de paiement valide. Les messages entrants, eux, arrivent.
   - Sans webhook, les statuts se lisent sur la page de test de Meta, sous « Vérifier les webhooks de test ».

## Étape 2 — Le webhook (la moitié « reçu »)

Meta n'appelle qu'une adresse **publique en HTTPS** avec un certificat valide. Deux voies :

- **La production** (recommandé) : BeRing déployé sur le VPS Infomaniak avec son domaine
  (`docs/DEPLOIEMENT.md`) → `https://<domaine>/whatsapp/webhook`.
- **Un tunnel vers le Mac**, le temps d'un essai (cloudflared, ngrok…) → `https://<tunnel>/whatsapp/webhook`,
  `PUBLIC_URL` à l'adresse du tunnel. Le tunnel expose la machine : à couper après l'essai.

Puis, chez Meta : WhatsApp → Configuration → **Webhook** :

1. URL de rappel : `https://…/whatsapp/webhook` ; jeton de vérification : `WHATSAPP_VERIFY_TOKEN`.
   Meta appelle `GET /whatsapp/webhook` ; BeRing répond le défi s'il reconnaît le jeton.
2. **S'abonner au champ `messages`** (sans lui, rien n'arrive).
3. Répondre « Bonjour » depuis le téléphone au numéro de test : la fenêtre de 24 h s'ouvre,
   BeRing range le message, joue le tour et répond. Les coches suivent dans `messages.status`.

**La phase 0 est faite quand ce dernier aller-retour passe avec le vrai Meta** :

- [ ] `hello_world` reçu sur le téléphone
- [ ] « Bonjour » depuis le téléphone → ligne `in` en base, statut `traite`
- [ ] réponse de BeRing reçue sur le téléphone, statut `lu` en base
- [ ] une notification non signée (curl) → 401

## Étape 3 — Un jeton qui ne meurt pas

Le jeton de la page de configuration expire en 24 h. Pour la production :
Business Manager → Paramètres de l'entreprise → **Utilisateurs système** → ajouter (rôle admin)
→ lui attribuer l'application et le compte WhatsApp → **Générer un jeton** avec les permissions
`whatsapp_business_messaging` et `whatsapp_business_management`. Le garder dans `.env.prod`
seulement (un jeton révoqué rend le code 190 : BeRing le journalise et n'insiste pas).

## Étape 4 — Le vrai numéro (après la TVA)

- Un **portefeuille Business** au nom de l'entreprise, et sa **vérification** (documents
  officiels : numéro d'entreprise BCE/TVA). Elle relève les limites d'envoi et ouvre les
  fonctions avancées.
- Un numéro qui n'est **pas** déjà actif dans l'application WhatsApp (ou retiré de celle-ci).
- Le **nom affiché** (« BeRing ») passe une revue de Meta.
- Changer `WHATSAPP_PHONE_NUMBER_ID` ; rien d'autre ne bouge dans le code.

## Ce que coûtent les messages (relevé du 8 décembre 2026)

Source : la page Tarifs de la documentation Meta (mise à jour le 2 décembre 2026), et le
calculateur de whatsappbusiness.com. La Belgique (+32) fait partie du marché « Reste de l'Europe
de l'Ouest ». Meta ne revoit ses prix que le 1er jour d'un trimestre ; à relire avant d'en tirer
un budget.

| Ce qui part | Prix par message DISTRIBUÉ (EUR) |
|---|---|
| Message libre dans les 24 h (« service ») | 0,0142, au-delà de **1 000 gratuits par mois et par numéro** |
| Modèle « utilitaire » (accueil, nouvelles) | 0,0142 (moins cher au-delà de 100 000 par mois) |
| Modèle « marketing » | 0,049 |
| Modèle « authentification » | 0,0142 |
| Message reçu d'un membre | gratuit |

Depuis le 1er octobre 2026, Meta facture de nouveau les messages de service et les modèles
utilitaires envoyés en réponse ; ils étaient gratuits auparavant. La page commerciale de
whatsappbusiness.com dit encore le contraire, mais c'est la documentation qui fait foi.

La conversation est gratuite pendant la « fenêtre d'entrée gratuite » qui suit une publicité
« clic vers WhatsApp » ou le bouton d'une Page Facebook. Un simple lien wa.me ne l'ouvre pas.

## Les modèles de message à faire approuver

Hors de la fenêtre de 24 h, seul un modèle approuvé peut partir (et il est facturé selon sa
catégorie). Ceux dont BeRing aura besoin, en **fr, nl et en** :

| Modèle | Réglage | Corps proposé (fr) | Quand |
|---|---|---|---|
| accueil | `WHATSAPP_TEMPLATE_WELCOME` | le texte EXACT de `modele_accueil` (`bering/textes.py`) : bienvenue, ce qu'est BeRing, « Pour activer votre accès, répondez simplement à ce message. » ({{1}} = prénom) | juste après le formulaire du site (une fois par 24 h au plus) |
| nouvelles | `WHATSAPP_TEMPLATE_NEWS` | le texte EXACT de `modele_nouvelles` : « J'ai du nouveau pour vous sur BeRing. Répondez à ce message pour le recevoir. » | un message attend hors de la fenêtre de 24 h (une proposition, une relance, le lien du retour…) |
| `invitation_appel` | phase 3 | | bouton d'appel pour l'onboarding vocal |

Le reste (propositions, relances, lien du retour) part en message LIBRE : dans la fenêtre de
24 h, ou dès que le membre répond au modèle « nouvelles ». Catégorie à demander : « utilitaire »
pour les deux (pas « marketing »). Les versions nl et en se soumettent sous le même nom.

Le texte soumis à Meta et celui de `bering/textes.py` doivent rester IDENTIQUES : c'est ce
dernier que le fil range et que le simulateur montre. Un modèle d'accueil qui explique le
service peut être reclassé « marketing » par Meta : à voir à la soumission.

Côté code, `services/envoi.envoyer_modele` refuse déjà tout modèle vers quelqu'un qui n'a ni
donné son accord (`contact_whatsapp`) ni écrit le premier.

## Les appels (phase 3)

WhatsApp Business **Calling API** : appels sur Internet, signalisation par le webhook (champ
`calls`) et média en WebRTC. On s'appuie sur les appels **lancés par le membre** (bouton) ;
ceux que l'entreprise lance demandent une permission au membre, en nombre limité. Les
conditions d'accès (vérification, limites) sont à relire au moment de l'activer.
