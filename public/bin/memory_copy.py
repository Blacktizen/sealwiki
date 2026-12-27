"""memory_copy.py - git ignores the memory, so git may erase it without a word (clean -x, a switch, a merge, a pull):
a fresh copy is kept, and put back (0.6.0).

The copy of a memory that lives in a repository is inside its git folder (<git folder>/sealwiki/memory): git clean never
touches it, it follows a renamed project, and every clone has its own. sync() runs at the start, at each request, before
each git command and at the end of each turn: it first puts back what git took, then copies what changed. The close
also makes a copy in the sealwiki home, for the day the whole folder is lost."""
import json
import os
import re
import shutil
import subprocess
import time
import urllib.parse

import local_only

SKIP = {".vault.lock", ".git"}
REWRITE = {"merge", "cherry-pick", "rebase", "revert", "reset", "checkout", "switch", "restore", "stash", "pull", "am", "bisect", "clean"}  # git commands that rewrite files
GRACE = 600  # seconds a page that disappeared may still belong to a git clean that is not over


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


def _mirror(source, target, but=(), aside=""):
    """target becomes the same as source. aside: where a page that is no longer in source goes, instead of being
    erased. Return ({file copied: hash of what it replaces}, [files gone])."""
    os.makedirs(target, exist_ok=True)
    mine, theirs, new = _files(source, but), _files(target, but), {}
    for rel, stat in mine.items():
        if rel not in theirs or not _same(stat, theirs[rel]):
            new[rel] = "" if rel.startswith("raw" + os.sep) else _hash(os.path.join(target, rel))
            _put(os.path.join(source, rel), os.path.join(target, rel))
    gone = [r for r in theirs if r not in mine]
    for rel in gone:
        if aside:
            _put(os.path.join(target, rel), os.path.join(aside, rel))
        os.remove(os.path.join(target, rel))
    return new, gone


def _hash(path):
    import hashlib
    data = _read(path)
    return hashlib.sha256(data).hexdigest() if data else ""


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


def _since(gitdir, size):
    """The lines git added to the history of HEAD since it had this size."""
    try:
        with open(os.path.join(gitdir, "logs", "HEAD"), "r", encoding="utf-8", errors="replace") as handle:
            text = handle.read()
    except OSError:
        return []
    return (text[size:] if size <= len(text) else text).splitlines()


def _went_through(top, rel, lines):
    """True when git went through a commit that holds the memory: only then can it have changed or removed its files."""
    seen = sorted({w for line in lines for w in line.split()[:2] if w.strip("0")})
    if not seen:
        return False
    merged = [l.split()[1:] for l in (local_only.git(top, "rev-list", "--no-walk", "--parents", "--merges", *seen[:2000]) or "").splitlines()]
    asked = "".join(sha + ":" + rel + "/log.md\n" for sha in set(seen).union(*merged))
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    answer = subprocess.run(["git", "-C", top, "cat-file", "--batch-check"], input=asked, capture_output=True, text=True, env=env, timeout=30).stdout
    return any(" blob " in line for line in answer.splitlines())


def _suspects(top, vault, kept, but):
    """The pages git may have removed, or replaced by a version it holds."""
    now, had = _files(vault, but), _files(kept, but)
    gone = [r for r in had if r not in now and local_only.git(top, "log", "--all", "-n", "1", "--format=%h", "--", os.path.join(vault, r))]
    changed = [r for r in had if r in now and not _same(had[r], now[r]) and _read(os.path.join(vault, r)) != _read(os.path.join(kept, r))]
    old = set(_in_git(top, vault, changed)) if changed else set()
    if "log.md" in changed and _entries(vault) < _entries(kept):
        old.add("log.md")  # notes only grow; those written meanwhile are put back by note_keep
    return gone + sorted(old)


def _entries(folder):
    return _read(os.path.join(folder, "log.md")).count(b"\n<!-- chain ")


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


