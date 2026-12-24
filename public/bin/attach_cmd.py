#!/usr/bin/env python3
"""attach_cmd.py - sealwiki.py attach: this folder becomes a part of a known project."""
import os
import re
import sys

BIN = os.path.dirname(os.path.abspath(__file__))
if BIN not in sys.path:
    sys.path.insert(0, BIN)

NOTICE = (
    "NAME      attach_cmd.py - joins a folder to the memory of a known project, in one command.\n"
    "READS     --project (default: current folder), --to (the name of a known project, or the path of its memory), $SEALWIKI_HOME/projets.json.\n"
    "WRITES    <project>/.memoire (kept out of git), one entry in the chosen memory holding what was already noted here, projets.json. The old memory stays as it is.\n"
    "          Exit 0 done, 2 usage or unknown project, 3 refused.\n"
    "EXAMPLE   python3 sealwiki.py attach --project ~/projects/site --to demo\n"
    "PITFALLS  2026-12-24 without a command, an assistant said \"attached\" and had written nothing; others took fifteen steps.\n"
)
LIMIT = 100000  # characters of old notes copied into the entry; beyond, the old memory is named


def _chosen(to):
    """(memory, error lines). A path, or the name of one known project."""
    import accueil_guard
    import vault_locate
    known = accueil_guard.attachable()
    listed = ["- " + str(p.get("name", "")) + " : " + str(p.get("vault", "")) for p in known]
    path = os.path.abspath(os.path.expanduser(to))
    if os.sep in to:
        vault = path if os.path.isfile(os.path.join(path, "log.md")) else (vault_locate.vault_of(path) if os.path.isdir(path) else "")
        return (vault, []) if vault else ("", ["REFUS : pas de mémoire ici : " + path] + listed)
    import projets_connus
    vaults = {os.path.realpath(p["vault"]) for p in known if projets_connus._fold(p.get("name", "")) == projets_connus._fold(to)}
    if len(vaults) == 1:
        return vaults.pop(), []
    return "", ["REFUS : " + ("plusieurs projets portent ce nom, donne le chemin de la mémoire : " if vaults else "aucun projet connu de ce nom : ") + to] + listed


def _notes(vault):
    """What was noted in the old memory: titles and fields, without the requests and the closings."""
    import chain_rules
    import requests_record
    with open(os.path.join(vault, "log.md"), "r", encoding="utf-8") as handle:
        found = chain_rules.entries(handle.read())
    out = []
    for entry in found:
        head, _, rest = entry["body"].partition("\n")
        title = head.split("] ", 1)[-1].strip()
        if title in ("setup", requests_record.TITLE) or re.search(r"^Manifeste:", rest, re.M):
            continue
        out.append("- " + head[3:].strip() + " | " + " ; ".join(l.strip() for l in rest.split("\n") if l.strip()))
    kept, size = [], 0
    for line in reversed(out):
        size += len(line) + 1
        if size > LIMIT:
            break
        kept.append(line)
    return "\n".join(reversed(kept)), len(out) - len(kept)


def _todos(vault):
    """The open lines of the old todo.md, without the one every new memory starts with."""
    try:
        with open(os.path.join(vault, "todo.md"), "r", encoding="utf-8") as handle:
            return [l.rstrip() for l in handle if l.startswith("- [ ]") and "Describe the project in overview.md at the first close" not in l]
    except (OSError, UnicodeDecodeError):
        return []


def _living(vault):
    """The memory really written to: the project of this one may itself have been attached to another."""
    import vault_locate
    for _ in range(10):
        after = vault_locate.resolve(os.path.dirname(vault))[1]
        if not after or os.path.realpath(after) == vault:
            break
        vault = os.path.realpath(after)
    return vault


def _join(folder, vault):
    """This folder now writes to that memory; the seal of its former memory is set aside, it says nothing of this one."""
    import accueil_guard
    import projets_connus
    accueil_guard._link(folder, accueil_guard._git_home(folder), vault)
    seal = os.path.join(folder, ".sealwiki", "manifest.json")
    if os.path.isfile(seal):
        os.replace(seal, seal + ".before-attach")
    projets_connus.record(folder, vault)


