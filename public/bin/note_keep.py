#!/usr/bin/env python3
"""note_keep.py - a second copy of every journal entry, outside the project, and its return when git throws one away."""
import datetime
import hashlib
import json
import os
import subprocess
import sys

BIN = os.path.dirname(os.path.abspath(__file__))
if BIN not in sys.path:
    sys.path.insert(0, BIN)

import chain_rules

NOTICE = (
    "NAME      note_keep.py - keeps a copy of each journal entry in the sealwiki home, and puts back the ones the log lost.\n"
    "READS     $SEALWIKI_HOME/notes/<memory>.jsonl, <vault>/log.md, the log.md of the other git branches and of the stash.\n"
    "WRITES    the copy (one line per entry: its text, the real instant it was written), and the missing entries at the end of log.md.\n"
    "PITFALLS  2026-12-24 \"git reset --hard\", \"git restore .\" or a revert dropped the notes not committed yet, and nobody said so.\n"
    "          An entry that another branch, a tag or a stash still holds is not lost: it is left where it is. One written on\n"
    "          a branch deleted since went with it.\n"
    "          Nothing is put back during a merge or a rebase, nor on a detached HEAD.\n"
)
KEPT = 3000  # lines; beyond, the oldest third goes: they are in the log, and in git


def _path(vault):
    """One file per memory, whatever the name of its folder; a worktree or a clone shares it, each note says its place."""
    import projets_connus
    home = os.environ.get("SEALWIKI_HOME") or os.path.join(os.path.expanduser("~"), ".sealwiki")
    ident = projets_connus.memory_id(vault) or hashlib.sha256(os.path.realpath(vault).encode("utf-8")).hexdigest()
    return os.path.join(home, "notes", ident[:20] + ".jsonl")


def load(vault):
    """Every copy made on this machine for this memory."""
    out = []
    try:
        with open(_path(vault), "r", encoding="utf-8") as handle:
            for line in handle:
                try:
                    note = json.loads(line)
                except ValueError:
                    continue
                if isinstance(note, dict) and isinstance(note.get("body"), str):
                    out.append(note)
    except OSError:
        return []
    return out


def _write(vault, notes):
    path = _path(vault)
    draft = path + "." + str(os.getpid())
    with open(draft, "w", encoding="utf-8") as handle:
        handle.write("".join(json.dumps(n, ensure_ascii=False) + "\n" for n in notes))
    os.replace(draft, path)


def _branch(vault):
    """The current branch, read without starting git; "" outside git, None on a detached HEAD."""
    folder = os.path.realpath(vault)
    while not os.path.exists(os.path.join(folder, ".git")):
        if os.path.dirname(folder) == folder:
            return ""
        folder = os.path.dirname(folder)
    own = os.path.join(folder, ".git")
    try:
        if os.path.isfile(own):
            with open(own, "r", encoding="utf-8") as handle:
                own = os.path.join(folder, handle.readline().split(":", 1)[1].strip())
        with open(os.path.join(own, "HEAD"), "r", encoding="utf-8") as handle:
            head = handle.read().strip()
    except (OSError, IndexError):
        return ""
    return head[len("ref: refs/heads/"):] if head.startswith("ref: refs/heads/") else None


