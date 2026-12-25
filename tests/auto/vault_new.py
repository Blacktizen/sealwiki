"""Self-tests of public/bin/vault_new.py: python3 tests/run.py vault_new"""
import tempfile
import shutil
import subprocess


def run_autotest():
    """Run the 6 acceptance tests and exit 0 or 1."""
    R = tempfile.mkdtemp()
    env_clean = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env_clean["SEALWIKI_HOME"] = os.path.join(R, "sealwiki-home")
    passed = 0
    total = 6
    try:
        # --- Test 1: templates structure and content ---
        t = templates("demo", "2026-09-26")
        cond1 = (
            len(t) == 12
            and "raw/.keep" in t
            and t["overview.md"].startswith("# demo - where we stand\nupdated: 2026-09-26\n")
            and "{" not in t["SCHEMA.md"]
            and chain_rules.verify(t["log.md"]) == (True, 1, None, "")
        )
        if cond1:
            print("PASS 1: expected=12 keys, no brace, sealed log ok; obtained=ok")
            passed += 1
        else:
            print("FAIL 1: expected=12 keys, no brace, sealed log ok; obtained=len="
                  + str(len(t)) + " raw_keep=" + str("raw/.keep" in t)
                  + " brace=" + str("{" in t["SCHEMA.md"])
                  + " verify=" + str(chain_rules.verify(t["log.md"])))

        # --- Test 2: create writes 12 files, correct structure ---
        R2 = os.path.join(R, "t2")
        os.makedirs(R2)
        try:
            res2 = create(R2, "demo", "2026-09-26")
            exp2_list = sorted(templates("demo", "2026-09-26"))
            schema_ok = os.path.isfile(os.path.join(R2, "vault", "SCHEMA.md"))
            keep_ok = os.path.isfile(os.path.join(R2, "vault", "05-reference", ".keep"))
            cond2 = (len(res2) == 12 and res2 == exp2_list and schema_ok and keep_ok)
            if cond2:
                print("PASS 2: expected=12 paths, SCHEMA.md and .keep exist; obtained=ok")
                passed += 1
            else:
                print("FAIL 2: expected=12 paths, SCHEMA.md and .keep exist; obtained=len="
                      + str(len(res2)) + " match=" + str(res2 == exp2_list)
                      + " schema=" + str(schema_ok) + " keep=" + str(keep_ok))
        except Exception as e:
            print("FAIL 2: expected=12 paths, SCHEMA.md and .keep exist; obtained=exception " + repr(e))

        # --- Test 3: non-empty vault is refused without modification ---
        R3 = os.path.join(R, "t3")
        vault3 = os.path.join(R3, "vault")
        os.makedirs(vault3)
        with open(os.path.join(vault3, "notes.md"), "w", encoding="utf-8") as f:
            f.write("mine\n")
        try:
            create(R3, "demo", "2026-09-26")
            raised = False
        except FileExistsError:
            raised = True
        listdir_ok = os.listdir(vault3) == ["notes.md"]
        with open(os.path.join(vault3, "notes.md"), "r", encoding="utf-8") as f:
            content_ok = f.read() == "mine\n"
        cond3 = raised and listdir_ok and content_ok
        if cond3:
            print("PASS 3: expected=FileExistsError, vault untouched; obtained=ok")
            passed += 1
        else:
            print("FAIL 3: expected=FileExistsError, vault untouched; obtained=raised="
                  + str(raised) + " listdir=" + str(os.listdir(vault3))
                  + " content_ok=" + str(content_ok))

        # --- Test 4: subprocess created then refused ---
        R4 = os.path.join(R, "t4")
        os.makedirs(R4)
        script = os.path.abspath(__file__)
        cmd4 = [sys.executable, script, "--root", R4, "--name", "demo", "--today", "2026-09-26"]
        p4a = subprocess.run(cmd4, capture_output=True, text=True, env=env_clean)
        vault4 = os.path.join(R4, "vault")
        exp4a_out = "CREATED the project memory in " + vault4 + "\n" + next_step(vault4) + "\n"
        cond4a = (p4a.returncode == 0 and p4a.stdout == exp4a_out)
        if cond4a:
            p4b = subprocess.run(cmd4, capture_output=True, text=True, env=env_clean)
            exp4b_out = "REFUSED " + vault4 + " is not empty: nothing written\n"
            cond4b = (p4b.returncode == 3 and p4b.stdout == exp4b_out)
            if cond4b:
                print("PASS 4: expected=code 0 CREATED then code 3 REFUSED; obtained=ok")
                passed += 1
            else:
                print("FAIL 4: expected=code 3, REFUSED; obtained=code="
                      + str(p4b.returncode) + " out=" + repr(p4b.stdout))
        else:
            print("FAIL 4: expected=code 0, CREATED; obtained=code="
                  + str(p4a.returncode) + " out=" + repr(p4a.stdout))

        # --- Test 5: notice, usage with no args, missing --name ---
        R5 = os.path.join(R, "t5")
        os.makedirs(R5)
        p5a = subprocess.run([sys.executable, script, "--notice"], capture_output=True, text=True, env=env_clean)
        cond5a = (p5a.returncode == 0 and p5a.stdout.startswith("NAME      vault_new.py"))
        p5b = subprocess.run([sys.executable, script], capture_output=True, text=True, env=env_clean)
        cond5b = (p5b.returncode == 2 and p5b.stdout == USAGE + "\n")
        p5c = subprocess.run([sys.executable, script, "--root", R5], capture_output=True, text=True, env=env_clean)
        cond5c = (p5c.returncode == 2)
        cond5 = cond5a and cond5b and cond5c
        if cond5:
            print("PASS 5: expected=notice 0, no-arg 2, missing-name 2; obtained=ok")
            passed += 1
        else:
            print("FAIL 5: expected=notice 0, no-arg 2, missing-name 2; obtained=notice_code="
                  + str(p5a.returncode) + " noarg_code=" + str(p5b.returncode)
                  + " noarg_out=" + repr(p5b.stdout) + " missing_code=" + str(p5c.returncode))

        # --- Test 6: empty name and name with a slash are refused, nothing written ---
        R6 = os.path.join(R, "t6")
        os.makedirs(R6)
        p6a = subprocess.run([sys.executable, script, "--root", R6, "--name", ""],
                             capture_output=True, text=True, env=env_clean)
        p6b = subprocess.run([sys.executable, script, "--root", R6, "--name", "a/b"],
                             capture_output=True, text=True, env=env_clean)
        cond6 = (p6a.returncode == 2 and "REFUS : nom invalide" in p6a.stderr
                 and p6b.returncode == 2 and "REFUS : nom invalide" in p6b.stderr
                 and os.listdir(R6) == [])
        if cond6:
            print("PASS 6: expected=code 2, REFUS : nom invalide en stderr, aucun dossier; obtained=ok")
            passed += 1
        else:
            print("FAIL 6: expected=code 2, REFUS : nom invalide en stderr, aucun dossier; obtained=empty_code="
                  + str(p6a.returncode) + " empty_stderr=" + repr(p6a.stderr)
                  + " slash_code=" + str(p6b.returncode) + " slash_stderr=" + repr(p6b.stderr)
                  + " listing=" + repr(os.listdir(R6)))
    finally:
        shutil.rmtree(R)

    if passed == total:
        sys.exit(0)
    else:
        sys.exit(1)


ENTRY = run_autotest
