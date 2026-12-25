"""Self-tests of public/bin/session_resume.py: python3 tests/run.py session_resume"""
import tempfile
import shutil
import subprocess


def run_autotest():
    bin_dir = os.path.dirname(os.path.abspath(__file__))
    script = os.path.abspath(__file__)
    base = tempfile.mkdtemp()
    results = []
    try:
        env = dict(os.environ)
        for key in list(env):
            if key.startswith("SEALWIKI_") or key.startswith("GIT_") or key == "CLAUDECODE":
                del env[key]
        env["HOME"] = os.path.join(base, "home")
        env["SEALWIKI_HOME"] = os.path.join(env["HOME"], ".sealwiki")
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        os.makedirs(env["HOME"], exist_ok=True)

        proj = os.path.join(base, "proj")
        vault = os.path.join(proj, "vault")
        subprocess.run(
            [sys.executable, os.path.join(bin_dir, "vault_new.py"),
             "--root", proj, "--name", "demo", "--today", "2026-11-14"],
            check=True, capture_output=True, env=env, timeout=30)
        subprocess.run(
            [sys.executable, os.path.join(bin_dir, "journal_add.py"),
             "--vault", vault, "--title", "Picked sqlite",
             "--field", "Decision=Picked sqlite",
             "--field", "Why=one file, no server"],
            check=True, capture_output=True, env=env, timeout=30)
        sansvault = os.path.join(base, "sansvault")
        os.makedirs(sansvault, exist_ok=True)

        def hook_run(payload_text, cwd, part=None):
            args = [sys.executable, script]
            if part is not None:
                args += ["--part", str(part)]
            return subprocess.run(
                args, input=payload_text, cwd=cwd, env=env,
                capture_output=True, text=True, timeout=30)

        def context_of(r):
            try:
                obj = json.loads(r.stdout)
                specific = obj.get("hookSpecificOutput")
                if not isinstance(specific, dict):
                    return None
                return specific.get("additionalContext")
            except ValueError:
                return None

        def parts_concat(payload_text, cwd):
            """Run --part 1..3, return (all rc 0, concatenated contexts)."""
            concat = ""
            ok = True
            for p in range(1, PARTS + 1):
                r = hook_run(payload_text, cwd, p)
                if r.returncode != 0:
                    ok = False
                c = context_of(r)
                if c:
                    concat += c
            return ok, concat

        # Test 1: vault folder -> hook JSON with the sealed title in additionalContext.
        r1 = hook_run(json.dumps({"hook_event_name": "SessionStart", "cwd": proj}), proj)
        ok1 = r1.returncode == 0
        context1 = ""
        if ok1:
            try:
                obj = json.loads(r1.stdout)
                specific = obj.get("hookSpecificOutput")
                ok1 = (isinstance(specific, dict)
                       and specific.get("hookEventName") == "SessionStart")
                context1 = specific.get("additionalContext", "") if isinstance(specific, dict) else ""
                ok1 = ok1 and "Picked sqlite" in context1 and "# Resume:" in context1
            except ValueError:
                ok1 = False
        results.append(("1 vault folder: resume injected with the sealed title", ok1,
                        "rc=%d len=%d" % (r1.returncode, len(context1))))

        # Test 2: no vault, broken JSON, missing cwd -> exit 0, empty stdout.
        r2a = hook_run(json.dumps({"hook_event_name": "SessionStart", "cwd": sansvault}), sansvault)
        r2b = hook_run("{not json", proj)
        r2c = hook_run(json.dumps({"hook_event_name": "SessionStart"}), proj)
        ok2 = (r2a.returncode == 0 and r2a.stdout == ""
               and r2b.returncode == 0 and r2b.stdout == ""
               and r2c.returncode == 0 and r2c.stdout == "")
        results.append(("2 no vault, broken JSON, missing cwd: exit 0, empty stdout", ok2,
                        "rc=%d/%d/%d out=%r/%r/%r" % (
                            r2a.returncode, r2b.returncode, r2c.returncode,
                            r2a.stdout[:40], r2b.stdout[:40], r2c.stdout[:40])))

        # Test 3: a resume past the cap -> carrier lines and the last entry
        # kept, the tail of the overview omitted, pointers, cap respected
        # across the three parts.
        long_line = "OVERVIEWLONGMARK " + ("filler word " * 230)
        with open(os.path.join(vault, "overview.md"), "w", encoding="utf-8") as fh:
            fh.write("# demo - long overview\n")
            for i in range(20):
                fh.write("overview line %d %s\n" % (i, long_line))
        ok3, context3 = parts_concat(
            json.dumps({"hook_event_name": "SessionStart", "cwd": proj}), proj)
        ok3 = (ok3
               and FULL_HANDOFF_LINE in context3
               and "vault/overview.md" in context3
               and "Never edit an old log entry" in context3
               and "Picked sqlite" in context3
               and "overview line 19" not in context3
               and len(context3) < RESUME_LIMIT + PARTS * 20)
        results.append(("3 past the cap: carrier lines and last entry kept, "
                        "overview tail omitted, pointers, under %d across the parts"
                        % (RESUME_LIMIT + PARTS * 20), ok3,
                        "len=%d" % len(context3)))

        # Test 4: --notice exits 0 with the notice.
        r4 = subprocess.run([sys.executable, script, "--notice"],
                            capture_output=True, text=True, env=env, timeout=30)
        ok4 = r4.returncode == 0 and r4.stdout.startswith("NAME      session_resume.py")
        results.append(("4 --notice exits 0 with the notice", ok4,
                        "rc=%d" % r4.returncode))

        # Test 5: a big resume (long journal entries) -> the carrier lines,
        # the last entry and the convention entry are present, the omitted
        # entries get a log pointer.
        subprocess.run(
            [sys.executable, os.path.join(bin_dir, "journal_add.py"),
             "--vault", vault, "--title", "Conventions demo",
             "--field", "Decision=annotations and 'Kata: <slug>' docstrings",
             "--field", "Why=durable project conventions, kept in every resume"],
            check=True, capture_output=True, env=env, timeout=30)
        for n in range(6):
            subprocess.run(
                [sys.executable, os.path.join(bin_dir, "journal_add.py"),
                 "--vault", vault, "--title", "long decision %d" % n,
                 "--field", "Decision=long decision %d sealed" % n,
                 "--field", "Why=" + ("filler text " * 630)],
                check=True, capture_output=True, env=env, timeout=30)
        subprocess.run(
            [sys.executable, os.path.join(bin_dir, "journal_add.py"),
             "--vault", vault, "--title", "LastDecision",
             "--field", "Decision=last decision sealed",
             "--field", "Why=kept in the capped resume"],
            check=True, capture_output=True, env=env, timeout=30)
        ok5, context5 = parts_concat(
            json.dumps({"hook_event_name": "SessionStart", "cwd": proj}), proj)
        ok5 = (ok5
               and "Never edit an old log entry" in context5
               and "LastDecision" in context5
               and "Conventions demo" in context5
               and "Kata: <slug>" in context5  # whole, not its title only
               and "vault/log.md" in context5
               and FULL_HANDOFF_LINE in context5
               and len(context5) < RESUME_LIMIT + PARTS * 20)
        results.append(("5 big resume: carrier lines, last entry and convention "
                        "entry present, log pointer for omitted entries, "
                        "under %d across the parts" % (RESUME_LIMIT + PARTS * 20), ok5,
                        "len=%d" % len(context5)))

        # Test 5b: little room -> the last entry and the convention entry whole, the long ones by their title.
        lines = ["# t", "Log: ok", "## Recent decisions", "### Conventions demo", "Decision: KEEPKATA"]
        for n in range(4):
            lines += ["### long %d" % n, "Decision: " + "x " * 400]
        cut = _fallback_resume(lines + ["### Last", "Decision: LASTONE"], 1000)
        ok5b = "KEEPKATA" in cut and "LASTONE" in cut and "x x" in cut
        results.append(("5b the conventions come before the newest long entries", ok5b, cut[-300:]))

        # Test 6: big vault fixture -> parts 1 and 2 non empty, each under
        # 10000 characters, the five witnesses present in the concatenation.
        proj2 = os.path.join(base, "proj2")
        vault2 = os.path.join(proj2, "vault")
        subprocess.run(
            [sys.executable, os.path.join(bin_dir, "vault_new.py"),
             "--root", proj2, "--name", "gros", "--today", "2026-12-03"],
            check=True, capture_output=True, env=env, timeout=30)
        for i in range(1, 6):
            subprocess.run(
                [sys.executable, os.path.join(bin_dir, "journal_add.py"),
                 "--vault", vault2, "--title", "e%d" % i,
                 "--field", "Décision=temoin%d " % i + ("mot%d " % i) * 600],
                check=True, capture_output=True, env=env, timeout=30)
        payload2 = json.dumps({"hook_event_name": "SessionStart", "cwd": proj2})
        r6a = hook_run(payload2, proj2, 1)
        r6b = hook_run(payload2, proj2, 2)
        c6a = context_of(r6a) or ""
        c6b = context_of(r6b) or ""
        ok6 = (r6a.returncode == 0 and r6b.returncode == 0
               and c6a != "" and c6b != ""
               and len(c6a) <= 10000 and len(c6b) <= 10000
               and all("temoin%d" % i in c6a + c6b for i in range(1, 6)))
        results.append(("6 big vault: parts 1 and 2 non empty, each under 10000, "
                        "the 5 witnesses in the concatenation", ok6,
                        "rc=%d/%d len=%d/%d" % (
                            r6a.returncode, r6b.returncode, len(c6a), len(c6b))))

        # Test 7: a brand new vault -> part 2 prints nothing.
        proj3 = os.path.join(base, "proj3")
        vault3 = os.path.join(proj3, "vault")
        subprocess.run(
            [sys.executable, os.path.join(bin_dir, "vault_new.py"),
             "--root", proj3, "--name", "neuf", "--today", "2026-12-03"],
            check=True, capture_output=True, env=env, timeout=30)
        payload3 = json.dumps({"hook_event_name": "SessionStart", "cwd": proj3})
        r7 = hook_run(payload3, proj3, 2)
        ok7 = r7.returncode == 0 and r7.stdout == ""
        results.append(("7 new vault: part 2 prints nothing", ok7,
                        "rc=%d out=%r" % (r7.returncode, r7.stdout[:40])))

        # Test 8: broken chain -> part 1 carries REPRISE BLOQUÉE, part 2 nothing.
        log_path = os.path.join(vault3, "log.md")
        with open(log_path, "r", encoding="utf-8") as fh:
            log_text = fh.read()
        with open(log_path, "w", encoding="utf-8") as fh:
            fh.write(log_text.replace("vault created by vault_new.py",
                                      "vault created by hand"))
        r8a = hook_run(payload3, proj3, 1)
        r8b = hook_run(payload3, proj3, 2)
        c8 = context_of(r8a) or ""
        ok8 = (r8a.returncode == 0 and "REPRISE BLOQUÉE" in c8
               and r8b.returncode == 0 and r8b.stdout == "")
        results.append(("8 broken chain: part 1 carries REPRISE BLOQUÉE, "
                        "part 2 prints nothing", ok8,
                        "rc=%d/%d out=%r" % (
                            r8a.returncode, r8b.returncode, r8b.stdout[:40])))

        # Test 9: no --part prints the same output as --part 1.
        payload1 = json.dumps({"hook_event_name": "SessionStart", "cwd": proj})
        r9a = hook_run(payload1, proj)
        r9b = hook_run(payload1, proj, 1)
        ok9 = (r9a.returncode == 0 and r9b.returncode == 0
               and r9a.stdout != "" and r9a.stdout == r9b.stdout)
        results.append(("9 without --part: output equal to --part 1", ok9,
                        "rc=%d/%d equal=%s len=%d" % (
                            r9a.returncode, r9b.returncode,
                            r9a.stdout == r9b.stdout, len(r9a.stdout))))

        # Test 10: parts() on a 25000-character text made of 100-character
        # lines -> 3 chunks, none above PART_LIMIT.
        code = ("import sys, json; sys.path.insert(0, %r); import session_resume; "
                "text = ('x' * 99 + '\\n') * 250; "
                "print(json.dumps([len(c) for c in session_resume.parts(text)]))"
                % bin_dir)
        r10 = subprocess.run([sys.executable, "-I", "-c", code],
                             capture_output=True, text=True, env=env, timeout=30)
        lengths = []
        try:
            lengths = json.loads(r10.stdout)
        except ValueError:
            pass
        ok10 = (r10.returncode == 0 and len(lengths) == 3
                and all(n <= PART_LIMIT for n in lengths))
        results.append(("10 parts() on 25000 chars in 100-char lines: 3 chunks, "
                        "none above %d" % PART_LIMIT, ok10,
                        "rc=%d lengths=%r" % (r10.returncode, lengths)))
    finally:
        shutil.rmtree(base, ignore_errors=True)

    all_pass = True
    for desc, passed, detail in results:
        if passed:
            print("PASS " + desc)
        else:
            print("FAIL " + desc + " | " + detail)
            all_pass = False
    print("AUTOTEST %d/10" % (10 if all_pass else sum(1 for _d, p, _x in results if p)))
    return 0 if all_pass else 1


ENTRY = run_autotest
