"""memory_copy.py - git ignores the memory, so git may erase it without a word (clean -x, a switch, a merge, a pull):
a fresh copy is kept, and put back (0.6.0).

The copy of a memory that lives in a repository is inside its git folder (<git folder>/sealwiki/memory): git clean never
touches it, it follows a renamed project, and every clone has its own. sync() runs at the start, at each request, before
each git command and at the end of each turn: it first puts back what git took, then copies what changed. The close
also makes a copy in the sealwiki home, for the day the whole folder is lost."""
import json
import os
import shutil
import subprocess
import urllib.parse

import local_only

SKIP = {".vault.lock", ".git"}


def _files(folder, but=()):
    """{relative path: stat} of the plain files of a folder. but: folders at its top that are left out."""
    out = {}
    for here, folders, files in os.walk(folder):
        folders[:] = [f for f in folders if f not in SKIP and not (here == folder and f in but)]
        for name in files:
            path = os.path.join(here, name)
            if name not in SKIP and not name.endswith(".sealnew") and not os.path.islink(path):
                try:
                    out[os.path.relpath(path, folder)] = os.stat(path)
                except OSError:
                    pass
    return out


def _put(one, two):
    os.makedirs(os.path.dirname(two), exist_ok=True)
    shutil.copy2(one, two + ".sealnew")
    os.replace(two + ".sealnew", two)


def _same(a, b):
    return a.st_size == b.st_size and a.st_mtime_ns // 1000 == b.st_mtime_ns // 1000


def _mirror(source, target, but=()):
    """target becomes the same as source. Return the files copied."""
    os.makedirs(target, exist_ok=True)
    mine, theirs, new = _files(source, but), _files(target, but), []
    for rel, stat in mine.items():
        if rel not in theirs or not _same(stat, theirs[rel]):
            _put(os.path.join(source, rel), os.path.join(target, rel))
            new.append(rel)
    for rel in set(theirs) - set(mine):
        os.remove(os.path.join(target, rel))
    return new


def _read(path):
    try:
        with open(path, "rb") as handle:
            return handle.read()
    except OSError:
        return b""


