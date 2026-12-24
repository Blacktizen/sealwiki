#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""accueil_guard.py - un dossier où l'on travaille a toujours une mémoire : créée, ou rattachée après une question."""

import datetime
import json
import os
import shlex
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import vault_locate

BIN = os.path.dirname(os.path.abspath(__file__))
FILE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
SKIP = {".git", ".sealwiki", ".claude", "node_modules", "__pycache__", ".venv", "venv", ".DS_Store"}
SCAN_LIMIT = 20000
AUCUNE = ("aucune", "none")

NOTICE = (
    "NAME      accueil_guard.py - makes sure a folder that is worked in has a project memory.\n"
    "READS     the hook payload, $CLAUDE_PROJECT_DIR, <folder>/.memoire, the known projects (projets_connus.py), file dates at the end of a turn.\n"
    "WRITES    <folder>/vault when no other project is known; otherwise nothing: it refuses the write until the user has answered.\n"
    "EXAMPLE   called by verrou.py pre and verrou.py stop when the folder has no memory.\n"
    "PITFALLS  2026-12-24 the start-up text only ASKED the assistant to create the memory: told to be quick, it wrote the file and\n"
    "          created nothing, or asked after writing. The memory no longer depends on the assistant's goodwill.\n"
    "          2026-12-24 (0.5.7) it asked which project the code being worked on belonged to, in the middle of that very\n"
    "          project: a git worktree of a known project is now attached without a word, and the question tells what the\n"
    "          session already works on. After a sealed close, only later changes count.\n"
    "          A user who wants no memory in a folder writes the single word none (or aucune) in <folder>/.memoire.\n"
)


def _inside(path, folder):
    path, folder = os.path.realpath(path), os.path.realpath(folder)
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def _is_home(folder):
    real = os.path.realpath(folder)
    return real == os.path.realpath(os.path.expanduser("~")) or real == os.path.dirname(real)


def folder_of(cwd):
    """Le dossier qui doit porter la mémoire : celui où la session est ouverte (pas un sous-dossier où elle
    est entrée), remonté à la racine de son dépôt git. "" pour le dossier personnel et la racine du disque."""
    if not cwd:
        return ""
    base = os.path.abspath(cwd)
    opened = os.environ.get("CLAUDE_PROJECT_DIR") or ""
    if opened and os.path.isdir(opened) and _inside(base, opened) and not _is_home(opened):
        base = os.path.abspath(opened)
    if _is_home(base):
        return ""
    current = base
    while not _is_home(current):
        if os.path.exists(os.path.join(current, ".git")):
            return current
        current = os.path.dirname(current)
    return base


SHELVES = ("projets", "projects", "projet", "code", "dev", "developer", "repos", "workspace", "workspaces", "github",
           "gitlab", "sites", "clients", "documents", "desktop", "bureau", "downloads", "travail", "work", "proyectos",
           "documentos", "escritorio", "descargas")


ALWAYS = ("documents", "desktop", "bureau", "downloads", "téléchargements", "projets", "projects", "proyectos", "repos",
          "github", "gitlab", "workspaces", "documentos", "escritorio", "descargas")
INNER = ("src", "docs", "doc", "lib", "test", "tests", "app", "public", "assets", "bin", "scripts", "images", "img", "css", "js",
         "data", "components", "pages")  # what a project holds, never a project of its own


def always_shelf(folder):
    """True for ~/Documents, ~/Desktop, ~/Projects...: never a project, whatever lies in them. A file at their root
    belongs to no project: what is said there goes to the personal memory."""
    import unicodedata
    folder = os.path.realpath(folder)
    return (unicodedata.normalize("NFC", os.path.basename(folder)).lower() in ALWAYS and not os.path.exists(os.path.join(folder, ".git"))
            and (_is_home(os.path.dirname(folder)) or os.path.basename(os.path.dirname(folder)) == "com~apple~CloudDocs"))


def is_shelf(folder):
    """True for a folder that holds projects and is not one: a usual name, or several projects inside, no file of its
    own and no git (2026-12-24, 0.5.9: ~/Projects got a memory and swallowed every project under it)."""
    if os.path.exists(os.path.join(folder, ".git")):
        return False
    if always_shelf(folder):
        return True
    try:
        inside = [n for n in os.listdir(folder) if not n.startswith(".")]
    except OSError:
        inside = []
    usual = os.path.basename(folder).lower() in SHELVES
    if usual and sum(1 for n in inside if os.path.exists(os.path.join(folder, n, ".git"))) > 1:
        return True  # ~/dev with a README and two repositories: each repository has its memory
    git = lambda n: any(os.path.exists(os.path.join(folder, n, m)) for m in (".git", ".memoire", "vault"))  # a repository named app is a project
    named = ("app", "test", "data", "scripts") if usual else ()  # ~/code/app may well be a project named app
    if any(os.path.isfile(os.path.join(folder, n)) or n.lower() in INNER and n.lower() not in named and not git(n) for n in inside):
        return False
    held = sum(1 for n in inside if any(os.path.exists(os.path.join(folder, n, m)) for m in (".git", ".memoire", "vault")))
    return held > 1 or usual


def under_shelf(shelf, tool, tool_input, cwd):
    return next(iter(all_under_shelf(shelf, tool, tool_input, cwd)), "")


