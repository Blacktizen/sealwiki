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
    "          An entry that another branch or the stash still holds is not lost: it is left where it is.\n"
    "          Nothing is put back during a merge or a rebase, nor on a detached HEAD.\n"
)
KEPT = 3000  # lines; beyond, the oldest third goes: they are in the log, and in git


def _path(vault):
    home = os.environ.get("SEALWIKI_HOME") or os.path.join(os.path.expanduser("~"), ".sealwiki")
    return os.path.join(home, "notes", hashlib.sha256(os.path.realpath(vault).encode("utf-8")).hexdigest()[:20] + ".jsonl")


def load(vault):
    """The copies made on this machine for this very memory (another one may have lived in the same folder)."""
    import projets_connus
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
    ident = projets_connus.memory_id(vault) if out else ""
    return [n for n in out if n.get("id") == ident]


def _write(vault, notes):
    path = _path(vault)
    draft = path + "." + str(os.getpid())
    with open(draft, "w", encoding="utf-8") as handle:
        handle.write("".join(json.dumps(n, ensure_ascii=False) + "\n" for n in notes))
    os.replace(draft, path)


def keep(vault, body):
    """One more copy. Never raises: the entry itself is already written."""
    import projets_connus
    try:
        path = _path(vault)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        note = {"id": projets_connus.memory_id(vault), "at": datetime.datetime.now().timestamp(), "body": body}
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


def _git(vault, *args, **more):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    return subprocess.run(["git", "-C", vault] + list(args), capture_output=True, env=env, timeout=10, **more)


def _elsewhere(vault):
    """The entries held by the branches HEAD does not contain and by the stash; None when it is not the time to look
    (merge, rebase, detached HEAD, git in trouble)."""
    try:
        inside = _git(vault, "rev-parse", "--absolute-git-dir", "--show-prefix")
    except OSError:
        return set()  # no git at all
    if inside.returncode != 0:
        return set()
    folder, prefix = (inside.stdout.decode("utf-8", "replace").split("\n") + [""])[:2]
    if any(os.path.exists(os.path.join(folder, n)) for n in ("MERGE_HEAD", "rebase-merge", "rebase-apply", "CHERRY_PICK_HEAD", "REVERT_HEAD")):
        return None
    if _git(vault, "symbolic-ref", "-q", "HEAD").returncode != 0:
        return None
    tips = _git(vault, "for-each-ref", "--no-merged", "HEAD", "--format=%(objectname)", "refs/heads", "refs/remotes")
    names = sorted(set(tips.stdout.decode().split()))[:500] + ["refs/stash", "refs/stash^3"]
    asked = "".join(n + ":" + prefix + "log.md\n" for n in names)
    blobs = set()
    for line in _git(vault, "cat-file", "--batch-check=%(objecttype) %(objectname)", input=asked.encode("utf-8")).stdout.decode("utf-8", "replace").split("\n"):
        if line.startswith("blob "):
            blobs.add(line.split()[1])
    held = set()
    for blob in blobs:
        held.update(e["body"] for e in chain_rules.entries(_git(vault, "cat-file", "blob", blob).stdout.decode("utf-8", "replace")))
    return held


def put_back(vault, path):
    """Append to the log the entries it lost. To call with the lock of the memory held. Return how many."""
    try:
        notes = load(vault)
        if not notes:
            return 0
        with open(path, "r", encoding="utf-8") as handle:
            text = handle.read()
        here = {e["body"] for e in chain_rules.entries(text)}
        if all(n["body"] in here for n in notes) or not chain_rules.verify(text)[0]:
            return 0
        held = _elsewhere(vault)
        if held is None:
            return 0
        count = 0
        for note in notes:
            if note["body"] in here or note["body"] in held:
                continue
            head, _, rest = note["body"].partition("\n")
            last = chain_rules.entries(text)[-1]["body"][4:20] if here else ""
            if head[4:20] < last:  # the log never goes back in time
                note["body"] = "## [" + last + head[20:] + "\n" + rest
            previous = chain_rules.last_hash(text)
            entry = note["body"] + "<!-- chain prev=" + previous + " hash=" + chain_rules.entry_hash(previous, note["body"]) + " -->\n"
            text += ("\n" if text.endswith("\n") else "\n\n") + entry
            here.add(note["body"])
            count += 1
        if not count or not chain_rules.verify(text)[0]:
            return 0
        draft = path + ".back"
        with open(draft, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(draft, path)
        _write(vault, notes)
        return count
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return 0


def accept(vault, titles):
    """After a repair: entries changed by hand stay as they are now, their old copy never comes back beside them."""
    notes = load(vault)
    if not notes or not titles:
        return
    try:
        with open(os.path.join(vault, "log.md"), "r", encoding="utf-8") as handle:
            here = {e["body"] for e in chain_rules.entries(handle.read())}
        kept = [n for n in notes if n["body"] in here or not any(n["body"].split("\n", 1)[0].split("] ", 1)[-1] in t for t in titles)]
        if len(kept) != len(notes):
            _write(vault, kept)
    except OSError:
        pass


def in_stash(vault):
    """The titles of the notes that only the git stash holds."""
    try:
        prefix = _git(vault, "rev-parse", "--show-prefix")
        if prefix.returncode != 0:
            return []
        with open(os.path.join(vault, "log.md"), "r", encoding="utf-8") as handle:
            here = {e["body"] for e in chain_rules.entries(handle.read())}
        out = []
        for tip in ("refs/stash", "refs/stash^3"):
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
