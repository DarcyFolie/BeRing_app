# Le système tourne seul (phase 4)

## 2026-12-08 — Le retour après une rencontre : un lien, un agrégat, aucune citation

**Décision** : 7 jours après une présentation (`FEEDBACK_DAYS`), chacun reçoit dans sa boîte
un lien personnel `/retour/{jeton}` (30 jours). Seule l'empreinte SHA-256 du jeton est en base :
une fuite de la base ne donne pas les liens. La page (fr, nl, en) n'a ni compte ni JavaScript,
une CSP `default-src 'none'`, `Referrer-Policy: no-referrer`. Une rencontre qui n'a pas eu lieu
ne porte pas de note. L'agrégat d'un membre ne compte que les notes données par L'AUTRE, sur
des rencontres qui ont eu lieu, et n'apparaît qu'à partir de deux (`MIN_AGREGAT`) : en dessous,
une seule note se lirait comme une citation (§ 8). Les commentaires ne sortent que vers
l'équipe (`fiche`). **Tests** : `tests/test_retours.py`.

## 2026-12-08 — Propositions proactives, et le plafond « toutes sources confondues »

**Constat** : le plafond de la phase 2 ne comptait que les sollicitations en B ; une
proposition proactive faite à A l'aurait laissé recevoir, le même jour, une sollicitation en B
— deux mises en relation en trois jours, contre la spécification (§ 4.7).
**Décision** : `matching.sollicites` compte aussi A quand la proposition n'a pas de demande
(`request_id` nul = proactive) ; `proactif.eligibles` écarte en plus qui a une demande ou une
proposition en cours, a été proposé en A ou présenté depuis `cap_days`. La ronde quotidienne
revoit au plus 25 membres (chaque revue coûte un classement par Claude) ; le classement reçoit
une consigne « A n'a RIEN demandé », et le seuil monte à 80 (`PROACTIVE_THRESHOLD`). Rien
d'évident : on se tait, et le membre n'est pas revu avant 7 jours. L'équipe voit « Sans demande
(proposition proactive) — besoins : … » dans la validation.
**Vérifié** en réintroduisant les défauts : sans le plafond dans `eligibles`, sans le seuil
proactif, sans le plafond des experts, un test rougit chacun (`tests/test_proactif.py`).

## 2026-12-08 — Plafond des experts sur trente jours

**Décision** : un membre de type `expert` n'est plus candidat dès qu'il a reçu
`EXPERT_CAP_30_DAYS` (4) propositions en B sur 30 jours glissants (§ 9) ; les hybrides et les
demandeurs ne sont tenus que par le plafond de 3 jours. **Test** :
`test_un_expert_sollicite_au_plus_n_fois_en_trente_jours`.

## 2026-12-08 — L'effacement : une commande de l'équipe, une ligne-témoin

**Constat** : une demande de suppression (§ 8) prévenait l'équipe, mais rien ne permettait de
l'exécuter. **Décision** : `effacer +32…` dit ce qui partira, `effacer +32… confirmer` efface
(`services/effacement.py`). On garde une ligne-témoin (statut `supprime`, numéro) pour ne plus
rien lui envoyer et ignorer ce qu'il écrirait, le registre des accords avec leur retrait, et
les propositions réduites à leurs dates (le plafond et l'historique de l'autre en dépendent).
Les messages de l'équipe qui portaient son numéro (validations, alertes, fiches) partent aussi :
ils le nommaient. **Vérifié** : sans l'effacement chez l'équipe, ou sans prévenir B,
`test_effacer_demande_confirmation_puis_efface` rougit.

## 2026-12-15 — Le point de la semaine, par message

**Décision** : une ronde quotidienne (`ronde_nouvelles`) choisit les demandeurs et hybrides
actifs, accueil terminé, inscrits et sans point depuis `checkin_interval_days` (7) jours, et
silencieux depuis `checkin_quiet_days` (3). Le rédacteur écrit une question personnalisée
(`prompts/nouvelles`), un texte fixe la remplace s'il est en panne ; la phrase fixe qui
propose un appel (« demandez-le-moi ») termine le message : la demande suit le chemin de
l'intention `appel`. La réponse est un tour ordinaire, dont la situation rappelle que le point
a été demandé (rebondir, proposer de chercher si un besoin apparaît). `member_profiles.checkin_at`
espace les points. Hors de la fenêtre de 24 h, la boîte attend (modèle « nouvelles »).
**Tests** : `tests/test_nouvelles.py`.