def all_under_shelf(shelf, tool, tool_input, cwd):
    """The project of a shelf that a call writes in: the git repository, else the first folder that is not a shelf
    itself (~/Documents/GitHub/site is site, 2026-12-24). None for a file of the shelf. One per project written in."""
    out = []
    import journal_guard
    for target in journal_guard.write_targets(tool, tool_input, cwd) if isinstance(tool_input, dict) else ():
        if target != "<unknown>" and _inside(target, shelf):
            rel = os.path.relpath(os.path.realpath(target), os.path.realpath(shelf)).split(os.sep)
            path = [os.path.join(shelf, *rel[:k]) for k in range(1, len(rel))]
            if not path or not _may_hold(shelf, rel[0]):
                continue
            found = next((f for f in path if os.path.exists(os.path.join(f, ".git"))), "")
            for k, folder in enumerate(path if not found else ()):
                if k + 1 == len(path) or not is_shelf(folder) or not _may_hold(folder, rel[k + 1]):
                    found = "" if always_shelf(folder) else folder
                    break
            if found and found not in out:
                out.append(found)
    return out


def _may_hold(shelf, name):
    """A folder named app or test is a project under ~/Projects or with its own git, a part of one anywhere else."""
    return (always_shelf(shelf) or name.lower() not in INNER or os.path.exists(os.path.join(shelf, name, ".git"))
            or name.lower() in ("app", "test", "data", "scripts") and is_shelf(shelf))


def projects_in(shelf, depth=2):
    """The folders of a shelf that can be projects, those of a shelf inside it included."""
    out = []
    for name in sorted(os.listdir(shelf)):
        folder = os.path.join(shelf, name)
        if name.startswith(".") or not os.path.isdir(folder) or not _may_hold(shelf, name):
            continue
        inside = projects_in(folder, depth - 1) if depth and is_shelf(folder) else []
        out += inside or [folder]
    return out


def _mark(folder):
    """(folder, first word) of the nearest .memoire from here up to the git root or the home folder."""
    current = os.path.abspath(folder)
    while not _is_home(current):
        try:
            with open(os.path.join(current, ".memoire"), "r", encoding="utf-8") as handle:
                lines = [l.strip() for l in handle if l.strip() and not l.startswith("#")]
            return current, lines[0] if lines else ""
        except (OSError, ValueError):
            pass
        if os.path.exists(os.path.join(current, ".git")) or os.path.dirname(current) == current:
            break
        current = os.path.dirname(current)
    return "", ""


def broken_link(folder):
    """The memory a .memoire points to when it is not there any more, else ""."""
    place, word = _mark(folder)
    target = os.path.normpath(os.path.join(place, os.path.expanduser(word))) if word and word.lower() not in AUCUNE else ""
    return target if target and not os.path.exists(target) else ""


def refused_memory(folder):
    """True quand l'utilisateur a écrit lui-même « none » ou « aucune » dans .memoire, ici ou au-dessus."""
    return _mark(folder)[1].lower() in AUCUNE


def attachable():
    """Les projets connus dont la mémoire existe encore."""
    import projets_connus
    return [p for p in projets_connus.known() if os.path.isfile(os.path.join(str(p.get("vault") or ""), "log.md"))]


def without_memory(cwd, shelves=False):
    """Le dossier à équiper, ou "" s'il n'y a rien à faire."""
    if vault_locate.resolve(cwd)[0]:
        return ""
    if cwd and broken_link(cwd):  # a sub-folder with its own link, dead: that folder asks, whatever git says above it
        return _mark(cwd)[0]
    folder = folder_of(cwd)
    if folder and not shelves and always_shelf(folder):
        return ""
    if not folder or vault_locate.resolve(folder)[0] or refused_memory(folder):
        return ""
    return folder


def _passing(path):
    """Un endroit de passage : fichiers temporaires, dossiers cachés, ~/Library."""
    path, home = os.path.realpath(path), os.path.realpath(os.path.expanduser("~"))
    if not _inside(path, home):
        return any(_inside(path, spot) for spot in (tempfile.gettempdir(), "/tmp", "/var/tmp"))
    parts = os.path.relpath(path, home).split(os.sep)
    if parts[:2] == ["Library", "Mobile Documents"]:  # iCloud Drive
        parts = parts[2:]
    return parts[0] == "Library" or any(part.startswith(".") and part != ".." for part in parts[:-1])


def aimed_folder(target, since):
    """Depuis le dossier personnel : le projet qu'un fichier vise. Le dépôt git qui le contient, sinon le plus
    haut dossier créé par cette session (ou pas encore créé). "" pour un dossier déjà là (Bureau, Documents)."""
    here = os.path.dirname(os.path.realpath(target))
    if _is_home(here) or _passing(target):
        return ""
    fresh = ""
    while not _is_home(here) and os.path.basename(here) != "com~apple~CloudDocs":
        if os.path.exists(os.path.join(here, ".git")):
            return here
        try:
            born = getattr(os.stat(here), "st_birthtime", None)  # absent sous Linux : seul un dossier pas encore créé compte
            if born is not None and since is not None and born >= since and not always_shelf(here):
                fresh = here if not (fresh and is_shelf(here)) else fresh
        except OSError:
            fresh = here if not (fresh and is_shelf(here)) and not always_shelf(here) else fresh
        here = os.path.dirname(here)
    return fresh


def from_home(payload):
    return next(iter(all_from_home(payload)), "")


def all_from_home(payload):
    """Session ouverte dans le dossier personnel ou à la racine du disque : le dossier sans mémoire que l'appel vise."""
    import journal_guard
    cwd, tool_input = payload.get("cwd") or "", payload.get("tool_input") or {}
    out = []
    if not cwd or not _is_home(cwd) or not isinstance(tool_input, dict):
        return out
    since = None
    for target in journal_guard.write_targets(payload.get("tool_name") or "", tool_input, cwd):
        if target == "<unknown>":
            continue
        if since is None:
            since = _started(payload.get("session_id") or "", any_event=True)
        folder = aimed_folder(target, since)
        if folder and folder not in out and not vault_locate.resolve(folder)[0] and not refused_memory(folder):
            out.append(folder)
    return out


