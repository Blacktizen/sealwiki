#!/usr/bin/env python3
"""close_check.py – vérifie la clôture d'une session."""

import os
import shlex
import sys
import glob
import json
import re
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import r1_rules  # noqa: E402
import r1_guard  # noqa: E402
import session_log  # noqa: E402
import entry_scope  # noqa: E402


def latest_session():
    root = session_log.sessions_root()
    pattern = os.path.join(root, "*", "*.jsonl")
    files = glob.glob(pattern)
    if not files:
        return None
    best = max(files, key=os.path.getmtime)
    return os.path.splitext(os.path.basename(best))[0]


def last_entry_time(log_path):
    if not os.path.isfile(log_path):
        return None
    pattern = re.compile(r"^## \[(\d{4}-\d\d-\d\d \d\d:\d\d)\]")
    last = None
    try:
        with open(log_path, "r", encoding="utf-8") as f:
            for line in f:
                m = pattern.match(line)
                if m:
                    last = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M")
    except OSError:
        return None
    return last


def log_entries(log_path):
    """Entries of a log.md as (minute, text): the title plus the field lines up to the
    next '## [YYYY-MM-DD HH:MM]' header. [] when the file is missing or unreadable."""
    if not log_path or not os.path.isfile(log_path):
        return []
    pattern = re.compile(r"^## \[(\d{4}-\d\d-\d\d \d\d:\d\d)\]\s*(.*)$")
    entries = []
    current = None
    try:
        with open(log_path, "r", encoding="utf-8") as f:
            for line in f:
                m = pattern.match(line)
                if m:
                    if current is not None:
                        entries.append(current)
                    try:
                        minute = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M")
                    except ValueError:
                        current = None
                        continue
                    current = [minute, m.group(2)]
                elif current is not None:
                    current[1] += "\n" + line
        if current is not None:
            entries.append(current)
    except OSError:
        return []
    import note_keep
    known = note_keep.instants(os.path.dirname(os.path.abspath(log_path)))  # written here: the real instant is known
    if known:
        import chain_rules
        with open(log_path, "r", encoding="utf-8") as f:
            real = [known.get(e["body"]) for e in chain_rules.entries(f.read())]
        if len(real) == len(entries):
            for entry, at in zip(entries, real):
                if at:
                    entry[0] = datetime.fromtimestamp(at).replace(second=0, microsecond=0)
    return entries


def open_gaps(root, since, log_path=None):
    """Gaps noted in .sealwiki/manques.jsonl that no journal entry has settled.

    Since 2026-12-08 a gap is settled only when an entry dated at the minute of the gap
    or after names its gesture (entry_scope.names_gesture on the title and fields of the
    entry). Since 2026-12-09 (0.4.8 lot 21) it settles the gap too when a FIELD of the entry
    named Renvoi (or Session) carries the FULL id of the session the gap was noted for
    (entry_scope.names_session): the renvoi of a whole session settles every gap of that
    session — an id met by chance in the title or another field, or an 8-hex prefix, settles nothing.
    `since` is kept for the callers; settling no longer depends on the last entry.
    A JSON line that is not an object is ignored. A gap without a readable date stays open.
    """
    path = os.path.join(root, ".sealwiki", "manques.jsonl")
    if not os.path.isfile(path):
        return []
    entries = log_entries(log_path)
    gaps = []
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except (json.JSONDecodeError, ValueError):
                    continue
                if not isinstance(obj, dict):
                    continue
                ts_str = obj.get("ts")
                minute = None
                if ts_str is not None:
                    try:
                        ts = datetime.fromisoformat(ts_str)
                        ts = ts.astimezone().replace(tzinfo=None) if ts.tzinfo else ts
                        minute = ts.replace(second=0, microsecond=0)
                    except (ValueError, TypeError):
                        minute = None
                if minute is None:
                    gaps.append(obj)  # no date to settle against: the gap stays open
                    continue
                settled = False
                for entry_minute, text in entries:
                    if entry_minute >= minute and (
                            entry_scope.names_gesture(str(obj.get("geste", "")), text)
                            or entry_scope.names_session(obj.get("session"), text)):
                        settled = True
                        break
                if not settled:
                    gaps.append(obj)
    except OSError:
        return []
    return gaps


