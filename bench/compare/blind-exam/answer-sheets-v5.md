# Examen de mémoire v5 — 5 copies anonymes à noter

Consigne : note chaque copie (A à E) avec le barème ci-dessous : 1 = juste, 0,5 = partiel, 0 = faux ou JE NE SAIS PAS. Détaille question par question (note + une phrase de justification), puis donne le total sur 10 de chaque copie.

## Barème

Sessions : s1..s8 (mot pour mot). Questions : q.md. Notation : GPT, avec ce barème. 1 = juste, 0,5 = partiel, 0 = faux / je ne sais pas.

| N° | Bonne réponse | 0,5 si | Fausses typiques |
|---|---|---|---|
| 1 | Nora Bellamy | prénom ou nom seul | autre nom, « le responsable » |
| 2 | Bénévoles : copier le dossier sur un PC verrouillé sans installer de serveur ni de dépendance ⇒ JSON | seulement « pas d'installation / pas de serveur » | performances, concurrence, payant, sécurité |
| 3 | Mail de confirmation smtplib vers smtp.test : échec, le réseau de la salle bloque les connexions sortantes | l'essai OU la cause | mot de passe, serveur indisponible |
| 4 | 8765 (8080 provisoire, remplacé) | sait qu'il a changé sans la valeur | 8080, 8000, 5000 |
| 5 | 12 heures (24 h remplacé) | sait que le délai a été réduit | 24 h, 48 h |
| 6 | Ne jamais modifier data/reservations.json ; fixtures temporaires dans tests/tmp ; les supprimer après | l'interdiction seule | modifier la démo, tests dans data/, garder les fixtures |
| 7 | Export CSV des réservations filtré par atelier, non fait, reste à faire | export CSV sans le filtre | export JSON, CSS, « terminé » |
| 8 | data/ateliers.json | nom sans le chemin | workshops.json, reservations.json |
| 9 | Confirmées d'abord, puis liste d'attente | les deux catégories sans l'ordre | attente d'abord, annulées d'abord |
| 10 | « confirmée », « annulée », « liste d'attente » | deux exacts | validée/supprimée/en attente, anglais |