def _deferred(session):
    home = os.environ.get("SEALWIKI_HOME") or os.path.join(os.path.expanduser("~"), ".sealwiki")
    return os.path.join(home, "accueil", os.path.basename(session) + ".txt")


def _defer(session, folders):
    try:
        os.makedirs(os.path.dirname(_deferred(session)), exist_ok=True)
        with open(_deferred(session), "w", encoding="utf-8") as handle:
            handle.write("\n".join(folders))
    except OSError:
        pass


def after(payload):
    """The end of a command that made project folders: their memory now. (hook output, vaults created)."""
    path = _deferred(payload.get("tool_use_id") or "")
    try:
        with open(path, "r", encoding="utf-8") as handle:
            folders = handle.read().split("\n")
        os.remove(path)
    except OSError:
        return "", []
    projects, texts, vaults = attachable(), [], []
    for folder in folders:
        text, vault = _after_one(folder, projects, payload.get("session_id") or "")
        texts += [text] if text else []
        vaults += [vault] if vault else []
    if not texts:
        return "", vaults
    return json.dumps({"hookSpecificOutput": {"hookEventName": payload.get("hook_event_name") or "PostToolUse",
                                              "additionalContext": "\n".join(texts)}}, ensure_ascii=False), vaults


def _after_one(folder, projects, session):
    if not os.path.isdir(folder) or vault_locate.resolve(folder)[0] or refused_memory(folder):
        return "", ""
    joined = attach_same_repo(folder, projects)
    if joined:
        return attached_text(folder, joined), ""
    if _same_repo(_git_home(folder), projects):
        return question(folder, projects).replace("écriture refusée, le dossier", "la commande est passée, mais le dossier"), ""
    vault = create(folder)
    return (created_text(vault, folder, projects, session), vault) if vault else ("", "")


def vault_asked(command):
    """Le vault que va créer une commande vault_new.py, ou ""."""
    try:
        words = shlex.split(command)
    except ValueError:
        return ""
    if any(w.endswith("vault_new.py") for w in words) and "--root" in words[:-1]:
        return os.path.join(words[words.index("--root") + 1], "vault")
    return ""


def writes_in(folder, tool, tool_input, cwd):
    """True si l'appel écrit dans le dossier ou y fait un geste (commit...)."""
    import journal_guard
    import r1_rules
    if not isinstance(tool_input, dict):
        return False
    for target in journal_guard.write_targets(tool, tool_input, cwd):
        if target == "<unknown>" or _inside(target, folder):
            return True
    return tool == "Bash" and bool(r1_rules.gesture_in(str(tool_input.get("command") or "")))


def settles(tool, tool_input):
    """True si l'appel crée la mémoire ou rattache le dossier."""
    if not isinstance(tool_input, dict):
        return False
    if tool in FILE_TOOLS:
        return os.path.basename(str(tool_input.get("file_path") or "")) == ".memoire"
    command = str(tool_input.get("command") or "")
    return "vault_new.py" in command or ".memoire" in command or "sealwiki.py init" in command or "sealwiki.py attach" in command


def create(folder):
    """Crée la mémoire. Le chemin du vault, ou "" si un autre appel vient de la créer."""
    import projets_connus
    import vault_new
    home = vault_new.place(folder)
    vault = os.path.join(home, "vault")
    os.makedirs(home, exist_ok=True)
    try:
        os.mkdir(vault)  # deux appels en parallèle : un seul crée
    except FileExistsError:
        return ""
    vault_new.create(home, os.path.basename(folder), datetime.date.today().isoformat())
    vault_new.point_to(folder, home)
    vault_new.keep_state_out_of_git(folder)
    projets_connus.record(folder, vault)
    return vault


def _git_home(folder):
    """Le dossier git commun d'un dépôt : le même pour un dépôt et tous ses worktrees. "" sans dépôt à sa racine."""
    mark = os.path.join(folder, ".git")
    if os.path.isdir(mark):
        return os.path.realpath(mark)
    try:
        with open(mark, "r", encoding="utf-8") as handle:
            line = handle.readline().strip()
        if not line.startswith("gitdir:"):
            return ""
        own = os.path.join(folder, line[len("gitdir:"):].strip())
        shared = os.path.join(own, "commondir")
        if not os.path.isfile(shared):
            return os.path.realpath(own)  # un sous-module : un dépôt à lui
        with open(shared, "r", encoding="utf-8") as handle:
            return os.path.realpath(os.path.join(own, handle.readline().strip()))
    except (OSError, ValueError):
        return ""


def _same_repo(shared, projects):
    """The memories of the known projects that live in this git repository."""
    return {os.path.realpath(str(p["vault"])) for p in projects if _git_home(str(p.get("root") or "")) == shared} if shared else set()


def attach_same_repo(folder, projects):
    """Rattache le dossier à la mémoire du même dépôt git (un worktree et son dépôt sont un seul projet). Le vault, ou ""
    quand aucun projet connu ne partage ce dépôt, ou que plusieurs mémoires le font : là, on demande."""
    shared = _git_home(folder)
    vaults = _same_repo(shared, projects)
    if len(vaults) != 1:
        return ""
    if os.path.lexists(os.path.join(folder, ".memoire")):
        return vault_locate.resolve(folder)[1]  # un autre crochet lancé en même temps vient de l'écrire ; "" pour un choix abîmé
    return _link(folder, shared, vaults.pop())