def keep(vault, body):
    """One more copy. Never raises: the entry itself is already written."""
    try:
        path = _path(vault)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        note = {"at": datetime.datetime.now().timestamp(), "place": os.path.realpath(vault), "branch": _branch(vault), "body": body}
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(note, ensure_ascii=False) + "\n")
        if os.path.getsize(path) > 1000000:
            notes = load(vault)
            if len(notes) > KEPT:
                _write(vault, notes[len(notes) // 3:])
    except (OSError, ValueError):
        pass


def instants(vault):
    """{entry text: the real instant it was written}: a clock that changed never lies about the order."""
    return {n["body"]: n["at"] for n in load(vault) if isinstance(n.get("at"), (int, float))}


def minute(body, known, written):
    """The minute an entry was really written, on today's clock; the one it shows when it was not written here."""
    at = known.get(body)
    return datetime.datetime.fromtimestamp(at).replace(second=0, microsecond=0) if at else written


def _places(vault):
    """This folder, and those it was renamed from. A copy or a clone thrown away is not one of them."""
    import projets_connus
    here = os.path.realpath(vault)
    return {here} | {os.path.realpath(old) for old in projets_connus._state("projets_renommes.json")
                     if os.path.realpath(projets_connus.moved_to(old)) == here}


def _committed(vault, prefix, notes):
    """Those git once had, on a branch deleted since: found in what HEAD went through."""
    log = _git(vault, "log", "--reflog", "-n", "300", "--format=%H", "--", "log.md")
    asked = "".join(c + ":" + prefix + "log.md\n" for c in log.stdout.decode().split())
    data = _git(vault, "cat-file", "--batch", input=asked.encode("utf-8"), timeout=30).stdout if asked else b""
    return [n for n in notes if n["body"].encode("utf-8") in data]


def _git(vault, *args, **more):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    return subprocess.run(["git", "-C", vault] + list(args), capture_output=True, env=env, timeout=more.pop("timeout", 10), **more)


def _stashes(vault):
    out = []
    for commit in _git(vault, "stash", "list", "--format=%H").stdout.decode().split():
        out += [commit, commit + "^3"]
    return out


def _lost(vault, missing):
    """Among the notes missing from the log, those no branch, tag or stash holds. None when it is not the time to look
    (merge, rebase, detached HEAD, git in trouble). Where a note was found is remembered in it: looked for once."""
    inside = _git(vault, "rev-parse", "--absolute-git-dir", "--show-prefix")
    if inside.returncode != 0:
        return missing  # no git at all
    folder, prefix = (inside.stdout.decode("utf-8", "replace").split("\n") + [""])[:2]
    if any(os.path.exists(os.path.join(folder, n)) for n in ("MERGE_HEAD", "rebase-merge", "rebase-apply", "CHERRY_PICK_HEAD", "REVERT_HEAD")):
        return None
    current = _branch(vault)
    if current is None:
        return None
    heads = set(_git(vault, "for-each-ref", "--format=%(refname)", "refs/heads").stdout.decode("utf-8", "replace").split("\n"))
    # written on a branch deleted since: thrown away with it, on purpose (its decision may contradict a newer one)
    orphans = [n for n in missing if n.get("branch") and n["branch"] != current and "refs/heads/" + n["branch"] not in heads]
    if orphans:  # a branch renamed is the same branch
        trail = _git(vault, "reflog", "show", "--format=%gs", "refs/heads/" + current, "--").stdout.decode("utf-8", "replace")
        orphans = [n for n in orphans if "renamed refs/heads/" + n["branch"] + " to " not in trail]
    if orphans:  # ... but one never committed is simply lost (a branch renamed, or left before the commit)
        for note in _committed(vault, prefix, orphans):
            note["dropped"] = True
    missing = [n for n in missing if not n.get("dropped")]
    if not missing:
        return []
    tips = _git(vault, "for-each-ref", "--format=%(objectname)", "refs/heads", "refs/remotes", "refs/tags")
    names = sorted(set(tips.stdout.decode().split())) + _stashes(vault)
    asked = "".join(n + ":" + prefix + "log.md\n" for n in names)
    found = _git(vault, "cat-file", "--batch-check=%(objecttype) %(objectname)", input=asked.encode("utf-8"))
    if tips.returncode != 0 or found.returncode != 0:
        return None
    blobs = {l.split()[1] for l in found.stdout.decode("utf-8", "replace").split("\n") if l.startswith("blob ")}
    left = [n for n in missing if n.get("held") not in blobs]
    if not left:
        return []
    asked = "".join(b + "\n" for b in sorted(blobs)).encode("utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    with subprocess.Popen(["git", "-C", vault, "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env) as reader:
        import threading
        threading.Thread(target=lambda: (reader.stdin.write(asked), reader.stdin.close()), daemon=True).start()
        for _ in blobs:
            head = reader.stdout.readline().split()
            data = reader.stdout.read(int(head[2]))
            reader.stdout.read(1)
            for note in left:
                if note["body"].encode("utf-8") in data:
                    note["held"] = head[0].decode()
    return [n for n in left if n.get("held") not in blobs]


def put_back(vault, path):
    """Append to the log the entries it lost. To call with the lock of the memory held. Return how many."""
    try:
        notes = load(vault)
        if not notes:
            return 0
        with open(path, "r", encoding="utf-8") as handle:
            text = handle.read()
        here = {e["body"] for e in chain_rules.entries(text)}
        place, places = os.path.realpath(vault), _places(vault)
        # two memories made the same day before 0.5.9 have the same identity: there, the folder alone decides
        own = "\nId: " in (chain_rules.entries(text) or [{"body": ""}])[0]["body"]
        # a note belongs to the folder it was written in, or to this one when that folder was renamed
        missing = [n for n in notes if n["body"] not in here and not n.get("dropped")
                   and (n.get("place") == place or (own and n.get("place") in places))]
        if not missing or not chain_rules.verify(text)[0]:
            return 0
        known = [(n.get("held"), n.get("dropped")) for n in missing]
        lost = _lost(vault, missing)
        if not lost:
            if lost is not None and known != [(n.get("held"), n.get("dropped")) for n in missing]:
                _write(vault, notes)
            return 0
        for note in lost:
            head, _, rest = note["body"].partition("\n")
            last = chain_rules.entries(text)[-1]["body"][4:20] if here else ""
            if head[4:20] < last:  # the log never goes back in time
                note["body"] = "## [" + last + head[20:] + "\n" + rest
            note["place"] = place
            previous = chain_rules.last_hash(text)
            entry = note["body"] + "<!-- chain prev=" + previous + " hash=" + chain_rules.entry_hash(previous, note["body"]) + " -->\n"
            text += ("\n" if text.endswith("\n") else "\n\n") + entry
            here.add(note["body"])
        if not chain_rules.verify(text)[0]:
            return 0
        draft = path + ".back"
        with open(draft, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(draft, path)
        _write(vault, notes)
        return len(lost)
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return 0


def waiting(vault):
    """The titles of the notes that left the log and that nothing else holds: they come back at the end of the turn."""
    try:
        with open(os.path.join(vault, "log.md"), "r", encoding="utf-8") as handle:
            here = {e["body"] for e in chain_rules.entries(handle.read())}
        places = _places(vault)
        gone = [n for n in load(vault) if n["body"] not in here and n.get("place") in places and not n.get("dropped")]
        return [n["body"].split("\n", 1)[0].split("] ", 1)[-1] for n in (_lost(vault, gone) or [])] if gone else []
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return []


def accept(vault):
    """After a repair the log is what the user wants: a note changed or taken out by hand (a password) never comes back.
    Return the titles of those that will not."""
    notes = load(vault)
    if not notes:
        return []
    try:
        with open(os.path.join(vault, "log.md"), "r", encoding="utf-8") as handle:
            here = {e["body"] for e in chain_rules.entries(handle.read())}
        places = _places(vault)
        gone = [n for n in notes if n["body"] not in here and n.get("place") in places and not n.get("dropped")]
        gone = _lost(vault, gone) if gone else []  # what a branch or a stash holds is not taken out: it only sleeps
        if gone:
            _write(vault, [n for n in notes if n not in gone])
        return [n["body"].split("\n", 1)[0].split("] ", 1)[-1] for n in gone or []]
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return []


def in_stash(vault):
    """The titles of the notes that only the git stash holds."""
    try:
        prefix = _git(vault, "rev-parse", "--show-prefix")
        if prefix.returncode != 0:
            return []
        with open(os.path.join(vault, "log.md"), "r", encoding="utf-8") as handle:
            here = {e["body"] for e in chain_rules.entries(handle.read())}
        out = []
        for tip in _stashes(vault)[:20]:
            shown = _git(vault, "show", tip + ":" + prefix.stdout.decode("utf-8", "replace").strip() + "log.md")
            if shown.returncode == 0:
                out += [e["body"].split("\n", 1)[0].split("] ", 1)[-1] for e in chain_rules.entries(shown.stdout.decode("utf-8", "replace")) if e["body"] not in here]
        return out
    except (OSError, subprocess.SubprocessError):
        return []


def restore(vault):
    """put_back() alone on its memory; quick when nothing is missing. Never raises."""
    if not vault or not os.path.isfile(_path(vault)) or not os.path.isfile(os.path.join(vault, "log.md")):
        return 0
    import journal_add
    try:
        lock = journal_add.vault_lock(vault)
    except OSError:
        return 0
    try:
        return put_back(vault, os.path.join(vault, "log.md"))
    finally:
        lock.close()


if __name__ == "__main__":
    print(NOTICE)
