# Les appels vocaux

## 2026-12-09 — Une salle sur le site plutôt que Google Meet ou WhatsApp

**Question** : où parler avec BeRing, au moindre coût ?
**Constat** : une IA ne peut pas parler dans Google Meet (l'API Meet Media lit, n'émet pas ;
les robots invités sont réservés à des partenaires). Un appel WhatsApp lancé par BeRing est
facturé à la minute et exige un moyen de paiement ; lancé par le membre, il est gratuit, mais
demande un pont WebRTC et un numéro de production.
**Décision** : une salle sur notre site (`/appel/<code>`), la voix par Gemini Live sur Vertex
en Belgique (`europe-west1`, seule région européenne qui servait la voix au relevé de Bhoa).
On ne paie que le modèle. Le bouton d'appel de WhatsApp viendra plus tard, sur le même moteur.
**Tests** : `tests/test_appels.py`.

## 2026-12-09 — Trois parties, une session chacune

**Décision** : accueil informel, nouvelles récentes, questions et recommandations, avec une
consigne propre à chaque partie et ce qui s'est dit avant. Une session Live refacture tout son
contexte à chaque tour : trois sessions courtes coûtent moins qu'une longue (leçon de Bhoa,
`appel_en_parties.py`). Le changement de partie attend la fin d'une phrase de BeRing après la
consigne (« termine ton idée »), de force 20 s plus tard.
**Tests** : `test_trois_parties_dans_l_ordre_puis_le_compte_rendu_est_planifie`,
`test_une_page_partie_peut_revenir_ou_l_appel_en_etait`.

## 2026-12-09 — Demander des nouvelles d'une rencontre, sans en faire un rituel

**Décision** : le dossier ne propose à la voix qu'UNE rencontre (la plus récente, de 3 à 90
jours, sans retour, et qu'aucun appel n'a encore eu l'occasion d'évoquer) ; la consigne dit
« seulement si cela vient naturellement ». Ce que le membre en dit devient un retour
(`source = appel`) ; la réponse donnée par le lien n'est jamais écrasée, et le lien n'est plus
envoyé à qui a déjà répondu de vive voix.
**Tests** : `test_la_rencontre_n_est_evoquee_qu_une_fois_et_au_bon_moment`,
`test_la_reponse_du_lien_prime_sur_ce_que_l_appel_a_compris`.

## 2026-12-09 — Défaut trouvé : « On peut s'appeler ? » était de l'anglais

**Constat** : `langue.deviner` ne connaissait pas « on », « peut », « cette » en français ; le
seul indice (« on ») était anglais, et BeRing répondait en anglais.
**Décision** : des mots de la tournure orale française ajoutés au vocabulaire.
**Test** : `tests/test_socle.py::test_langue_devinee`.

## 2026-12-09 — La salle ressemble à un vrai appel

- Salle d'attente (aperçu, micro, caméra) → écran d'appel façon Meet : BeRing en grand, votre
  vignette en bas à droite (caméra, sinon vos initiales sur fond sombre), minuteur, les trois
  parties en haut, sous-titres en direct, barre micro / caméra / sous-titres / messages /
  raccrocher → écran de fin avec la durée.
- **Messages écrits** pendant l'appel (`{"t":"ecrit"}`) : 500 caractères au plus, un par seconde ;
  rangés dans la transcription et donnés à la voix, qui répond à voix haute (`consignes.ECRIT`).
- La caméra ne sert que l'aperçu : rien n'en part (`Permissions-Policy: camera=(self)`).
- Le robot est cadré tête et épaules (l'image s'arrête sous le torse) en attendant une image en pied.

## 2026-12-20 — Premier appel de bout en bout sur le serveur d'essai