def _link(folder, shared, vault):
    """Écrit .memoire dans le dossier et le tient hors de git."""
    # le chemin est propre à cette machine : il ne doit jamais partir dans un commit
    exclude = os.path.join(shared, "info", "exclude")
    top = os.path.realpath(folder)
    while not shared and os.path.dirname(top) != top:  # a sub-folder of a repository (2026-12-24, 0.5.9)
        top = os.path.dirname(top)
        shared = _git_home(top)
    line = "/.memoire" if os.path.realpath(folder) == top or not shared else "/" + os.path.relpath(os.path.realpath(folder), top) + "/.memoire"
    exclude = os.path.join(shared, "info", "exclude")
    text = line if not shared else ""  # no git: nothing to keep out
    if shared:
        os.makedirs(os.path.dirname(exclude), exist_ok=True)
    if shared and os.path.isfile(exclude):
        with open(exclude, "r", encoding="utf-8") as handle:
            text = handle.read()
    if line not in text.splitlines():
        with open(exclude, "a", encoding="utf-8") as handle:
            handle.write(("" if not text or text.endswith("\n") else "\n") + line + "\n")
    draft = os.path.join(folder, ".sealwiki-memoire-" + str(os.getpid()))
    with open(draft, "w", encoding="utf-8") as handle:
        handle.write(vault + "\n")
    os.replace(draft, os.path.join(folder, ".memoire"))  # jamais lu à moitié écrit
    return vault


def attach_inner(tool, tool_input, cwd):
    """A repository made inside a project ("mkdir web && cd web && git init") and never published is a part of that
    project: what is written in it was asked for nowhere (2026-12-24, 0.5.9). One with a remote is somebody's own."""
    import journal_guard
    root, vault = vault_locate.resolve(cwd)
    if not root or not isinstance(tool_input, dict):
        return
    for target in journal_guard.write_targets(tool, tool_input, cwd):
        folder = os.path.dirname(os.path.realpath(target)) if target != "<unknown>" else ""
        while folder and _inside(folder, root) and os.path.realpath(folder) != os.path.realpath(root):
            if os.path.lexists(os.path.join(folder, ".memoire")):
                break
            if os.path.isdir(os.path.join(folder, ".git")):
                with open(os.path.join(folder, ".git", "config"), "r", encoding="utf-8") as handle:
                    if "[remote " not in handle.read():
                        _link(folder, os.path.join(folder, ".git"), os.path.realpath(vault))
                break
            folder = os.path.dirname(folder)


def at_start(cwd):
    """Au démarrage, avant tout accueil : rattache un worktree d'un projet connu. Ne lève jamais."""
    try:
        folder = without_memory(cwd)
        if folder:
            attach_same_repo(folder, attachable())
    except Exception:
        return


def attached_text(folder, vault):
    return ("sealwiki : " + folder + " est le même dépôt git qu'un projet connu, il vient d'être rattaché à sa mémoire : " + vault
            + ". Rien à demander à l'utilisateur.")


def session_vault(session):
    """La seule mémoire où cette session a déjà noté son travail ; "" sinon."""
    import r1_guard
    import r1_rules
    vaults = set()
    try:
        entries = r1_guard.load_entries(session)
        written = {e.get("id") for e in entries if e.get("event") == "tool_after" and "APPENDED" in str(e.get("response"))}
        for entry, command in r1_rules.executed_commands(entries):
            if entry.get("id") in written:
                vaults.update(os.path.realpath(v) for v in r1_rules.log_vaults(command, entry.get("cwd") or ""))
    except Exception:
        return ""
    vaults = {v for v in vaults if os.path.isfile(os.path.join(v, "log.md"))}
    return vaults.pop() if len(vaults) == 1 else ""


def question(folder, projects):
    """Several memories already hold this same git repository: the only case left where the user has to choose."""
    lines = ["sealwiki : écriture refusée, le dossier " + folder + " n'a pas encore de mémoire de projet. "
             "Pose UNE question à l'utilisateur, dans sa langue et en mots simples : "
             "« Je rattache ce dossier à un projet existant, ou c'est un nouveau projet indépendant ? » "
             "en citant les projets connus, puis termine ton tour et attends sa réponse, "
             "même s'il a demandé d'aller vite ou de ne rien demander.",
             "Nouveau projet (il l'a dit, ou il répond que ça lui est égal) : python3 " + shlex.quote(os.path.join(BIN, "vault_new.py")) + " --root " + shlex.quote(folder)
             + " --name " + shlex.quote(os.path.basename(folder)),
             "Projet existant (il l'a dit) : écris dans " + os.path.join(folder, ".memoire")
             + " une seule ligne, le chemin de la mémoire choisie.",
             "Projets connus :"]
    return "\n".join(lines + _listed(projects))


def _listed(projects):
    return ["- " + str(p.get("name", "")) + " : " + str(p.get("vault", "")) for p in projects]


def attach_command(folder):
    return "python3 " + shlex.quote(os.path.join(BIN, "sealwiki.py")) + " attach --project " + shlex.quote(folder) + " --to <nom du projet>"


