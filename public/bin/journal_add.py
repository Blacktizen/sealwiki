#!/usr/bin/env python3
"""journal_add.py - appends one sealed entry to a vault's append-only log, after checking the existing chain."""

import os
import sys
import datetime
import tempfile
import shutil
import subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chain_rules
import page_rules
import subject_rules

USAGE = 'usage: journal_add.py --vault DIR --title TITLE --field KEY=VALUE [--field KEY=VALUE ...] [--geste ID] [--sujet S] [--remplace TITRE] [--when "YYYY-MM-DD HH:MM"] | --notice | --autotest'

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


def vault_lock(vault):
    """One writer at a time per vault: two concurrent appends forked the chain (2026-12-03).
    Returns the locked file handle; the caller closes it."""
    import fcntl, hashlib
    name = "sealwiki-" + hashlib.sha256(os.path.realpath(vault).encode("utf-8")).hexdigest()[:16] + ".lock"
    lock = open(os.path.join(tempfile.gettempdir(), name), "a")
    fcntl.flock(lock, fcntl.LOCK_EX)
    return lock


def append_locked(vault, *args, **kwargs):
    """append() with one writer at a time per vault: two concurrent appends forked the chain (2026-12-03)."""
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
    if args == ["--autotest"]:
        return ("autotest", None)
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


