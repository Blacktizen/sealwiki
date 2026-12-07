#!/usr/bin/env python3
"""close_check.py – vérifie la clôture d'une session."""

import os
import sys
import glob
import json
import re
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import r1_rules  # noqa: E402
import r1_guard  # noqa: E402
import session_log  # noqa: E402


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


def open_gaps(root, since, log_path=None):
    """Gaps noted after the last log entry. Entries are stamped to the minute: within the
    minute of the last entry, the log file's modification time decides (2026-12-04: a gap
    noted seconds after an entry of the same minute was taken as settled)."""
    path = os.path.join(root, ".sealwiki", "manques.jsonl")
    if not os.path.isfile(path):
        return []
    precise = None
    if log_path:
        try:
            precise = datetime.fromtimestamp(int(os.path.getmtime(log_path)))
        except OSError:
            precise = None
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
                ts_str = obj.get("ts")
                if ts_str is None:
                    continue
                try:
                    ts = datetime.fromisoformat(ts_str).replace(tzinfo=None)
                except (ValueError, TypeError):
                    continue
                minute = ts.replace(second=0, microsecond=0)
                if since is None or minute > since:
                    gaps.append(obj)
                elif minute == since and precise is not None and ts.replace(microsecond=0) >= precise:
                    gaps.append(obj)
    except OSError:
        return []
    return gaps


def check(project, session):
    root = r1_rules.project_root(project)
    if not root:
        return 3, ["pas de vault : " + project]

    if session is not None:
        entries = r1_guard.load_entries(session)
        gestes = r1_rules.missing_log(
            entries, r1_guard.exempt, landed=r1_guard.entry_landed
        )
    else:
        gestes = []

    import vault_locate
    log_path = os.path.join(vault_locate.resolve(project)[1], "log.md")
    since = last_entry_time(log_path)
    manques = open_gaps(root, since, log_path=log_path)

    lignes = []
    for g in gestes:
        lignes.append("GESTE SANS ENTRÉE : " + g)
    for m in manques:
        lignes.append(
            "MANQUE : " + m["geste"] + " (" + m["ts"] + ")"
        )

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

    # Épreuve 4b : modifier log.md pour rattraper
    subprocess.run([sys.executable, "-I", os.path.join(os.path.dirname(os.path.abspath(__file__)), "journal_add.py"),
                    "--vault", vault, "--title", "rattrapage", "--field", "Decision=b"],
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