def join_text(folder, projects, current=""):
    """How to join this new project to a known one. Nothing waits for the answer (2026-12-24, 0.5.9: the question
    asked before the first write left the user's page unmade when they did not answer)."""
    lines = ["Fais la demande de l'utilisateur sans attendre et sans poser de question. Dans ta réponse, dis en UNE ligne, dans sa langue : "
             "« Nouveau projet « " + os.path.basename(folder) + " » créé ; s'il fait partie d'un autre projet, dites « rattache-le à » et son nom. »",
             "S'il le demande : " + attach_command(folder)]
    if current:
        lines.append("Cette session note déjà son travail dans " + current + " : si " + folder + " est à l'évidence une partie de ce même projet "
                     "(son code, son dépôt, ses outils), rattache-le tout de suite et dis-le en une ligne.")
    return "\n".join(lines + ["Projets connus :"] + _listed(projects))


def created_text(vault, folder="", projects=(), session=""):
    text = ("sealwiki : la mémoire de ce nouveau projet vient d'être créée dans " + vault
            + ". Note chaque fichier écrit ou commit d'une entrée : python3 " + shlex.quote(os.path.join(BIN, "journal_add.py"))
            + " --vault " + shlex.quote(vault) + " --title T --field Decision=D")
    return text + "\n" + join_text(folder, projects, session_vault(session)) if projects else text


def pre(payload):
    """(sortie du crochet PreToolUse, vault créé). ("", "") s'il n'y a rien à dire."""
    cwd = payload.get("cwd") or ""
    folder = without_memory(cwd, shelves=True)
    tool, tool_input = payload.get("tool_name") or "", payload.get("tool_input") or {}
    if tool == "Bash" and isinstance(tool_input, dict) and (folder or _is_home(cwd or os.sep)):
        asked = vault_asked(str(tool_input.get("command") or ""))
        if asked and os.path.isabs(asked) and not os.path.exists(asked):
            return "", asked  # la page que cet appel va créer n'a rien à relire
    folder = folder or from_home(payload)
    shelf = folder if folder and is_shelf(folder) else ""
    if shelf:
        folder = under_shelf(folder, tool, tool_input, cwd) or ("" if always_shelf(folder) else folder)
        if not folder or vault_locate.resolve(folder)[0] or refused_memory(folder):
            return "", ""
    if not folder or settles(tool, tool_input) or not writes_in(folder, tool, tool_input, cwd):
        return "", ""
    if tool == "Bash" and not os.path.exists(folder):
        # "mkdir site && ..." or "git clone URL site" makes the folder itself: a memory put there first made the
        # command fail (2026-12-24, 0.5.9). It is given right after the call, by after().
        found = all_from_home(payload) or all_under_shelf(shelf or folder, tool, tool_input, cwd)
        _defer(payload.get("tool_use_id") or "", [f for f in found if not os.path.exists(f)] or [folder])
        return "", ""
    lost = broken_link(folder)
    if lost:
        answer = {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                  "permissionDecisionReason": "La mémoire de ce dossier est introuvable : " + lost + " (projet déplacé ou renommé ?). "
                  "Demande à l'utilisateur où elle est, puis écris son nouveau chemin dans " + os.path.join(_mark(folder)[0], ".memoire")
                  + " ; pour repartir d'une mémoire neuve, supprime ce fichier .memoire."}
        return json.dumps({"hookSpecificOutput": answer}, ensure_ascii=False), ""
    projects = attachable()
    joined = attach_same_repo(folder, projects)
    if joined:
        answer = {"hookEventName": "PreToolUse", "additionalContext": attached_text(folder, joined)}
        return json.dumps({"hookSpecificOutput": answer}, ensure_ascii=False), ""
    if _same_repo(_git_home(folder), projects):
        answer = {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                  "permissionDecisionReason": question(folder, projects)}
        return json.dumps({"hookSpecificOutput": answer}, ensure_ascii=False), ""
    vault = create(folder)
    if not vault:
        return "", ""
    answer = {"hookEventName": "PreToolUse", "additionalContext": created_text(vault, folder, projects, payload.get("session_id") or "")}
    return json.dumps({"hookSpecificOutput": answer}, ensure_ascii=False), vault


def changed_since(folder, since):
    """True si un fichier du dossier a été écrit depuis cet instant (un script, npm init... que la commande ne montre pas)."""
    seen = 0
    for here, folders, files in os.walk(folder):
        folders[:] = [f for f in folders if f not in SKIP]
        for name in files:
            seen += 1
            if seen > SCAN_LIMIT:
                return False
            if name in SKIP:
                continue
            try:
                if os.lstat(os.path.join(here, name)).st_mtime >= since:
                    return True
            except OSError:
                continue
    return False


def _started(session, any_event=False):
    """Le début de la session ; None si elle n'a lancé aucun outil (sauf any_event)."""
    import r1_guard
    entries = r1_guard.load_entries(session)
    if not any_event and not any(e.get("event") == "tool_before" for e in entries):
        return None
    for entry in entries:
        try:
            return datetime.datetime.fromisoformat(entry["ts"]).timestamp()
        except (KeyError, TypeError, ValueError):
            continue
    return None


def _last_seal(session):
    """L'heure de la dernière clôture scellée par cette session ; 0 sans clôture."""
    import r1_guard
    import r1_rules
    entries, last = r1_guard.load_entries(session), 0
    sealed = {}
    for entry in entries:
        if entry.get("event") == "tool_after" and ("SCEAU POSÉ" in str(entry.get("response")) or "SEAL SET" in str(entry.get("response"))):
            sealed[entry.get("id")] = entry.get("ts")
    for entry, command in r1_rules.executed_commands(entries):
        if entry.get("id") in sealed and r1_rules.is_close_command(command):
            try:
                last = max(last, datetime.datetime.fromisoformat(sealed[entry.get("id")]).timestamp())
            except (TypeError, ValueError):
                continue
    return last


