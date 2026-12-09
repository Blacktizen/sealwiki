<div align="center">

# 🔏 sealwiki

**A project memory for Claude Code that cannot forget, and cannot lie about what it forgot.**

[![tests](https://github.com/Blacktizen/sealwiki/actions/workflows/tests.yml/badge.svg)](https://github.com/Blacktizen/sealwiki/actions/workflows/tests.yml)
![version](https://img.shields.io/badge/version-0.4.8-blue)
![python](https://img.shields.io/badge/python-3.10%2B-3776AB)
![dependencies](https://img.shields.io/badge/dependencies-0-brightgreen)
![network](https://img.shields.io/badge/network-none-brightgreen)
[![license](https://img.shields.io/badge/license-MIT-green)](LICENSE)

Plain Markdown + Git · SHA-256 sealed journal · zero dependencies · zero network · zero AI calls

[Quick start](#-quick-start) · [What you see](#-what-you-see) · [Why sealwiki](#-why-sealwiki) · [How it keeps memory complete](#-how-it-keeps-your-memory-complete) · [Report a problem](#-young-and-improving-with-every-release) · [Français](#-en-français)

</div>

<p align="center"><img src="docs/demo.svg" alt="sealwiki demo: start banner, R1 blocks a commit without a journal entry, a tampered journal is detected" width="860"></p>

> [!IMPORTANT]
> The vault is only updated at the close (*clôture*). Before leaving, say **"close the session"**,
> or run `sealwiki.py close --check`, then `sealwiki.py close --seal`.

---

## ✨ What it does

Most AI memory tools help the assistant **remember**. sealwiki makes the assistant **keep a record you can trust**:

- **📝 Every action leaves a trace (rule R1).** A commit, a push or a file written without a journal entry blocks the end of the turn until the entry is written. Nothing slips through silently.
- **🔒 The journal is sealed.** Each entry is chained to the previous one with SHA-256. Editing or deleting an old entry breaks the chain, and `check` says where.
- **🔁 Every session starts where the last one stopped (rule R2).** At start-up, Claude gets the project overview, the open todos and the latest decisions — read from your files, nothing invented.
- **✅ A verifiable close.** `close --check` proves that nothing is missing, then `close --seal` seals the session.
- **🪶 Light.** Python standard library only, no database, no server, no model call, no network. Your memory is a folder of Markdown files in your own Git repository.

## 🚀 Quick start

Inside Claude Code:

```
/plugin marketplace add Blacktizen/sealwiki
/plugin install sealwiki@sealwiki
```

Restart the session. That's it. Open a project folder: sealwiki asks once whether it is a new or an existing project and creates its `vault/`. Before leaving, say **"close the session"** or type **`/sealwiki:close`**.

Check everything at any time with **`/sealwiki:doctor`**: one OK or FAIL line per component, with the exact fix for every FAIL.

> Requires Python 3.10+ on macOS or Linux (native Windows is not supported: `fcntl`). Prefer a clone?
> `git clone https://github.com/Blacktizen/sealwiki ~/sealwiki`, then `/plugin marketplace add ~/sealwiki`.

## 👀 What you see

At the start of every session, three short lines tell you where your memory is and what to do:

```
🟢 sealwiki is on and keeps this project's memory (vault ~/code/my-app/vault): the vault is only updated at the close, run it before leaving.
⚠️ Before leaving: say “close the session” or type /sealwiki:close (close --check then close --seal; status: /sealwiki:doctor).
Unplug: claude plugin disable sealwiki@sealwiki
```

🟢 everything is plugged in · 🟠 something needs fixing, followed by one 🔴 line per problem with its fix.
Messages are in English, or in French on a French system (`SEALWIKI_LANG=en|fr` to choose).

Your vault is plain Markdown you can read, diff and push — see a real one in [`examples/demo/vault`](examples/demo/vault):

```
vault/
├── overview.md        where the project stands
├── todo.md            what is left, and who decides
├── log.md             the sealed journal (append-only, SHA-256 chained)
├── 02-decisions/      04-pitfalls/   05-reference/
└── SCHEMA.md          the rules of the vault
```

## 🤔 Why sealwiki

|                         | Retrieval memories (vector / graph stores) | **sealwiki**                                  |
|-------------------------|--------------------------------------------|-----------------------------------------------|
| Goal                    | find a past detail again                   | **prove** what was done and decided           |
| Who writes              | an AI summarises in the background         | the assistant, and a guard blocks if it skips |
| Storage                 | database, embeddings                       | Markdown + Git, readable by you               |
| Tamper evidence         | none                                       | SHA-256 chain, `check`, sealed closes         |
| Cost per session        | extra model calls                          | none: plain scripts                           |
| Dependencies / network  | services, packages                         | **none**                                      |

Use sealwiki when the memory must be **reliable**: decisions you will be held to, long projects, several sessions or several assistants on the same code.

## 🛡️ How it keeps your memory complete

- **Gestures are seen:** commits, pushes, tags, files written by a tool, by the terminal or by an MCP tool, and what a terminal command really changed (two snapshots of the project frame it, even when it `cd`s elsewhere); failed calls and sessions killed mid-call too. Without its entry, the end of the turn is blocked, then further writes, then the close.
- **Requests are kept:** every request you make reaches the vault at the sealed close, one entry per session.
- **Decisions are kept:** when you state a decision in the conversation ("we go with SQLite", "from now on…"), the turn does not end until it is in the journal.
- **An entry settles only what it names:** one vague note cannot clear several gestures at once.
- **Every session of the project is checked** at the close, not only the last one.
- **Crash-safe:** entries are verified before they are written and synced to disk; a line cut by a crash is set aside and the chain resumes; `sealwiki.py repair` removes a torn last entry and keeps a copy.
- **Nothing lost at the end:** the seal records the size and fingerprint of the log; if its end disappears later (rollback, old copy, sync), `check`, `close --check` and the start-up resume say so.
- **Fails closed:** an internal error of a guard refuses rather than lets through.
- Push the vault's repository to a remote: the pushed history is your off-site copy.

## 🌱 Young, and improving with every release

sealwiki is a young project that gets better with each version, and your reports drive it. Found something it missed, or a block that got in your way? [Open an issue](https://github.com/Blacktizen/sealwiki/issues/new/choose) — every report becomes a bench case so it never comes back. Questions and ideas: [Discussions](https://github.com/Blacktizen/sealwiki/discussions). Security: [report privately](https://github.com/Blacktizen/sealwiki/security/advisories/new).

## 🧪 Tested — and you can rerun every test

Every push runs on Linux and macOS × Python 3.10 and 3.12 ([CI](https://github.com/Blacktizen/sealwiki/actions/workflows/tests.yml)):

| Bench | What it proves | Run it |
|---|---|---|
| Self-tests | every module checks itself (`--autotest`) | `python3 public/bin/<module>.py --autotest` |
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

## 🧰 Commands

In Claude Code: **`/sealwiki:doctor`** (status) and **`/sealwiki:close`** (close the session). From a shell (`pip install .` also gives a `sealwiki` command):

```
sealwiki.py doctor              # one OK/FAIL line per component, with the fix
sealwiki.py check               # is the journal chain intact?
sealwiki.py close --check       # is the session complete?
sealwiki.py close --seal        # same check, then seal
sealwiki.py repair              # remove a torn last entry after a crash (a copy is kept)
sealwiki.py init --name NAME    # create a vault by hand
journal_add.py --vault V --title T --field "Décision=..."   # add an entry (also an MCP tool)
```

To unplug: `claude plugin disable sealwiki@sealwiki` · to plug back: `claude plugin enable sealwiki@sealwiki`.
What the install writes, where, and how to uninstall: [`docs/INSTALL.md`](docs/INSTALL.md). Extending it: [`docs/MODULES.md`](docs/MODULES.md). Changes: [`CHANGELOG.md`](CHANGELOG.md).

## 🇫🇷 En français

sealwiki est une mémoire de projet pour Claude Code, en Markdown + Git : un journal scellé par empreintes SHA-256, un contrôle à la fin de chaque tour (R1 : tout geste qui change un état laisse une entrée), une reprise au démarrage (R2) et une clôture vérifiable. Aucune dépendance, aucun réseau, aucun appel à un modèle.

**Installer** (dans Claude Code) : `/plugin marketplace add Blacktizen/sealwiki`, puis `/plugin install sealwiki@sealwiki`, puis redémarrer la session.

**À savoir** : le vault ne se met à jour qu'à la clôture. Avant de partir, dites « clos la session » ou tapez `/sealwiki:close` (état : `/sealwiki:doctor`). Les messages sont en français sur un système français (`SEALWIKI_LANG=fr` pour l'imposer). Le bandeau du démarrage le rappelle : 🟢 tout est branché, 🟠 quelque chose à corriger (une ligne 🔴 par problème, avec la correction).

**La première ligne** du démarrage dit que sealwiki est branché et où est le vault.

**OVERVIEW À REVOIR** : si des décisions sont journalisées depuis le dernier sceau et que `overview.md` n'a pas bougé, la clôture refuse ; il faut relire l'overview et la mettre d'accord avec les décisions.

**Projets connus** : chaque projet ouvert une fois est inscrit dans `~/.sealwiki/projets.json`. Hors projet, le démarrage liste les projets connus, et un message qui nomme l'un d'eux fait proposer d'y travailler ; un projet dont le dossier n'existe plus est oublié.

**Un problème, une idée ?** Ouvrez une *issue* sur GitHub : chaque signalement devient un cas du banc, pour qu'il ne revienne jamais. Les décisions dites dans la conversation sont, elles aussi, gardées au journal.

**Débrancher** : `claude plugin disable sealwiki@sealwiki` ; rebrancher : `claude plugin enable sealwiki@sealwiki`.

Licence MIT.