def _in_git(top, folder, rels):
    """Those of these files whose very content is a version git keeps."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    run = lambda args, text: subprocess.run(["git", "-C", top] + args, input=text, capture_output=True, text=True, env=env, timeout=30).stdout.splitlines()
    rels = [r for r in rels if "\n" not in r]
    try:
        shas = run(["hash-object", "--no-filters", "--stdin-paths"], "".join(os.path.join(folder, r) + "\n" for r in rels))
        kept = run(["cat-file", "--batch-check"], "".join(s + "\n" for s in shas))
    except (OSError, subprocess.SubprocessError):
        return []
    return [r for r, line in zip(rels, kept) if not line.endswith("missing")] if len(shas) == len(kept) == len(rels) else []


def _went_through(top, gitdir, rel, since):
    """True when git went, since the last copy, through a commit that holds the memory: only then can it have changed
    or removed its files."""
    try:
        with open(os.path.join(gitdir, "logs", "HEAD"), "r", encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    except OSError:
        return False
    seen = {w for line in (text[since:] if since <= len(text) else text).splitlines()[-200:] for w in line.split()[:2] if w.strip("0")}
    if not seen:
        return False
    merged = [l.split()[1:] for l in (local_only.git(top, "rev-list", "--no-walk", "--parents", "--merges", *sorted(seen)) or "").splitlines()]
    return any(local_only.git(top, "rev-parse", "-q", "--verify", sha + ":" + rel + "/log.md") for sha in seen.union(*merged))


def _restore(top, vault, kept, moved, but):
    """Put back what git took. moved: git went through a commit that holds the memory. Return True when something came back."""
    now, had = _files(vault, but), _files(kept, but)
    whole = _whole(vault, kept)
    gone = [r for r in had if r not in now]
    if not whole and not moved:
        return False
    if not whole:  # a page removed on purpose stays removed, unless git ever held it
        gone = [r for r in gone if local_only.git(top, "log", "--all", "-n", "1", "--format=%h", "--", os.path.join(vault, r))]
    changed = [r for r in had if r in now and not _same(had[r], now[r]) and _read(os.path.join(vault, r)) != _read(os.path.join(kept, r))]
    old = set(_in_git(top, vault, changed)) if changed else set()
    if "log.md" in changed and _read(os.path.join(vault, "log.md")).count(b"\n<!-- chain ") < _read(os.path.join(kept, "log.md")).count(b"\n<!-- chain "):
        old.add("log.md")  # notes only grow; those written meanwhile are put back by note_keep
    for rel in gone + sorted(old):
        _put(os.path.join(kept, rel), os.path.join(vault, rel))
    return bool(gone or old)


def _whole(vault, kept):
    """True when the memory itself is gone, not only some of its pages."""
    here = lambda f, n: os.path.isfile(os.path.join(f, n))
    return not here(vault, "log.md") or here(kept, "SCHEMA.md") and not here(vault, "SCHEMA.md")


def _state(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            found = json.load(handle)
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def _store(gitdir):
    """Where the copies of a checkout are. Those of a worktree are with the main ones: removing it erases its git folder."""
    common = local_only._common(gitdir)
    return os.path.join(gitdir, "sealwiki", "memory") if common == gitdir else os.path.join(common, "sealwiki", "memory-of", os.path.basename(gitdir))


def _keep(place, name, value):
    with open(os.path.join(place, name + ".new"), "w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False)
    os.replace(os.path.join(place, name + ".new"), os.path.join(place, name))


def _raw_stamp(vault):
    """Changes when a file enters or leaves raw/, whose files never change: they are not looked at one by one each time."""
    raw, out = os.path.join(vault, "raw"), []
    try:
        out = [os.stat(raw).st_mtime_ns] + sorted(e.stat().st_mtime_ns for e in os.scandir(raw) if e.is_dir(follow_symlinks=False))
    except OSError:
        pass
    return out


def _one(top, gitdir, rel, full):
    """Bring one memory and its copy together. Return True when git had taken something from it."""
    vault = os.path.normpath(os.path.join(top, rel))
    name = urllib.parse.quote(rel, safe="")
    place, sign = os.path.join(_store(gitdir), name), os.path.join(top, ".sealwiki", "here-" + name)
    kept, back = os.path.join(place, "vault"), False
    here, copied = os.path.isfile(os.path.join(vault, "log.md")), os.path.isfile(os.path.join(kept, "log.md"))
    if not here and not copied:
        return False
    os.makedirs(place, exist_ok=True)
    with open(os.path.join(place, "lock"), "w") as lock:
        try:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        except (ImportError, OSError):
            pass
        here, copied = os.path.isfile(os.path.join(vault, "log.md")), os.path.isfile(os.path.join(kept, "log.md"))
        if not here and not copied:  # another program just put it away
            return False
        state = _state(os.path.join(place, "state.json"))
        held = bool(local_only.git(top, "ls-files", "--", rel))
        if held and state.get("in_git") is False:  # an old commit is shown, with its old memory: the good copy waits
            if not state.get("old"):
                _keep(place, "state.json", dict(state, old=True))
            return False
        try:
            moves = os.path.getsize(os.path.join(gitdir, "logs", "HEAD"))
        except OSError:
            moves = 0
        away = state.get("away", [])
        if held:
            for page in away:  # written on a branch without the memory, then replaced by git on the way back
                mine, theirs = _read(os.path.join(kept, page)), _read(os.path.join(vault, page))
                if mine and mine != theirs and (page != "log.md" or mine.startswith(theirs)):
                    _put(os.path.join(kept, page), os.path.join(vault, page))
                    back = True
            away = []
        elif copied:
            moved = state.get("old") or moves != state.get("moves") and _went_through(top, gitdir, rel, state.get("moves", 0))
            whole = _whole(vault, kept)
            if whole and not here and not moved and os.path.exists(sign):
                _put_away(gitdir, place, vault)  # git clean takes this sign too: somebody removed or moved the memory
                return False
            back = _restore(top, vault, kept, moved, () if whole or full else ("raw",))
        if not held:
            local_only.hide(vault)
        # taken out of git for good, or never in it: from now on a version git shows is an old one
        gone = state.get("in_git") and local_only.git(top, "log", "-n", "1", "--format=%h", "--diff-filter=D", "HEAD", "--", os.path.join(rel, "log.md"))
        raw = _raw_stamp(vault)
        new = _mirror(vault, kept, () if full or raw != state.get("raw") else ("raw",))
        in_git = bool(held or state.get("in_git") and not gone)
        if in_git and not held:
            away = sorted(set(away) | set(new) - {".gitignore"})
        fresh = {"in_git": in_git, "moves": moves, "raw": raw, "away": away, "top": top}
        if fresh != state:
            _keep(place, "state.json", fresh)
        if not os.path.exists(sign):
            os.makedirs(os.path.dirname(sign), exist_ok=True)
            if not os.path.exists(os.path.join(top, ".sealwiki", ".gitignore")):
                with open(os.path.join(top, ".sealwiki", ".gitignore"), "w", encoding="utf-8") as handle:
                    handle.write("*\n")
            open(sign, "w").close()
    return back


def _put_away(gitdir, place, vault):
    """The memory was removed or moved on purpose: it is not put back, its copy is kept aside, and the user is told."""
    import time
    aside = os.path.join(local_only._common(gitdir), "sealwiki", "removed", time.strftime("%Y-%m-%d-%H%M%S") + "-" + os.path.basename(place))
    os.makedirs(os.path.dirname(aside), exist_ok=True)
    os.replace(place, aside)
    _keep(os.path.dirname(aside), "say.json", {"vault": vault, "copy": os.path.join(aside, "vault")})


def to_say(folder):
    """Said once: a memory that is not there any more, and where its copy is."""
    for _top, gitdir in local_only.checkouts(folder)[:1]:
        path = os.path.join(local_only._common(gitdir), "sealwiki", "removed", "say.json")
        found = _state(path)
        if found:
            os.remove(path)
            return ("La mémoire du projet n'est plus à sa place (supprimée ou déplacée exprès) : " + found["vault"] + ". Une copie est gardée ici : "
                    + found["copy"] + " ; dis-le à l'utilisateur, et remets-la seulement s'il le veut.")
    return ""


def _adopt(folder):
    """The memory lived in a worktree that was removed: it moves to this one, which has none."""
    import projets_connus
    import vault_locate
    for top, gitdir in local_only.checkouts(folder)[:1]:
        store = os.path.join(local_only._common(gitdir), "sealwiki", "memory-of")
        for name in os.listdir(store) if os.path.isdir(store) else ():
            for rel in os.listdir(os.path.join(store, name)):
                place = os.path.join(store, name, rel)
                state = _state(os.path.join(place, "state.json"))
                vault = os.path.join(top, urllib.parse.unquote(rel))
                if not state.get("top") or os.path.exists(state["top"]) or state.get("in_git") or os.path.exists(vault) or vault_locate.resolve(folder)[1]:
                    continue
                shutil.copytree(os.path.join(place, "vault"), vault)
                link = os.path.join(top, ".memoire")
                if vault_locate.closed_here(top) and os.path.isfile(link):
                    os.remove(link)
                projets_connus.record(top, vault)
                shutil.rmtree(place)
                return True
    return False


def sync(folder, full=False):
    """Every memory of the repository of this folder: what git took is put back, then the copy is refreshed. full: raw/
    is looked at file by file. Never raises. Return True when something was put back."""
    back = False
    try:
        import vault_locate
        vault = vault_locate.resolve(folder)[1]
        if not vault:
            back = _adopt(folder)
            vault = vault_locate.resolve(folder)[1]
        seen = set()
        for start in (folder, vault):
            for top, gitdir in local_only.checkouts(start) if start else ():
                if gitdir in seen:
                    continue
                seen.add(gitdir)
                store = _store(gitdir)
                rels = set(local_only.memories(top, vault)) | ({urllib.parse.unquote(n) for n in os.listdir(store)} if os.path.isdir(store) else set())
                for rel in sorted(rels):
                    try:
                        back = _one(top, gitdir, rel, full) or back
                    except OSError:
                        continue
    except Exception:
        return back
    return back


def refresh(root, vault):
    """The memory was rewritten on purpose (repair): its copies follow it, whatever they held."""
    where = os.path.realpath(vault)
    for top, gitdir in local_only.checkouts(vault)[:1]:
        kept = os.path.join(_store(gitdir), urllib.parse.quote(os.path.relpath(where, top), safe=""), "vault")
        if os.path.isdir(kept):
            _mirror(vault, kept)
    if os.path.isdir(_home_place(vault)):
        in_home(root, vault)


def erased(folder):
    """True when a copy exists here for a memory that is not on the disk any more (cheap: no program is run)."""
    for top, gitdir in local_only.checkouts(folder):
        store = _store(gitdir)
        for name in os.listdir(store) if os.path.isdir(store) else ():
            if not os.path.isfile(os.path.join(top, urllib.parse.unquote(name), "log.md")) and os.path.isfile(os.path.join(store, name, "vault", "log.md")):
                return True
    return False


def at_event(payload):
    """Before the checks of an event: each request, each git command, each end of turn."""
    cwd = payload.get("cwd") or ""
    if not cwd:
        return
    name, given = payload.get("tool_name"), payload.get("tool_input")
    if name and not (name == "Bash" and isinstance(given, dict) and "git" in str(given.get("command"))) and not erased(cwd):
        return
    sync(cwd)
    local_only.arm(cwd, light=True)  # Husky may have just been installed


def _home_place(vault):
    import hashlib
    import projets_connus
    home = os.environ.get("SEALWIKI_HOME") or os.path.expanduser("~/.sealwiki")
    return os.path.join(home, "copies", projets_connus.memory_id(vault)[:20] + "-" + hashlib.sha256(os.path.realpath(vault).encode()).hexdigest()[:8])


def in_home(root, vault):
    """The copy a close makes outside the project. Return its folder, "" when it could not be made."""
    where, place = os.path.realpath(vault), _home_place(vault)
    source = vault
    for top, gitdir in local_only.checkouts(vault)[:1]:  # on an old commit, the good memory is the copy
        kept = os.path.join(_store(gitdir), urllib.parse.quote(os.path.relpath(where, top), safe=""), "vault")
        source = kept if os.path.isfile(os.path.join(kept, "log.md")) else vault
    try:
        _mirror(source, os.path.join(place, "vault"))
        with open(os.path.join(place, "place.json"), "w", encoding="utf-8") as handle:
            json.dump({"root": os.path.realpath(root), "vault": where}, handle)
    except OSError:
        return ""
    return place
