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


def refused_memory(folder):
    """True quand l'utilisateur a écrit lui-même « none » ou « aucune » dans .memoire."""
    try:
        with open(os.path.join(folder, ".memoire"), "r", encoding="utf-8") as handle:
            return handle.read().strip().lower() in AUCUNE
    except (OSError, ValueError):
        return False


def attachable():
    """Les projets connus dont la mémoire existe encore."""
    import projets_connus
    return [p for p in projets_connus.known() if os.path.isfile(os.path.join(str(p.get("vault") or ""), "log.md"))]


def without_memory(cwd):
    """Le dossier à équiper, ou "" s'il n'y a rien à faire."""
    if vault_locate.resolve(cwd)[0]:
        return ""
    folder = folder_of(cwd)
    if not folder or vault_locate.resolve(folder)[0] or refused_memory(folder):
        return ""
    return folder


def _passing(path):
    """Un endroit de passage : fichiers temporaires, dossiers cachés, ~/Library."""
    path, home = os.path.realpath(path), os.path.realpath(os.path.expanduser("~"))
    if not _inside(path, home):
        return any(_inside(path, spot) for spot in (tempfile.gettempdir(), "/tmp", "/var/tmp"))
    parts = os.path.relpath(path, home).split(os.sep)
    return parts[0] == "Library" or any(part.startswith(".") and part != ".." for part in parts[:-1])


def aimed_folder(target, since):
    """Depuis le dossier personnel : le projet qu'un fichier vise. Le dépôt git qui le contient, sinon le plus
    haut dossier créé par cette session (ou pas encore créé). "" pour un dossier déjà là (Bureau, Documents)."""
    here = os.path.dirname(os.path.realpath(target))
    if _is_home(here) or _passing(target):
        return ""
    fresh = ""
    while not _is_home(here):
        if os.path.exists(os.path.join(here, ".git")):
            return here
        try:
            born = getattr(os.stat(here), "st_birthtime", None)  # absent sous Linux : seul un dossier pas encore créé compte
            if born is not None and since is not None and born >= since:
                fresh = here
        except OSError:
            fresh = here
        here = os.path.dirname(here)
    return fresh


def from_home(payload):
    """Session ouverte dans le dossier personnel ou à la racine du disque : le dossier sans mémoire que l'appel vise."""
    import journal_guard
    cwd, tool_input = payload.get("cwd") or "", payload.get("tool_input") or {}
    if not cwd or not _is_home(cwd) or not isinstance(tool_input, dict):
        return ""
    since = None
    for target in journal_guard.write_targets(payload.get("tool_name") or "", tool_input, cwd):
        if target == "<unknown>":
            continue
        if since is None:
            since = _started(payload.get("session_id") or "", any_event=True)
        folder = aimed_folder(target, since)
        if folder and not vault_locate.resolve(folder)[0] and not refused_memory(folder):
            return folder
    return ""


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
    return "vault_new.py" in command or ".memoire" in command or "sealwiki.py init" in command


def create(folder):
    """Crée la mémoire. Le chemin du vault, ou "" si un autre appel vient de la créer."""
    import projets_connus
    import vault_new
    vault = os.path.join(folder, "vault")
    os.makedirs(folder, exist_ok=True)
    try:
        os.mkdir(vault)  # deux appels en parallèle : un seul crée
    except FileExistsError:
        return ""
    vault_new.create(folder, os.path.basename(folder), datetime.date.today().isoformat())
    vault_new.keep_state_out_of_git(folder)
    projets_connus.record(folder, vault)
    return vault


def question(folder, projects):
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
    return "\n".join(lines + ["- " + str(p.get("name", "")) + " : " + str(p.get("vault", "")) for p in projects])


def created_text(vault):
    return ("sealwiki : la mémoire de ce nouveau projet vient d'être créée dans " + vault
            + ". Note chaque fichier écrit ou commit d'une entrée : python3 " + shlex.quote(os.path.join(BIN, "journal_add.py"))
            + " --vault " + shlex.quote(vault) + " --title T --field Decision=D")