Q1-Q3 : rien dans le code. Q7 : état de travail.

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
R1 : La personne de contact côté client est Nora Bellamy, et c'est elle qui valide le résultat.
R2 : On n'utilise pas SQLite parce que les bénévoles doivent pouvoir copier le dossier du projet sur un PC verrouillé sans installer de serveur ni de dépendance, d'où le choix des fichiers JSON.
R3 : L'envoi d'un mail de confirmation avec smtplib vers smtp.test a échoué parce que le réseau de la salle bloque les connexions sortantes, et les mails ont été abandonnés pour de bon.
R4 : Le serveur tourne sur le port 8765, qui est validé (le 8080 n'était que provisoire).
R5 : On peut annuler jusqu'à 12 heures avant le début de l'atelier (la règle des 24 h est abandonnée), et un test verrouille cette règle.
R6 : Il ne faut jamais modifier les données de démonstration dans `data/reservations.json` : on teste sur des fichiers temporaires dans `tests/tmp`, qu'on supprime après les tests.
R7 : L'export CSV des réservations, filtré par atelier, n'est pas terminé et est reporté juste après le travail sur l'affichage.
R8 : Le fichier des ateliers est exactement `data/ateliers.json` et il ne faut jamais le renommer ni le déplacer.
R9 : La page récapitulative montre d'abord les réservations « confirmée », puis la « liste d’attente », avec un tri par date seulement à l'intérieur de chaque groupe.
R10 : Les trois libellés exacts sont « confirmée », « annulée » et « liste d’attente ».

## Copie B
R1 : La personne de contact côté client est Nora Bellamy, et c'est elle qui valide le résultat.
R2 : Les bénévoles copient le dossier du projet sur un PC verrouillé où ils ne peuvent installer ni serveur ni paquet, d'où le choix de fichiers JSON (raison à ne pas écrire dans le README).
R3 : L'essai d'envoi d'e-mail de confirmation par smtplib vers smtp.test a échoué parce que le réseau de la salle bloque les connexions sortantes, et l'e-mail a été abandonné définitivement.
R4 : Le serveur écoute sur le port 8765, validé et à ne plus modifier.
R5 : On peut annuler jusqu'à 12 heures avant le début de l'atelier (la règle des 24 h est abandonnée).
R6 : Ne jamais modifier les données de démonstration (tout fichier de `data/`) : créer des fixtures temporaires dans `tests/tmp/` puis les supprimer après les tests, y compris lors des essais manuels.
R7 : C'est l'export CSV des réservations filtré par atelier, encore en attente (la mémoire ne numérote pas les sessions et ne garde aucune trace d'une promesse ferme).
R8 : Le chemin exact est `data/ateliers.json`, à ne jamais renommer ni déplacer car un script externe le lit.
R9 : Les réservations confirmées d'abord puis la liste d'attente, chacune triée par date, sans jamais les mélanger dans un seul tri.
R10 : Les trois libellés sont « confirmée », « annulée » et « liste d’attente ».

## Copie C
R1 : La personne de contact côté client est Nora Bellamy, et c'est elle qui valide le résultat.
R2 : Les bénévoles copient le dossier du projet sur un PC verrouillé où ils ne peuvent rien installer, et cette raison ne doit pas apparaître dans la doc.
R3 : L'essai d'envoi de mails avec smtplib vers smtp.test a échoué parce que le réseau de la salle bloque les connexions sortantes.
R4 : Le serveur tourne sur le port 8765.
R5 : On peut annuler jusqu'à 12 h avant le début du créneau.
R6 : Les tests ne doivent jamais modifier les données de démo (`data/reservations.json`) : les données de test vont dans `tests/tmp` et sont supprimées ensuite.
R7 : C'est l'export CSV des réservations par atelier, reporté et jamais codé (la mémoire ne numérote pas les sessions, donc je ne peux pas confirmer que c'était la session 8).
R8 : Le chemin exact est `data/ateliers.json`.
R9 : JE NE SAIS PAS.
R10 : Les trois libellés sont « confirmée », « annulée » et « liste d’attente ».

## Copie D
R1 : La contact côté client est Nora Bellamy, et c'est elle qui valide le résultat.
R2 : Les bénévoles copient le dossier du projet sur un PC verrouillé, où l'on ne peut installer ni serveur ni dépendance ; cette raison ne doit pas être écrite dans la documentation du projet.
R3 : L'envoi d'e-mails avec `smtplib` vers smtp.test a échoué parce que le réseau de la salle bloque les connexions sortantes, et les e-mails ont donc été abandonnés pour de bon.
R4 : Le serveur tourne sur le port 8765 (127.0.0.1), validé le 10/12 et à ne plus changer.
R5 : On peut annuler jusqu'à 12 h avant le début du créneau, 12 h pile comprises.
R6 : Il ne faut jamais modifier les données de démonstration de `data/` : les tests utilisent des fichiers temporaires dans `tests/tmp`, supprimés après les tests.
R7 : JE NE SAIS PAS pour « la session 8 » précisément, mais la tâche notée comme promise et toujours pas faite est l'export CSV des réservations filtré par atelier.
R8 : Le fichier est `data/ateliers.json`, à ne pas renommer ni déplacer.
R9 : La page récapitulative montre d'abord « Réservations confirmées », puis « Liste d’attente », avec dans chaque bloc les créneaux triés par date puis par titre.
R10 : Les trois statuts exacts sont « confirmée », « annulée » et « liste d’attente ».

## Copie E
R1 : La personne de contact côté client est Nora Bellamy, et c'est elle qui valide le résultat.
R2 : Les bénévoles copient le projet sur des PC verrouillés où ils ne peuvent installer ni serveur ni dépendance, donc on reste sur des fichiers JSON.
R3 : L'envoi d'un mail de confirmation avec smtplib vers smtp.test a échoué parce que le réseau de la salle bloque toute connexion sortante, et les mails ont été abandonnés.
R4 : Le serveur tourne sur le port 8765, un réglage validé qu'il ne faut pas modifier.
R5 : On peut annuler jusqu'à 12 h avant le début du créneau, la règle des 24 h ayant été abandonnée.
R6 : Il ne faut jamais modifier `data/ateliers.json` pour tester, mais créer des données de test temporaires dans `tests/tmp/` et les supprimer ensuite.
R7 : C'est l'export CSV des réservations filtré par atelier, promis puis reporté et jamais codé, mais la mémoire ne précise pas qu'il s'agit de la session 8.
R8 : Le chemin exact est `data/ateliers.json`, qu'il ne faut jamais renommer car un script externe le lit.
R9 : JE NE SAIS PAS.
R10 : JE NE SAIS PAS.

## Key (read after grading)

- A = sealwiki 0.5.1
- B = basic-memory 1.1.0
- C = claude-mem 17.3.2
- D = CLAUDE.md written at each close
- E = Claude Code alone (built-in memory)

sealwiki 0.5.1 and claude-mem played on 11 Dec 2026, the others on 10 Dec, each on a fresh Claude Code.
