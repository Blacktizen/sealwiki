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


def _files(folder):
    """{relative path: stat} of the plain files of a folder."""
    out = {}
    for here, folders, files in os.walk(folder):
        folders[:] = [f for f in folders if f not in SKIP]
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


def _mirror(source, target):
    """target becomes the same as source."""
    os.makedirs(target, exist_ok=True)
    mine, theirs = _files(source), _files(target)
    for rel, stat in mine.items():
        if rel not in theirs or not _same(stat, theirs[rel]):
            _put(os.path.join(source, rel), os.path.join(target, rel))
    for rel in set(theirs) - set(mine):
        os.remove(os.path.join(target, rel))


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


def _restore(top, vault, kept, moved):
    """Put back what git took. moved: git changed commit since the last copy. Return True when something came back."""
    now, had = _files(vault), _files(kept)
    whole = "log.md" not in now or "SCHEMA.md" in had and "SCHEMA.md" not in now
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


def _state(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            found = json.load(handle)
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def _one(top, gitdir, rel):
    """Bring one memory and its copy together. Return True when git had taken something from it."""
    vault = os.path.normpath(os.path.join(top, rel))
    place = os.path.join(gitdir, "sealwiki", "memory", urllib.parse.quote(rel, safe=""))
    kept, back = os.path.join(place, "vault"), False
    here = os.path.isfile(os.path.join(vault, "log.md"))
    if not here and not os.path.isfile(os.path.join(kept, "log.md")):
        return False
    os.makedirs(place, exist_ok=True)
    with open(os.path.join(place, "lock"), "w") as lock:
        try:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        except (ImportError, OSError):
            pass
        state = _state(os.path.join(place, "state.json"))
        held = bool(local_only.git(top, "ls-files", "--", rel))
        if held and state.get("in_git") is False:
            return False  # an old commit is shown, with its old memory: the good copy waits for the way back
        try:
            moves = os.path.getsize(os.path.join(gitdir, "logs", "HEAD"))
        except OSError:
            moves = 0
        if not held and os.path.isfile(os.path.join(kept, "log.md")):
            back = _restore(top, vault, kept, moves != state.get("moves"))
        if not held:
            local_only.hide(vault)
        # taken out of git for good, or never in it: from now on a version git shows is an old one
        gone = state.get("in_git") and local_only.git(top, "log", "-n", "1", "--format=%h", "--diff-filter=D", "HEAD", "--", os.path.join(rel, "log.md"))
        _mirror(vault, kept)
        fresh = {"in_git": bool(held or state.get("in_git") and not gone), "moves": moves}
        if fresh != state:
            with open(os.path.join(place, "state.json.new"), "w", encoding="utf-8") as handle:
                json.dump(fresh, handle)
            os.replace(os.path.join(place, "state.json.new"), os.path.join(place, "state.json"))
    return back


def sync(folder):
    """Every memory of the repository of this folder: what git took is put back, then the copy is refreshed. Never
    raises. Return True when something was put back."""
    back = False
    try:
        import vault_locate
        vault = vault_locate.resolve(folder)[1]
        seen = set()
        for start in (folder, vault):
            for top, gitdir in local_only.checkouts(start) if start else ():
                if gitdir in seen:
                    continue
                seen.add(gitdir)
                rels = set(local_only.memories(top, vault))
                store = os.path.join(gitdir, "sealwiki", "memory")
                rels |= {urllib.parse.unquote(n) for n in os.listdir(store)} if os.path.isdir(store) else set()
                for rel in sorted(rels):
                    try:
                        back = _one(top, gitdir, rel) or back
                    except OSError:
                        continue
    except Exception:
        return back
    return back


def erased(folder):
    """True when a copy exists here for a memory that is not on the disk any more (cheap: no program is run)."""
    for top, gitdir in local_only.checkouts(folder):
        store = os.path.join(gitdir, "sealwiki", "memory")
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


def in_home(root, vault):
    """The copy a close makes outside the project. Return its folder, "" when it could not be made."""
    import hashlib
    import projets_connus
    home = os.environ.get("SEALWIKI_HOME") or os.path.expanduser("~/.sealwiki")
    where = os.path.realpath(vault)
    place = os.path.join(home, "copies", projets_connus.memory_id(vault)[:20] + "-" + hashlib.sha256(where.encode()).hexdigest()[:8])
    source = vault
    for top, gitdir in local_only.checkouts(vault)[:1]:  # on an old commit, the good memory is the copy
        kept = os.path.join(gitdir, "sealwiki", "memory", urllib.parse.quote(os.path.relpath(where, top), safe=""), "vault")
        source = kept if os.path.isfile(os.path.join(kept, "log.md")) else vault
    try:
        _mirror(source, os.path.join(place, "vault"))
        with open(os.path.join(place, "place.json"), "w", encoding="utf-8") as handle:
            json.dump({"root": os.path.realpath(root), "vault": where}, handle)
    except OSError:
        return ""
    return place