def _inside(folder):
    """The folders below that name their memory in a .memoire of their own."""
    out = set()
    for place, names, files in os.walk(folder):
        if place.count(os.sep) - folder.count(os.sep) >= 5:
            names[:] = []
        names[:] = [n for n in names if n not in (".git", "node_modules", "vault", ".venv", "venv", "__pycache__")]
        if ".memoire" in files and place != folder:
            out.add(os.path.realpath(place))
    return out


def _tracked(folder):
    import subprocess
    try:
        return subprocess.run(["git", "-C", folder, "ls-files", "--error-unmatch", ".memoire"], capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def attach(project, to):
    """Return (code, lines)."""
    import accueil_guard
    import journal_add
    import projets_connus
    import vault_locate
    project = os.path.realpath(project)
    vault, problem = _chosen(to)
    if problem:
        return 2, problem
    vault = os.path.realpath(vault)
    root, old = vault_locate.resolve(project)
    folder = os.path.realpath(root or accueil_guard.folder_of(project) or project)
    if not os.path.isdir(folder) or accueil_guard._is_home(folder) or accueil_guard.always_shelf(folder):
        return 3, ["REFUS : ce dossier n'est pas un projet : " + folder]
    if not vault.startswith(folder + os.sep):  # its own former memory: the way back
        vault = _living(vault)
    if old and os.path.realpath(old) == vault:
        return 0, ["DÉJÀ RATTACHÉ : " + folder + " -> " + vault]
    own = old if old and os.path.realpath(old).startswith(folder + os.sep) else ""
    fields = [("Décision", folder + " fait maintenant partie de ce projet (.memoire) ; ses notes s'écrivent ici")]
    notes, cut = _notes(old) if own else ("", 0)
    todos = _todos(old) if own else []
    if own:
        fields.append(("Ancienne mémoire", old + " (gardée telle quelle, on n'y écrit plus)"))
    if notes:
        fields.append(("Déjà noté là-bas", "\n" + notes))
    if cut:
        fields.append(("Non repris", str(cut) + " notes plus anciennes, à lire dans " + os.path.join(old, "log.md")))
    if todos:
        fields.append(("Tâches reprises dans todo.md", "\n" + "\n".join(todos)))
    # the entry first: a memory that refuses it (broken chain, no right to write) leaves the folder as it was
    code, message = journal_add.append_locked(vault, None, "Dossier rattaché : " + os.path.basename(folder), fields)
    if code != 0:
        return 3, [message]
    if todos:
        with open(os.path.join(vault, "todo.md"), "a", encoding="utf-8") as handle:
            handle.write("\n## " + os.path.basename(folder) + "\n" + "\n".join(todos) + "\n")
    _join(folder, vault)
    said = []
    # folders attached to this one before, and repositories inside it: they follow it
    others = {os.path.realpath(p["root"]) for p in projets_connus.known()} | _inside(folder) if own else set()
    for other in sorted(others - {folder}):
        if os.path.realpath(vault_locate.resolve(other)[1] or "/") == os.path.realpath(own):
            _join(other, vault)
            said.append("SUIT AUSSI : " + other + " -> " + vault)
    if cut:
        said.append("ATTENTION : " + str(cut) + " notes anciennes non recopiées, elles restent dans " + os.path.join(old, "log.md"))
    if _tracked(folder):
        said.append("ATTENTION : .memoire est suivi par git ici, un retour en arrière (git reset) annulerait le rattachement ; le retirer du suivi : git rm --cached .memoire")
    return 0, said + ["RATTACHÉ : " + folder + " -> " + vault, message,
               ("Ce qui était noté ici est repris dans cette entrée. " if own else "Ce qui était noté avant reste dans " + old + ". " if old else "") + "Lis " + os.path.join(vault, "overview.md")
               + ", ajoutes-y ce dossier en une ligne, et note la suite avec --vault " + vault]


def main(argv):
    if argv == ["--notice"]:
        print(NOTICE)
        return 0
    project, to, rest = os.getcwd(), "", list(argv)
    while len(rest) >= 2 and rest[0] in ("--project", "--to"):
        if rest[0] == "--project":
            project = os.path.expanduser(rest[1])
        else:
            to = rest[1]
        rest = rest[2:]
    if rest or not to:
        sys.stderr.write("usage: sealwiki.py attach [--project DIR] --to NAME_OR_MEMORY\n")
        return 2
    code, lines = attach(project, to)
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