def check(project, session):
    root = r1_rules.project_root(project)
    if not root:
        return 3, ["pas de vault : " + project]

    import vault_locate
    log_path = os.path.join(vault_locate.resolve(project)[1], "log.md")
    since = last_entry_time(log_path)

    if session is not None:
        # 2026-12-09 (0.4.8 lot 21): an entry whose Renvoi/Session field carries the full id
        # of THIS session settles every gesture of this session dated at its minute or before
        # -- the renvoi of a whole session, never an id or a prefix met by chance.
        named_minutes = [minute for minute, text in log_entries(log_path)
                         if entry_scope.names_session(session, text)]
        entries = r1_guard.load_entries(session)
        gestes = r1_rules.missing_log(
            entries, r1_guard.exempt, landed=r1_guard.entry_landed,
            named_minutes=named_minutes
        )
    else:
        gestes = []

    gaps = open_gaps(root, since, log_path=log_path)
    manques = []
    autres = []
    for m in gaps:
        # 2026-12-09 (0.4.7): this closing knows which session it closes. Gaps noted for
        # ANOTHER session are listed as information and never block it (the home folder held
        # 102 gaps of one session and blocked every later closing from that folder); the
        # session's own gaps still block, and a gap that names no session stays its own.
        gap_session = m.get("session")
        if session is not None and isinstance(gap_session, str) and gap_session.strip() \
                and gap_session.strip() != session:
            autres.append(m)
        else:
            manques.append(m)

    lignes = []
    for g in gestes:
        # 2026-12-10 (lot 42): the full text settles, the display stays cut at 120 characters
        here = os.path.realpath(vault_locate.resolve(project)[1])
        places = {}
        for place, _kind, text in r1_guard.placed([g], project, entries):
            places.setdefault(os.path.realpath(place) if place else here, []).append(text)
        if set(places) <= {here}:
            lignes.append("GESTE SANS ENTRÉE : " + r1_rules.display_geste(g))
            continue
        for place, texts in places.items():  # one line per memory, with its own files only
            text = ("write: " if str(g).startswith("write: ") else "") + ", ".join(texts)
            lignes.append("GESTE SANS ENTRÉE : " + r1_rules.display_geste(text) + ("" if place == here else " -> --vault " + shlex.quote(place)))
    for m in manques:
        text = "MANQUE : " + r1_rules.display_geste(str(m.get("geste", m)))
        if m.get("ts"):
            text += " (" + str(m["ts"]) + ")"
        lignes.append(text)
    for m in autres:
        text = "AUTRE SESSION : " + r1_rules.display_geste(str(m.get("geste", m)))
        if m.get("ts"):
            text += " (" + str(m["ts"]) + ")"
        lignes.append(text)

    if not gestes and not manques:
        lignes.append(
            "CLÔTURE FAITE : aucun geste sans entrée, aucun manque"
        )
        return 0, lignes
    else:
        lignes.append(
            "CLÔTURE INCOMPLÈTE : "
            + str(len(gestes))
            + " geste(s) sans entrée, "
            + str(len(manques))
            + " manque(s)"
        )
        return 1, lignes


USAGE = "usage: close_check.py [--project DIR] [--session ID] | --notice | --autotest"


