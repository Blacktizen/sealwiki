# demo-app - where we stand
updated: 2026-12-02

- A small notes app (`notes.py`), single user.
- **Storage: SQLite**, not PostgreSQL (decided 2026-12-01: one user, no server to run).
- Notes are stored as JSON lines (`notes.py`, commit 3f2a1c0).
- The server stays on **port 8080**: the reverse proxy already points there.
- Next: [[todo]].
