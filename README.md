<div align="center">

# 🔏 sealwiki

**A project memory for Claude Code that cannot forget, and cannot lie about what it forgot.**

[![tests](https://github.com/Blacktizen/sealwiki/actions/workflows/tests.yml/badge.svg)](https://github.com/Blacktizen/sealwiki/actions/workflows/tests.yml)
![version](https://img.shields.io/badge/version-0.2.15-blue)
![python](https://img.shields.io/badge/python-3.10%2B-3776AB)
![dependencies](https://img.shields.io/badge/dependencies-0-brightgreen)
![network](https://img.shields.io/badge/network-none-brightgreen)
[![license](https://img.shields.io/badge/license-MIT-green)](LICENSE)

Plain Markdown + Git · SHA-256 sealed journal · zero dependencies · zero network · zero AI calls

[Quick start](#-quick-start) · [What you see](#-what-you-see) · [Why sealwiki](#-why-sealwiki) · [Guarantees](#-what-it-guarantees-and-what-it-does-not) · [Français](#-en-français)

</div>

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

Restart the session. That's it. Open a project folder: sealwiki asks once whether it is a new or an existing project and creates its `vault/`. Before leaving, just say **"close the session"**.

Check everything at any time:

```
python3 ~/.claude/plugins/cache/sealwiki/sealwiki/*/public/bin/sealwiki.py doctor
```

`doctor` prints one green or red line per component, with the exact fix for every red line.

> Requires Python 3.10+ on macOS or Linux (native Windows is not supported: `fcntl`). Prefer a clone?
> `git clone https://github.com/Blacktizen/sealwiki ~/sealwiki`, then `/plugin marketplace add ~/sealwiki`.

## 👀 What you see

At the start of every session, three short lines tell you where your memory is and what to do:

```
🟢 sealwiki est branché et tient la mémoire de ce projet (vault ~/code/my-app/vault) : le vault ne se met à jour qu'à la clôture, lance-la avant de partir.
⚠️ Avant de partir : dis « clos la session » (ou sealwiki.py close --check, puis close --seal).
Débrancher : claude plugin disable sealwiki@sealwiki
```

🟢 everything is plugged in · 🟠 something needs fixing, followed by one 🔴 line per problem with its fix.

Your vault is plain Markdown you can read, diff and push:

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

## 🛡️ What it guarantees, and what it does not

- **Guaranteed:** a forgotten entry is seen. A gesture (commit, push, write by a tool or by the terminal, failed call, session killed mid-call) without an entry blocks the end of the turn, then further writes, then the close. An internal error of a guard refuses rather than lets through.
- **Protected:** its settings, session logs and own code are protected from the assistant (`write_guard.py`).
- **Not guaranteed:** that an entry tells the truth — sealwiki checks it exists and names what it settles.
- **Not resistant to** someone with full rights on the account outside Claude Code: the hashes are not signed. Push the vault's repository to a remote: the pushed history is the anchor.

## 🧪 Tested

- 60+ self-tests (`--autotest` on every module), run by CI on Linux and macOS × Python 3.10 and 3.12, plus a `pip install` run.
- Hook bench: 35 scenarios on the real Claude Code hooks.
- Endurance bench: real Claude Code sessions driving a user (new project, contradictions, long loops, context compaction).
- Fresh-install bench: an empty home and an empty Claude config, install from GitHub, a real session creates a project, then `doctor` and the close must be green.

## 🧰 Commands

```
sealwiki.py doctor              # one VERT/ROUGE line per component, with the fix
sealwiki.py check               # is the journal chain intact?
sealwiki.py close --check       # is the session complete?
sealwiki.py close --seal        # same check, then seal
sealwiki.py init --name NAME    # create a vault by hand
journal_add.py --vault V --title T --field "Décision=..."   # add an entry (also an MCP tool)
```

To unplug: `claude plugin disable sealwiki@sealwiki` · to plug back: `claude plugin enable sealwiki@sealwiki`.
What the install writes, where, and how to uninstall: [`docs/INSTALL.md`](docs/INSTALL.md). Extending it: [`docs/MODULES.md`](docs/MODULES.md). Changes: [`CHANGELOG.md`](CHANGELOG.md).

## 🇫🇷 En français

sealwiki est une mémoire de projet pour Claude Code, en Markdown + Git : un journal scellé par empreintes SHA-256, un contrôle à la fin de chaque tour (R1 : tout geste qui change un état laisse une entrée), une reprise au démarrage (R2) et une clôture vérifiable. Aucune dépendance, aucun réseau, aucun appel à un modèle.

**Installer** (dans Claude Code) : `/plugin marketplace add Blacktizen/sealwiki`, puis `/plugin install sealwiki@sealwiki`, puis redémarrer la session.

**À savoir** : le vault ne se met à jour qu'à la clôture. Avant de partir, dites « clos la session » (ou `sealwiki.py close --check`, puis `close --seal`). Le bandeau du démarrage le rappelle : 🟢 tout est branché, 🟠 quelque chose à corriger (une ligne 🔴 par problème, avec la correction).

**La première ligne** du démarrage dit que sealwiki est branché et où est le vault.

**OVERVIEW À REVOIR** : si des décisions sont journalisées depuis le dernier sceau et que `overview.md` n'a pas bougé, la clôture refuse ; il faut relire l'overview et la mettre d'accord avec les décisions.

**Projets connus** : chaque projet ouvert une fois est inscrit dans `~/.sealwiki/projets.json`. Hors projet, le démarrage liste les projets connus, et un message qui nomme l'un d'eux fait proposer d'y travailler ; un projet dont le dossier n'existe plus est oublié.

**Débrancher** : `claude plugin disable sealwiki@sealwiki` ; rebrancher : `claude plugin enable sealwiki@sealwiki`.

Licence MIT.
