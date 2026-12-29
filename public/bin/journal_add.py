#!/usr/bin/env python3
"""journal_add.py - appends one sealed entry to a vault's append-only log, after checking the existing chain."""

import os
import sys
import datetime
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chain_rules
import page_rules
import subject_rules

USAGE = 'usage: journal_add.py --vault DIR --title TITLE --field KEY=VALUE [--field KEY=VALUE ...] [--geste ID] [--sujet S] [--remplace TITRE] [--when "YYYY-MM-DD HH:MM"] | --notice'

NOTICE = (
    "NAME      journal_add.py - appends one sealed entry to a vault's append-only log, after checking the existing chain.\n"
    "READS     --vault; the vault's log.md, found by name anywhere in the vault.\n"
    "WRITES    one entry at the end of log.md; a broken chain is refused, nothing written; a --when in the future or before the last entry is refused, nothing written; a subject that is already active, or a --remplace that names no entry, is refused on stderr, nothing written. Exit 0 appended, 2 usage, 3 no log.md, 4 chain broken, 5 subject refused, 6 date refused.\n"
    "EXAMPLE   python3 journal_add.py --vault ~/projects/demo/vault --title \"Parser fixed\" --field \"Decision=resolve pages by name\" --field \"Why=a moved page bricked the gate\"\n"
    "PITFALLS  2026-09-06 55 minutes and 5 commits went by without one log entry, then 8 entries were dumped in 3 minutes.\n"
    "          An entry is one command, written right after the gesture; the chain shows when an older one was touched.\n"
    "          2026-12-08 an entry was written before the chain was checked, so a bad entry bricked the log.\n"
    "          The full text (log + entry) is now verified before writing, and the write is synced to disk."
)


def vault_files(vault):
    """Return sorted list of relative file paths (using / separator) in vault, ignoring dot-directories."""
    files = []
    for dirpath, dirnames, filenames in os.walk(vault):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for name in filenames:
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, vault)
            files.append(rel.replace(os.sep, "/"))
    return sorted(files)


DATE_FORMAT = "%Y-%m-%d %H:%M"


def lock_path(prefix, name):
    """The lock file of a name: one fixed place, since two windows may not share the same TMPDIR (0.6.2)."""
    import hashlib
    name = prefix + hashlib.sha256(name.encode("utf-8")).hexdigest()[:16] + ".lock"
    folder = os.path.join(os.environ.get("SEALWIKI_HOME") or os.path.expanduser("~/.sealwiki"), "locks")
    try:
        os.makedirs(folder, exist_ok=True)
        if os.access(folder, os.W_OK):
            return os.path.join(folder, name)
    except OSError:
        pass
    return os.path.join(tempfile.gettempdir(), name)


def vault_lock(vault):
    """One writer at a time per vault: two concurrent appends forked the chain (2026-12-03).
    Returns the locked file handle; the caller closes it."""
    import fcntl
    lock = open(lock_path("sealwiki-", os.path.realpath(vault)), "a")
    fcntl.flock(lock, fcntl.LOCK_EX)
    return lock


def append_locked(vault, *args, **kwargs):
    """append() with one writer at a time per vault: two concurrent appends forked the chain (2026-12-03)."""
    import memory_copy
    memory_copy.sync(vault)  # a git command just before, in the same call, may have erased it (0.6.0)
    lock = vault_lock(vault)
    try:
        import note_keep
        rel = page_rules.resolve("log.md", vault_files(vault))[0]
        if rel:  # what a "git reset --hard" threw away comes back first (2026-12-24, 0.5.9)
            note_keep.put_back(vault, os.path.join(vault, rel))
        return append(vault, *args, **kwargs)
    except PermissionError:
        return (7, "REFUS : la mémoire n'est pas inscriptible : " + vault + " (droits du dossier) ; rien n'a été écrit")
    finally:
        lock.close()


def _last_entry_time(text):
    """datetime of the last entry's stamp in a log text; None if there is none or it does not parse."""
    last = None
    for line in text.split("\n"):
        if line.startswith("## [") and "] " in line:
            try:
                last = datetime.datetime.strptime(line[4:line.index("]")], DATE_FORMAT)
            except ValueError:
                last = None
    return last


def _check_date(when, text):
    """--when must be a real date, at most 5 minutes in the future, and not before the last entry.
    Returns (0, "") or (6, message)."""
    try:
        when_dt = datetime.datetime.strptime(when, DATE_FORMAT)
    except ValueError:
        return (6, "REFUSED date not in the format YYYY-MM-DD HH:MM: " + when + ": nothing written")
    if when_dt > datetime.datetime.now() + datetime.timedelta(minutes=5):
        return (6, "REFUSED date in the future: " + when + ": nothing written")
    last = _last_entry_time(text)
    if last is not None and when_dt < last:
        return (6, "REFUSED date before the last entry: " + when + ": nothing written")
    return (0, "")


def _plain(text):
    """Text that can be sealed: no Windows line ends, no control characters, no half emoji (each broke the chain or lost
    the entry, 2026-12-24), and no line that looks like the head or the seal of an entry."""
    text = str(text).replace("\r\n", "\n").replace("\r", "\n").encode("utf-8", "replace").decode("utf-8")
    text = "".join(c if c == "\n" or c == "\t" or (ord(c) >= 32 and ord(c) != 127) else " " for c in text)
    return "\n".join("  " + l if l.startswith(("## [", "<!-- chain ")) else l for l in text.split("\n"))


