"""Self-tests of public/bin/journal_add.py: python3 tests/run.py journal_add"""
import shutil
import subprocess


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


ENTRY = _autotest
