"""Self-tests of public/bin/r1_guard.py: python3 tests/run.py r1_guard"""
import tempfile
import shutil


LOG = "python3 public/bin/journal_add.py --vault /w/vault --title t --field Decision=d"


def autotest():
    base = tempfile.mkdtemp()
    os.environ["SEALWIKI_SESSIONS"] = os.path.join(base, "sessions")
    os.environ["SEALWIKI_ANCHORS"] = os.path.join(base, "anchors")
    # No git environment variable may leak into the autotest's git subprocesses
    # or into the tool re-runs: they must measure the product, not the caller's git state.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    # Hook mode reads the switch from SEALWIKI_HOME/preferences.json: pin it to a
    # temporary active home so the tests measure the product, not the machine's settings.
    home_dir = os.path.join(base, "home")
    os.makedirs(home_dir, exist_ok=True)
    with open(os.path.join(home_dir, "preferences.json"), "w", encoding="utf-8") as handle:
        handle.write(json.dumps({"switch": {"enabled": True, "mode": "active"}}))
    env["SEALWIKI_HOME"] = home_dir
    results = []

    try:
        repo = os.path.join(base, "repo")
        os.makedirs(os.path.join(repo, "vault"))
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True, env=env)
        subprocess.run(["git", "config", "user.email", "t@t"], cwd=repo, check=True, env=env)
        subprocess.run(["git", "config", "user.name", "t"], cwd=repo, check=True, env=env)

        s1_ok = True
        try:
            # The push runs in the repo (a folder with a vault): the hook mode only
            # blocks where a vault exists.
            session_log.append("s1", before("b1", "git push", repo))
            session_log.append("s1", after("b1"))
        except Exception:
            s1_ok = False

        # Test 1
        if not s1_ok:
            results.append(("FAIL", "test1 exempt trace/trace+push", "s1 log missing"))
        else:
            with open(os.path.join(repo, "vault", "log.md"), "w") as handle:
                handle.write("x\n")
            subprocess.run(["git", "add", "vault/log.md"], cwd=repo, check=True, env=env)
            subprocess.run(["git", "commit", "-q", "-m", "trace"], cwd=repo, check=True, env=env)
            r1 = exempt("git commit -m trace", before("a1", "git commit -m trace", repo))
            r2 = exempt("git commit -m trace && git push", before("a2", "git commit -m trace && git push", repo))
            if r1 is True and r2 is False:
                results.append(("PASS", "test1 exempt trace=True trace+push=False", "True/False"))
            else:
                results.append(("FAIL", "test1 exempt trace=True trace+push=False", "got " + str(r1) + "/" + str(r2)))

        # Test 2
        if not s1_ok:
            results.append(("FAIL", "test2 exempt code=False", "s1 log missing"))
        else:
            with open(os.path.join(repo, "code.py"), "w") as handle:
                handle.write("y\n")
            subprocess.run(["git", "add", "code.py"], cwd=repo, check=True, env=env)
            subprocess.run(["git", "commit", "-q", "-m", "code"], cwd=repo, check=True, env=env)
            r3 = exempt("git commit -m code", before("a3", "git commit -m code", repo))
            if r3 is False:
                results.append(("PASS", "test2 exempt code=False", "False"))
            else:
                results.append(("FAIL", "test2 exempt code=False", "got " + str(r3)))

        # Test 3
        if not s1_ok:
            results.append(("FAIL", "test3 hook block + r1-missing.log", "s1 log missing"))
        else:
            payload_a = json.dumps({"session_id": "s1"})
            proc_a = subprocess.run([sys.executable, __file__], input=payload_a, capture_output=True, text=True, env=env)
            payload_b = json.dumps({"session_id": "s1", "stop_hook_active": True})
            proc_b = subprocess.run([sys.executable, __file__], input=payload_b, capture_output=True, text=True, env=env)
            miss_log_path = os.path.join(base, "sessions", "r1-missing.log")
            line_count = 0
            if os.path.exists(miss_log_path):
                with open(miss_log_path) as handle:
                    line_count = len(handle.readlines())
            ok_a = proc_a.returncode == 0 and '"decision": "block"' in proc_a.stdout and "R1 MISSING: 1 gesture(s)" in proc_a.stdout
            ok_b = proc_b.returncode == 0 and proc_b.stdout == "" and line_count == 1
            if ok_a and ok_b:
                results.append(("PASS", "test3 hook block + r1-missing.log 1 line", "0/block/0//1"))
            else:
                results.append(("FAIL", "test3 hook block + r1-missing.log 1 line",
                                "a:" + str(proc_a.returncode) + " b:" + str(proc_b.returncode) + " lines:" + str(line_count)))

        # Test 4
        if not s1_ok:
            results.append(("FAIL", "test4 session 6 then 0 then hook empty", "s1 log missing"))
        else:
            proc_4a = subprocess.run([sys.executable, __file__, "--session", "s1"], capture_output=True, text=True, env=env)
            ok_4a = proc_4a.returncode == 6 and "R1 MISSING: 1" in proc_4a.stdout

            # Create a valid vault with a proper log.md for the real journal_add.py call
            valid_vault = os.path.join(base, "valid_vault")
            os.makedirs(os.path.join(valid_vault, "vault"))
            # Write a genesis entry to log.md so journal_add.py can append to it
            genesis_entry = chain_rules.render(chain_rules.GENESIS, "2026-09-26 00:00", "setup", [("Decision", "created")])
            with open(os.path.join(valid_vault, "vault", "log.md"), "w") as handle:
                handle.write("# Log\n\n" + genesis_entry)

            # Run REAL journal_add.py to the valid vault and capture its output
            journal_add_path = os.path.join(os.path.dirname(__file__), "journal_add.py")
            proc_journal = subprocess.run(
                [sys.executable, journal_add_path, "--vault", os.path.join(valid_vault, "vault"), "--title", "push t1", "--field", "Decision=d"],
                capture_output=True, text=True, env=env
            )
            journal_output = proc_journal.stdout.strip()

            session_log.append("s1", before("b2", "python3 " + journal_add_path + " --vault " + os.path.join(valid_vault, "vault") + " --title \"push t1\" --field Decision=d", base))
            session_log.append("s1", after("b2", journal_output))

            # noted in the memory of another project: still claimed (one memory per project, 2026-12-24)
            proc_4w = subprocess.run([sys.executable, __file__, "--session", "s1"], capture_output=True, text=True, env=env)
            own = os.path.join(base, "repo", "vault")
            kept = open(os.path.join(own, "log.md")).read() if os.path.isfile(os.path.join(own, "log.md")) else None
            with open(os.path.join(own, "log.md"), "w") as handle:
                handle.write("# Log\n\n" + genesis_entry)
            subprocess.run([sys.executable, journal_add_path, "--vault", own, "--title", "push t1", "--field", "Decision=git push"], capture_output=True, text=True, env=env)
            session_log.append("s1", before("b3", "python3 " + journal_add_path + " --vault " + own + " --title \"push t1\" --field \"Decision=git push\"", base))
            session_log.append("s1", after("b3", journal_output))
            proc_4b = subprocess.run([sys.executable, __file__, "--session", "s1"], capture_output=True, text=True, env=env)
            ok_4b = proc_4w.returncode == 6 and proc_4b.returncode == 0 and "R1 OK s1" in proc_4b.stdout
            proc_4c = subprocess.run([sys.executable, __file__], input=json.dumps({"session_id": "s1"}), capture_output=True, text=True, env=env)
            ok_4c = proc_4c.returncode == 0 and proc_4c.stdout == ""
            if kept is not None:
                with open(os.path.join(own, "log.md"), "w") as handle:
                    handle.write(kept)
            if ok_4a and ok_4b and ok_4c:
                results.append(("PASS", "test4 session 6->0 hook empty", "6/0/empty"))
            else:
                results.append(("FAIL", "test4 session 6->0 hook empty",
                                "4a:" + str(proc_4a.returncode) + " 4b:" + str(proc_4b.returncode) + " 4c:" + str(proc_4c.returncode)))

        # Test 5
        if not s1_ok:
            results.append(("FAIL", "test5 notice/bogus/bad-json", "s1 log missing"))
        else:
            proc_5a = subprocess.run([sys.executable, __file__, "--notice"], capture_output=True, text=True, env=env)
            ok_5a = proc_5a.returncode == 0 and proc_5a.stdout.startswith("NAME      r1_guard.py")
            proc_5b = subprocess.run([sys.executable, __file__, "--bogus"], capture_output=True, text=True, env=env)
            ok_5b = proc_5b.returncode == 2 and "usage: r1_guard.py" in proc_5b.stdout
            proc_5c = subprocess.run([sys.executable, __file__], input="not json", capture_output=True, text=True, env=env)
            ok_5c = proc_5c.returncode == 1 and "block" in proc_5c.stdout and "R1 GUARD DOWN: " in proc_5c.stderr
            if ok_5a and ok_5b and ok_5c:
                results.append(("PASS", "test5 notice/bogus/bad-json", "0/2/1"))
            else:
                results.append(("FAIL", "test5 notice/bogus/bad-json",
                                "5a:" + str(proc_5a.returncode) + " 5b:" + str(proc_5b.returncode) + " 5c:" + str(proc_5c.returncode)))

        # Test 6: entry_landed with explicit true/false scenarios
        # Create a vault with a genesis entry and a sealed entry
        test_vault = os.path.join(base, "test_vault")
        os.makedirs(os.path.join(test_vault, "vault"))
        genesis_entry = chain_rules.render(chain_rules.GENESIS, "2026-09-26 00:00", "setup", [("Decision", "created")])
        entry1 = chain_rules.render(chain_rules.entry_hash(chain_rules.GENESIS, genesis_entry.split("<!--")[0]), "2026-09-26 10:00", "my title", [("Decision", "d")])
        with open(os.path.join(test_vault, "vault", "log.md"), "w") as handle:
            handle.write("# Log\n\n" + genesis_entry + "\n" + entry1)

        # entry_landed should return True for matching title and time
        # log.md headers are local wall-clock minutes, so the test instants are
        # local too; an explicit offset made the test depend on the machine time zone.
        test_entry = {"ts": "2026-09-26T09:59:00", "cwd": base}
        test_command = "python3 journal_add.py --vault " + os.path.join(test_vault, "vault") + " --title \"my title\" --field Decision=d"
        r6a = entry_landed(test_command, test_entry, "2026-09-26T09:59:00")

        # entry_landed should return False for non-matching title
        test_command2 = "python3 journal_add.py --vault " + os.path.join(test_vault, "vault") + " --title \"other title\" --field Decision=d"
        r6b = entry_landed(test_command2, test_entry, "2026-09-26T09:59:00")

        # entry_landed should return False for time before gesture
        test_entry3 = {"ts": "2026-09-26T10:01:00", "cwd": base}
        r6c = entry_landed(test_command, test_entry3, "2026-09-26T10:01:00")

        if r6a is True and r6b is False and r6c is False:
            results.append(("PASS", "test6 entry_landed true/false/false", "True/False/False"))
        else:
            results.append(("FAIL", "test6 entry_landed true/false/false", "got " + str(r6a) + "/" + str(r6b) + "/" + str(r6c)))

        # Test 7: git global options in exempt (commit gesture recognition)
        # Wait to ensure previous commits are outside the 5-second time window
        import time
        time.sleep(6)
        # These should be recognized as commit gestures (exempt checks trace_only)
        with open(os.path.join(repo, "vault", "log.md"), "w") as handle:
            handle.write("y\n")
        subprocess.run(["git", "add", "vault/log.md"], cwd=repo, check=True, env=env)
        subprocess.run(["git", "commit", "-q", "-m", "trace2"], cwd=repo, check=True, env=env)

        r7a = exempt("git -c commit.gpgsign=false commit -m trace", before("a7a", "git -c commit.gpgsign=false commit -m trace", repo))
        r7b = exempt("git --no-pager commit -m trace", before("a7b", "git --no-pager commit -m trace", repo))
        # This should NOT be a commit gesture
        r7c = exempt("git -c k=v status", before("a7c", "git -c k=v status", repo))

        if r7a is True and r7b is True and r7c is False:
            results.append(("PASS", "test7 exempt git globals", "True/True/False"))
        else:
            results.append(("FAIL", "test7 exempt git globals", "got " + str(r7a) + "/" + str(r7b) + "/" + str(r7c)))

        # Test 8: has_vault / project_root climb to the parent folders
        t8 = tempfile.mkdtemp()
        try:
            clean = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
            proj8 = os.path.join(t8, "proj")
            deep8 = os.path.join(proj8, "a", "b")
            os.makedirs(os.path.join(proj8, "vault"))
            os.makedirs(deep8)
            subprocess.run(["git", "init", "-q"], cwd=proj8, check=True, env=clean)
            solo8 = os.path.join(t8, "solo")
            vault8 = os.path.join(solo8, "wiki")
            os.makedirs(vault8)
            for name in ("SCHEMA.md", "log.md"):
                with open(os.path.join(vault8, name), "w") as handle:
                    handle.write("x\n")
            got8 = [has_vault(deep8), project_root(deep8) == proj8, project_root(vault8) == solo8, has_vault(os.path.join(t8, "nowhere"))]
            exp8 = [True, True, True, False]
            if got8 == exp8:
                results.append(("PASS", "test8 has_vault climbs to parents", repr(got8)))
            else:
                results.append(("FAIL", "test8 has_vault climbs to parents", "expected " + repr(exp8) + " got " + repr(got8)))
        finally:
            shutil.rmtree(t8, ignore_errors=True)

        # Test 9: Edit/Write are gestures, one single "write:" gesture
        t9 = tempfile.mkdtemp()
        try:
            proj9 = os.path.join(t9, "proj")
            os.makedirs(os.path.join(proj9, "vault"))

            def wcall(ident, tool, path, cwd=proj9, raw=None):
                entry = {"event": "tool_before", "tool": tool, "id": ident, "cwd": cwd,
                         "ts": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                         "input": raw if raw is not None else json.dumps({"file_path": path})}
                return [entry, after(ident)]

            ev9 = wcall("w1", "Write", os.path.join(proj9, "alpha.py")) + wcall("w2", "Edit", os.path.join(proj9, "beta.py"))
            ev9 += wcall("w3", "Edit", os.path.join(proj9, "alpha.py"))
            ev9 += wcall("w4", "Write", os.path.join(proj9, "vault", "log.md"))
            ev9 += wcall("w5", "Write", os.path.join(proj9, ".sealwiki", "manques.jsonl"))
            ev9 += wcall("w6", "Write", os.path.join(t9, "outside", "x.py"))
            cut = '{"file_path": "' + os.path.join(proj9, "gros.py") + '", "content": "' + "x" * 50
            ev9 += wcall("w7", "Write", "", raw=cut)
            ev9 += [{"event": "tool_before", "tool": "Write", "id": "w8", "cwd": proj9, "input": json.dumps({"file_path": os.path.join(proj9, "pending.py")})}]
            got9 = r1_rules.missing_log(ev9, exempt)
            # pending.py: last call, no tool_after = outcome unknown, counted since 2026-12-03 (call_outcome.py)
            exp9 = ["write: alpha.py, beta.py, gros.py, pending.py"]
            if got9 == exp9:
                results.append(("PASS", "test9 Edit/Write one write gesture", repr(got9)))
            else:
                results.append(("FAIL", "test9 Edit/Write one write gesture", "expected " + repr(exp9) + " got " + repr(got9)))
        finally:
            shutil.rmtree(t9, ignore_errors=True)

        # Test 10: second Stop persists the missing gestures in .sealwiki/manques.jsonl, no duplicates
        t10 = tempfile.mkdtemp()
        try:
            clean10 = {k: v for k, v in env.items() if not k.startswith("GIT_")}
            proj10 = os.path.join(t10, "proj")
            os.makedirs(os.path.join(proj10, "vault"))
            subprocess.run(["git", "init", "-q"], cwd=proj10, check=True, env=clean10)
            session_log.append("s10", before("m1", "git push", proj10))
            session_log.append("s10", after("m1"))
            payload10 = json.dumps({"session_id": "s10", "stop_hook_active": True, "cwd": os.path.join(proj10, "vault")})
            codes10 = []
            for _ in range(2):
                proc10 = subprocess.run([sys.executable, __file__], input=payload10, capture_output=True, text=True, env=clean10)
                codes10.append((proc10.returncode, proc10.stdout))
            rows10 = []
            target10 = os.path.join(proj10, ".sealwiki", "manques.jsonl")
            if os.path.exists(target10):
                with open(target10, encoding="utf-8") as handle:
                    rows10 = [json.loads(raw) for raw in handle if raw.strip()]
            ok10 = codes10 == [(0, ""), (0, "")] and len(rows10) == 1 and rows10[0].get("session") == "s10" \
                and rows10[0].get("geste") == "git push" and sorted(rows10[0]) == ["geste", "session", "ts"]
            if ok10:
                results.append(("PASS", "test10 manques.jsonl one line no duplicate", "1 row"))
            else:
                results.append(("FAIL", "test10 manques.jsonl one line no duplicate", "expected 1 row git push got " + repr(codes10) + " " + repr(rows10)))
        finally:
            shutil.rmtree(t10, ignore_errors=True)

        # Tests 11-13: entry_landed scans EVERY sealed entry, not only the last one.
        # Fixture: vault made by vault_new.py, journal_add "geste un", then another
        # session appends "autre session 1"; the session holds a commit gesture in a
        # repo without a vault, then the journal_add call itself.
        t11 = tempfile.mkdtemp()
        try:
            clean11 = {k: v for k, v in env.items() if not k.startswith("GIT_")}
            repoA = os.path.join(t11, "repoA")
            os.makedirs(repoA)
            subprocess.run(["git", "init", "-q"], cwd=repoA, check=True, env=clean11)
            subprocess.run(["git", "config", "user.email", "t@t"], cwd=repoA, check=True, env=clean11)
            subprocess.run(["git", "config", "user.name", "t"], cwd=repoA, check=True, env=clean11)
            with open(os.path.join(repoA, "un.py"), "w") as handle:
                handle.write("1\n")
            subprocess.run(["git", "add", "un.py"], cwd=repoA, check=True, env=clean11)

            vault_root = os.path.join(t11, "proj")
            os.makedirs(vault_root)
            bin_dir = os.path.dirname(os.path.abspath(__file__))
            vault_new_path = os.path.join(bin_dir, "vault_new.py")
            journal_add_path = os.path.join(bin_dir, "journal_add.py")
            subprocess.run([sys.executable, vault_new_path, "--root", vault_root, "--name", "proj"],
                           check=True, env=clean11)
            vault11 = os.path.join(vault_root, "vault")
            subprocess.run([sys.executable, journal_add_path, "--vault", vault11,
                            "--title", "commit un", "--field", "Decision=d"], check=True, env=clean11)
            subprocess.run([sys.executable, journal_add_path, "--vault", vault11,
                            "--title", "autre session 1", "--field", "Decision=d"], check=True, env=clean11)

            # Pin the session instants to the minute of the "geste un" entry read from
            # the log itself (never from journal_add output or file mtime), so the
            # fixture does not depend on where the minute boundary falls.
            with open(os.path.join(vault11, "log.md"), encoding="utf-8") as handle:
                log11 = handle.read()
            minute11 = ""
            for sealed11 in chain_rules.entries(log11):
                head11 = re.match(r"^## \[(\d{4}-\d{2}-\d{2} \d{2}:\d{2})\] commit un$",
                                  sealed11["body"].split("\n")[0])
                if head11:
                    minute11 = head11.group(1)
            ts11 = datetime.datetime.strptime(minute11, "%Y-%m-%d %H:%M").isoformat(timespec="seconds")

            cmd_commit11 = "git commit -qm un"
            cmd_un11 = "python3 " + journal_add_path + " --vault " + vault11 + " --title \"commit un\" --field Decision=d"

            ev11 = [{"ts": ts11, "cwd": repoA, "event": "tool_before", "tool": "Bash", "id": "g1",
                     "input": json.dumps({"command": cmd_commit11})}]
            subprocess.run(["git", "commit", "-qm", "un"], cwd=repoA, check=True, env=clean11)
            ev11.append(after("g1"))
            ev11.append({"ts": ts11, "cwd": repoA, "event": "tool_before", "tool": "Bash", "id": "g2",
                         "input": json.dumps({"command": cmd_un11})})
            ev11.append(after("g2"))
            for ev in ev11:
                session_log.append("s11", ev)

            # Test 11: the entry still counts after another session appended one
            r11 = entry_landed(cmd_un11, ev11[2], ts11)
            if r11 is True:
                results.append(("PASS", "test11 entry_landed True after other session entry", "True"))
            else:
                results.append(("FAIL", "test11 entry_landed True after other session entry", "got " + str(r11)))

            # Test 12: hook mode on this session issues no block decision
            proc12 = subprocess.run([sys.executable, __file__],
                                    input=json.dumps({"session_id": "s11", "cwd": repoA}),
                                    capture_output=True, text=True, env=clean11)
            if proc12.returncode == 0 and proc12.stdout == "":
                results.append(("PASS", "test12 hook no block on fixture session", "0/empty"))
            else:
                results.append(("FAIL", "test12 hook no block on fixture session",
                                "code " + str(proc12.returncode) + " out " + repr(proc12.stdout)))

            # Test 13: same title but entry dated before since (since one hour later)
            since13 = (datetime.datetime.strptime(minute11, "%Y-%m-%d %H:%M")
                       + datetime.timedelta(hours=1)).isoformat()
            r13 = entry_landed(cmd_un11, ev11[2], since13)
            if r13 is False:
                results.append(("PASS", "test13 entry_landed False when entry older than since", "False"))
            else:
                results.append(("FAIL", "test13 entry_landed False when entry older than since", "got " + str(r13)))
        finally:
            shutil.rmtree(t11, ignore_errors=True)

        # Test 14: an entry written in another project's vault settles nothing here
        # (2026-12-08, 0.4.2 lot 5). Two temporary projects A and B: a commit in A, an
        # entry naming it in B's vault -- the gesture of A stays pending; the same entry
        # in A's own vault settles it.
        t14 = tempfile.mkdtemp()
        try:
            clean14 = {k: v for k, v in env.items() if not k.startswith("GIT_")}
            bin14 = os.path.dirname(os.path.abspath(__file__))
            vault_new14 = os.path.join(bin14, "vault_new.py")
            journal14 = os.path.join(bin14, "journal_add.py")
            projA = os.path.join(t14, "projA")
            projB = os.path.join(t14, "projB")
            os.makedirs(projA)
            os.makedirs(projB)
            subprocess.run(["git", "init", "-q"], cwd=projA, check=True, env=clean14)
            subprocess.run(["git", "config", "user.email", "t@t"], cwd=projA, check=True, env=clean14)
            subprocess.run(["git", "config", "user.name", "t"], cwd=projA, check=True, env=clean14)
            for proj14, name14 in ((projA, "projA"), (projB, "projB")):
                subprocess.run([sys.executable, vault_new14, "--root", proj14, "--name", name14],
                               check=True, env=clean14)
            vaultA = os.path.join(projA, "vault")
            vaultB = os.path.join(projB, "vault")
            with open(os.path.join(projA, "a14.py"), "w") as handle:
                handle.write("1\n")
            subprocess.run(["git", "add", "a14.py"], cwd=projA, check=True, env=clean14)

            ts14 = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
            cmd_commit14 = "git commit -qm feat14"
            cmd_other14 = "python3 " + journal14 + " --vault " + vaultB + ' --title "commit feat14" --field Decision=d'
            cmd_own14 = "python3 " + journal14 + " --vault " + vaultA + ' --title "commit feat14 in A" --field Decision=d'

            ev14 = [{"ts": ts14, "cwd": projA, "event": "tool_before", "tool": "Bash", "id": "c1",
                     "input": json.dumps({"command": cmd_commit14})}]
            subprocess.run(["git", "commit", "-qm", "feat14"], cwd=projA, check=True, env=clean14)
            ev14.append(after("c1"))
            subprocess.run(cmd_other14, shell=True, check=True, cwd=projA, env=clean14)
            ev14.append({"ts": ts14, "cwd": projA, "event": "tool_before", "tool": "Bash", "id": "c2",
                         "input": json.dumps({"command": cmd_other14})})
            ev14.append(after("c2"))

            # the entry landed in B's vault, but it settles nothing in A
            r14a = entry_landed(cmd_other14, ev14[2], ts14)
            r14b = r1_rules.missing_log(ev14, exempt, landed=entry_landed)
            ok14a = r14a is False and r14b == [cmd_commit14]

            # the same entry in A's own vault settles the commit of A
            subprocess.run(cmd_own14, shell=True, check=True, cwd=projA, env=clean14)
            ev14.append({"ts": ts14, "cwd": projA, "event": "tool_before", "tool": "Bash", "id": "c3",
                         "input": json.dumps({"command": cmd_own14})})
            ev14.append(after("c3"))
            r14c = entry_landed(cmd_own14, ev14[4], ts14)
            r14d = r1_rules.missing_log(ev14, exempt, landed=entry_landed)
            ok14c = r14c is True and r14d == []

            if ok14a and ok14c:
                results.append(("PASS", "test14 entry in another project's vault settles nothing", "False/pending then True/[]"))
            else:
                results.append(("FAIL", "test14 entry in another project's vault settles nothing",
                                "expected False then pending " + repr(cmd_commit14) + ", then True/[] got "
                                + str(r14a) + "/" + repr(r14b) + "/" + str(r14c) + "/" + repr(r14d)))
        finally:
            shutil.rmtree(t14, ignore_errors=True)

    finally:
        for status, expected, got in results:
            print(status + " " + expected + " [" + got + "]")
        shutil.rmtree(base, ignore_errors=True)

    all_pass = all(status == "PASS" for status, _, _ in results)
    sys.exit(0 if all_pass else 1)


ENTRY = autotest
