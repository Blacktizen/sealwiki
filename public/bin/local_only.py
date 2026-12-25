"""local_only.py - the memory of a project is personal: it stays on this computer and never reaches GitHub (0.6.0).

A new memory holds a .gitignore that ignores everything, so git never sees it. A push that would send a memory to a
remote server is refused. A memory that an older sealwiki put in git is taken out by `sealwiki.py keep-local`. As git
no longer keeps a second copy, every close makes one in the sealwiki home, brought back if git wipes the folder."""
import json
import os
import re
import shlex
import shutil
import subprocess

BIN = os.path.dirname(os.path.abspath(__file__))
IGNORE = "# the memory of this project stays on this computer: never in git\n*\n"


def git(folder, *args, index=""):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") or k.startswith(("GIT_AUTHOR", "GIT_COMMITTER"))}
    if index:
        env["GIT_INDEX_FILE"] = index
    try:
        done = subprocess.run(["git", "-C", folder] + list(args), capture_output=True, text=True, errors="replace", env=env, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def tracked(vault):
    """True when git holds files of this memory."""
    return bool(git(vault, "ls-files", "--", "."))


def hide(vault):
    """Git never sees this memory. One that git already holds is left as it is: keep-local is the user's choice."""
    path = os.path.join(vault, ".gitignore")
    try:
        with open(path, "r", encoding="utf-8") as handle:
            text = handle.read()
    except OSError:
        text = ""
    if "*" in text.splitlines() or tracked(vault):
        return
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write((text.rstrip("\n") + "\n" if text else "") + IGNORE)
    except OSError:
        pass


# --- the second copy

def _birth(folder):
    """The first commit of the repository: what tells the same project from another one made in the same place."""
    return ((git(folder, "rev-list", "--max-parents=0", "HEAD") or "").split() or [""])[-1]


def _copies():
    return os.path.join(os.environ.get("SEALWIKI_HOME") or os.path.expanduser("~/.sealwiki"), "copies")


def copy(root, vault):
    """Copy what changed; nothing is ever removed from the copy. Return its folder, "" when it could not be made."""
    import projets_connus
    ident = projets_connus.memory_id(vault)
    if not ident:
        return ""
    place, held = os.path.join(_copies(), ident[:20]), tracked(vault)
    try:
        with open(os.path.join(place, "place.json"), "r", encoding="utf-8") as handle:
            before = json.load(handle)
        if held and before.get("in_git") is False and before.get("vault") == os.path.realpath(vault):
            return place  # an old commit is checked out and shows an old memory: the good copy stays as it is
    except (OSError, ValueError, AttributeError):
        pass
    try:
        for here, folders, files in os.walk(vault):
            folders[:] = [f for f in folders if f != ".git"]
            there = os.path.join(place, "vault", os.path.relpath(here, vault))
            os.makedirs(there, exist_ok=True)
            for name in files:
                one, two = os.path.join(here, name), os.path.join(there, name)
                if os.path.islink(one) or name == ".vault.lock":
                    continue
                now = os.stat(one)
                if os.path.isfile(two) and (os.stat(two).st_size, int(os.stat(two).st_mtime)) == (now.st_size, int(now.st_mtime)):
                    continue
                shutil.copy2(one, two + ".new")
                os.replace(two + ".new", two)
        with open(os.path.join(place, "place.json"), "w", encoding="utf-8") as handle:
            json.dump({"root": os.path.realpath(root), "vault": os.path.realpath(vault), "birth": _birth(root), "in_git": held}, handle)
    except OSError:
        return ""
    return place


def bring_back(folder):
    """The memory of this repository was wiped from the disk (git clean -x, a switch between an old branch that holds it
    and one that does not): put the copy back. Only for the same repository. Return the vault, or ""."""
    if not folder or not os.path.isdir(_copies()):
        return ""
    folder, birth = os.path.realpath(folder), None
    for name in os.listdir(_copies()):
        try:
            with open(os.path.join(_copies(), name, "place.json"), "r", encoding="utf-8") as handle:
                note = json.load(handle)
        except (OSError, ValueError):
            continue
        vault = note.get("vault") or ""
        if note.get("root") != folder or not note.get("birth") or os.path.exists(os.path.join(vault, "log.md")):
            continue
        birth = _birth(folder) if birth is None else birth
        if birth != note["birth"]:
            continue
        shutil.copytree(os.path.join(_copies(), name, "vault"), vault, dirs_exist_ok=True)
        hide(vault)
        return vault
    return ""


# --- the push

def _is_local(url):
    return url.startswith(("/", ".", "~", "file:")) or (":" not in url and "@" not in url)


def _calls(command, cwd):
    """[(folder, words after git)] of the git and gh calls of a command, moves between folders followed."""
    out, here = [], cwd
    for part in re.split(r"[;&|\n()]+", command):
        try:
            words = shlex.split(part)
        except ValueError:
            words = part.replace('"', " ").replace("'", " ").split()
        while words and (re.match(r"\w+=", words[0]) or words[0] in ("sudo", "env", "command", "time", "nohup", "rtk", "then", "do", "!", "{")):
            words.pop(0)
        if not words:
            continue
        folder = lambda w, base: os.path.normpath(os.path.join(base, os.path.expanduser(os.path.expandvars(w))))
        head = os.path.basename(words[0])
        if head == "cd" and len(words) > 1:
            here = folder(words[1], here)
        elif head == "gh":
            out.append((here, words))
        elif head == "git":
            where, rest = here, words[1:]
            while rest and rest[0].startswith("-"):
                if rest[0] == "-C" and len(rest) > 1:
                    where = folder(rest[1], where)
                rest = rest[2 if rest[0] in ("-C", "-c", "--git-dir", "--work-tree") else 1:]
            if rest:
                out.append((where, rest))
    return out


def _memories(top):
    """The memories that live inside this repository, as paths git understands."""
    import projets_connus
    import vault_locate
    found = {vault_locate.resolve(top)[1]} | {str(p.get("vault") or "") for p in projets_connus.known()}
    top = os.path.realpath(top)
    out = set()
    for vault in found:
        real = os.path.realpath(vault) if vault else ""
        if real == top or real.startswith(top + os.sep):
            out.add(os.path.relpath(real, top))
    return sorted(out)


def _unsent(top, rels, what, remote):
    """The commits about to leave that write in a memory: those this remote does not have, whatever another one has."""
    known = ["--not", "--remotes=" + remote] if remote else []
    return (git(top, "log", "--format=%h", "--diff-filter=AMR", "-m", *(what + known + ["--"] + rels)) or "").split()


def _remote(top, given, urls):
    """The name of the remote a push goes to, "" for a bare address."""
    if given:
        return given[0] if given[0] in [name for name, _url in urls] else ""
    branch = git(top, "symbolic-ref", "--short", "-q", "HEAD") or ""
    return git(top, "config", "branch." + branch + ".pushRemote") or git(top, "config", "remote.pushDefault") or git(top, "config", "branch." + branch + ".remote") or "origin"


def refusal(command, cwd):
    """Why this command must not run (it would send a memory to a server), or ""."""
    if not isinstance(command, str) or "push" not in command:
        return ""
    forced = set()
    for folder, words in _calls(command, cwd or os.getcwd()):
        top = git(folder, "rev-parse", "--show-toplevel")
        if not top:
            continue
        if words[0] == "add" and any(w == "--force" or re.match(r"-[a-zA-Z]*f", w) for w in words[1:]):
            forced.add(top)
        if not (words[0] == "push" or words[0] == "gh" and words[1:3] == ["repo", "create"] and "--push" in words):
            continue
        given = [w for w in words[1:] if not w.startswith("-")]
        # as written in the settings and as git reads them (insteadOf): both must be on this computer
        urls = [(l.split()[0], l.split()[1]) for l in (git(top, "remote", "-v") or "").split("\n") if len(l.split()) > 1]
        urls += [(l.split(" ", 1)[0][len("remote."):].rsplit(".", 1)[0], l.split(" ", 1)[1])
                 for l in (git(top, "config", "--get-regexp", r"^remote\..*\.(push)?url$") or "").split("\n") if " " in l]
        to = _remote(top, given, urls) if words[0] == "push" else ""
        named = [url for name, url in urls if name == to]
        if words[0] == "push" and not named and given:
            named = given[:1] if re.search(r"[/:]", given[0]) else []
        if words[0] == "push" and named and all(map(_is_local, named)):
            continue  # another disk of the user
        rels = _memories(top)
        if not rels:
            continue
        what = ["--branches", "--tags"] if words[0] == "gh" or {"--all", "--mirror"} & set(words) else [
            r for r in (w.lstrip("+").split(":")[0] for w in given[1:]) if r and git(top, "rev-parse", "-q", "--verify", r + "^{commit}")] or ["HEAD"]
        held = git(top, "ls-files", "--", *rels)
        if held or top in forced or _unsent(top, rels, what, to):
            return ("sealwiki : envoi refusé, la mémoire du projet partirait avec (" + ", ".join(rels) + "). Elle est personnelle et ne quitte jamais cet ordinateur. "
                    + ("Pour la sortir de git sans rien perdre : " + _command(top) if held or top in forced else
                       "Des commits pas encore envoyés la contiennent : regroupe-les en un seul sans elle (git reset --soft <branche distante>, puis git commit), après accord de l'utilisateur."))
    return ""


def _command(root):
    return "python3 " + shlex.quote(os.path.join(BIN, "sealwiki.py")) + " keep-local --project " + shlex.quote(root)


# --- the close, and taking a memory out of git

def after_close(project):
    """The lines a close adds: the second copy, and a word when git still holds the memory."""
    import vault_locate
    root, vault = vault_locate.resolve(os.path.abspath(project))
    if not vault:
        return []
    hide(vault)
    out = [] if copy(root, vault) else ["COPIE DE SECOURS IMPOSSIBLE : " + _copies()]
    if tracked(vault):
        out.append("MÉMOIRE ENCORE DANS GIT : elle partirait avec un envoi sur GitHub. Dis-le à l'utilisateur et propose : " + _command(root))
    return out


def keep_local(project):
    """Take the memory out of git, without touching the files on disk. Return (code, lines)."""
    import vault_locate
    root, vault = vault_locate.resolve(os.path.abspath(project))
    if not vault:
        return 3, ["REFUS : aucune mémoire dans " + project]
    if not tracked(vault):
        hide(vault)
        return 0, ["La mémoire est déjà hors de git"]
    if not copy(root, vault):
        return 4, ["REFUS : la copie de secours n'a pas pu être faite, rien n'est changé"]
    top = git(vault, "rev-parse", "--show-toplevel")
    rel = os.path.relpath(os.path.realpath(vault), os.path.realpath(top))
    for state in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "rebase-merge", "rebase-apply"):
        if os.path.exists(os.path.join(top, git(top, "rev-parse", "--git-path", state) or "?")):
            return 4, ["REFUS : une fusion git est en cours, rien n'est changé"]
    if git(top, "rev-parse", "-q", "--verify", "HEAD"):  # its own commit, made aside: what the user staged stays staged
        index = os.path.join(git(top, "rev-parse", "--absolute-git-dir"), "sealwiki-index")
        try:
            tree = "" if git(top, "read-tree", "HEAD", index=index) is None else (
                None if git(top, "rm", "-r", "-q", "--cached", "--ignore-unmatch", "--", rel, index=index) is None else git(top, "write-tree", index=index))
            made = git(top, "commit-tree", tree, "-p", "HEAD", "-m", "Project memory kept on this computer only") if tree else ""
            if not made or git(top, "update-ref", "HEAD", made) is None:
                return 4, ["REFUS : git n'a pas pu sortir la mémoire, rien n'est changé"]
        finally:
            if os.path.exists(index):
                os.remove(index)
    if git(top, "rm", "-r", "-q", "--cached", "-f", "--", rel) is None:
        return 4, ["REFUS : git n'a pas pu sortir la mémoire du prochain commit ; elle est intacte sur le disque"]
    hide(vault)
    copy(root, vault)  # from now on this copy is the good one, whatever old commit is looked at
    out = ["FAIT : la mémoire est sortie de git, elle reste sur le disque (" + vault + ")"]
    if git(top, "log", "-n", "1", "--format=%h", "--remotes", "--", rel):
        out.append("À DIRE À L'UTILISATEUR : les anciennes versions déjà envoyées la contiennent encore ; seule une réécriture de l'historique les efface.")
    elif _unsent(top, [rel], ["HEAD"], ""):
        out.append("À DIRE À L'UTILISATEUR : d'anciens commits, jamais envoyés, la contiennent encore ; un envoi sera refusé tant qu'ils ne sont pas regroupés sans elle.")
    return 0, out