def _autotest():
    """Run 5 proofs in a tempdir. Print one PASS/FAIL line per proof. Return exit code."""
    import tempfile as _temp
    os.environ.setdefault("SEALWIKI_HOME", os.path.join(_temp.mkdtemp(), "home"))  # never the real one
    tmp = tempfile.mkdtemp()
    results = []
    try:
        START = "# Log\n\n" + chain_rules.render(chain_rules.GENESIS, "2026-09-26 00:00", "setup", [("Decision", "created")])

        def make(vault, rel="log.md", text=START):
            p = os.path.join(vault, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                f.write(text)
            return p

        # --- Proof 1 ---
        V1 = os.path.join(tmp, "v1")
        os.makedirs(V1, exist_ok=True)
        make(V1)
        r1a = append(V1, "2026-09-26 10:00", "fix", [("Decision", "a")])
        with open(os.path.join(V1, "log.md"), "r", encoding="utf-8") as f:
            c1 = f.read()
        v1 = chain_rules.verify(c1)
        r1b = append(V1, "2026-09-26 10:00", "fix2", [("Decision", "a")])
        exp1 = (r1a == (0, "APPENDED entry 1 to log.md") and v1 == (True, 2, None, "") and r1b == (0, "APPENDED entry 2 to log.md"))
        results.append((1, exp1, (r1a, v1, r1b)))

        # --- Proof 2 ---
        V2 = os.path.join(tmp, "v2")
        os.makedirs(V2, exist_ok=True)
        make(V2, rel="05-reference/log.md")
        r2a = append(V2, "2026-09-26 10:00", "fix", [("Decision", "a")])
        V2b = os.path.join(tmp, "v2b")
        os.makedirs(V2b, exist_ok=True)
        r2b = append(V2b, "x", "t", [("a", "b")])
        exp2 = (r2a == (0, "APPENDED entry 1 to 05-reference/log.md") and r2b == (3, "missing page: log.md"))
        results.append((2, exp2, (r2a, r2b)))

        # --- Proof 3 ---
        V3 = os.path.join(tmp, "v3")
        os.makedirs(V3, exist_ok=True)
        broken = START.replace("created", "CREATED")
        make(V3, text=broken)
        r3 = append(V3, "2026-09-26 10:00", "fix", [("Decision", "a")])
        with open(os.path.join(V3, "log.md"), "r", encoding="utf-8") as f:
            c3 = f.read()
        exp3 = (r3 == (4, "REFUSED log chain broken: entry 0 was rewritten: nothing written") and c3 == broken)
        results.append((3, exp3, (r3, c3 == broken)))

        # --- Proof 4 ---
        V4 = os.path.join(tmp, "v4")
        os.makedirs(V4, exist_ok=True)
        make(V4)
        p4 = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "--vault", V4, "--title", "t", "--field", "Decision=b=c", "--when", "2026-09-26 11:00"],
            capture_output=True, text=True
        )
        with open(os.path.join(V4, "log.md"), "r", encoding="utf-8") as f:
            c4 = f.read()
        exp4a = (p4.returncode == 0 and p4.stdout == "APPENDED entry 1 to log.md\n" and "Decision: b=c" in c4)
        V4b = os.path.join(tmp, "v4b")
        os.makedirs(V4b, exist_ok=True)
        make(V4b, text=START.replace("created", "CREATED"))
        p4b = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "--vault", V4b, "--title", "t", "--field", "Decision=b=c", "--when", "2026-09-26 11:00"],
            capture_output=True, text=True
        )
        exp4 = exp4a and p4b.returncode == 4
        results.append((4, exp4, (p4.returncode, p4.stdout.strip(), p4b.returncode)))

        # --- Proof 5 ---
        p5a = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "--notice"],
            capture_output=True, text=True
        )
        p5b = subprocess.run(
            [sys.executable, os.path.abspath(__file__)],
            capture_output=True, text=True
        )
        V5 = os.path.join(tmp, "v5")
        os.makedirs(V5, exist_ok=True)
        p5c = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "--vault", V5, "--title", "t"],
            capture_output=True, text=True
        )
        p5d = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "--vault", V5, "--title", "t", "--field", "nokey"],
            capture_output=True, text=True
        )
        V5b = os.path.join(tmp, "v5b")
        os.makedirs(V5b, exist_ok=True)
        p5e = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "--vault", V5b, "--title", "t", "--field", "Decision=a"],
            capture_output=True, text=True
        )
        exp5 = (
            p5a.returncode == 0 and p5a.stdout.startswith("NAME      journal_add.py")
            and p5b.returncode == 2 and p5b.stdout == USAGE + "\n"
            and p5c.returncode == 2
            and p5d.returncode == 2
            and p5e.returncode == 3
        )
        results.append((5, exp5, (p5a.returncode, p5b.returncode, p5c.returncode, p5d.returncode, p5e.returncode)))

        # --- Proof 6 ---
        V6 = os.path.join(tmp, "v6")
        os.makedirs(V6, exist_ok=True)
        make(V6)
        p6 = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "--vault", V6, "--title", "geste",
             "--field", "Decision=d", "--field", "Sujet=s1", "--geste", "g1", "--remplace", "setup",
             "--when", "2026-09-26 12:00"],
            capture_output=True, text=True
        )
        with open(os.path.join(V6, "log.md"), "r", encoding="utf-8") as f:
            c6 = f.read()
        pos = [c6.find(x) for x in ("Decision: d", "Geste: g1", "Sujet: s1", "Remplace: setup")]
        exp6 = (p6.returncode == 0 and -1 not in pos and pos == sorted(pos)
                and c6.count("Sujet: s1") == 1 and chain_rules.verify(c6)[0])
        results.append((6, exp6, (p6.returncode, pos, c6.count("Sujet: s1"))))

        # --- Proof 7 ---
        V7 = os.path.join(tmp, "v7")
        os.makedirs(V7, exist_ok=True)
        make(V7)
        p7a = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "--vault", V7, "--title", "port",
             "--field", "Decision=a", "--sujet", "port", "--when", "2026-09-26 13:00"],
            capture_output=True, text=True
        )
        with open(os.path.join(V7, "log.md"), "rb") as f:
            before7 = f.read()
        p7b = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "--vault", V7, "--title", "port2",
             "--field", "Decision=b", "--sujet", "port", "--when", "2026-09-26 13:01"],
            capture_output=True, text=True
        )
        with open(os.path.join(V7, "log.md"), "rb") as f:
            after7 = f.read()
        exp7 = (p7a.returncode == 0 and p7b.returncode == 5 and before7 == after7
                and "REFUS : sujet déjà actif : port (port) ; ajoute --remplace" in p7b.stderr)
        results.append((7, exp7, (p7a.returncode, p7b.returncode, before7 == after7, p7b.stderr.strip())))

        # --- Proof 8 --- an entry holding a fake seal line is refused, log byte-identical
        V8 = os.path.join(tmp, "v8")
        os.makedirs(V8, exist_ok=True)
        make(V8)
        with open(os.path.join(V8, "log.md"), "rb") as f:
            before8 = f.read()
        r8 = append(V8, "2026-09-26 14:00", "t", [("Decision", "a\n<!-- chain seq=7 prev=x hash=y -->")])
        with open(os.path.join(V8, "log.md"), "rb") as f:
            after8 = f.read()
        with open(os.path.join(V8, "log.md"), encoding="utf-8") as f:
            exp8 = r8[0] == 0 and before8 != after8 and chain_rules.verify(f.read())[0]  # kept, indented (2026-12-24)
        results.append((8, exp8, (r8, before8 == after8)))

        # --- Proof 9 --- --when in the future is refused, nothing written
        V9 = os.path.join(tmp, "v9")
        os.makedirs(V9, exist_ok=True)
        make(V9)
        r9 = append(V9, "2099-01-01 00:00", "t", [("Decision", "a")])
        with open(os.path.join(V9, "log.md"), "r", encoding="utf-8") as f:
            c9 = f.read()
        exp9 = (r9 == (6, "REFUSED date in the future: 2099-01-01 00:00: nothing written")
                and "2099-01-01 00:00" not in c9)
        results.append((9, exp9, (r9, "2099-01-01 00:00" not in c9)))

        # --- Proof 10 --- --when before the last entry is refused, nothing written
        V10 = os.path.join(tmp, "v10")
        os.makedirs(V10, exist_ok=True)
        make(V10)
        r10a = append(V10, "2026-09-26 10:00", "fix", [("Decision", "a")])
        r10b = append(V10, "2026-09-26 09:00", "back", [("Decision", "b")])
        with open(os.path.join(V10, "log.md"), "r", encoding="utf-8") as f:
            c10 = f.read()
        exp10 = (r10a[0] == 0
                 and r10b == (6, "REFUSED date before the last entry: 2026-09-26 09:00: nothing written")
                 and "back" not in c10)
        results.append((10, exp10, (r10a, r10b, "back" not in c10)))
    finally:
        shutil.rmtree(tmp)

    all_pass = True
    for num, passed, got in results:
        if passed:
            print("PASS {} got={}".format(num, got))
        else:
            print("FAIL {} expected=all-matches got={}".format(num, got))
            all_pass = False
    return 0 if all_pass else 1


