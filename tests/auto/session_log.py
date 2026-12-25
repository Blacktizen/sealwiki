"""Self-tests of public/bin/session_log.py: python3 tests/run.py session_log"""
import shutil
import subprocess


def _autotest():
    START = {"session_id": "s1", "cwd": "", "hook_event_name": "SessionStart", "source": "startup"}
    BEFORE = {"session_id": "s1", "cwd": "", "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_use_id": "t1", "tool_input": {"command": "git status"}}

    base = tempfile.mkdtemp()
    # HOME and SEALWIKI_HOME are pinned to base so the new block lines stay inside the temporary working folder.
    base2 = tempfile.mkdtemp()
    env = dict(os.environ, HOME=base, SEALWIKI_HOME=os.path.join(base, "home"), SEALWIKI_SESSIONS=os.path.join(base, "sessions"), SEALWIKI_ANCHORS=os.path.join(base, "anchors"))
    results = []

    try:
        # Test 1: find_vault
        os.makedirs(os.path.join(base, "proj", "vault"))
        os.makedirs(os.path.join(base, "proj", "src", "deep"))
        expected_vault = os.path.normpath(os.path.join(base, "proj", "vault"))
        got_vault = find_vault(os.path.join(base, "proj", "src", "deep"))
        got_empty = find_vault("")
        if got_vault == expected_vault and got_empty == "":
            results.append("PASS 1: find_vault")
        else:
            results.append("FAIL 1: find_vault expected vault=" + expected_vault + " empty='' got vault=" + repr(got_vault) + " empty=" + repr(got_empty))

        # Test 2: hook mode writes two sealed lines
        proc_a = subprocess.run([sys.executable, os.path.abspath(__file__)], input=json.dumps(START), capture_output=True, text=True, env=env)
        proc_b = subprocess.run([sys.executable, os.path.abspath(__file__)], input=json.dumps(BEFORE), capture_output=True, text=True, env=env)
        log_matches = glob.glob(os.path.join(base, "sessions", "*", "s1.jsonl"))
        if log_matches:
            raw_lines = read_lines(log_matches[0])
            non_empty = [l for l in raw_lines if l.strip()]
            second = json.loads(non_empty[1]) if len(non_empty) >= 2 else {}
        else:
            non_empty = []
            second = {}
        cond = (
            proc_a.returncode == 0
            and proc_b.returncode == 0
            and len(non_empty) == 2
            and second.get("seq") == 1
            and second.get("event") == "tool_before"
            and second.get("session") == "s1"
        )
        if cond:
            results.append("PASS 2: hook mode writes 2 lines, seq=1, event=tool_before")
        else:
            results.append("FAIL 2: hook mode expected rc=0/0, 2 lines, seq=1, event=tool_before, session=s1 got rc=" + str(proc_a.returncode) + "/" + str(proc_b.returncode) + " lines=" + str(len(non_empty)) + " second=" + repr(second))

        # Test 3: --check s1 passes
        proc_c = subprocess.run([sys.executable, os.path.abspath(__file__), "--check", "s1"], capture_output=True, text=True, env=env)
        expected_prefix = "SESSION LOG OK 2 lines, anchor INTACT"
        if proc_c.returncode == 0 and proc_c.stdout.startswith(expected_prefix):
            results.append("PASS 3: --check s1 exits 0 with INTACT")
        else:
            results.append("FAIL 3: --check s1 expected rc=0 stdout starts with '" + expected_prefix + "' got rc=" + str(proc_c.returncode) + " stdout=" + repr(proc_c.stdout[:80]))

        # Test 4: alteration, truncation, unknown session
        log_file = log_matches[0]
        with open(log_file, "r", encoding="utf-8") as fh:
            original = fh.read()

        # 4a: rewrite first line
        modified = original.replace("startup", "resume", 1)
        with open(log_file, "w", encoding="utf-8") as fh:
            fh.write(modified)
        proc_d1 = subprocess.run([sys.executable, os.path.abspath(__file__), "--check", "s1"], capture_output=True, text=True, env=env)
        cond_4a = proc_d1.returncode == 6 and "SESSION LOG BROKEN: line 0 was rewritten" in proc_d1.stdout

        # 4b: truncate to first line only
        first_line = original.split("\n")[0] + "\n"
        with open(log_file, "w", encoding="utf-8") as fh:
            fh.write(first_line)
        proc_d2 = subprocess.run([sys.executable, os.path.abspath(__file__), "--check", "s1"], capture_output=True, text=True, env=env)
        cond_4b = proc_d2.returncode == 6 and "anchor TRUNCATED" in proc_d2.stdout

        # 4c: unknown session
        proc_d3 = subprocess.run([sys.executable, os.path.abspath(__file__), "--check", "unknown"], capture_output=True, text=True, env=env)
        cond_4c = proc_d3.returncode == 3 and "SESSION LOG MISSING unknown" in proc_d3.stdout

        if cond_4a and cond_4b and cond_4c:
            results.append("PASS 4: rewritten=6, truncated=6, unknown=3")
        else:
            details = "4a=" + str(cond_4a) + "(rc=" + str(proc_d1.returncode) + " out=" + repr(proc_d1.stdout[:60]) + ") 4b=" + str(cond_4b) + "(rc=" + str(proc_d2.returncode) + " out=" + repr(proc_d2.stdout[:60]) + ") 4c=" + str(cond_4c) + "(rc=" + str(proc_d3.returncode) + " out=" + repr(proc_d3.stdout[:60]) + ")"
            results.append("FAIL 4: expected rewritten=6, truncated=6, unknown=3 got " + details)

        # Test 5: --notice, --bogus, invalid JSON
        proc_e1 = subprocess.run([sys.executable, os.path.abspath(__file__), "--notice"], capture_output=True, text=True, env=env)
        proc_e2 = subprocess.run([sys.executable, os.path.abspath(__file__), "--bogus"], capture_output=True, text=True, env=env)
        proc_e3 = subprocess.run([sys.executable, os.path.abspath(__file__)], input="not json", capture_output=True, text=True, env=env)
        cond_5 = (
            proc_e1.returncode == 0
            and proc_e1.stdout.startswith("NAME      session_log.py")
            and proc_e2.returncode == 2
            and "usage: session_log.py" in proc_e2.stdout
            and proc_e3.returncode == 1
            and "SESSION LOG DOWN: " in proc_e3.stderr
        )
        if cond_5:
            results.append("PASS 5: notice=0, bogus=2, bad-json=1")
        else:
            details = "notice_rc=" + str(proc_e1.returncode) + " bogus_rc=" + str(proc_e2.returncode) + " bad_rc=" + str(proc_e3.returncode) + " bad_err=" + repr(proc_e3.stderr[:60])
            results.append("FAIL 5: expected notice=0, bogus=2, bad-json=1 got " + details)

        # Test 6: SEALWIKI_HOME routes log and anchors; nothing under ~/.sealwiki; a clean hook writes no refusal line.
        home2 = os.path.join(base2, "home")
        env2 = dict(os.environ, HOME=base2, SEALWIKI_HOME=home2)
        env2.pop("SEALWIKI_SESSIONS", None)
        env2.pop("SEALWIKI_ANCHORS", None)
        proc_f = subprocess.run([sys.executable, os.path.abspath(__file__)], input=json.dumps(START), capture_output=True, text=True, env=env2)
        log2 = glob.glob(os.path.join(home2, "sessions", "*", "s1.jsonl"))
        anchor2 = glob.glob(os.path.join(home2, "sessions-anchors", "s1.head.json"))
        blocks2 = os.path.join(home2, "blocks", "session_log.jsonl")
        stray = os.path.exists(os.path.join(base2, ".sealwiki"))
        cond_6 = (
            proc_f.returncode == 0
            and len(log2) == 1
            and len(anchor2) == 1
            and not stray
            and len(read_lines(blocks2)) == 0
        )
        if cond_6:
            results.append("PASS 6: SEALWIKI_HOME routes log+anchor, no ~/.sealwiki, 0 refusal lines")
        else:
            results.append("FAIL 6: expected rc=0, 1 log under home/sessions, 1 anchor under home/sessions-anchors, no ~/.sealwiki, 0 block lines, got rc=" + str(proc_f.returncode) + " log=" + str(len(log2)) + " anchor=" + str(len(anchor2)) + " stray=" + str(stray) + " blocks=" + str(len(read_lines(blocks2))))

        # Test 7: refusals are logged exit_3, exit_2, exit_1; errors.log under home/sessions; notice stays silent.
        proc_g1 = subprocess.run([sys.executable, os.path.abspath(__file__), "--check", "unknown"], capture_output=True, text=True, env=env2)
        proc_g2 = subprocess.run([sys.executable, os.path.abspath(__file__), "--bogus"], capture_output=True, text=True, env=env2)
        proc_g3 = subprocess.run([sys.executable, os.path.abspath(__file__)], input="not json", capture_output=True, text=True, env=env2)
        proc_g4 = subprocess.run([sys.executable, os.path.abspath(__file__), "--notice"], capture_output=True, text=True, env=env2)
        rules = []
        for line in read_lines(blocks2):
            try:
                rules.append(json.loads(line).get("rule"))
            except ValueError:
                rules.append(None)
        cond_7 = (
            proc_g1.returncode == 3
            and proc_g2.returncode == 2
            and proc_g3.returncode == 1
            and proc_g4.returncode == 0
            and "SESSION LOG DOWN: " in proc_g3.stderr
            and os.path.isfile(os.path.join(home2, "sessions", "errors.log"))
            and rules == ["exit_3", "exit_2", "exit_1"]
            and "SEALWIKI_HOME" in proc_g4.stdout
        )
        if cond_7:
            results.append("PASS 7: check-unknown=3 exit_3, bogus=2 exit_2, bad-json=1 exit_1 + errors.log, notice=0 no line")
        else:
            results.append("FAIL 7: expected rc 3/2/1/0, SESSION LOG DOWN on bad-json stderr, errors.log under home/sessions, rules ['exit_3', 'exit_2', 'exit_1'], notice with SEALWIKI_HOME, got rc=" + str(proc_g1.returncode) + "/" + str(proc_g2.returncode) + "/" + str(proc_g3.returncode) + "/" + str(proc_g4.returncode) + " err=" + repr(proc_g3.stderr[:60]) + " errors.log=" + str(os.path.isfile(os.path.join(home2, "sessions", "errors.log"))) + " rules=" + repr(rules) + " notice_home=" + str("SEALWIKI_HOME" in proc_g4.stdout))

        # Test 8: a torn last line is kept in <log>.torn, cut out, and the chain resumes (repair + new event).
        torn_half = '{"seq": 9, "half'
        start8 = dict(START, session_id="s8")
        before8 = dict(BEFORE, session_id="s8", tool_use_id="t8a")
        after8 = dict(BEFORE, session_id="s8", hook_event_name="PostToolUse", tool_use_id="t8b", tool_response={"ok": True})
        proc_h1 = subprocess.run([sys.executable, os.path.abspath(__file__)], input=json.dumps(start8), capture_output=True, text=True, env=env)
        proc_h2 = subprocess.run([sys.executable, os.path.abspath(__file__)], input=json.dumps(before8), capture_output=True, text=True, env=env)
        proc_h3 = proc_h4 = None
        parsed8, torn8 = [], []
        logs8 = glob.glob(os.path.join(base, "sessions", "*", "s8.jsonl"))
        cond_8 = proc_h1.returncode == 0 and proc_h2.returncode == 0 and len(logs8) == 1
        if cond_8:
            with open(logs8[0], "a", encoding="utf-8") as fh:
                fh.write(torn_half)
            proc_h3 = subprocess.run([sys.executable, os.path.abspath(__file__)], input=json.dumps(after8), capture_output=True, text=True, env=env)
            cond_8 = cond_8 and proc_h3.returncode == 0
            valid8 = [l for l in read_lines(logs8[0]) if l.strip()]
            parsed8 = []
            try:
                parsed8 = [json.loads(l) for l in valid8]
            except ValueError:
                parsed8 = []
            torn8 = read_lines(logs8[0] + ".torn") if os.path.exists(logs8[0] + ".torn") else []
            proc_h4 = subprocess.run([sys.executable, os.path.abspath(__file__), "--check", "s8"], capture_output=True, text=True, env=env)
            cond_8 = (
                cond_8
                and len(parsed8) == 4
                and [p.get("seq") for p in parsed8] == [0, 1, 2, 3]
                and parsed8[2].get("kind") == "repair"
                and parsed8[2].get("torn") == torn_half
                and parsed8[3].get("event") == "tool_after"
                and torn8 == [torn_half]
                and proc_h4.returncode == 0
            )
        if cond_8:
            results.append("PASS 8: torn line moved to .torn, journal has 4 valid lines (repair + event), check=0")
        else:
            rc3 = proc_h3.returncode if proc_h3 is not None else "-"
            rc4 = proc_h4.returncode if proc_h4 is not None else "-"
            results.append("FAIL 8: expected rc 0/0/0, 4 valid lines seq 0..3, line 2 kind=repair torn=" + repr(torn_half) + ", line 3 event=tool_after, .torn=[" + repr(torn_half) + "], check rc=0, got rc=" + str(proc_h1.returncode) + "/" + str(proc_h2.returncode) + "/" + str(rc3) + " lines=" + str(len(parsed8)) + " torn8=" + repr(torn8) + " check_rc=" + str(rc4))

        # Test 9: a Bash call framed by two snapshots that saw no change records snap_writes []
        # on its tool_after line (2026-12-08, 0.4.2 lot 4): [] means "no change", not "no snapshot".
        proj9 = os.path.join(base, "proj9")
        os.makedirs(os.path.join(proj9, "vault"))
        with open(os.path.join(proj9, "vault", "log.md"), "w", encoding="utf-8") as fh:
            fh.write("# log\n")
        with open(os.path.join(proj9, ".memoire"), "w", encoding="utf-8") as fh:
            fh.write("vault\n")
        subprocess.run(["git", "init", "-q", proj9], capture_output=True, text=True, env=env)
        before9 = dict(BEFORE, session_id="s9", cwd=proj9, tool_use_id="t9a", tool_input={"command": "ls"})
        after9 = dict(before9, hook_event_name="PostToolUse", tool_response={"ok": True})
        proc_i1 = subprocess.run([sys.executable, os.path.abspath(__file__)], input=json.dumps(before9), capture_output=True, text=True, env=env)
        proc_i2 = subprocess.run([sys.executable, os.path.abspath(__file__)], input=json.dumps(after9), capture_output=True, text=True, env=env)
        logs9 = glob.glob(os.path.join(base, "sessions", "*", "s9.jsonl"))
        parsed9 = []
        if logs9:
            try:
                parsed9 = [json.loads(l) for l in read_lines(logs9[0]) if l.strip()]
            except ValueError:
                parsed9 = []
        after_line9 = next((p for p in parsed9 if p.get("event") == "tool_after"), {})
        cond_9 = (
            proc_i1.returncode == 0
            and proc_i2.returncode == 0
            and after_line9.get("snap_writes") == []
        )
        if cond_9:
            results.append("PASS 9: framed Bash call with no change records snap_writes [] on the tool_after line")
        else:
            results.append("FAIL 9: expected rc 0/0 and snap_writes [] on the tool_after line, got rc=" + str(proc_i1.returncode) + "/" + str(proc_i2.returncode) + " line=" + repr(after_line9.get("snap_writes")))

    finally:
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(base2, ignore_errors=True)

    for line in results:
        print(line)
    return 0 if all(r.startswith("PASS") for r in results) else 1


ENTRY = _autotest
