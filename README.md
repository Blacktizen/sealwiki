# sealwiki

Mémoire de projet en Markdown + Git pour Claude Code : un journal append-only scellé par empreintes
SHA-256, un contrôle à la fin de chaque tour (R1 : tout geste qui change un état laisse une entrée),
une reprise injectée au démarrage (R2) et une clôture vérifiable. Python 3.10+, bibliothèque standard
seulement, aucune dépendance, aucun réseau.

## Installation

Dans Claude Code, depuis GitHub :

```
/plugin marketplace add Blacktizen/sealwiki
/plugin install sealwiki@sealwiki
```

Ou depuis un clone local du dépôt :

```
/plugin marketplace add /chemin/vers/sealwiki
/plugin install sealwiki@sealwiki
```

Ou en ligne de commande, sans session ouverte :

```
claude plugin marketplace add /chemin/vers/sealwiki
claude plugin install sealwiki@sealwiki
```

Puis, dans le projet à doter d'une mémoire :

```
PYTHONPATH=/chemin/vers/sealwiki/public/bin python3 -m sealwiki init --name mon-projet
```

`sealwiki init` crée `vault/` (journal scellé, `overview.md`, `todo.md`…), le fichier `.memoire`
qui désigne le vault, et branche `core.hooksPath` sur un crochet `pre-commit` qui refuse un commit
quand la chaîne du journal est cassée. Un projet qui a déjà un vault est refusé, rien n'est écrasé.

`pip install .` fonctionne aussi (point d'entrée `sealwiki`), mais demande `setuptools`.

## Usage

```
python3 public/bin/journal_add.py --vault <vault absolu> --title "<titre>" --field "Décision=<d>" --field "Pourquoi=<p>"
python3 -m sealwiki check            # chaîne du journal intacte ?
python3 -m sealwiki doctor           # une ligne VERT/ROUGE par composant
python3 -m sealwiki close --check    # gestes sans entrée, manques
python3 -m sealwiki seal-history LOG # scelle d'un bloc un ancien journal
```

Les données de session vont sous `~/.sealwiki` (ou `$SEALWIKI_HOME`). Chaque module de `public/bin`
se vérifie avec `--autotest`. Extensions : voir `docs/MODULES.md`.
Un vault qui cite des commits de plusieurs dépôts : `--repo` répétable dans `close_cmd.py`, ou un `repos.txt` dans le vault (un chemin par ligne, `~` accepté, `#` ignoré).

Licence MIT.

## English

sealwiki is a Markdown + Git project memory for Claude Code: a SHA-256 sealed append-only journal,
an end-of-turn check that every state-changing action left an entry, a resume injected at session
start, and a verifiable close. Python 3.10+ standard library only, no network.

Inside Claude Code, from GitHub:

```
/plugin marketplace add Blacktizen/sealwiki
/plugin install sealwiki@sealwiki
```

Or from a local clone:

```
/plugin marketplace add /path/to/sealwiki
/plugin install sealwiki@sealwiki
```

Then in your project: `PYTHONPATH=/path/to/sealwiki/public/bin python3 -m sealwiki init --name my-project`.
It creates `vault/`, `.memoire`, and sets `core.hooksPath` to a `pre-commit` hook that refuses a
commit while the journal chain is broken. Run `python3 -m sealwiki doctor` to see the state of each
component. MIT licensed.
