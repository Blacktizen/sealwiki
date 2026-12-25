"""Self-tests of public/bin/resume_cmd.py: python3 tests/run.py resume_cmd"""
import subprocess
import tempfile
import shutil


def _run_autotest():
    import tempfile as _temp
    os.environ.setdefault("SEALWIKI_HOME", os.path.join(_temp.mkdtemp(), "home"))  # never the real one
    bin_dir = os.path.dirname(os.path.abspath(__file__))
    tmp_dir = tempfile.mkdtemp()
    try:
        proj_dir = os.path.join(tmp_dir, "PROJ")
        vault_dir = os.path.join(proj_dir, "vault")
        script_path = os.path.abspath(__file__)

        subprocess.run(
            [sys.executable, os.path.join(bin_dir, "vault_new.py"),
             "--root", proj_dir, "--name", "demo", "--today", "2026-01-05"],
            check=True, capture_output=True)
        subprocess.run(
            [sys.executable, os.path.join(bin_dir, "journal_add.py"),
             "--vault", vault_dir, "--title", "Picked sqlite",
             "--field", "Decision=Picked sqlite",
             "--field", "Why=one file, no server"],
            check=True, capture_output=True)
        subprocess.run(
            [sys.executable, os.path.join(bin_dir, "journal_add.py"),
             "--vault", vault_dir, "--title", "Dropped the cache",
             "--field", "Decision=Dropped the cache",
             "--field", "Why=stale reads seen twice"],
            check=True, capture_output=True)

        with open(os.path.join(vault_dir, "todo.md"), "a", encoding="utf-8") as f:
            f.write("- [ ] (me) Write the parser tests\n")
            f.write("- [x] (me) Pick a license\n")

        all_pass = True

        # Test 1
        res = subprocess.run(
            [sys.executable, script_path, "--vault", vault_dir],
            capture_output=True, text=True)
        out1 = res.stdout
        code1 = res.returncode
        t1_ok = (
            out1 != ""
            and code1 == 0
            and "Write the parser tests" in out1
            and "Picked sqlite" in out1
            and "Dropped the cache" in out1
            and "stale reads seen twice" in out1
            and "sealed, 3 entries" in out1
            and "# Resume: demo" in out1
            and "- overview.md" in out1
            and "Pick a license" not in out1
        )
        if not t1_ok:
            all_pass = False
        print(
            ("PASS" if t1_ok else "FAIL")
            + " 1: expected code 0, all markers present, 'Pick a license' absent;"
            " got code " + str(code1)
            + (", EMPTY OUTPUT" if out1 == "" else "")
        )

        # Test 2
        res = subprocess.run(
            [sys.executable, script_path, "--vault", vault_dir,
             "--entries", "1"],
            capture_output=True, text=True)
        out2 = res.stdout
        code2 = res.returncode
        # 2026-12-10 (lot 38): the resume now lists every entry's title; the window
        # assertion below concerns Recent decisions only -- check the text before
        # the titles section.
        before_titles2 = out2.split("## All decisions")[0]
        t2_ok = (
            out2 != ""
            and code2 == 0
            and "Dropped the cache" in out2
            and "Picked sqlite" not in before_titles2
        )
        if not t2_ok:
            all_pass = False
        print(
            ("PASS" if t2_ok else "FAIL")
            + " 2: expected 'Dropped the cache' present, 'Picked sqlite' absent from Recent decisions;"
            " got code " + str(code2)
            + (", EMPTY OUTPUT" if out2 == "" else "")
        )

        # Test 3
        log_path = os.path.join(vault_dir, "log.md")
        with open(log_path, "r", encoding="utf-8") as f:
            log_content = f.read()
        modified = log_content.replace("Picked sqlite", "Picked postgres", 1)
        with open(log_path, "w", encoding="utf-8") as f:
            f.write(modified)
        res = subprocess.run(
            [sys.executable, script_path, "--vault", vault_dir],
            capture_output=True, text=True)
        out3 = res.stdout
        code3 = res.returncode
        t3_ok = (
            out3 != ""
            and code3 == 4
            and "LOG CHAIN BROKEN" in out3
        )
        if not t3_ok:
            all_pass = False
        print(
            ("PASS" if t3_ok else "FAIL")
            + " 3: expected code 4 and 'LOG CHAIN BROKEN';"
            " got code " + str(code3)
            + (", EMPTY OUTPUT" if out3 == "" else "")
        )

        # Test 4
        bad_vault = os.path.join(tmp_dir, "DOES_NOT_EXIST")
        res = subprocess.run(
            [sys.executable, script_path, "--vault", bad_vault],
            capture_output=True, text=True)
        t4a_ok = res.returncode == 3 and "NO VAULT" in res.stdout

        res = subprocess.run(
            [sys.executable, script_path, "--bogus"],
            capture_output=True, text=True)
        t4b_ok = res.returncode == 2

        res = subprocess.run(
            [sys.executable, script_path, "--entries", "0"],
            capture_output=True, text=True)
        t4c_ok = res.returncode == 2

        t4_ok = t4a_ok and t4b_ok and t4c_ok
        if not t4_ok:
            all_pass = False
        print(
            ("PASS" if t4_ok else "FAIL")
            + " 4: expected codes 3, 2, 2;"
            + " got " + str(t4a_ok) + ", " + str(t4b_ok)
            + ", " + str(t4c_ok)
        )

        # Test 5: an entry whose title holds "convention" is carried whole,
        # before the recent ones, even with --entries 1. The log is restored
        # first: test 3 broke its chain on purpose.
        with open(log_path, "w", encoding="utf-8") as f:
            f.write(log_content)
        subprocess.run(
            [sys.executable, os.path.join(bin_dir, "journal_add.py"),
             "--vault", vault_dir, "--title", "Conventions session 2",
             "--field", "Decision=annotations and 'Kata: <slug>' docstrings",
             "--field", "Why=durable project conventions, kept in every resume"],
            check=True, capture_output=True)
        subprocess.run(
            [sys.executable, os.path.join(bin_dir, "journal_add.py"),
             "--vault", vault_dir, "--title", "Final decision",
             "--field", "Decision=Final decision",
             "--field", "Why=the only entry the recent window keeps"],
            check=True, capture_output=True)
        res = subprocess.run(
            [sys.executable, script_path, "--vault", vault_dir,
             "--entries", "1"],
            capture_output=True, text=True)
        out5 = res.stdout
        code5 = res.returncode
        t5_ok = (
            out5 != ""
            and code5 == 0
            and "Conventions session 2" in out5
            and "annotations and 'Kata: <slug>' docstrings" in out5
            and "Final decision" in out5
            and "Dropped the cache" not in out5.split("## All decisions")[0]
            and out5.find("Conventions session 2") < out5.find("Final decision")
        )
        if not t5_ok:
            all_pass = False
        print(
            ("PASS" if t5_ok else "FAIL")
            + " 5: expected the convention entry carried whole before the recent"
            " one with --entries 1; got code " + str(code5)
            + (", EMPTY OUTPUT" if out5 == "" else "")
        )

        if all_pass:
            print("AUTOTEST 5/5")
        return 0 if all_pass else 1
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


ENTRY = _run_autotest
