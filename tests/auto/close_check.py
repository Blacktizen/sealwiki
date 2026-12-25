"""Self-tests of public/bin/close_check.py: python3 tests/run.py close_check"""
import glob
import session_log  # noqa: E402


def latest_session():
    root = session_log.sessions_root()
    pattern = os.path.join(root, "*", "*.jsonl")
    files = glob.glob(pattern)
    if not files:
        return None
    best = max(files, key=os.path.getmtime)
    return os.path.splitext(os.path.basename(best))[0]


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


ENTRY = _run_autotest
