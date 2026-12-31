<div align="center">

# 🦭 sealwiki

### Claude Code that remembers your project.

**What you did, what you decided, and why.**<br>
Kept for you while you work, in plain Markdown, on your own computer.

[![tests](https://github.com/Blacktizen/sealwiki/actions/workflows/tests.yml/badge.svg)](https://github.com/Blacktizen/sealwiki/actions/workflows/tests.yml)
![version](https://img.shields.io/badge/version-0.7.0-blue)
![python](https://img.shields.io/badge/python-3.10%2B-3776AB)
![dependencies](https://img.shields.io/badge/dependencies-0-brightgreen)
![telemetry](https://img.shields.io/badge/telemetry-none-brightgreen)
[![license](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[**Install**](#-install-in-30-seconds) · [What you get](#-what-you-get) · [How it works](#%EF%B8%8F-how-it-works) · [Results](#-results) · [FAQ](#-faq) · [Français](#-en-français)

</div>

<p align="center"><img src="docs/demo.svg" alt="Example: on Monday you choose SQLite and say close. On Thursday, in a new session, Claude recalls the choice, the reason, and what is left to do." width="860"></p>

## 🚀 Install in 30 seconds

Inside Claude Code:

```
/plugin marketplace add Blacktizen/sealwiki
/plugin install sealwiki@sealwiki
```

Restart Claude Code. **That's it**: open a project and work as usual. Its memory is created on its own.

> [!TIP]
> **One word to remember: "close".** Say it before you leave, in any language, and the session is checked and sealed.
> Next time, ask *"where were we?"*

## ✨ What you get

| | |
|---|---|
| 🔁 **Pick up where you left off** | Every session starts with where the project stands, what is left to do and the latest decisions. |
| 🧠 **The why, not only the what** | "We go with SQLite, one user, no server." Say it once: the decision and its reason go into the journal. |
| 🕰️ **The whole history** | When a decision changes, the earlier one stays. Ask what it was before, and when it moved. |
| 📝 **Nothing to write yourself** | Claude notes each change and each stated decision, and sealwiki checks it was done before the turn ends. |
| 🔏 **A journal you can trust** | Entries are chained with SHA-256. If an old one is edited, `check` shows where. |
| 🏠 **Yours, and private** | Markdown files on your computer. Git ignores them and refuses a push that would carry them. |
| 🌉 **A bridge between projects** | *New in 0.7.* One shared notepad: say "note in the bridge that…" and every project sees it. |
| 🪶 **Light** | Python standard library only. No database, no server, no account, no API key. |

## ⚙️ How it works

```mermaid
flowchart LR
    A["💬 You work<br>with Claude"] --> B["📝 Changes and decisions<br>go into the journal"]
    B --> C["🔏 You say 'close'<br>the session is sealed"]
    C --> D["🔁 Next session starts<br>with all of it"]
    D --> A
```

Your memory is a folder you can open, read and search with any editor:

```
vault/
├── overview.md        where the project stands
├── todo.md            what is left, and who decides
├── log.md             the sealed journal
└── 02-decisions/ …    decisions, pitfalls, references
```

👉 [See an example memory](examples/demo/vault)

## 📊 Results

Played by Claude Code on real open-source projects (**httpx, flask, django**), then quizzed in a fresh session:

| | |
|---|---|
| **18 / 18** | earlier values found again, after 18 django settings had changed |
| **94 / 96** | current decisions recalled across the three projects |
| **10 / 10** | on an 8-session project with changing facts and a trap question |

Every push is also tested on Linux and macOS, with 760+ checks in the memory bench alone.

[Method, comparisons and limits](docs/BENCHMARKS.md) · measured in December 2026 on versions 0.4.9 and 0.5.2, one run each

## 🔍 Check it yourself

The journal format is [documented](docs/FORMAT.md), and a small standalone script verifies it without sealwiki:

```
python3 tools/verify_log.py vault/log.md
```

In Claude Code, **`/sealwiki:doctor`** shows the state of every part, with the fix if one needs it.

## ❓ FAQ

**Where is my memory?** In the `vault/` folder of your project, on your computer only: never in git, never on GitHub.

**Does it send my code or notes anywhere?** No. No telemetry and no extra model call. Its only network access reads the latest version number from GitHub, about once a day (`SEALWIKI_LATEST=` empty turns it off).

**What if I forget to say "close"?** Your requests, changes and decisions reach the journal as you go. The close checks that nothing is missing and seals the session.

**Why does Claude sometimes write a note before finishing?** That is sealwiki at work: a change or a decision had no entry yet, so it is written before the turn ends.

**Which systems?** macOS and Linux, Python 3.10 or later.

**How do I turn it off?** `claude plugin disable sealwiki@sealwiki`, and `enable` to turn it back on. Your memory stays yours, in plain files.

<details>
<summary><b>🧰 All commands</b></summary>

<br>

In Claude Code: `/sealwiki:doctor` (status) and `/sealwiki:close` (close the session). From a shell:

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


</details>

## 📚 Go further

[Guide](docs/GUIDE.md) · [Benchmarks](docs/BENCHMARKS.md) · [Install details](docs/INSTALL.md) · [Journal format](docs/FORMAT.md) · [Modules](docs/MODULES.md) · [Changelog](CHANGELOG.md)

An idea, a question, something to improve? [Open an issue](https://github.com/Blacktizen/sealwiki/issues/new/choose) or join the [Discussions](https://github.com/Blacktizen/sealwiki/discussions). Security: [report privately](https://github.com/Blacktizen/sealwiki/security/advisories/new).

**If sealwiki helps you, a ⭐ helps others find it.**

## 🇫🇷 En français

**Claude Code se souvient de votre projet : ce que vous avez fait, ce que vous avez décidé, et pourquoi.** Tout est noté pendant que vous travaillez, en Markdown, sur votre ordinateur seulement.

**Installer**, dans Claude Code, puis redémarrer :

```
/plugin marketplace add Blacktizen/sealwiki
/plugin install sealwiki@sealwiki
```

- **Travaillez comme d'habitude** : la mémoire du projet se crée toute seule.
- **Dites « clôture » avant de partir** : la session est vérifiée et scellée.
- **Le lendemain, demandez « on en était où ? »** : Claude reprend avec l'état du projet, ce qui reste à faire et les dernières décisions.
- **Le pont** *(nouveau en 0.7)* : dites « note dans le pont que… », et tous vos projets le voient.

Aucune dépendance, aucune télémétrie. Seul accès réseau : la lecture du dernier numéro de version sur GitHub, environ une fois par jour. Les messages sont en français sur un système français.

---

<div align="center">MIT license</div>