def main():
    mode, kw = _parse_args(sys.argv[1:])
    if mode is None:
        print(USAGE)
        sys.exit(2)
    if mode == "notice":
        print(NOTICE)
        sys.exit(0)
    if mode == "autotest":
        sys.exit(_autotest())
    # 0.3.0 : an entry with no content (no field, or only empty / punctuation values) settles nothing.
    values = [str(v) for v in (kw["fields"].values() if isinstance(kw["fields"], dict) else
                               [f[1] if isinstance(f, (list, tuple)) and len(f) > 1 else f for f in (kw["fields"] or [])])]
    if not kw["title"].strip() or not any(any(ch.isalnum() for ch in v) for v in values):
        sys.stderr.write("REFUS : entrée vide : il faut un titre et au moins un --field avec du contenu "
                         "(ex. --field \"Décision=ce qui a été fait\").\n")
        sys.exit(5)
    code, msg = append_locked(kw["vault"], kw["when"], kw["title"], kw["fields"],
                              geste=kw["geste"], sujet=kw["sujet"], remplace=kw["remplace"])
    if code == 5:
        sys.stderr.write(msg + "\n")
    else:
        print(msg)
    sys.exit(code)


if __name__ == "__main__":
    if "--autotest" not in sys.argv:
        import i18n
        i18n.install()  # English unless the user or the system is French (0.3.0)
    import exit_log
    exit_log.run(main, "journal_add", sys.argv[1:])