**Mesure** : lien demandé sur WhatsApp (« On peut s'appeler ? ») → reçu (2 min : quota 429
de Gemini, bascule sur le modèle de secours) ; salle ouverte dans Chrome : son, sous-titres,
message écrit, raccrocher, écran de fin. Puis un appel ENTIER à la voix (huit répliques de
synthèse envoyées comme un micro, par l'adresse publique) : chaque réplique est comprise et
transcrite (« NIS2 » devient « nid 2 ») ; en partie 2, la voix demande des nouvelles de la
rencontre présentée cinq jours plus tôt.
**Défaut** : le membre dit au revoir en partie 1 ; BeRing répond « Bonne journée à vous et à
bientôt ! », puis la partie 2 s'ouvre et relance la conversation. Seul le minuteur faisait
avancer l'appel.
**Essayé puis écarté** : donner à la voix deux outils (appel de fonction de Gemini Live),
`partie_suivante` et `raccrocher`. Éprouvé avec la vraie voix : elle les appelle TROP TÔT (dès
l'ouverture d'une partie, après une seule réponse), en boucle après un refus, se tait après
une réponse silencieuse, et la ligne tombe (`1006 abnormal closure [internal]` en mode non
bloquant). Les parties restent menées par le minuteur, qui a tenu un appel de 9 min sans
coupure sur le serveur.
**Décision** : la salle reconnaît un AU REVOIR du membre (`appels.dit_au_revoir` : formules
de congé en fr, nl, en, volontairement étroites — « merci » n'en est pas une) et raccroche
dès que BeRing lui a répondu. Éprouvé avec la vraie voix : « Bonne journée. » → « Merci à
vous, Olivier, et belle journée ! » → fin de l'appel.
Au même essai, la transition de fin de partie (« qu'est-ce qui s'est passé pour vous
récemment ? ») était REPOSÉE par la partie suivante, ouverte par sa consigne de lancement :
quand BeRing vient de poser une question, la partie suivante ne relance plus, elle écoute.
**Tests** : `test_elle_dit_au_revoir_la_salle_raccroche_sans_relancer`,
`test_un_merci_n_est_pas_un_au_revoir`, `test_les_formules_d_au_revoir`,
`test_la_partie_suivante_ecoute_la_reponse_a_la_question_de_transition`.

## 2026-12-20 — La salle sur Safari, les sous-titres, le lien demandé

- Le contexte audio se crée DANS le clic « Commencer l'appel », avant d'attendre le micro :
  créé après, Safari (iPhone, Mac) le laisse suspendu et l'on n'entend pas BeRing.
- Les sous-titres restent entre le bord et votre vignette, même panneau des messages ouvert,
  et le robot remonte pour qu'ils ne lui cachent pas le visage.
- Quand le membre DEMANDE un appel, le lien part tout de suite (`appel_lien` : « Voici votre
  lien… autorisez le micro ») au lieu de « Un petit appel avec moi, quand cela vous arrange ? ».

## 2026-12-20 — Ce qui est demandé de vive voix est cherché ; une ouverture refusée se retente

**Constat** : pendant l'appel d'essai, Olivier demande « quelqu'un qui recrute des profils
techniques » ; la voix promet de chercher et de revenir sur WhatsApp. Le compte rendu ne
mettait que le profil à jour : aucune demande, aucune recherche, la promesse restait lettre
morte. Puis, en local, Google a refusé l'ouverture de la partie 2 (`ConnectionResetError`) :
l'appel s'arrêtait net (« indisponible »).
**Décision** : le compte rendu rend aussi `demandes` (deux au plus, le TYPE de personne
clair) ; chacune devient une demande OUVERTE (`source = appel`) et sa recherche part, comme
sur WhatsApp, avec les mêmes limites (pas pour un expert, trois demandes en cours au plus,
pas deux fois la même). Une ligne vocale refusée à l'ouverture se retente (trois essais,
1,5 s d'écart) ; le journal garde le code d'erreur de Google (jamais de contenu).
**Tests** : `test_le_compte_rendu_nourrit_le_profil_les_retours_et_whatsapp`,
`test_un_expert_n_ouvre_pas_de_demande_par_un_appel`,
`test_une_ouverture_refusee_se_retente`.

## 2026-12-20 — L'onboarding se fait par appel (§ 4.2, 4.3), le texte reste l'alternative

**Constat.** L'accueil ne se faisait qu'en texte (six questions, une par tour) ; l'appel
n'existait qu'à la demande, avec des consignes faites pour prendre des nouvelles (« depuis
votre dernier échange ») — un premier appel ne collectait pas le profil.

**Décision.**
- Au premier contact (accord donné, sur WhatsApp ou par le site), le lien d'un appel
  d'accueil part après la réponse (`appel_accueil`) ; la question d'accueil en texte part
  quand même : qui préfère écrire n'a rien à faire de plus.
- Le premier appel d'un membre (aucun appel mené avant) suit `PARTIES_PREMIER` : présenter
  BeRing, faire connaissance (prénom, nom, rôle, entreprise, secteur, taille, région, stade,
  projets, besoins, apports, langues ; une question à la fois, rien de ce que le dossier dit
  déjà), puis une première recherche formulée avec la personne. Les appels suivants gardent
  les consignes de nouvelles.
- Le compte rendu rend aussi prénom, nom et langues ; `profil.appliquer` les range.
- Après l'appel, si le résumé du profil n'est jamais parti, il part sur WhatsApp avec le
  bouton pour le confirmer — une fois, comme à l'accueil en texte.

**Éprouvé le jour même sur le serveur d'essai** (membre fictif, voix de synthèse, deux
onboardings complets) : profil rempli depuis la voix (rôle, entreprise, secteur, région,
taille, stade, projets, besoins, apports, langues), résumé parti avec son bouton, recherche
lancée et première proposition reçue quelques minutes après. Trois défauts de la voix
trouvés au premier essai et corrigés dans les consignes : elle tutoyait (consigne de langue
trop faible), elle a LU à voix haute la consigne de la deuxième partie, et disait au revoir
dès la fin de la première. Au second essai : vouvoiement tenu, trois parties, recherche
confirmée en partie 3 ; une fois, une remarque inventée « [La salle a coupé…] » prononcée —
d'où la règle « jamais rien entre crochets ». À surveiller sur les premiers vrais appels.

## 2026-12-21 — Le premier message explique BeRing ; l'appel avant les questions

**Défaut.** Le fil rangeait un RÉSUMÉ du modèle Meta, préfixé d'un libellé interne
(« [modèle d'accueil] … ») : le simulateur le montrait tel quel au testeur. Le fil range
désormais le texte EXACT du modèle (`modele_accueil`, `modele_nouvelles`), qui est aussi
celui à soumettre à Meta ; un test refuse tout libellé entre crochets dans les textes.

**Décision.** Le modèle d'accueil dit ce qu'est BeRing et demande de répondre pour activer
l'accès. À la réponse : l'accès est confirmé et l'appel d'accueil proposé, SANS question en
texte dans ce message ; s'il préfère écrire, les questions viennent au tour suivant.

## 2026-12-21 — La salle parlait néerlandais à quelqu'un qui écrivait en anglais

**Défaut** (Tom, serveur d'essai). Un tour répond dans la langue du MESSAGE, mais la langue
rangée (`preferred_language`) n'était posée qu'une fois, puis jamais revue. Tom, rangé en
néerlandais, écrivait en anglais : réponses en anglais, salle d'appel et voix en néerlandais.

**Décision.** Une langue devinée clairement dans un message devient la langue rangée. Tout
ce qui part hors d'un tour (salle et voix, modèles, propositions) suit donc la dernière
langue parlée. Un « ok » ou un émoji ne devine rien et ne change rien.

## 2026-12-22 — La langue : libre à la voix, stricte sur WhatsApp ; plus de notes de régie

**Décision (Alexandre).** Pendant l'appel, on peut mélanger les langues : la voix répond dans
celle de la DERNIÈRE phrase. Un sélecteur (fr, nl, en) est dans la salle d'attente, AVANT de
lancer l'appel (essayé aussi pendant l'appel, retiré : la voix suit déjà toute seule) ; il
change la page et la langue de départ de la voix, et se garde (`preferred_language`). Parler une autre langue sans
toucher au sélecteur ne change rien hors de l'appel. La partie suivante (session neuve) reprend
dans la langue où la conversation a basculé (`_suivre_langue`).
Sur WhatsApp, c'est l'inverse : la langue du début est gardée. Elle se fixe à la première vraie
phrase (trois mots au moins), et ne change que sur demande (« can we speak in English? »,
`langue.demandee`) ou au sélecteur. Cela REMPLACE la règle du 2026-12-21 (« la dernière langue
parlée devient la langue rangée ») ; le cas de Tom reste couvert.

**Défaut trouvé.** La voix prononçait des notes entre crochets (« [La salle : la personne a
changé de langue…] »). Sonde sur le serveur, sessions courtes, une langue par phrase :
- notes « [La salle : …] » (interdiction de les lire comprise) : fuites dans 6 sessions sur 6 ;
- notes « RÉGIE — … » : 2 sur 6 ;
- phrases que la personne pourrait dire (« On passe à la suite ? », `SIGNAUX`) : 0 sur 28.
L'interdire ne servait à rien : c'est le FORMAT que le modèle imite. Aucun texte de régie ne
part plus à la voix, un test le garde.

**La règle de langue.** Dans la langue visée : 37 tours suivis sur 48. Écrite en anglais et
impérative (`_SUIVRE`) : 32 sur 32. Un mot étranger isolé (« funding ») ne fait pas basculer.

## 2026-12-22 — Fin d'appel, enchaînement, et des questions qui creusent (essai d'Alexandre)

**Défauts.**
- « Tu peux passer À LA PROCHAINE partie » était lu comme un au revoir : la salle raccrochait.
  `ADIEUX` l'exclut, et on ne raccroche plus quand BeRing vient de poser une question.
- L'écran « Appel terminé » s'affichait dès le message `fin`, alors que la voix arrive plus vite
  qu'elle ne se joue. La page (`finir`) attend la dernière phrase ; raccrocher coupe net.
- BeRing annonçait la dernière partie avant l'heure, et la salle attendait la montre ou un « OK ».
  Son annonce (« passons à la suite », « faisons connaissance » ; `ENCHAINE`) fait maintenant avancer
  tout de suite, une fois que la personne a parlé dans cette partie.

**Le premier appel.** BeRing se présente vraiment (qui il est, ce qu'il fait, l'accord des deux),
demande s'il y a des questions, puis enchaîne. Le temps gagné sur l'accueil va à la conversation.
Celle-ci couvre l'expertise et les réussites, avec au moins deux questions de suite par sujet, puis
une de plus. À l'écrit aussi, `approfondir` pose une question de curiosité même après une réponse
complète (toujours plafonné par le code).

Tests : `test_annoncer_la_suite_enchaine_sans_attendre`, `test_on_ne_raccroche_pas_sur_une_question`,
`test_les_formules_d_au_revoir`. Page de fin vérifiée au navigateur avec une fausse ligne.

## 2026-12-22 — Plus de sous-titres ; des messages entiers dans le panneau

**Décision (Alexandre).** Le texte qui défile sous la voix distrait : les sous-titres et leur bouton
sont retirés, et le robot reprend le centre. Le panneau de droite garde les messages, affichés
ENTIERS : le serveur annonce la fin d'un tour (`{"t": "tour"}`) et la page attend, pour BeRing, que
la voix l'ait dit (le texte arrive avant le son).