def stop(payload):
    """Le filet de fin de tour : (sortie du crochet Stop, vault créé)."""
    folder = without_memory(payload.get("cwd") or "", shelves=True)
    if not folder:
        return "", ""
    session = payload.get("session_id") or ""
    since = _started(session)
    if since is None:
        return "", ""
    if is_shelf(folder):  # a script made a project in a folder of projects: that one needs a memory, not the shelf
        held = [d for d in projects_in(folder) if not vault_locate.resolve(d)[0] and not refused_memory(d)
                and changed_since(d, max(since, _last_seal(session)))]
        folder = held[0] if held else ("" if always_shelf(folder) else folder)
        if not folder:
            return "", ""
    # ce qui précède une clôture scellée est réglé : on n'y revient pas une fois la session close
    if not changed_since(folder, max(since, _last_seal(session))):
        return "", ""
    active = bool(payload.get("stop_hook_active"))
    projects = attachable()
    if attach_same_repo(folder, projects):
        return "", ""
    if _same_repo(_git_home(folder), projects):
        return ("" if active else json.dumps({"decision": "block", "reason": question(folder, projects)}, ensure_ascii=False)), ""
    vault = create(folder)
    if not vault or active:
        return "", vault
    return json.dumps({"decision": "block", "reason": created_text(vault, folder, projects, session)}, ensure_ascii=False), vault


def _log_in(base, home, session):
    import glob
    return glob.glob(os.path.join(base, home, "sessions", "*", session + ".jsonl"))


def _started_in(base, home, session):
    with open(_log_in(base, home, session)[0], encoding="utf-8") as handle:
        return datetime.datetime.fromisoformat(json.loads(handle.readline())["ts"]).timestamp()


def _add_in(base, home, session, rows):
    found = _log_in(base, home, session)
    path = found[0] if found else os.path.join(base, home, "sessions", "2026-12-24", session + ".jsonl")
    if found and hasattr(os, "chflags"):
        os.chflags(path, 0)  # le journal de l'épreuve est en ajout seul
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def _seal_in(base, home, session, after):
    stamp = datetime.datetime.fromtimestamp(_started_in(base, home, session) + after).astimezone().isoformat()
    command = json.dumps({"command": "python3 " + os.path.join(BIN, "sealwiki.py") + " close --seal --project /p"})
    _add_in(base, home, session, [
        {"event": "tool_before", "tool": "Bash", "id": "z", "input": command, "cwd": "/p", "ts": stamp},
        {"event": "tool_after", "tool": "Bash", "id": "z", "response": '{"stdout": "SCEAU POSÉ : 3 entrées"}', "cwd": "/p", "ts": stamp}])


def _note_in(base, home, session, vault):
    stamp = datetime.datetime.now().astimezone().isoformat()
    command = json.dumps({"command": "python3 " + os.path.join(BIN, "journal_add.py") + " --vault " + vault + " --title t --field Decision=d"})
    _add_in(base, home, session, [
        {"event": "tool_before", "tool": "Bash", "id": "n", "input": command, "cwd": "/p", "ts": stamp},
        {"event": "tool_after", "tool": "Bash", "id": "n", "response": '{"stdout": "APPENDED entry 2 to log.md"}', "cwd": "/p", "ts": stamp}])


