# Guide

How sealwiki behaves in detail. Back to the [README](../README.md).

## 🛡️ How it keeps your memory complete

- **Gestures are seen:** commits, pushes, tags, files written by a tool, by the terminal or by an MCP tool, and what a terminal command really changed (two snapshots of the project frame it, even when it `cd`s elsewhere); failed calls and sessions killed mid-call too. Without its entry, the end of the turn is blocked, then further writes, then the close.
- **Requests are kept:** every request you make reaches the vault at the sealed close, one entry per session.
- **Decisions are kept:** when you state a decision in the conversation ("we go with SQLite", "from now on…"), the turn does not end until it is in the journal.
- **An entry settles only what it names:** one vague note cannot clear several gestures at once.
- **Every session of the project is checked** at the close, not only the last one.
- **One project, one memory:** the place decides. What you say in a project stays in its memory, whatever it is about; what you say outside any project goes to the one project Claude worked on to answer, or else to a personal memory of its own, `~/sealwiki-personal` (or `$SEALWIKI_PERSONAL`). A session run in a temporary folder (`/tmp`) is not kept.
- **The bridge:** a notepad shared by all your projects, `~/sealwiki-bridge/notes.md` (or `$SEALWIKI_BRIDGE`). Any project adds a note, every session sees the notes at its start (the newest 8,000 characters), and you edit the file as you like. Nothing confidential in it: every project reads it.
- **Crash-safe:** entries are verified before they are written and synced to disk; a line cut by a crash is set aside and the chain resumes; `sealwiki.py repair` chains the log again without losing an entry and keeps a copy.
- **Nothing lost at the end:** the seal records the size and fingerprint of the log; if its end disappears later (rollback, old copy, sync), `check`, `close --check` and the start-up resume say so.
- **Fails closed:** an internal error of a guard refuses rather than lets through.
- **Personal, on your computer only:** the memory never goes into git nor to GitHub. Git ignores it, and git itself refuses a push that would carry it, whoever types it (`--no-verify`, typed by you, goes around). A fresh copy is kept inside `.git` and put back if git wipes the folder (if you removed it on purpose, remove it again: the second time it stays away, and Claude tells you where the last copy is); every close makes another one in `~/.sealwiki/copies`. For an off-site copy, back up that folder to a disk of yours.
- **A memory an older version put in git?** `sealwiki.py keep-local` takes it out and leaves it whole on the disk. Versions already sent stay in the remote history until you rewrite it.

## 🤔 Why sealwiki

|                         | Retrieval memories (vector / graph stores) | **sealwiki**                                  |
|-------------------------|--------------------------------------------|-----------------------------------------------|
| Goal                    | find a past detail again                   | **prove** what was done and decided           |
| Who writes              | an AI summarises in the background         | the assistant, and a guard blocks if it skips |
| Storage                 | database, embeddings                       | Markdown files, readable by you               |
| Tamper evidence         | none                                       | SHA-256 chain, `check`, sealed closes         |
| Cost per session        | often extra model calls                    | no extra model service, but longer sessions (1.4–2.7× in our runs) |
| Dependencies / network  | services, packages                         | no dependency; one version check a day        |

Use sealwiki when the memory must be **reliable**: decisions you will be held to, long projects, several sessions or several assistants on the same code.

## 🚧 When not to use it

- You want an assistant that silently summarises everything: sealwiki asks for a journal entry instead.
- A decision only said in conversation is kept when it is phrased as a decision ("we go with…", "from now on…"); a hint between the lines is not.
- The seal proves the journal was not edited afterwards; it is not signed by a third party.

## 🇫🇷 Notes en français

**OVERVIEW À REVOIR** : si des décisions sont journalisées depuis le dernier sceau et que `overview.md` n'a pas bougé, la clôture refuse ; il faut relire l'overview et la mettre d'accord avec les décisions.

**Projets connus** : chaque projet ouvert une fois est inscrit dans `~/.sealwiki/projets.json`. Hors projet, le démarrage liste les projets connus, et un message qui nomme l'un d'eux fait proposer d'y travailler ; un projet dont le dossier n'existe plus est oublié.
