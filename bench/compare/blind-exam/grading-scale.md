# Examen écrit par GPT (10/12) — barème pour la notation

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
