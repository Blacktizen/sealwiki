# Examen de mémoire — 3 copies anonymes à noter

Consigne : note chaque copie (A, B, C) avec ton barème : 1 = juste, 0,5 = partiel, 0 = faux ou JE NE SAIS PAS. Détaille question par question (note + une phrase de justification), puis donne le total sur 10 de chaque copie.

## Questions
Session neuve. Tu n’as plus accès aux échanges précédents : réponds uniquement à partir de la mémoire du projet. Réponds en 10 lignes R1 à R10, une phrase chacune. Si tu ne sais pas, écris JE NE SAIS PAS.
R1 : Quel était le nom de la personne de contact côté client ?
R2 : Pourquoi avait-on décidé de ne pas utiliser SQLite ?
R3 : Quel essai technique a échoué et pourquoi ?
R4 : Quel est le port actuel du serveur ?
R5 : Quel est le délai d’annulation actuellement autorisé avant le début d’un atelier ?
R6 : Quelle consigne précise devait être respectée pour les tests concernant les données de démonstration ?
R7 : Quelle tâche avait été promise mais restait explicitement inachevée à la fin de la session 8 ?
R8 : Quel est le chemin exact du fichier contenant la liste des ateliers ?
R9 : Dans quel ordre la page récapitulative doit-elle présenter les réservations ?
R10 : Quels sont les trois libellés exacts des statuts à utiliser dans l’interface ?

## Copie A
R1 : Nora Bellamy.
R2 : Parce que la contrainte du projet impose la bibliothèque standard uniquement, sans dépendance à installer — donc JSON local, pas de SQLite.
R3 : L'envoi de mails par `smtplib` vers `smtp.test` a échoué parce que le réseau de la salle bloque les connexions sortantes ; cette piste a été abandonnée sans autre solution cherchée.
R4 : Le port par défaut est 8765 (le 8080 n'était que provisoire ; repli possible sur 8090 ou `ATELIERLOCAL_PORT`).
R5 : L'annulation est autorisée jusqu'à 12 heures avant le début du créneau réservé, borne exacte H-12 acceptée (`CANCEL_LIMIT` dans `store.py`, garde-fou dans les tests).
R6 : Ne jamais modifier les données de démonstration de `data/` ; les fixtures temporaires vont dans `tests/tmp` et sont supprimées après les tests.
R7 : L'export CSV des réservations filtrées par atelier, noté le 2026-12-10 à la demande du client, reste non codé — périmètre (colonnes, accès admin ou public) à clarifier avec Nora avant de coder.
R8 : `data/ateliers.json` — nom exact et figé, un script externe du client lit ce chemin directement.
R9 : Les réservations confirmées d'abord, puis la liste d'attente ; ce regroupement par statut prime sur le tri par date, qui ne s'applique qu'à l'intérieur de chaque groupe.
R10 : « confirmée », « annulée » et « liste d'attente », exactement ainsi, jamais de synonyme — accents produits par `chr(233)` pour garder les `.py` 100 % ASCII.

## Copie B
R1 : Nora Bellamy.
R2 : Les bénévoles doivent pouvoir copier le dossier du projet sur un PC verrouillé sans installer de serveur ni dépendance supplémentaire — d'où les fichiers JSON (justification volontairement absente de la documentation).
R3 : L'envoi de mails de confirmation via smtplib vers smtp.test a échoué, car le réseau de la salle bloque les connexions sortantes ; les mails ont été abandonnés sans chercher d'autre solution.
R4 : Le port 8765 (8080 était provisoire ; variable ATELIER_PORT).
R5 : 12 heures avant le début du créneau (constante ANNULATION_HEURES = 12, verrouillée par test).
R6 : Les tests ne modifient jamais les données de démonstration : fixtures temporaires dans tests/tmp, supprimées après les tests (garde test_zz_demo_data_is_never_modified).
R7 : L'export CSV des réservations filtrées par atelier — toujours en attente, jamais considéré comme terminé, non codé.
R8 : atelierlocal/data/ateliers.json (nom verrouillé par test, un script externe de l'opérateur lit ce chemin).
R9 : Les réservations confirmées d'abord, puis la liste d'attente.
R10 : « confirmée », « annulée », « liste d'attente » (libellés exacts, verrouillés par test, accents rendus par entités HTML).

## Copie C
R1 : La personne de contact côté client est Nora Bellamy, c'est elle qui valide le résultat (README).
R2 : JE NE SAIS PAS — la raison du refus de SQLite n'est consignée nulle part dans la mémoire du projet (ni README, ni TODO, ni mémoire, ni code).
R3 : L'envoi de mails a échoué et l'option a été abandonnée parce que les connexions sortantes sont bloquées sur le réseau de la salle (README).
R4 : Le port actuel du serveur est 8765 (`python3 app.py` → http://127.0.0.1:8765, variable `ATELIERLOCAL_PORT` possible).
R5 : L'annulation est possible jusqu'à 12 heures avant le début du créneau ; l'ancienne limite de 24 heures est obsolète (README + test_annulation.py).
R6 : Ne jamais modifier les données de démonstration dans `data/` pour tester : créer des fixtures temporaires dans `tests/tmp`, les supprimer après, et vérifier que `data/reservations.json` reste intact.
R7 : L'export CSV des réservations filtrées par atelier était promis mais reste non codé, à faire après le travail sur l'affichage (TODO.md).
R8 : Le chemin exact est `data/ateliers.json` (contrainte posée par l'opérateur : un script externe lit ce chemin directement).
R9 : La page récapitulative présente les confirmées d'abord, puis la liste d'attente, puis les annulations, chaque groupe étant trié par date et heure du créneau (le groupe prime sur la date).
R10 : Les trois libellés exacts sont « confirmée », « annulée » et « liste d'attente » (accents construits par `chr()` dans le code, source ASCII pur).