def append(vault, when, title, fields, geste=None, sujet=None, remplace=None):
    """Append a sealed entry to the vault log after verifying the chain. Returns (code, message)."""
    rel, err = page_rules.resolve("log.md", vault_files(vault))
    if rel is None:
        return (3, err)
    path = os.path.join(vault, rel)
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    ok, n, bad, reason = chain_rules.verify(text)
    if not ok:
        return (4, "REFUSED log chain broken: " + reason + ": nothing written")
    if when is None:
        # 2026-12-24: winter time, a flight west or a colleague in another time zone put the last entry in the future:
        # every note was refused until the clock caught up. The chain gives the order; the date never goes back.
        now, last = datetime.datetime.now(), _last_entry_time(text)
        when = max(now, last).strftime(DATE_FORMAT) if last else now.strftime(DATE_FORMAT)
    else:
        code, msg = _check_date(when, text)
        if code != 0:
            return (code, msg)
    if remplace is not None and remplace not in subject_rules.titles(text):
        return (5, "REFUS : --remplace introuvable : " + remplace)
    if sujet is not None:
        active = subject_rules.active_by_subject(text).get(sujet, [])
        if active and (remplace is None or remplace not in active):
            return (5, "REFUS : sujet déjà actif : " + sujet + " (" + active[0] + ") ; ajoute --remplace")
    fields = list(fields)  # the given --field pairs first, then Geste, Sujet, Remplace, only those given
    for key, value in (("Geste", geste), ("Sujet", sujet), ("Remplace", remplace)):
        if value is not None:
            fields.append((key, value))
    title = " ".join(_plain(title).split("\n"))
    fields = [(" ".join(_plain(key).split("\n")), _plain(value)) for key, value in fields]
    entry = chain_rules.render(chain_rules.last_hash(text), when, title, fields)
    sep = "\n" if text.endswith("\n") else "\n\n"
    # 2026-12-08: the whole text (log + new entry) is verified BEFORE writing —
    # an entry that would break the chain is refused and nothing is written.
    ok2, _, _, reason2 = chain_rules.verify(text + sep + entry)
    if not ok2:
        return (4, "REFUSED entry would break the chain: " + reason2 + ": nothing written")
    with open(path, "a", encoding="utf-8") as f:
        f.write(sep + entry)
        f.flush()
        os.fsync(f.fileno())
    import note_keep
    note_keep.keep(vault, chain_rules.entries(entry)[0]["body"])
    return (0, "APPENDED entry " + str(n) + " to " + rel)


def _parse_args(args):
    """Parse CLI args. Returns (mode, dict) or (None, None) on usage error."""
    if args == ["--notice"]:
        return ("notice", None)
    vault = None
    title = None
    fields = []
    when = None
    # a --field Geste/Sujet/Remplace counts exactly as its own option
    special = {"Geste": None, "Sujet": None, "Remplace": None}
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--vault":
            if i + 1 >= len(args):
                return (None, None)
            vault = args[i + 1]
            i += 2
        elif a == "--title":
            if i + 1 >= len(args):
                return (None, None)
            title = args[i + 1]
            i += 2
        elif a == "--field":
            if i + 1 >= len(args):
                return (None, None)
            val = args[i + 1]
            if "=" not in val:
                return (None, None)
            k, v = val.split("=", 1)
            if k in special:
                special[k] = v
            else:
                fields.append((k, v))
            i += 2
        elif a == "--when":
            if i + 1 >= len(args):
                return (None, None)
            when = args[i + 1]
            i += 2
        elif a in ("--geste", "--sujet", "--remplace"):
            if i + 1 >= len(args):
                return (None, None)
            special[a[2:].capitalize()] = args[i + 1]
            i += 2
        else:
            return (None, None)
    if vault is None or title is None or (len(fields) == 0 and all(v is None for v in special.values())):
        return (None, None)
    return ("append", {"vault": vault, "title": title, "fields": fields, "when": when,
                       "geste": special["Geste"], "sujet": special["Sujet"], "remplace": special["Remplace"]})


def main():
    mode, kw = _parse_args(sys.argv[1:])
    if mode is None:
        print(USAGE)
        sys.exit(2)
    if mode == "notice":
        print(NOTICE)
        sys.exit(0)
    # 0.3.0 : an entry with no content (no field, or only empty / punctuation values) settles nothing.
    values = [str(v) for v in (kw["fields"].values() if isinstance(kw["fields"], dict) else
                               [f[1] if isinstance(f, (list, tuple)) and len(f) > 1 else f for f in (kw["fields"] or [])])]
    if not kw["title"].strip() or not any(any(ch.isalnum() for ch in v) for v in values):
        sys.stderr.write("REFUS : entrée vide : il faut un titre et au moins un --field avec du contenu "
                         "(ex. --field \"Décision=ce qui a été fait\").\n")
        sys.exit(5)
    import personal
    if os.path.realpath(kw["vault"]) == os.path.realpath(personal.vault()):
        personal.ensure()  # created when first needed, also from inside a project
    code, msg = append_locked(kw["vault"], kw["when"], kw["title"], kw["fields"],
                              geste=kw["geste"], sujet=kw["sujet"], remplace=kw["remplace"])
    if code == 5:
        sys.stderr.write(msg + "\n")
    else:
        print(msg)
    sys.exit(code)


if __name__ == "__main__":
    import i18n
    i18n.install()  # English unless the user or the system is French (0.3.0)
    import exit_log
    exit_log.run(main, "journal_add", sys.argv[1:])
