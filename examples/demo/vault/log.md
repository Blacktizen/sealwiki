# Log - append-only, sealed

## [2026-12-07 00:00] setup
Decision: vault created by vault_new.py
<!-- chain prev=0000000000000000000000000000000000000000000000000000000000000000 hash=1518d9b6c9ba92130a1e9124b7ca73f759bffb3faf818b2d5a772a3d527546be -->

## [2026-12-01 10:12] Storage: SQLite, not PostgreSQL
Decision: SQLite file next to the app
Why: single user, no server to run
<!-- chain prev=1518d9b6c9ba92130a1e9124b7ca73f759bffb3faf818b2d5a772a3d527546be hash=8296e7d7f6aff17cfee0d28afe5b35eacaac3208fcc1893ad85b176c71d035ef -->

## [2026-12-01 10:40] commit 3f2a1c0: add notes.py
Files: notes.py
Decision: notes stored as JSON lines
<!-- chain prev=8296e7d7f6aff17cfee0d28afe5b35eacaac3208fcc1893ad85b176c71d035ef hash=3cfaec56d2b2e9c7c7bd3ba3353b01cf08bd10ecf33f4ecef040ce64c4560a10 -->

## [2026-12-02 09:05] Port 8080 kept
Decision: the server stays on 8080
Why: the reverse proxy already points there
<!-- chain prev=3cfaec56d2b2e9c7c7bd3ba3353b01cf08bd10ecf33f4ecef040ce64c4560a10 hash=cfa5c0cbcb0bc57691180585831223a2cfcf2c1c29fa8ecafb6f639a3fce8c9f -->