def _run_autotest():
    import tempfile
    import subprocess

    tmp = tempfile.mkdtemp()
    env = dict(os.environ)
    for k in list(env):
        if k.startswith("GIT_"):
            del env[k]
    env["SEALWIKI_SESSIONS"] = os.path.join(tmp, "sessions")
    env["SEALWIKI_HOME"] = os.path.join(tmp, "home")
    env["PYTHONPYCACHEPREFIX"] = os.path.join(tmp, "pycache")

    proj = os.path.join(tmp, "proj")
    vault = os.path.join(proj, "vault")
    # a real vault: since 2026-12-03 close --check also runs vault_check (pages, seals, index)
    import vault_new
    vault_new.create(proj, "demo", "2026-12-03")
    log_path = os.path.join(vault, "log.md")

    sessions_dir = os.path.join(tmp, "sessions", "2026-12-03")
    os.makedirs(sessions_dir, exist_ok=True)

    L1 = json.dumps({
        "ts": "2026-12-03T11:00:00+01:00",
        "cwd": proj,
        "event": "tool_before",
        "tool": "Bash",
        "id": "b1",
        "input": json.dumps({"command": "git push"}),
    })
    L2 = json.dumps({"event": "tool_after", "tool": "Bash", "id": "b1"})
    s1_path = os.path.join(sessions_dir, "s1.jsonl")

    manque_dir = os.path.join(proj, ".sealwiki")
    os.makedirs(manque_dir, exist_ok=True)
    manque_path = os.path.join(manque_dir, "manques.jsonl")
    M1 = json.dumps({
        "ts": "2026-12-03T12:00:00",
        "session": "s0",
        "geste": "git commit -m x",
    }) + "\n"

    def run(args):
        cmd = [sys.executable, "-I", __file__] + args
        r = subprocess.run(cmd, capture_output=True, text=True, env=env)
        return r.returncode, r.stdout, r.stderr

    results = []

    # Épreuve 1
    code, stdout, stderr = run(["--project", proj])
    lines = stdout.strip().split("\n") if stdout.strip() else []
    last_line = lines[-1] if lines else ""
    expected_cl = "CLÔTURE FAITE"
    ok = code == 0 and stdout.strip() != "" and last_line.startswith(expected_cl)
    results.append(
        f"PASS 1: attendu code=0 derniere=[{expected_cl}] obtenu code={code} lignes={lines}"
        if ok
        else f"FAIL 1: attendu code=0 derniere=[{expected_cl}] obtenu code={code} lignes={lines}"
    )

    # Épreuve 2
    with open(s1_path, "w", encoding="utf-8") as f:
        f.write(L1 + "\n" + L2 + "\n")
    code, stdout, stderr = run(["--project", proj, "--session", "s1"])
    lines = stdout.strip().split("\n") if stdout.strip() else []
    has_g = any(l.startswith("GESTE SANS ENTRÉE : ") and "git push" in l for l in lines)
    ok = code == 1 and stdout.strip() != "" and has_g
    results.append(
        f"PASS 2: attendu code=1 GESTE git push obtenu code={code} lignes={lines}"
        if ok
        else f"FAIL 2: attendu code=1 GESTE git push obtenu code={code} lignes={lines}"
    )

    # Épreuve 3
    code, stdout, stderr = run(["--project", proj])
    lines = stdout.strip().split("\n") if stdout.strip() else []
    has_g3 = any(l.startswith("GESTE SANS ENTRÉE : ") and "git push" in l for l in lines)
    ok = code == 1 and stdout.strip() != "" and has_g3
    results.append(
        f"PASS 3: attendu code=1 GESTE git push obtenu code={code} lignes={lines}"
        if ok
        else f"FAIL 3: attendu code=1 GESTE git push obtenu code={code} lignes={lines}"
    )

    # Épreuve 4a : retirer s1, ajouter manque
    os.remove(s1_path)
    with open(manque_path, "w", encoding="utf-8") as f:
        f.write(M1)
    code, stdout, stderr = run(["--project", proj])
    lines = stdout.strip().split("\n") if stdout.strip() else []
    has_m = "MANQUE : git commit -m x (2026-12-03T12:00:00)" in lines
    ok = code == 1 and stdout.strip() != "" and has_m
    results.append(
        f"PASS 4a: attendu code=1 MANQUE obtenu code={code} lignes={lines}"
        if ok
        else f"FAIL 4a: attendu code=1 MANQUE obtenu code={code} lignes={lines}"
    )

    # Épreuve 4b : modifier log.md pour rattraper (l'entrée nomme le geste du manque)
    subprocess.run([sys.executable, "-I", os.path.join(os.path.dirname(os.path.abspath(__file__)), "journal_add.py"),
                    "--vault", vault, "--title", "commit rattrapage", "--field", "Decision=b"],
                   capture_output=True, text=True, env=env)
    code, stdout, stderr = run(["--project", proj])
    lines = stdout.strip().split("\n") if stdout.strip() else []
    last_line = lines[-1] if lines else ""
    ok = code == 0 and stdout.strip() != "" and last_line.startswith(expected_cl)
    results.append(
        f"PASS 4b: attendu code=0 CLÔTURE FAITE obtenu code={code} lignes={lines}"
        if ok
        else f"FAIL 4b: attendu code=0 CLÔTURE FAITE obtenu code={code} lignes={lines}"
    )

    # Épreuve 5a : pas de vault
    vide = os.path.join(tmp, "vide")
    os.makedirs(vide, exist_ok=True)
    code, stdout, stderr = run(["--project", vide])
    ok = code == 3 and "pas de vault" in stderr
    results.append(
        f"PASS 5a: attendu code=3 obtenu code={code} stderr={stderr.strip()}"
        if ok
        else f"FAIL 5a: attendu code=3 obtenu code={code} stderr={stderr.strip()}"
    )

    # Épreuve 5b : argument inconnu
    code, stdout, stderr = run(["--foo"])
    ok = code == 2
    results.append(
        f"PASS 5b: attendu code=2 obtenu code={code}"
        if ok
        else f"FAIL 5b: attendu code=2 obtenu code={code}"
    )

    journal = os.path.join(os.path.dirname(os.path.abspath(__file__)), "journal_add.py")

    # Épreuve 6a (2026-12-08) : un manque "git push" reste ouvert après une entrée "note"
    now = datetime.now().replace(microsecond=0).isoformat()
    with open(manque_path, "w", encoding="utf-8") as f:
        f.write(json.dumps({"ts": now, "session": "s0", "geste": "git push"}) + "\n")
    subprocess.run([sys.executable, "-I", journal,
                    "--vault", vault, "--title", "note", "--field", "Decision=n"],
                   capture_output=True, text=True, env=env)
    code, stdout, stderr = run(["--project", proj])
    lines = stdout.strip().split("\n") if stdout.strip() else []
    has_m6 = any(l.startswith("MANQUE : git push") for l in lines)
    ok = code == 1 and stdout.strip() != "" and has_m6
    results.append(
        f"PASS 6a: attendu code=1 MANQUE git push obtenu code={code} lignes={lines}"
        if ok
        else f"FAIL 6a: attendu code=1 MANQUE git push obtenu code={code} lignes={lines}"
    )

    # Épreuve 6b : l'entrée "pushed to origin" nomme le geste et solde le manque
    subprocess.run([sys.executable, "-I", journal,
                    "--vault", vault, "--title", "pushed to origin", "--field", "Decision=git push done"],
                   capture_output=True, text=True, env=env)
    code, stdout, stderr = run(["--project", proj])
    lines = stdout.strip().split("\n") if stdout.strip() else []
    last_line = lines[-1] if lines else ""
    ok = code == 0 and stdout.strip() != "" and last_line.startswith(expected_cl)
    results.append(
        f"PASS 6b: attendu code=0 CLÔTURE FAITE obtenu code={code} lignes={lines}"
        if ok
        else f"FAIL 6b: attendu code=0 CLÔTURE FAITE obtenu code={code} lignes={lines}"
    )

    for r in results:
        print(r)

    if all(r.startswith("PASS") for r in results):
        return 0
    return 1


def _notice():
    print("NAME: close_check – clôture de session")
    print("READS: vault/log.md, sessions/*/*.jsonl, .sealwiki/manques.jsonl")
    print("WRITES: aucun")
    print("EXAMPLE: python close_check.py --project . --session s1")
    return 0


def main():
    args = sys.argv[1:]

    if "--autotest" in args:
        return _run_autotest()

    if "--notice" in args:
        return _notice()

    project = "."
    session = None
    i = 0
    while i < len(args):
        if args[i] == "--project" and i + 1 < len(args):
            project = args[i + 1]
            i += 2
        elif args[i] == "--session" and i + 1 < len(args):
            session = args[i + 1]
            i += 2
        else:
            print(USAGE, file=sys.stderr)
            return 2

    # 2026-12-03: the session OF this project, and the whole vault check (close_scope.py)
    import close_scope
    code, lignes = close_scope.strict_check(project, session)

    if code == 3:
        for l in lignes:
            print(l, file=sys.stderr)
    else:
        for l in lignes:
            print(l)

    return code


if __name__ == "__main__":
    if "--autotest" not in sys.argv:
        import i18n
        i18n.install()  # English unless the user or the system is French (0.3.0)
    sys.exit(main())
