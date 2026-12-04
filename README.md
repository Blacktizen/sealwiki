# sealwiki

Mémoire de projet en Markdown + Git pour Claude Code : un journal append-only scellé par empreintes
SHA-256, un contrôle à la fin de chaque tour (R1 : tout geste qui change un état laisse une entrée),
une reprise injectée au démarrage (R2) et une clôture vérifiable. Python 3.10+, bibliothèque standard
seulement, aucune dépendance, aucun réseau. macOS et Linux (Windows natif non pris en charge : `fcntl`).

## À savoir d'abord

sealwiki est branché dès que le plugin est installé : au démarrage de chaque session, la première ligne
affichée le dit, et dit où est le vault.

Le vault ne se met à jour qu'à la clôture : avant de partir, lancez ces deux commandes.

```
python3 ~/sealwiki/public/bin/sealwiki.py close --check
python3 ~/sealwiki/public/bin/sealwiki.py close --seal
```

Débrancher : `claude plugin disable sealwiki@sealwiki` ; rebrancher : `claude plugin enable sealwiki@sealwiki`.

## Installation (5 minutes)

```
git clone https://github.com/Blacktizen/sealwiki ~/sealwiki
```

Dans Claude Code :

```
/plugin marketplace add ~/sealwiki
/plugin install sealwiki@sealwiki
```

Puis, dans le projet à doter d'une mémoire :

```
python3 ~/sealwiki/public/bin/sealwiki.py init --name mon-projet
python3 ~/sealwiki/public/bin/sealwiki.py doctor
```

`sealwiki init` crée `vault/` (journal scellé, `overview.md`, `todo.md`…), le fichier `.memoire` qui désigne
le vault, et un crochet git `pre-commit` qui refuse un commit quand la chaîne du journal est cassée.
Les crochets git que le projet avait déjà (`.git/hooks/`, Husky, Lefthook…) sont chaînés et
continuent de tourner. Un projet qui a déjà un vault est refusé : rien n'est écrasé. `doctor` doit
afficher huit lignes VERT (dont garde-fous, plugin installé, inscription). Ce que l'installation écrit, où, et comment désinstaller : `docs/INSTALL.md`.

`pip install .` fournit aussi une commande `sealwiki` (il demande `setuptools`) ; elle est facultative.

## Usage

```
python3 ~/sealwiki/public/bin/journal_add.py --vault <vault absolu> --title "<titre>" --field "Décision=<d>" --field "Pourquoi=<p>"
python3 ~/sealwiki/public/bin/sealwiki.py check             # chaîne du journal intacte ?
python3 ~/sealwiki/public/bin/sealwiki.py doctor            # une ligne VERT/ROUGE par composant
python3 ~/sealwiki/public/bin/sealwiki.py close --check     # clôture complète (voir plus bas)
python3 ~/sealwiki/public/bin/sealwiki.py close --seal      # même contrôle, puis sceau
python3 ~/sealwiki/public/bin/sealwiki.py seal-history LOG  # scelle d'un bloc un ancien journal
```

Une entrée solde les écritures qu'elle **nomme** (nom du fichier ou de son dossier) ; les autres
restent en attente. `close --check` et `close --seal` font le même contrôle : les gestes de la session
de CE projet, les manques laissés aux sessions précédentes, la chaîne du journal, les pages, l'index,
les sources et les commits cités. Un vault qui cite des commits de plusieurs dépôts : un `repos.txt`
dans le vault (un chemin par ligne, `~` accepté, `#` ignoré).

Les données de session vont sous `~/.sealwiki` (ou `$SEALWIKI_HOME`). Chaque module de `public/bin`
se vérifie avec `--autotest`. Extensions : voir `docs/MODULES.md`.

**OVERVIEW À REVOIR** : si des décisions sont journalisées depuis le dernier sceau et que `overview.md`
n'a pas bougé, la clôture refuse ; il faut relire l'overview et la mettre d'accord avec les décisions.

**projets connus** : chaque projet ouvert une fois est inscrit dans `~/.sealwiki/projets.json`. Hors
projet, le démarrage liste les projets connus, et un message qui nomme l'un d'eux fait proposer d'y
travailler ; un projet dont le dossier n'existe plus est oublié.

## Ce que sealwiki garantit, et ce qu'il ne garantit pas

- **Il garantit** qu'un oubli se voit : un geste (commit, push, écriture par un outil ou par le terminal,
  appel en échec ou session tuée en cours d'appel) sans entrée de journal bloque la fin du tour, puis
  les écritures suivantes, puis la clôture. Une erreur interne d'un garde refuse l'écriture au lieu de
  la laisser passer.
- **Il protège** ses réglages, ses journaux de session et son propre code contre l'assistant : un appel
  d'outil qui les écrit est refusé (`write_guard.py`).
- **Il ne garantit pas** la qualité d'une entrée : il vérifie qu'elle existe et nomme ce qu'elle solde,
  pas qu'elle dit vrai.
- **Il ne résiste pas** à un acteur qui a tous les droits du compte en dehors de Claude Code : les
  empreintes SHA-256 ne sont pas signées, quelqu'un qui réécrit le journal ET recalcule toute la chaîne
  n'est pas détecté localement. Pour cela, poussez le dépôt du vault sur un serveur distant : l'historique
  poussé sert d'ancre.

Licence MIT.

## English

sealwiki is a Markdown + Git project memory for Claude Code: a SHA-256 sealed append-only journal,
an end-of-turn check that every state-changing action left an entry, a resume injected at session
start, and a verifiable close. Python 3.10+ standard library only, no network. macOS and Linux.

```
git clone https://github.com/Blacktizen/sealwiki ~/sealwiki
/plugin marketplace add ~/sealwiki          # inside Claude Code
/plugin install sealwiki@sealwiki
python3 ~/sealwiki/public/bin/sealwiki.py init --name my-project   # in your project
python3 ~/sealwiki/public/bin/sealwiki.py doctor
```

`init` creates `vault/`, `.memoire`, and a `pre-commit` hook that refuses a commit while the journal
chain is broken; existing git hooks (`.git/hooks`, Husky, Lefthook…) are chained and keep running.
What it guarantees: a forgotten entry is seen and blocks the turn, further writes and the close; its
settings, session logs and code are protected from the assistant. What it does not: the truth of an
entry, nor resistance to someone with full account rights outside Claude Code (hashes are not signed:
push the vault repository to a remote to anchor its history). The vault is only updated at the close:
run `python3 ~/sealwiki/public/bin/sealwiki.py close --check` then `python3 ~/sealwiki/public/bin/sealwiki.py close --seal`
before leaving. To unplug sealwiki: `claude plugin disable sealwiki@sealwiki` ; to plug it back:
`claude plugin enable sealwiki@sealwiki`. MIT licensed.
