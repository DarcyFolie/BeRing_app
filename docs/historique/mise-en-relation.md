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

## 2026-12-15 — Le plus proche, creuser une proposition, un accueil plus poussé

**Constat** : sous le seuil (70), BeRing disait seulement « personne » ; une proposition ne
disait pas qu'on pouvait en apprendre plus, et la rédaction ne voyait que la carte courte de
la personne proposée ; l'accueil s'arrêtait au profil minimal (quatre questions) ; le résumé
du profil n'affichait jamais les projets.
**Décision** : à la PREMIÈRE recherche seulement, un candidat « plausible » est proposé
comme « le plus proche » (les seuils de cette entrée ont été remplacés par des verdicts, voir
plus bas), en le disant, la demande restant ouverte
(`proposition_proche`) ; le classement motive alors ce qui colle ET ce qui diffère. Chaque
proposition (A, proactive, B) invite à poser des questions ; la situation donne au rédacteur
la fiche anonyme complète (apports, besoins, projets), toujours sous la garde d'anonymat.
L'accueil pose six questions (rôle, secteur, région, projets, besoins, apports), chacune une
fois au plus, un champ déjà dit n'en appelant pas ; le résumé part ensuite. Le résumé montre
les projets (« En ce moment »).
**Tests** : `tests/test_matching.py` (le plus proche), `tests/test_orchestrateur.py`.

## 2026-12-15 — Plus de score : un verdict, un lien, et la demande vague qui explore

**Constat** : un score sur 100 et des seuils (70, 55, 80) disaient mal ce qui compte : le
membre qui demande « un investisseur spécialisé énergie » veut un investisseur, pas un expert
de l'énergie ; le proactif ne regardait que les besoins déclarés, pas ce qui est utile à une
entreprise de ce secteur et de ce stade ; une demande vague recevait une question, ou un profil.
**Décision** (choix de l'équipe) : le classement rend un VERDICT — « exact » (le type demandé
et toutes les précisions), « proche » (le type demandé, une précision manque, dite dans
`manque`) — et un LIEN (client, partenaire, fournisseur, expert, investisseur, accompagnement,
pair). Le TYPE demandé est un critère dur : un autre type n'est jamais rendu. Un « exact » est
proposé ; sinon, à la première recherche, le « proche » en disant ce qui manque ; sinon « je
n'ai personne ». Le proactif cherche dans les deux sens (`matching.dans_les_deux_sens` : qui
apporte ce qu'il cherche, qui cherche ce qu'il apporte) et ne propose qu'un « exact ». Une
demande VAGUE, la première fois, n'est pas proposée : la tâche `explorer` montre au plus trois
pistes en une ligne (le lien et une accroche anonyme), il choisit celle à creuser ; rien n'est
réservé ni sollicité, aucune carte n'est grillée. `matches.score` garde le verdict en rang
(2 exact, 1 proche). Le cercle de démonstration passe à 28 membres (investisseurs, incubateur,
accélérateur, grands acheteurs, agence export, banque), noms inventés.
**Tests** : `tests/test_matching.py`, `tests/test_proactif.py`, banc `test_classement`,
`test_classement_proactif`, `test_demande_vague_puis_une_piste_creusee`.

## 2026-12-20 — Ce que la personne sollicitée y gagne, éprouvé sur le cas réel

**Constat** (essai du 15 déc.) : Olivier (B) recevait « Pourquoi vous : … développer votre
réseau professionnel auprès de pairs de l'écosystème tech » : rien sur son gain, rien sur ce
qu'on attendait de lui. Le correctif du 15 (commit 18db6f2 : « Ce que vous y gagnez », gains
creux interdits) n'avait pas été rejoué sur ce cas. Rejoué le 20 sur le serveur (trois
tirages) : le gain devient concret (« une visibilité directe pour présenter vos audits de
sécurité et vos offres NIS2 à des dirigeants »), l'attente aussi (« solliciter vos
interventions et retours d'expérience en sécurité »). Défaut restant : « cette personne est
directrice technique, cofondatrice » — l'accord avec « cette personne » devine un genre.
**Décision** : en français, jamais de métier accordé avec « cette personne » ; un verbe
(« dirige la technique de… ») ou un titre invariable (CTO).
**Tests** : banc `test_classement` (gains creux).

