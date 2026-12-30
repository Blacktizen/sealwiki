<div align="center">

# 🔏 sealwiki

**The decision log your project should have, kept for you while you work with Claude Code.**

Every change and every stated decision goes into a sealed Markdown journal, on your computer.
The next session starts from it.

[![tests](https://github.com/Blacktizen/sealwiki/actions/workflows/tests.yml/badge.svg)](https://github.com/Blacktizen/sealwiki/actions/workflows/tests.yml)
![version](https://img.shields.io/badge/version-0.7.0-blue)
![python](https://img.shields.io/badge/python-3.10%2B-3776AB)
![dependencies](https://img.shields.io/badge/dependencies-0-brightgreen)
![telemetry](https://img.shields.io/badge/telemetry-none-brightgreen)
[![license](https://img.shields.io/badge/license-MIT-green)](LICENSE)

Plain Markdown · on your computer only · SHA-256 sealed journal · zero dependencies · no telemetry · no extra AI calls

**Measured on real GitHub projects (django, 18 settings that changed):** asked for the value *before* the current one, sealwiki finds **18/18**. Nothing to write by hand: sealwiki has each change and each stated decision recorded as you work. [Details and limits](#-measured-on-real-projects-12-dec-2026-sealwiki-052)

[Quick start](#-quick-start) · [How it works](#%EF%B8%8F-how-it-works) · [What you see](#-what-you-see) · [Why sealwiki](#-why-sealwiki) · [How it keeps memory complete](#-how-it-keeps-your-memory-complete) · [Report a problem](#-young-and-improving-with-every-release) · [FAQ](#-faq) · [Français](#-en-français)

</div>

<p align="center"><img src="docs/demo.svg" alt="sealwiki demo: start banner, R1 blocks a commit without a journal entry, a tampered journal is detected" width="860"></p>

> [!IMPORTANT]
> **One thing to remember: say "close" before you leave.** The close saves the session into the project's
> memory. Any language works ("close", "clôture", "cierra", "schließen"…), or type `/sealwiki:close`.

---

## ✨ What it does

Most AI memory tools help the assistant **remember**. sealwiki makes the assistant **keep a record you can trust**:

- **📝 Every action leaves a trace (rule R1).** A commit, a push or a file written without a journal entry blocks the end of the turn until the entry is written. Nothing slips through silently.
- **🔒 The journal is sealed.** Each entry is chained to the previous one with SHA-256. Editing or deleting an old entry breaks the chain, and `check` says where.
- **🔁 Every session starts where the last one stopped (rule R2).** At start-up, Claude gets the project overview, the open todos and the latest decisions — read from your files, nothing invented.
- **✅ A verifiable close.** `close --check` looks for any recorded change or decision left without an entry, then `close --seal` seals the session.
- **🪶 Light.** Python standard library only, no database, no server, no model call. Your notes never leave your machine; the only network access is one request a day to GitHub, to read the latest version number. Your memory is a folder of Markdown files on your computer, never in git.

## 🚀 Quick start

Inside Claude Code:

```
/plugin marketplace add Blacktizen/sealwiki
/plugin install sealwiki@sealwiki
```

Restart Claude Code. That's it.

1. **Open any project folder.** No memory yet? sealwiki makes sure one exists before the first file is written: the folder gets its own `vault/` straight away, without a question. If it is really a part of another project, say “attach it to” and its name, at any time (`sealwiki.py attach` does it in one command): from then on it uses that project's memory.
2. **Work as usual.** Every change and every decision goes into the project's journal, on its own.
3. **Say "close" before leaving.** Claude writes where the project stands and seals the session. Tomorrow, ask "where were we?": Claude starts where you stopped.

Check everything at any time with **`/sealwiki:doctor`**: one OK or FAIL line per component, with the exact fix for every FAIL.

> Requires Python 3.10+ on macOS or Linux (native Windows is not supported: `fcntl`). Prefer a clone?
> `git clone https://github.com/Blacktizen/sealwiki ~/sealwiki`, then `/plugin marketplace add ~/sealwiki`.

## 👀 What you see

At the start of every session, two lines: it is on (and whether an update exists), and how to save.

```
➡️ 🦭 sealwiki 0.7.0 is on ✅ up to date
➡️ say “close” to save to the project memory
```

Nothing else, unless something is broken: then a third line, `⚠️ to fix: …`, sends you to `/sealwiki:doctor`.
Messages are in English, or in French on a French system (`SEALWIKI_LANG=en|fr` to choose).

Your vault is plain Markdown you can read — see a real one in [`examples/demo/vault`](examples/demo/vault):

```
vault/
├── overview.md        where the project stands
├── todo.md            what is left, and who decides
├── log.md             the sealed journal (append-only, SHA-256 chained)
├── 02-decisions/      04-pitfalls/   05-reference/
└── SCHEMA.md          the rules of the vault
```

## ⚙️ How it works

```
  you work with Claude            sealwiki checks                 next session
 ─────────────────────     ─────────────────────────────     ─────────────────────
  commit, write, decide ──▶ no journal entry? the turn  ──▶  Claude starts with the
                            waits until it is written        overview, open todos and
  say "close"           ──▶ nothing missing? the journal     latest decisions, read
                            is sealed (SHA-256 chain)        from your Markdown files
```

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

## 📊 Measured on real projects (12 Dec 2026, sealwiki 0.5.2)

Public repositories **httpx**, **flask** and **django**, played by Claude Code on a local model: 8 to 15 sessions, 24 to 48 decisions
of which some change along the way, then a quiz in a fresh session. Each memory runs isolated (no personal config).

| What is asked (httpx · flask · django) | **sealwiki** | Claude Code built-in memory | CLAUDE.md in the repo |
|---|---|---|---|
| Current decisions, same machine | 24/24 · 23/24 · 47/48 | 24/24 · 24/24 · 48/48 | 24/24 · not run · 48/48 |
| **The value before the current one** (django, 18 changed settings) | **18/18** | — | 0/18 if never recommitted, 18/18 if committed every session |

**What it means:** on current values all three do as well; sealwiki also keeps the **history**, not only the last word.
Since 0.6.0 the memory is personal and stays on your computer: it no longer travels with the repository.
sealwiki has each decision written down when it is made, and the next session starts from it.
It pays off between sessions, not inside a single long session. One run each: a sign, not a ranking.

## 📊 Measured against the others

Same scripted project played by the same agent (Claude Code on a local model): 8 separate sessions, 15 facts
of which 3 change along the way (port, database, delivery date), then 10 questions in a fresh session —
current values, the order of two decisions, and one trap with no answer. Question types borrowed from
LongMemEval (recall, knowledge update, temporal order, abstention); this is **not** a LongMemEval run.

| Memory | Score | Time | Install |
|---|---|---|---|
| **sealwiki 0.4.9** | **10/10** | 324 s | plugin, Python stdlib only |
| basic-memory 1.1.0 | 10/10 | 722 s | 465 MB of Python packages + `uv` + MCP server |
| claude-mem 17.3.2 ¹ | 9/10 | 321 s | node + bun + background worker + AI summariser |
| CLAUDE.md written at each close | 9/10 | 284 s | nothing |
| Claude Code alone (built-in memory) | 9/10 | 259 s | nothing |

¹ Run isolated with its summariser forced to a free model; it did not start, so claude-mem ran without its main
feature. Sessions, questions and grader: [`bench/compare/`](bench/compare) · 10 Dec 2026 · one run each, small sample: read it as a sign,
not a ranking.

**Blind exam, harder:** 8 sessions where one key reason was only *said*, never written in any file (why not
SQLite). An outside model (GPT) graded three anonymous answer sheets with its own scale: **sealwiki 9.5/10 — the
only one to recall the spoken reason**; CLAUDE.md at each close 9.5/10 (partial on it); Claude Code alone 8.5/10
("I don't know"). Files: [`bench/compare/`](bench/compare).

**Rerun on a fresh Claude Code (11 Dec, sealwiki 0.5.1, five memories):** same sessions and questions, anonymous
sheets in [`bench/compare/blind-exam/answer-sheets-v5.md`](bench/compare/blind-exam/answer-sheets-v5.md) (key at the
end). Against the answer key: sealwiki, CLAUDE.md and basic-memory 10/10, claude-mem 9/10, Claude Code alone
7.5/10 — our grading; an outside grading by GPT will replace it.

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

## 🌱 Young, and improving with every release

sealwiki is a young project that gets better with each version, and your reports drive it. Found something it missed, or a block that got in your way? [Open an issue](https://github.com/Blacktizen/sealwiki/issues/new/choose) — every report becomes a bench case so it never comes back. Questions and ideas: [Discussions](https://github.com/Blacktizen/sealwiki/discussions). Security: [report privately](https://github.com/Blacktizen/sealwiki/security/advisories/new).

## 🧪 Tested — and you can rerun every test

Every push runs on Linux and macOS × Python 3.10 and 3.12 ([CI](https://github.com/Blacktizen/sealwiki/actions/workflows/tests.yml)):

| Bench | What it proves | Run it |
|---|---|---|
| [Self-tests](tests/auto) | every module, on its own | `python3 tests/run.py` |
| [Hook bench](bench/hooks_bench.py) | the plugin's **real** hooks, fed realistic Claude Code events: gestures blocked, entries accepted, crashes, catch-up | `python3 bench/hooks_bench.py` |
| [Memory bench](bench/memory_bench.py) | every way a change or a decision could be forgotten — crash mid-write, vague entries, hidden commands, scripts, MCP tools, parallel sessions, decisions said in chat — is caught | `python3 bench/memory_bench.py` |
| [Journal bench](bench/journal_bench.py) | 10,000 entries checked in well under a second; 6 kinds of tampering (edit, delete, insert, swap, unseal, last entry) refused by **two independent verifiers** | `python3 bench/journal_bench.py` |
| pip install | `pip install .` then `init` and `close --check` work | see CI |
| English output | the default language prints no French | see CI |

Run outside CI, because they drive real Claude Code sessions: an **endurance bench** (new project, contradictions, long loops, context compaction) and a **fresh-install bench** (empty home and Claude config, install from GitHub, a real session creates a project; `doctor` and the close must be green — 9/9).

## 🔍 Verify it yourself

The journal format is documented in [`docs/FORMAT.md`](docs/FORMAT.md). [`tools/verify_log.py`](tools/verify_log.py) checks a journal in about 50 lines of standard-library Python, without sealwiki:

```
python3 tools/verify_log.py vault/log.md      # OK … chain intact   |   BROKEN entry N was rewritten
```

## ❓ FAQ

**Where is my memory?** In a `vault/` folder of your project: plain Markdown, on your computer only: never in git, never on GitHub. A worktree shares the memory of its project; another computer needs its own copy of the folder.

**What if I forget to close?** Your requests, changes and decisions reach the journal as you go. The close checks that nothing is missing and seals the session: say "close" before leaving, Claude reminds you.

**Does it send my code or notes anywhere?** No. No model call, no telemetry, nothing about your project is ever sent. Since 0.5.5, sealwiki reads its latest version number from GitHub, at most once a day after a successful check; set `SEALWIKI_LATEST=` (empty) to turn that off.

**Why was my turn blocked?** Something changed (a commit, a file, a decision) without a journal entry. The message gives the exact command to copy; then Claude repeats its answer.

**What if I want no memory in a folder?** Write the single word `none` in a `.memoire` file there.

**Windows?** Not yet (it needs `fcntl`). macOS and Linux, Python 3.10+.

**How do I turn it off?** `claude plugin disable sealwiki@sealwiki` (back on: `claude plugin enable sealwiki@sealwiki`).

## 🚧 When not to use it

- You want an assistant that silently summarises everything: sealwiki asks for a journal entry instead.
- A decision only said in conversation is kept when it is phrased as a decision ("we go with…", "from now on…"); a hint between the lines is not.
- The seal proves the journal was not edited afterwards; it is not signed by a third party.

## 🧰 Commands

In Claude Code: **`/sealwiki:doctor`** (status) and **`/sealwiki:close`** (close the session). From a shell (`pip install .` also gives a `sealwiki` command):

```
sealwiki.py doctor              # one OK/FAIL line per component, with the fix
sealwiki.py check               # is the journal chain intact?
sealwiki.py close --check       # is the session complete?
sealwiki.py close --seal        # same check, then seal and keep a second copy
sealwiki.py keep-local          # take out of git a memory that an older version put there
sealwiki.py repair              # chain the log again after a merge or a crash (a copy is kept)
sealwiki.py repair --forget     # after you took a note out by hand (a password): it never comes back
sealwiki.py init --name NAME    # create a vault by hand
journal_add.py --vault V --title T --field "Décision=..."   # add an entry (also an MCP tool)
```

To unplug: `claude plugin disable sealwiki@sealwiki` · to plug back: `claude plugin enable sealwiki@sealwiki`.
What the install writes, where, and how to uninstall: [`docs/INSTALL.md`](docs/INSTALL.md). Extending it: [`docs/MODULES.md`](docs/MODULES.md). Changes: [`CHANGELOG.md`](CHANGELOG.md).

## 🇫🇷 En français

sealwiki est une mémoire de projet pour Claude Code, en Markdown, sur votre ordinateur seulement : un journal scellé par empreintes SHA-256, un contrôle à la fin de chaque tour (R1 : tout geste qui change un état laisse une entrée), une reprise au démarrage (R2) et une clôture vérifiable. Aucune dépendance, aucune télémétrie, aucun appel à un modèle. Seul accès réseau : la lecture, une fois par jour, du dernier numéro de version sur GitHub (`SEALWIKI_LATEST=` vide pour le couper).

**Installer** (dans Claude Code) : `/plugin marketplace add Blacktizen/sealwiki`, puis `/plugin install sealwiki@sealwiki`, puis redémarrer la session.

**À retenir** : dites « clôture » avant de partir (toute langue marche) : la session est enregistrée dans la mémoire du projet. Ou tapez `/sealwiki:close` (état : `/sealwiki:doctor`). Les messages sont en français sur un système français (`SEALWIKI_LANG=fr` pour l'imposer). Le démarrage le rappelle ; une ligne ⚠️ n'apparaît que si quelque chose est à réparer.

**Au démarrage**, deux lignes : sealwiki est branché, et comment enregistrer. Le détail est dans `/sealwiki:doctor`.

**Trois gestes** : ouvrez le dossier du projet (sa mémoire se crée à la première demande) ; travaillez comme d'habitude ; dites « clôture » avant de partir. Le lendemain : « on en était où ? ».

**OVERVIEW À REVOIR** : si des décisions sont journalisées depuis le dernier sceau et que `overview.md` n'a pas bougé, la clôture refuse ; il faut relire l'overview et la mettre d'accord avec les décisions.

**Projets connus** : chaque projet ouvert une fois est inscrit dans `~/.sealwiki/projets.json`. Hors projet, le démarrage liste les projets connus, et un message qui nomme l'un d'eux fait proposer d'y travailler ; un projet dont le dossier n'existe plus est oublié.

**Un problème, une idée ?** Ouvrez une *issue* sur GitHub : chaque signalement devient un cas du banc, pour qu'il ne revienne jamais. Les décisions dites dans la conversation sont, elles aussi, gardées au journal.

**Débrancher** : `claude plugin disable sealwiki@sealwiki` ; rebrancher : `claude plugin enable sealwiki@sealwiki`.

Licence MIT.