def pre(payload):
    """(sortie du crochet PreToolUse, vault créé). ("", "") s'il n'y a rien à dire."""
    cwd = payload.get("cwd") or ""
    folder = without_memory(cwd)
    tool, tool_input = payload.get("tool_name") or "", payload.get("tool_input") or {}
    if tool == "Bash" and isinstance(tool_input, dict) and (folder or _is_home(cwd or os.sep)):
        asked = vault_asked(str(tool_input.get("command") or ""))
        if asked and os.path.isabs(asked) and not os.path.exists(asked):
            return "", asked  # la page que cet appel va créer n'a rien à relire
    folder = folder or from_home(payload)
    if not folder or settles(tool, tool_input) or not writes_in(folder, tool, tool_input, cwd):
        return "", ""
    projects = attachable()
    if projects:
        answer = {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                  "permissionDecisionReason": question(folder, projects)}
        return json.dumps({"hookSpecificOutput": answer}, ensure_ascii=False), ""
    vault = create(folder)
    if not vault:
        return "", ""
    answer = {"hookEventName": "PreToolUse", "additionalContext": created_text(vault)}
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


def stop(payload):
    """Le filet de fin de tour : (sortie du crochet Stop, vault créé)."""
    folder = without_memory(payload.get("cwd") or "")
    if not folder:
        return "", ""
    since = _started(payload.get("session_id") or "")
    if since is None or not changed_since(folder, since):
        return "", ""
    active = bool(payload.get("stop_hook_active"))
    projects = attachable()
    if projects:
        return ("" if active else json.dumps({"decision": "block", "reason": question(folder, projects)}, ensure_ascii=False)), ""
    vault = create(folder)
    if not vault or active:
        return "", vault
    return json.dumps({"decision": "block", "reason": created_text(vault)}, ensure_ascii=False), vault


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
        check("4 deuxième projet, même jour : écriture refusée, question posée, premier projet cité",
              "deny" in out and "nouveau projet indépendant" in out and os.path.join(one, "vault") in out and not has(two), out)
        out = hook("pre", "h1", two, "Bash", {"command": "echo a > a.py"})
        check("5 même refus par le terminal", "deny" in out and not has(two), out)
        out = hook("pre", "h1", two, "Bash", {"command": "ls -la && cat a.py"})
        check("6 lire par le terminal reste libre", out == "", out)
        out = hook("pre", "h1", two, "Write", {"file_path": os.path.join(base, "h1", "x")})
        check("7 écrire ailleurs reste libre", out == "", out)
        out = hook("pre", "h1", two, "Write", {"file_path": os.path.join(two, ".memoire")})
        check("8 rattacher est permis", out == "", out)
        with open(os.path.join(two, ".memoire"), "w") as handle:
            handle.write(os.path.join(one, "vault") + "\n")
        out = hook("pre", "h1", two, "Write", {"file_path": os.path.join(two, "a.py")})
        check("9 rattaché : l'écriture passe", "deny" not in out, out)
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
        check("13 un vault créé à la commande est connu tout de suite", "deny" in out and "trois" in out, out)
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
        check("14d puis un deuxième : la question", "deny" in out and "neuf" in out and not has(other), out)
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
                                 ("h1", "18 écriture invisible, autre projet connu : la question en fin de tour")):
            five = new("cinq-" + home_name)
            log(home_name, five, "SessionStart", home_name)
            calm = hook("stop", home_name, five, session=home_name)
            log(home_name, five, "PreToolUse", home_name)
            with open(os.path.join(five, "produit.txt"), "w") as handle:
                handle.write("x")
            out = hook("stop", home_name, five, session=home_name)
            again = hook("stop", home_name, five, session=home_name, stop_hook_active=True)
            good = calm == "" and '"block"' in out and again == "" and has(five) == (home_name == "h7")
            check(label, good, [calm, out, again])
        spaced = new("mon dossier")
        check("19 un dossier avec un espace : commande utilisable", "--root '" + spaced + "'" in
              hook("pre", "h1", spaced, "Write", {"file_path": os.path.join(spaced, "a")}))
        out = hook("pre", "h1", two + "x", "Write", "pas un objet")
        check("20 une entrée abîmée ne plante pas", "Traceback" not in out, out)
    finally:
        shutil.rmtree(base, ignore_errors=True)
    print("VERT" if all(results) else "ROUGE")
    return 0 if all(results) else 1


if __name__ == "__main__":
    if "--autotest" in sys.argv:
        sys.exit(_autotest())
    print(NOTICE)