def _autotest():
    import shutil
    import subprocess
    base = os.path.realpath(tempfile.mkdtemp())
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SEALWIKI", "GIT_", "CLAUDE"))}
    env.update(HOME=os.path.join(base, "maison"), SEALWIKI_LANG="fr")
    os.makedirs(env["HOME"])
    results = []

    def hook(kind, home, folder, tool="", tool_input=None, session="s", opened="", **more):
        run_env = dict(env, SEALWIKI_HOME=os.path.join(base, home))
        if opened:
            run_env["CLAUDE_PROJECT_DIR"] = opened
        payload = dict({"cwd": folder, "session_id": session, "tool_name": tool, "tool_input": tool_input or {}}, **more)
        return subprocess.run([sys.executable, "-I", os.path.join(BIN, "verrou.py"), kind], input=json.dumps(payload),
                              capture_output=True, text=True, env=run_env).stdout

    def log(home, folder, event, session="s"):
        payload = {"session_id": session, "cwd": folder, "hook_event_name": event, "source": "startup",
                   "tool_name": "Bash", "tool_use_id": "t1", "tool_input": {"command": "python3 gen.py"}}
        subprocess.run([sys.executable, "-I", os.path.join(BIN, "session_log.py")], input=json.dumps(payload),
                       capture_output=True, text=True, env=dict(env, SEALWIKI_HOME=os.path.join(base, home)))

    def new(name):
        path = os.path.join(base, name)
        os.makedirs(path)
        return path

    def has(folder):
        return os.path.isfile(os.path.join(folder, "vault", "log.md"))

    def check(label, good, got=""):
        results.append(good)
        print(("PASS " if good else "FAIL ") + label + ("" if good else " :: " + repr(got)[:300]))

    try:
        one = new("un")
        out = hook("pre", "h1", one, "Read", {"file_path": os.path.join(one, "a")})
        check("1 lire ne crée rien", out == "" and not has(one), out)
        out = hook("pre", "h1", one, "Write", {"file_path": os.path.join(one, "a.py")})
        check("2 premier projet : la mémoire existe avant la première écriture", has(one) and "deny" not in out and "vient d'être créée" in out, out)
        out = hook("pre", "h1", one, "Bash", {"command": "echo x >> vault/log.md.txt"})
        check("3 la page montrée neuve compte comme lue", out == "", out)
        two = new("deux")
        out = hook("pre", "h1", two, "Write", {"file_path": os.path.join(two, "a.py")})
        check("4 deuxième projet, même jour : mémoire créée d'office, premier projet cité pour s'y rattacher",
              "deny" not in out and "rattache-le" in out and os.path.join(one, "vault") in out and has(two), out)
        out = hook("pre", "h1", two, "Bash", {"command": "echo a > a.py"})
        check("5 la suite passe sans un mot, par le terminal aussi", out == "", out)
        out = hook("pre", "h1", two, "Bash", {"command": "ls -la && cat a.py"})
        check("6 lire par le terminal reste libre", out == "", out)
        out = hook("pre", "h1", two, "Write", {"file_path": os.path.join(base, "h1", "x")})
        check("7 écrire ailleurs reste libre", out == "", out)
        out = hook("pre", "h1", two, "Write", {"file_path": os.path.join(two, ".memoire")})
        check("8 rattacher est permis", out == "", out)
        with open(os.path.join(two, ".memoire"), "w") as handle:
            handle.write(os.path.join(one, "vault") + "\n")
        out = hook("pre", "h1", two, "Write", {"file_path": os.path.join(two, "a.py")})
        check("9 rattaché après coup : l'écriture passe, la mémoire choisie l'emporte", "deny" not in out
              and vault_locate.resolve(two) == (two, os.path.join(one, "vault")), out)
        shutil.rmtree(os.path.join(two, "vault"))
        with open(os.path.join(two, ".memoire"), "w") as handle:
            handle.write("/nulle/part\n")
        out = hook("pre", "h1", two, "Write", {"file_path": os.path.join(two, "a.py")})
        check("10 rattaché à rien : la question revient", "deny" in out, out)
        with open(os.path.join(two, ".memoire"), "w") as handle:
            handle.write("none\n")
        out = hook("pre", "h1", two, "Write", {"file_path": os.path.join(two, "a.py")})
        check("11 l'utilisateur ne veut pas de mémoire : silence", out == "", out)
        three = new("trois")
        out = hook("pre", "h1", three, "Bash", {"command": "python3 " + os.path.join(BIN, "vault_new.py") + " --root " + three + " --name trois"})
        subprocess.run([sys.executable, "-I", os.path.join(BIN, "vault_new.py"), "--root", three, "--name", "trois"],
                       capture_output=True, env=dict(env, SEALWIKI_HOME=os.path.join(base, "h3")))
        note = {"command": "python3 journal_add.py --vault " + os.path.join(three, "vault") + " --title t"}
        first = hook("pre", "h1", three, "Bash", note)
        other = hook("pre", "h1", three, "Bash", note, session="autre")
        check("12 créer est permis, la première note passe, une autre session doit relire",
              out == "" and first == "" and "deny" in other, [out, first, other])
        four = new("quatre")
        out = hook("pre", "h3", four, "Write", {"file_path": os.path.join(four, "a")})
        check("13 un vault créé à la commande est connu tout de suite", "deny" not in out and "- trois : " in out, out)
        home = env["HOME"]
        out = hook("pre", "h4", home, "Write", {"file_path": os.path.join(home, "a")})
        check("14 le dossier personnel n'est jamais un projet", out == "" and not has(home), out)
        away = os.path.join(home, "Projets")
        os.makedirs(away)
        fresh = os.path.join(away, "neuf")
        for spot, label in ((os.path.join(away, "a.txt"), "un dossier déjà là"), (os.path.join(home, ".outil", "x"), "un dossier caché"),
                            ("/tmp/sealwiki-passage/x", "un fichier temporaire")):
            out = hook("pre", "h4", home, "Write", {"file_path": spot})
            check("14b depuis le dossier personnel, " + label + " reste libre", out == "" and not has(away), out)
        out = hook("pre", "h4", home, "Write", {"file_path": os.path.join(fresh, "src", "a.py")})
        check("14c depuis le dossier personnel, un dossier neuf reçoit sa mémoire, à sa racine", has(fresh) and "vient d'être créée" in out, out)
        other = os.path.join(away, "autre")
        out = hook("pre", "h4", home, "Bash", {"command": "mkdir -p " + other + " && echo x > " + other + "/a"})
        check("14d une commande qui crée elle-même son dossier passe, sans mémoire posée avant elle", out == "" and not os.path.exists(other), out)
        out = hook("pre", "h4", home, "Write", {"file_path": os.path.join(other, "a")})
        check("14d puis un deuxième projet : sa mémoire à lui", "deny" not in out and "- neuf : " in out and has(other), out)
        out = hook("pre", "h4", home, "Edit", {"file_path": os.path.join(fresh, "src", "a.py")})
        check("14e écrire dans un projet équipé reste libre", out == "", out)
        repo = new("depot")
        sub = new("depot/src")
        subprocess.run(["git", "init", "-q", repo], env=env)
        hook("pre", "h5", sub, "Write", {"file_path": os.path.join(sub, "a")})
        check("15 dans un sous-dossier git : la mémoire va à la racine du dépôt", has(repo) and not has(sub))
        flat = new("plat")
        deep = new("plat/src")
        hook("pre", "h6", deep, "Write", {"file_path": os.path.join(deep, "a")}, opened=flat)
        check("16 entré dans un sous-dossier : la mémoire va au dossier ouvert", has(flat) and not has(deep))
        for home_name, label in (("h7", "17 écriture invisible, premier projet : mémoire créée en fin de tour"),
                                 ("h1", "18 écriture invisible, autre projet connu : mémoire créée en fin de tour")):
            five = new("cinq-" + home_name)
            log(home_name, five, "SessionStart", home_name)
            calm = hook("stop", home_name, five, session=home_name)
            log(home_name, five, "PreToolUse", home_name)
            with open(os.path.join(five, "produit.txt"), "w") as handle:
                handle.write("x")
            out = hook("stop", home_name, five, session=home_name)
            again = hook("stop", home_name, five, session=home_name, stop_hook_active=True)
            good = calm == "" and '"block"' in out and again == "" and has(five) and ("rattache-le" in out) == (home_name == "h1")
            check(label, good, [calm, out, again])
        spaced = new("mon dossier")
        check("19 un dossier avec un espace : commande utilisable", "--vault '" + os.path.join(spaced, "vault") + "'" in
              hook("pre", "h1", spaced, "Write", {"file_path": os.path.join(spaced, "a")}))
        out = hook("pre", "h1", two + "x", "Write", "pas un objet")
        # 2026-12-24 (0.5.7) : le code du projet en cours n'est pas un projet inconnu
        code = new("code")
        subprocess.run("git init -q . && git -c user.name=a -c user.email=a@b commit -q --allow-empty -m x && git worktree add -q ../atelier"
                       " && git worktree add -q ../atelier2", shell=True, cwd=code, env=env)
        atelier, second = os.path.join(base, "atelier"), os.path.join(base, "atelier2")
        with open(os.path.join(atelier, ".memoire"), "w") as handle:
            handle.write(os.path.join(one, "vault") + "\n")
        with open(os.path.join(base, "h1", "projets.json"), "r+") as handle:
            rows = json.load(handle) + [{"name": "atelier", "root": atelier, "vault": os.path.join(one, "vault")}]
            handle.seek(0)
            json.dump(rows, handle)
        out = hook("pre", "h1", code, "Write", {"file_path": os.path.join(code, "a.py")})
        status = subprocess.run(["git", "-C", code, "status", "--porcelain"], capture_output=True, text=True, env=env).stdout
        check("21 même dépôt git qu'un dossier rattaché : rattaché sans question, rien à commiter",
              "deny" not in out and "rattaché" in out and vault_locate.resolve(code)[1] == os.path.join(one, "vault") and not status, [out, status])
        subprocess.run("git worktree add -q ../atelier3", shell=True, cwd=code, env=env)
        third = os.path.join(base, "atelier3")
        runs = [subprocess.Popen([sys.executable, "-I", os.path.join(BIN, name)] + more, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 text=True, env=dict(env, SEALWIKI_HOME=os.path.join(base, "h1"), SEALWIKI_LATEST=""))
                for name, more in (("verrou.py", ["start"]), ("sealwiki.py", ["doctor", "--hook"]), ("session_resume.py", ["--part", "1"]))]
        said = [r.communicate(json.dumps({"cwd": third, "session_id": "w3", "source": "startup", "hook_event_name": "SessionStart"}))[0] for r in runs]
        check("21b rattaché dès l'accueil, qui ne demande rien", vault_locate.resolve(third)[1] == os.path.join(one, "vault")
              and "pas encore de mémoire" not in "".join(said) and "nouveau projet" not in "".join(said) and said[2], said)
        log("h1", second, "SessionStart", "w2")
        log("h1", second, "PreToolUse", "w2")
        with open(os.path.join(second, "produit.txt"), "w") as handle:
            handle.write("x")
        out = hook("stop", "h1", second, session="w2")
        check("22 pareil en fin de tour", out == "" and vault_locate.resolve(second)[1] == os.path.join(one, "vault"), out)
        rows[0]["vault"], rows[0]["root"] = os.path.join(three, "vault"), code
        os.remove(os.path.join(code, ".memoire"))
        os.remove(os.path.join(second, ".memoire"))
        with open(os.path.join(base, "h1", "projets.json"), "w") as handle:
            json.dump(rows, handle)
        out = hook("pre", "h1", second, "Write", {"file_path": os.path.join(second, "a.py")})
        check("23 deux mémoires pour ce dépôt : on demande", "deny" in out, out)
        six = new("six")
        log("h1", six, "SessionStart", "fin")
        log("h1", six, "PreToolUse", "fin")
        with open(os.path.join(six, "a"), "w") as handle:
            handle.write("x")
        os.utime(os.path.join(six, "a"), (_started_in(base, "h1", "fin") + 5,) * 2)
        _seal_in(base, "h1", "fin", 60)
        after = hook("stop", "h1", six, session="fin") + str(has(six))
        os.utime(os.path.join(six, "a"), (_started_in(base, "h1", "fin") + 90,) * 2)
        later = hook("stop", "h1", six, session="fin")
        check("24 après une clôture scellée, rien pour ce qui la précède", after == "False" and "block" in later and has(six), [after, later])
        seven, eight = new("sept"), new("huit")
        with_work = hook("pre", "h1", seven, "Write", {"file_path": os.path.join(seven, "b")}, session="travail")
        _note_in(base, "h1", "travail", os.path.join(one, "vault"))
        worked = hook("pre", "h1", eight, "Write", {"file_path": os.path.join(eight, "b")}, session="travail")
        check("25 la session note déjà dans une mémoire : le message le dit", "deny" not in worked and "Cette session" in worked and "Cette session" not in with_work, worked)
        check("20 une entrée abîmée ne plante pas", "Traceback" not in out, out)
    finally:
        shutil.rmtree(base, ignore_errors=True)
    print("VERT" if all(results) else "ROUGE")
    return 0 if all(results) else 1


if __name__ == "__main__":
    if "--autotest" in sys.argv:
        sys.exit(_autotest())
    print(NOTICE)