def old_shown(vault):
    """True on a branch made before keep-local: git shows the memory of then. Nothing is written in it by itself, or git
    would refuse to leave the branch; the good one waits in its copy."""
    try:
        for top, gitdir in local_only.checkouts(vault)[:1]:
            rel = os.path.relpath(os.path.realpath(vault), os.path.realpath(top))
            return bool(_state(os.path.join(_store(gitdir), urllib.parse.quote(rel, safe=""), "state.json")).get("old"))
    except (OSError, ValueError):
        pass
    return False


def _keep(place, name, value):
    with open(os.path.join(place, name + ".new"), "w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False)
    os.replace(os.path.join(place, name + ".new"), os.path.join(place, name))


def _raw_stamp(vault):
    """Changes when a file enters or leaves raw/, whose files never change: they are not looked at one by one each time."""
    out = []
    for here, _folders, _names in os.walk(os.path.join(vault, "raw")):
        try:
            out.append(os.stat(here).st_mtime_ns)
        except OSError:
            pass
    return sorted(out)


def _sign(top, vault, name):
    """A file git clean takes with the memory. It is beside it: a clean started from a sub-folder takes both."""
    beside = os.path.dirname(vault)
    return os.path.join(beside if (beside + os.sep).startswith(top + os.sep) else top, ".sealwiki", "here-" + name)


def _shared(top, rel, kept):
    """For a worktree: the memory of the main folder, when it is the same one. The worktree uses it, not one of its own."""
    import projets_connus
    for main, _dir in local_only.checkouts(top)[1:]:
        vault = os.path.join(main, rel)
        if projets_connus.memory_id(kept) and projets_connus.memory_id(vault) == projets_connus.memory_id(kept):
            return vault
    return ""


def _titles(folder):
    return {line for line in _read(os.path.join(folder, "log.md")).splitlines() if line.startswith(b"## [")}


def _elsewhere(top, vault, kept):
    """True when the same memory, whole, is at another place of the repository: it was moved. An older copy (another
    checkout, a backup) is not it, nor one that git holds."""
    import projets_connus
    mine = projets_connus.memory_id(kept)
    for here, folders, names in os.walk(top) if mine else ():
        if here != top and os.path.exists(os.path.join(here, ".git")):  # a worktree or another repository
            folders[:] = []
            continue
        folders[:] = [f for f in folders if f not in (".git", "node_modules", ".sealwiki")] if here[len(top):].count(os.sep) < 5 else []
        if "log.md" in names and here != vault and projets_connus.memory_id(here) == mine \
                and _titles(kept) <= _titles(here) and not local_only.git(top, "ls-files", "--", here):
            return True
    return False


def _one(top, gitdir, rel, full):
    """Bring one memory and its copy together. Return True when git had taken something from it. What git did is not
    always known: in doubt the memory is put back and it is said; nothing is ever thrown away on a guess."""
    vault = os.path.normpath(os.path.join(top, rel))
    name = urllib.parse.quote(rel, safe="")
    place, sign = os.path.join(_store(gitdir), name), _sign(top, vault, name)
    kept, before, back = os.path.join(place, "vault"), os.path.join(place, "before"), False
    there = lambda: (os.path.isfile(os.path.join(vault, "log.md")), os.path.isfile(os.path.join(kept, "log.md")))
    if there() == (False, False):
        return False
    os.makedirs(place, exist_ok=True)
    with open(os.path.join(place, "lock"), "w") as lock:
        try:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        except (ImportError, OSError):
            pass
        here, copied = there()
        if not here and not copied:  # another program just put it away
            return False
        now, state = time.time(), _state(os.path.join(place, "state.json"))
        held = bool(local_only.git(top, "ls-files", "--", rel))
        if held and state.get("in_git") is False and not local_only.git(top, "ls-tree", "--name-only", "HEAD", "--", rel + "/log.md"):
            held = False  # a page or two brought back from an old commit, or added by hand: this copy is still the good one
        if held and state.get("in_git") is False:  # an old commit is shown, with its old memory: the good copy waits
            if not state.get("old"):
                _keep(place, "state.json", dict(state, old=True))
            return False
        try:
            moves = os.path.getsize(os.path.join(gitdir, "logs", "HEAD"))
        except OSError:
            moves = 0
        try:
            index = os.stat(os.path.join(gitdir, "index")).st_mtime_ns
        except OSError:
            index = 0
        try:  # written by a merge, a cherry-pick or a reset, also when they are given up; never by add, commit or status
            reset = os.stat(os.path.join(gitdir, "ORIG_HEAD")).st_mtime_ns
        except OSError:
            reset = 0
        try:  # a merge given up twice leaves no trace at all: the commands of the assistant are noted as they go
            ran = os.stat(os.path.join(gitdir, "sealwiki-ran")).st_mtime_ns
        except OSError:
            ran = 0
        away, again, gone = [dict(state[k]) if isinstance(state.get(k), dict) else {} for k in ("away", "again", "gone")]
        again = {k: t for k, t in again.items() if now - t < 86400}
        put = lambda source, pages: [_put(os.path.join(source, r), os.path.join(vault, r)) for r in pages]
        aside = lambda pages: [_put(os.path.join(kept, r), os.path.join(before, r)) for r in pages if os.path.isfile(os.path.join(kept, r))]
        if held:
            lost = []
            for page, base in away.items():  # written on a branch without the memory, then replaced by git on the way back
                mine, theirs = os.path.join(kept, page), os.path.join(vault, page)
                if not os.path.isfile(mine) or _read(mine) == _read(theirs):
                    continue
                if _read(mine).startswith(_read(theirs)) if page == "log.md" else _hash(theirs) == base:
                    put(kept, [page])
                    back = True
                elif page != "log.md":  # this branch has a newer version, or its own: both are kept
                    lost.append(page)
            if lost:
                aside(lost)
                _say(gitdir, OTHER + ", ".join(lost) + COPY + before + END)
            away = {}
        elif copied:
            lines = _since(gitdir, state.get("moves", 0)) if moves != state.get("moves") else []
            moved = bool(state.get("old") or reset != state.get("reset", reset) or ran != state.get("ran", 0) or _went_through(top, rel, lines))
            if _whole(vault, kept):
                shared = "" if here else _shared(top, rel, kept)
                if shared or not here and not moved and _elsewhere(top, vault, kept):
                    _put_away(gitdir, place, vault, told=not shared or bool(_titles(kept) - _titles(shared)))
                    return False
                if not here and not moved and os.path.exists(sign):
                    if "" in again:
                        _put_away(gitdir, place, vault)
                        return False
                    again[""] = now
                    _say(gitdir, WHOLE + vault + AGAIN)
                put(before, [r for r, t in gone.items() if now - t < GRACE and os.path.isfile(os.path.join(before, r))])  # taken by the same clean
                put(kept, [r for r in _files(kept) if not os.path.exists(os.path.join(vault, r))] + [r for r in _suspects(top, vault, kept, ()) if moved or r == "log.md"])
                back = True
            elif moved or lines or index != state.get("index"):
                try:  # pages the assistant asked git to bring back to another version
                    with open(os.path.join(gitdir, "sealwiki-meant"), "r", encoding="utf-8") as handle:
                        meant = set(handle.read().split("\n"))
                    os.remove(os.path.join(gitdir, "sealwiki-meant"))
                except OSError:
                    meant = set()
                pages = [r for r in _suspects(top, vault, kept, () if full else ("raw",)) if r == "log.md" or os.path.join(vault, r) not in meant]
                commits = bool(lines) and all("\tcommit" in line for line in lines)
                mine = pages if moved else [r for r in pages if r not in again and not commits]
                put(kept, mine)
                back = bool(mine)
                if mine and not moved:
                    again.update({r: now for r in mine})
                    _say(gitdir, PAGES + ", ".join(mine) + AGAIN)
                rest = [r for r in pages if r not in mine]
                if rest:
                    aside(rest)
                    _say(gitdir, LEFT + ", ".join(rest) + COPY + before + END)
        if not held:
            local_only.hide(vault)
        # taken out of git for good, or never in it: from now on a version git shows is an old one
        out = state.get("in_git") and local_only.git(top, "log", "-n", "1", "--format=%h", "--diff-filter=D", "HEAD", "--", os.path.join(rel, "log.md"))
        raw = _raw_stamp(vault)
        new, missing = _mirror(vault, kept, () if full or raw != state.get("raw") else ("raw",), before)
        in_git = bool(held or state.get("in_git") and not out)
        if in_git and not held:
            for page, base in new.items():
                if page not in (".gitignore", ".ignore"):
                    away.setdefault(page, base)
        gone.update({r: now for r in missing})
        for page in [r for r, t in gone.items() if os.path.exists(os.path.join(vault, r)) or now - t > GRACE]:
            del gone[page]
            path = os.path.join(before, page)  # removed by the user, and git never had it: it leaves for good
            if not os.path.exists(os.path.join(vault, page)) and os.path.isfile(path) and not local_only.git(top, "log", "--all", "-n", "1", "--format=%h", "--", os.path.join(vault, page)):
                os.remove(path)
        fresh = {"in_git": in_git, "moves": moves, "index": index, "reset": reset, "ran": ran, "raw": raw, "away": away, "again": again, "gone": gone, "top": top}
        if fresh != state:
            _keep(place, "state.json", fresh)
        if not os.path.exists(sign):
            os.makedirs(os.path.dirname(sign), exist_ok=True)
            if not os.path.exists(os.path.join(os.path.dirname(sign), ".gitignore")):
                with open(os.path.join(os.path.dirname(sign), ".gitignore"), "w", encoding="utf-8") as handle:
                    handle.write("*\n")
            open(sign, "w").close()
    return back


COPY = ". Une copie est gardée ici : "
AGAIN = ". Dis-le à l'utilisateur ; si c'était voulu, il suffit de recommencer : ce ne sera pas remis une seconde fois."
END = " ; dis-le à l'utilisateur, et remets-la seulement s'il le veut."
AWAY = "La mémoire du projet n'est plus à sa place (supprimée ou déplacée exprès) : "
WHOLE = "La mémoire du projet avait disparu, elle a été remise : "
PAGES = "Des pages de la mémoire avaient disparu ou étaient revenues à une ancienne version après une commande git, elles ont été remises : "
LEFT = "Des pages de la mémoire ont disparu ou sont revenues à une ancienne version, sans doute exprès : "
OTHER = "Des pages de la mémoire modifiées sur une autre branche ont ici une autre version, laissée en place : "


def _say(gitdir, text):
    """Told once, at the next request."""
    folder = os.path.join(local_only._common(gitdir), "sealwiki")
    said = _state(os.path.join(folder, "say.json")).get("say") or []
    if text not in said:
        _keep(folder, "say.json", {"say": said + [text]})


def _put_away(gitdir, place, vault, told=True):
    """The memory was removed or moved on purpose: it is not put back and its copy is kept aside. told: False
    when the same memory, whole, is at another place."""
    aside = os.path.join(local_only._common(gitdir), "sealwiki", "removed", time.strftime("%Y-%m-%d-%H%M%S") + "-" + os.path.basename(place))
    os.makedirs(os.path.dirname(aside), exist_ok=True)
    os.replace(place, aside)
    if told:
        _say(gitdir, AWAY + vault + COPY + os.path.join(aside, "vault") + END)


def to_say(folder):
    """What sync() has to tell, once."""
    for _top, gitdir in local_only.checkouts(folder)[:1]:
        path = os.path.join(local_only._common(gitdir), "sealwiki", "say.json")
        found = _state(path).get("say")
        if found:
            os.remove(path)
            return "\n".join(found)
    return ""


def _lives_at(common, name):
    """The folder of a worktree now ("" when it was removed): git notes it when the worktree is moved."""
    try:
        with open(os.path.join(common, "worktrees", name, "gitdir"), "r", encoding="utf-8") as handle:
            path = os.path.dirname(handle.read().strip())
        return path if os.path.isdir(path) else ""
    except OSError:
        return ""


def _adopt(folder):
    """The memory lived in a worktree that was removed: it moves to this one, which has none."""
    import projets_connus
    import vault_locate
    for top, gitdir in local_only.checkouts(folder)[:1]:
        common = local_only._common(gitdir)
        store = os.path.join(common, "sealwiki", "memory-of")
        for name in os.listdir(store) if os.path.isdir(store) else ():
            for rel in os.listdir(os.path.join(store, name)):
                place = os.path.join(store, name, rel)
                state = _state(os.path.join(place, "state.json"))
                vault = os.path.join(top, urllib.parse.unquote(rel))
                if not state.get("top") or os.path.exists(state["top"]) or state.get("in_git") or os.path.exists(vault) or vault_locate.resolve(folder)[1]:
                    continue
                old = os.path.normpath(os.path.join(state["top"], urllib.parse.unquote(rel)))
                lives = _lives_at(common, name)
                if lives:  # git worktree move: the memory went with it
                    if os.path.isfile(os.path.join(lives, urllib.parse.unquote(rel), "log.md")):
                        projets_connus.moved(old, os.path.join(lives, urllib.parse.unquote(rel)))
                    continue
                shutil.copytree(os.path.join(place, "vault"), vault)
                link = os.path.join(top, ".memoire")
                if vault_locate.closed_here(top) and os.path.isfile(link):
                    os.remove(link)
                projets_connus.record(top, vault)
                projets_connus.moved(old, vault)  # the other worktrees find it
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
            shutil.rmtree(os.path.join(os.path.dirname(kept), "before"), ignore_errors=True)
    if os.path.isdir(_home_place(vault)):
        in_home(root, vault)


def old_copies(vault):
    """The copies kept aside when this memory was once removed."""
    import projets_connus
    out = []
    for _top, gitdir in local_only.checkouts(vault)[:1]:
        store = os.path.join(local_only._common(gitdir), "sealwiki", "removed")
        for name in sorted(os.listdir(store)) if os.path.isdir(store) else ():
            if projets_connus.memory_id(os.path.join(store, name, "vault")) == projets_connus.memory_id(vault):
                out.append(os.path.join(store, name))
    return out


def erased(folder):
    """True when a copy exists here for a memory that is not on the disk any more (cheap: no program is run)."""
    for top, gitdir in local_only.checkouts(folder):
        store = _store(gitdir)
        for name in os.listdir(store) if os.path.isdir(store) else ():
            if not os.path.isfile(os.path.join(top, urllib.parse.unquote(name), "log.md")) and os.path.isfile(os.path.join(store, name, "vault", "log.md")):
                return True
    return False


def _leave(vault, gitdir):
    """Before git leaves a branch made before keep-local: the notes added to its log since the last commit would hold it
    back. Each has its double outside the project and comes back on the next branch; without all the doubles, or with
    anything else written in that log, nothing is touched. What is taken out waits aside: _stayed puts it back."""
    import chain_rules
    import note_keep
    path = os.path.join(vault, "log.md")
    base = local_only.git(vault, "show", "HEAD:./log.md")
    now = _read(path).decode("utf-8", "replace")
    if not base or not now.startswith(base) or now.strip() == base:
        return
    place = os.path.realpath(vault)
    left, known = now[len(base):], {n["body"] for n in note_keep.load(vault) if n.get("place") == place and not n.get("dropped")}
    for entry in chain_rules.entries(left):
        if entry["body"] not in known or not entry["hash"]:
            return
        left = left.replace(entry["body"], "", 1)
    if any(line.strip() and not chain_rules.SEAL.fullmatch(line) for line in left.split("\n")):
        return  # written by hand between two entries: it has no double
    _keep(gitdir, "sealwiki-left", {"log": path, "text": now, "head": local_only.git(vault, "rev-parse", "HEAD")})
    local_only.git(vault, "checkout", "HEAD", "--", "log.md")


def _stayed(folder):
    """git shows an old branch still (refused, a new branch made there, a file asked for): its log gets its notes back."""
    import chain_rules
    import journal_add
    import note_keep
    for _top, gitdir in local_only.checkouts(folder)[:1]:
        aside = os.path.join(gitdir, "sealwiki-left")
        if not os.path.isfile(aside):
            continue
        kept = _state(aside)
        os.remove(aside)
        path = kept.get("log") or ""
        vault = os.path.dirname(path)
        if not path or not os.path.isfile(path):
            continue
        with journal_add.vault_lock(vault):
            base = local_only.git(vault, "show", "HEAD:./log.md")
            if not base or _read(path).decode("utf-8", "replace").strip() != base:
                continue
            note_keep.put_back(vault, path)
            here = {e["body"] for e in chain_rules.entries(_read(path).decode("utf-8", "replace"))}
            if any(e["body"] not in here for e in chain_rules.entries(kept["text"])) and local_only.git(vault, "rev-parse", "HEAD") == kept.get("head"):
                with open(path + ".new", "w", encoding="utf-8", newline="") as handle:
                    handle.write(kept["text"])
                os.replace(path + ".new", path)


def _takes_log(folder, words, vault):
    """True when this git command puts the log somewhere (a stash, the next commit) instead of leaving it on the disk."""
    if words[0] == "commit":
        return any(w == "--all" or re.match(r"-[a-zA-Z]*a", w) for w in words[1:])
    if words[0] == "add":
        inside = lambda w: (os.path.realpath(vault) + os.sep).startswith(os.path.realpath(os.path.join(folder, w)) + os.sep) or os.path.realpath(os.path.join(folder, w)).startswith(os.path.realpath(vault) + os.sep)
        return any(w in ("--all", "--update") or re.match(r"-[a-zA-Z]*[Au]", w) or w.startswith(":") or not w.startswith("-") and (set(w) & set("*?[$") or inside(w)) for w in words[1:])
    return words[0] == "stash"


def at_event(payload):
    """Before the checks of an event: each request, each git command, each end of turn."""
    cwd = payload.get("cwd") or ""
    if not cwd:
        return
    try:
        _stayed(cwd)
    except (OSError, ValueError, KeyError):
        pass
    name, given = payload.get("tool_name"), payload.get("tool_input")
    if name and not (name == "Bash" and isinstance(given, dict) and "git" in str(given.get("command"))) and not erased(cwd):
        return
    sync(cwd)
    for _top, gitdir in local_only.checkouts(cwd)[:1]:
        try:  # said for one command only: left behind, it would hide a later loss
            os.remove(os.path.join(gitdir, "sealwiki-meant"))
        except OSError:
            pass
    if name == "Bash" and payload.get("hook_event_name") == "PreToolUse":
        before = []  # what git does first in the same command
        for folder, words in local_only._calls(str(given.get("command")), cwd):
            first, before = before, before + [(folder, words)]
            for _top, gitdir in local_only.checkouts(folder)[:1] if words[0] in REWRITE else ():
                files = [os.path.realpath(os.path.join(folder, w)) for w in words[1:] if words[0] in ("restore", "checkout") and w.endswith(".md")]
                if files:
                    with open(os.path.join(gitdir, "sealwiki-meant"), "a", encoding="utf-8") as handle:
                        handle.write("\n".join(files) + "\n")
                    continue
                with open(os.path.join(gitdir, "sealwiki-ran"), "w") as handle:
                    handle.write("")
                if words[0] in ("checkout", "switch") and "--" not in words[:-1]:
                    import vault_locate
                    vault = vault_locate.resolve(folder)[1]
                    if vault and old_shown(vault) and not any(_takes_log(f, w, vault) for f, w in first):
                        _leave(vault, gitdir)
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
