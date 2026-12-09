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