## 2026-12-22 — Rester large : la mémoire s'adapte à la personne

**Constat (Alexandre, compte d'essai).** À « je veux tester ici aussi », BeRing demandait « quel
est votre rôle et le nom de votre entreprise ? ». Quelqu'un qui ne travaille plus, mais a une
longue expérience, n'a rien à répondre. Le profil n'avait que les cases d'un dirigeant en
activité, et l'accueil enchaînait six questions fixes sans creuser aucune réponse.

**Décision.**
- `member_profiles.situation` (vocabulaire fermé, `textes.SITUATIONS`) : dirige, à son compte,
  salarié, investit, ne travaille plus, entre deux projets. Déduite, jamais présumée.
- `member_profiles.details` (chiffré) : des faits par rubrique (`prompts/rubriques.py`). Tout
  fait utile se range quelle que soit la situation ; `GUIDES` dit, pour chacune, quoi chercher.
  Une rubrique corrigée par le membre est remplacée ; sinon les faits s'ajoutent.
- **Creuser puis avancer** : l'analyse rend `approfondir`, une question accrochée à ce que le
  membre vient de dire, ou « » quand on en sait assez. Le CODE plafonne : 2 relances par sujet,
  6 sur l'accueil (`relance_possible`, marques « role+1 » dans `asked_fields`).
- L'ordre et la formulation des questions suivent la situation (`ORDRES`, `QUESTION_SELON`) : à
  qui ne travaille plus, ce qu'il aimerait partager avant ce qu'il cherche.
- L'appel, son compte rendu, la mémoire résumée, le point de la semaine et les propositions
  spontanées suivent la même règle. Le modèle d'accueil parle aussi des « personnes d'expérience ».

**Anonymat.** « Ancien patron de X » dit qui c'est : les organisations passées ont leur rubrique,
entrent dans `identifiants`, et tout fait qui les cite sort de la fiche anonyme.
**Jamais gardé** : santé, famille, opinions, religion, finances privées, noms de personnes.

Tests : `test_creuser_puis_passer_a_la_suite`, `test_les_details_s_ajoutent_et_ne_trahissent_pas` ;
banc : `test_accueil_adapte` (un modèle joue la personne), cas `retraite_fr`.

## 2026-12-22 — Une seule question par message

« Que fait votre startup dans l'énergie et quel est votre principal défi ? » : on ne sait pas à quoi
répondre (Alexandre). Plusieurs de NOS consignes en demandaient deux (`QUESTION_SELON`, texte
`bienvenue`) : simplifiées. La règle est dans les prompts, à l'écrit comme à la voix, et
`services/questions.doubles` la vérifie à l'écrit : une double question est réécrite UNE fois avant
de partir. À la voix, rien ne se rattrape : sonde, 0 double sur 26 questions. Et le modèle ne déduit
plus (« ingénieur en énergie » + « startup » ≠ « startup dans l'énergie »).
Tests : `tests/test_questions.py` ; banc `test_accueil_adapte`.

## 2026-12-22 — Moins de compliments, des questions utiles aux rencontres, une vraie fin d'accueil

Essai d'Alexandre. (1) Un compliment avant CHAQUE question fait lourd : la consigne le demandait.
Le code décide maintenant (`orchestrateur._entree`) : droit à la question, une réaction une fois sur
trois. (2) BeRing ne conseille pas, il met en relation : on creuse ce qui aide à savoir qui
présenter (clients, entourage, ce qui manque), pas les détails techniques. À la voix, NOMMER
l'interdit (« défis techniques ») le soufflait au modèle : consigne positive, et trois questions au
plus par sujet. (3) La fin de l'accueil dit que BeRing vient de lui-même (la ronde proactive), puis
demande s'il cherche un profil (`profil_recherche`) ; pas si une demande est en cours, ni après un
appel, où la voix l'a déjà demandé. (4) Une sonde vocale a dit « gratuit » : BeRing ne sait pas si
c'est gratuit ou payant, l'équipe en parle.

## 2026-12-24 — L'autre angle et les sources externes

Demande d'Alexandre et de Lheo : quand le cercle n'a pas la bonne personne, le membre doit quand même
repartir avec quelque chose. Entre « proche » et « personne », deux niveaux de plus.

- **« angle »** (verdict du classement, rang 0) : un autre TYPE que celui demandé, mais dont la fiche
  dit qu'il a vécu ou résolu le même problème. Première recherche seulement, après « exact » et
  « proche », annoncé comme tel. Jamais en proactif ni en exploration.
- **Sources externes** : `bering/repertoire.py`, tiré du « Répertoire de renvois BeRing » (40 sources,
  lues le 24 décembre 2026). Le modèle choisit des numéros de lignes, le code filtre la région et la
  langue du site, trie par priorité et écrit les liens. Elles partent si personne ne convient, si une
  proposition n'a pas abouti, ou tout de suite (`immediat`) pour une urgence ou un métier réglementé.
- **La `piste` libre est supprimée** : le modèle y nommait des organismes belges de mémoire.
- `requests.referred_at` et `requests.referrals` gardent le besoin non couvert et ce qu'on a proposé.
- `verifier_liens` : chaque semaine, l'équipe est prévenue des liens morts.

**Écarts avec le document.** « En cas de doute, poser la question » : la condition d'accès est écrite
dans le message, le membre juge lui-même. « Pas si : aucun autre financeur » (finance&invest.brussels)
est assoupli : tel quel, il contredisait la demande de test n° 1.
**Trous du répertoire** : avocat néerlandophone, export et cession en Flandre, crise hors de Bruxelles.

Tests : `tests/test_renvois.py` ; banc : `test_renvoi` (les 20 demandes du document).

## 2026-12-24 — Les besoins non couverts

L'équipe doit savoir QUI inviter. Chaque demande sans profil « exact » est notée
(`requests.uncovered_at`), même si un « proche », un autre angle ou une source externe est proposé :
le profil demandé manque quand même. Un « exact » trouvé plus tard lève le besoin.
Une tâche à part (`qualifier_besoin`) donne le type (vocabulaire fermé, en clair, pour compter) et un
libellé court (chiffré). La commande `besoins [jours]` les classe par nombre de MEMBRES, puis de
demandes : un membre insistant ne fait pas une priorité. Les demandes expirées comptent, pas les
annulées ni les satisfaites. Les demandes d'avant cette date ne sont pas reprises.

Tests : `tests/test_besoins.py` ; banc : `test_besoin`.

## 2026-12-24 — Un expert demande comme tout le monde

Décision d'Alexandre : un expert peut lui aussi chercher quelqu'un. Le refus (`expert_pas_de_demande`)
est retiré, à l'écrit comme après un appel : même recherche dans le cercle, mêmes sources externes,
même suivi des besoins. Inchangé : BeRing ne le démarche pas (ni point de la semaine, ni proposition
spontanée), et il reste sollicité 4 fois sur 30 jours au plus.

Tests : `test_un_expert_demande_comme_tout_le_monde`, `test_un_expert_ouvre_aussi_une_demande_par_un_appel`.

## 2026-12-24 — La suggestion de la semaine

Retour de Lheo : beaucoup de membres ne savent pas à quoi BeRing peut leur servir. Après un appel ou
une réponse au point de la semaine (`suggerer`, 20 minutes plus tard, reporté s'il écrit encore) :
1. une personne, si le classement la juge « exact » (mêmes plafonds que le proactif) ;
2. sinon, une recherche à lancer, tirée d'un fait de ses nouvelles, et seulement si une fiche du
   cercle peut la servir. Deux boutons ; un simple « oui » écrit vaut le bouton ;
3. sinon, rien : une suggestion passe-partout ferait ignorer les suivantes.

Une au plus tous les 5 jours (moins de 7 : on ne répond pas toujours le même jour). Rien s'il a fait
une demande dans les 24 h, s'il en précise une, ou si une proposition est en cours. Pas pour un expert.
La recherche suggérée a son propre statut (`suggeree`) : en brouillon, elle aurait bloqué les
propositions proactives et compté dans ses trois demandes. La réponse du tour ne propose plus
elle-même de chercher quelqu'un : il aurait reçu deux propositions.

Banc (`test_suggestion`, six cas, trois essais chacun) : le premier prompt se taisait deux fois sur
trois en néerlandais, alors qu'un business angel qui coache des fondateurs était dans le cercle.
Précisé : celui qui connaît la situation « de l'autre côté » convient aussi.

Tests : `tests/test_suggestion.py`.
