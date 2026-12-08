# Conversation et mise en relation (phases 1 et 2)

## 2026-12-08 — La boîte d'envoi : rejouer l'envoi, jamais la décision

**Constat** : un tour qui créait une demande (ou une proposition) puis échouait à l'envoyer
était rejoué par la file : la décision se reprenait — deux demandes, deux propositions au même B.
**Décision** : ce qui part d'un tour ou d'une tâche se DÉPOSE dans la transaction qui décide
(`envoi.deposer`, ligne `PENDING` + `error_title = "boite"`), puis part ensuite (`vider_boite`).
L'envoi RÉCLAME ses lignes sous verrou (`"envoi"`) : deux envois concurrents ne prennent jamais
la même. Une réponse de Meta perdue n'est pas renvoyée ; une panne passagère rend la boîte à
une tâche `boite`. Hors de la fenêtre de 24 h, la boîte attend et le modèle « nouvelles »
invite le membre à répondre (une fois par jour au plus).
**Tests** : `test_panne_passagere_l_envoi_est_rejoue_pas_la_decision`, la section « boîte »
de `test_envoi.py`. Vérifié en réintroduisant les défauts : sans la réclamation, trois envois
concurrents envoient 7 messages pour 4 ; une réponse perdue rendue à la boîte part deux fois.

## 2026-12-08 — L'anonymat tenu par le code, pas par le prompt

**Décision** : le classement ne reçoit que des fiches anonymes (ni nom, ni entreprise, ni
numéro) étiquetées C1…Cn ; chaque texte qui part vers l'autre côté avant le double accord
(raisons, aperçus, réponse rédigée, raison d'un refus) passe `profil.fuite` contre les
identifiants de l'autre, et une fuite écarte le texte (le candidat, la réponse, le relais).
Cela remplace la pseudonymisation de Bhoa : le tiers n'a pas besoin d'être nommé pour être
choisi. **Vérifié** en rendant `fuite` toujours fausse : trois tests rougissent, un par endroit
(`test_un_texte_qui_trahirait_b_ecarte_le_candidat`,
`test_reponse_qui_trahirait_une_identite_est_ecartee`,
`test_raison_qui_trahirait_b_n_est_pas_transmise`).

## 2026-12-08 — `MatchRequest.text` masquait `sqlalchemy.text`

**Constat** : la migration plantait (`'MappedColumn' object is not callable`). **Cause** :
dans le corps de la classe, l'attribut `text` cachait la fonction `text()` utilisée par les
`server_default` qui suivent. **Décision** : la colonne s'appelle `body`.

## 2026-12-08 — « En fait, je veux bien » lu comme du néerlandais

**Constat** : la langue devinée sans modèle (`services/langue.py`) prenait des phrases
françaises courantes pour du néerlandais (« en », « je » existent dans les deux), et
répondait en néerlandais au repli. **Décision** : des mots-outils que le néerlandais n'a pas
(« fait », « veux », « bien », « mais », « besoin », « mettez »…).

## 2026-12-08 — Un numéro avec des espaces dans une commande de l'équipe

**Constat** : `ajouter +32 475 11 22 33 Jeanne Dupont` répondait « Numéro invalide : +32 » :
la commande coupait aux espaces. **Décision** : le numéro en tête se lit d'un bloc (chiffres,
espaces, points, tirets, barres), pour `ajouter`, `type`, `pause`, `reprise`, `fiche`.
**Test** : `test_ajouter_type_pause_reprise_fiche`.

## 2026-12-08 — Délais du double accord, choisis par défaut

B voit A anonymement ; B a 72 h, relancé à 36 h ; A a 7 jours ; une raison de refus est
attendue 12 h avant de prévenir A ; une demande reste ouverte 42 jours ; une sollicitation
par membre tous les 3 jours. Ce sont des réglages (`.env`), posés pour avancer : à confirmer
avec les premiers membres (spécification § 12.3, 12.4).

## 2026-12-08 — La mémoire : plier l'ancien, montrer le récent

**Décision** : un tour montre les 12 derniers messages tels quels ; au-delà (6 au moins à
plier), la tâche `resumer` les plie dans `member_profiles.memory` (Gemini, 15 lignes au plus,
ni numéro ni email, échanges cités comme données). Seuls comptent les messages VUS par le
membre (entrants, ou sortants partis) : une boîte en attente n'est pas encore un échange.
`memory_until` est relu sous verrou avant d'écrire : un résumé plus ancien n'écrase jamais un
plus récent. Une panne du modèle relance la tâche ; `non_configure` la laisse tomber.
**Tests** : `tests/test_memoire.py`.

## 2026-12-08 — L'inscription par le site, sans seconde demande d'accord

**Décision** : `POST /inscription` exige les quatre accords (version `site-…`, source `site`) ;
la réponse est la même pour un numéro nouveau ou connu (on ne dit pas qui est membre), un
champ piège (`site_web`) et 5 essais par IP et par heure arrêtent les robots. Un membre
actif ou en pause n'est pas modifié ; un membre effacé alerte l'équipe sans être recréé. Le
modèle d'accueil part au plus une fois par 24 h et seulement si la personne n'a pas déjà
écrit ; à son premier message, le prospect devient actif SANS qu'on lui redemande l'accord.
**Tests** : `tests/test_inscription.py`.
