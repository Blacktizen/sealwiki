"""Self-tests of public/bin/block_log.py: python3 tests/run.py block_log"""
import tempfile


def _autotest():
    PY = sys.executable
    S_RC = {"argv": [PY, "-c", "import sys; sys.exit(5)"], "stdin": None, "blocked_if": {"rc": 5}}
    S_OK = {"argv": [PY, "-c", "print('ok')"], "stdin": None, "blocked_if": {"stdout_contains": "deny"}}
    S_MISSING = {"argv": ["/nonexistent/tool-xyz"], "stdin": None, "blocked_if": {"rc": 5}}
    S_SLOW = {"argv": [PY, "-c", "import time; time.sleep(5)"], "stdin": None, "blocked_if": {"rc": 5}}
    S_ENV = {"argv": [PY, "-c", "import os; print(os.environ.get('ZZ_REPLAY'))"], "stdin": None, "env": {"ZZ_REPLAY": "deny"}, "blocked_if": {"stdout_contains": "deny"}}

    def MK(n, spec):
        return block_rules.make_block("guard", "r", {"command": "c" + str(n)}, "refused", "2026-09-01T00:00:00+02:00", "v1", spec, "history")

    def RUN(home, args):
        env = dict(os.environ)
        env["SEALWIKI_HOME"] = home
        result = subprocess.run(
            [sys.executable, os.path.abspath(__file__)] + args,
            capture_output=True,
            text=True,
            env=env,
        )
        return (result.returncode, result.stdout)

    def LOG(home):
        p = os.path.join(home, "blocks", "guard.jsonl")
        if not os.path.isfile(p):
            return []
        with open(p, "r", encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    def JS(home, records):
        p = os.path.join(home, "in.json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(records, f)
        return p

    results = []

    # --- Proof 1 ---
    with tempfile.TemporaryDirectory() as h:
        ok = True
        msg = ""
        try:
            record_block("guard", "shell_write", {"command": "x"}, "no", "v1", None, home=h)
            log = LOG(h)
            if len(log) != 1:
                ok = False
                msg = f"expected 1 line, got {len(log)}"
            else:
                if log[0].get("kind") != "block":
                    ok = False
                    msg = f"kind={log[0].get('kind')}"
                if log[0].get("id") != block_rules.block_id("guard", {"command": "x"}):
                    ok = False
                    msg = f"id={log[0].get('id')}"
            try:
                record_block("Bad/Name", "r", {}, "", None, None, home=h)
                ok = False
                msg = "ValueError not raised"
            except ValueError:
                pass
            log2 = LOG(h)
            if len(log2) != 1:
                ok = False
                msg = f"expected 1 line after ValueError, got {len(log2)}"
        except Exception as e:
            ok = False
            msg = str(e)
        if ok:
            results.append("PASS 1: record_block direct + ValueError on bad tool")
        else:
            results.append(f"FAIL 1: {msg}")

    # --- Proof 2 ---
    with tempfile.TemporaryDirectory() as h:
        ok = True
        msg = ""
        p = JS(h, [MK(1, S_RC), MK(2, None), dict(MK(3, None), id="0000000000000000")])
        code, stdout = RUN(h, ["add", "--tool", "guard", "--json", p])
        expected = "added 2, duplicates 0, rejected 1\n"
        if code != 0:
            ok = False
            msg = f"code={code}"
        elif stdout != expected:
            ok = False
            msg = f"got {stdout!r}"
        else:
            code2, stdout2 = RUN(h, ["add", "--tool", "guard", "--json", p])
            expected2 = "added 0, duplicates 2, rejected 1\n"
            if code2 != 0:
                ok = False
                msg = f"second code={code2}"
            elif stdout2 != expected2:
                ok = False
                msg = f"second got {stdout2!r}"
            else:
                log = LOG(h)
                if len(log) != 2:
                    ok = False
                    msg = f"log has {len(log)} lines, expected 2"
        if ok:
            results.append("PASS 2: add with duplicates and rejection")
        else:
            results.append(f"FAIL 2: {msg}")

    # --- Proof 3 ---
    with tempfile.TemporaryDirectory() as h:
        ok = True
        msg = ""
        p = JS(h, [MK(1, S_RC), MK(2, S_OK), MK(3, None), MK(4, S_MISSING)])
        RUN(h, ["add", "--tool", "guard", "--json", p])
        code, stdout = RUN(h, ["replay", "--tool", "guard", "--tool-version", "v2"])
        expected = "replayed 4: reproduced 1, no_longer_reproduced 1, not_replayable 2\n"
        if code != 0:
            ok = False
            msg = f"code={code}"
        elif stdout != expected:
            ok = False
            msg = f"got {stdout!r}"
        else:
            log = LOG(h)
            blocks = [r for r in log if r.get("kind") == "block"]
            replays = [r for r in log if r.get("kind") == "replay"]
            if len(blocks) != 4:
                ok = False
                msg = f"blocks={len(blocks)}"
            elif len(replays) != 4:
                ok = False
                msg = f"replays={len(replays)}"
            else:
                for rp in replays:
                    if rp.get("tool_version") != "v2":
                        ok = False
                        msg = f"tool_version={rp.get('tool_version')}"
                        break
        if ok:
            results.append("PASS 3: replay with mixed outcomes")
        else:
            results.append(f"FAIL 3: {msg}")

    # --- Proof 4 ---
    with tempfile.TemporaryDirectory() as h:
        ok = True
        msg = ""
        p = JS(h, [MK(1, S_SLOW), MK(2, S_ENV)])
        RUN(h, ["add", "--tool", "guard", "--json", p])
        code, stdout = RUN(h, ["replay", "--tool", "guard", "--tool-version", "v2", "--timeout", "1"])
        expected = "replayed 2: reproduced 1, no_longer_reproduced 0, not_replayable 1\n"
        if code != 0:
            ok = False
            msg = f"code={code}"
        elif stdout != expected:
            ok = False
            msg = f"got {stdout!r}"
        else:
            log = LOG(h)
            replays = [r for r in log if r.get("kind") == "replay"]
            slow_id = MK(1, S_SLOW)["id"]
            slow_replays = [r for r in replays if r.get("id") == slow_id]
            if not slow_replays:
                ok = False
                msg = "slow replay line not found"
            else:
                if slow_replays[0].get("outcome") != "not_replayable":
                    ok = False
                    msg = f"slow outcome={slow_replays[0].get('outcome')}"
                if slow_replays[0].get("rc") is not None:
                    ok = False
                    msg = f"slow rc={slow_replays[0].get('rc')}"
        if ok:
            results.append("PASS 4: replay with timeout and env")
        else:
            results.append(f"FAIL 4: {msg}")

    # --- Proof 5 ---
    with tempfile.TemporaryDirectory() as h:
        ok = True
        msg = ""
        p = JS(h, [MK(1, S_RC), MK(2, S_OK), MK(3, None), MK(4, S_MISSING)])
        RUN(h, ["add", "--tool", "guard", "--json", p])
        RUN(h, ["replay", "--tool", "guard", "--tool-version", "v2"])
        code, stdout = RUN(h, ["report", "--tool", "guard"])
        expected_report = (
            "tool guard: 4 blocks, 4 distinct, 0 unreadable lines\n"
            "reproduced: 1\n"
            "no_longer_reproduced: 1\n"
            "not_replayable: 2\n"
            "never_replayed: 0\n"
        )
        if code != 0:
            ok = False
            msg = f"report code={code}"
        elif stdout != expected_report:
            ok = False
            msg = f"report got {stdout!r}"
        else:
            code2, stdout2 = RUN(h, ["add", "--tool", "guard", "--json", os.path.join(h, "absent.json")])
            if code2 != 2:
                ok = False
                msg = f"absent code={code2}"
            elif not stdout2.startswith("cannot read "):
                ok = False
                msg = f"absent stdout={stdout2!r}"
            else:
                code3, stdout3 = RUN(h, ["--notice"])
                if code3 != 0:
                    ok = False
                    msg = f"notice code={code3}"
                elif not stdout3.startswith("NAME      block_log.py"):
                    ok = False
                    msg = f"notice stdout={stdout3!r}"
                else:
                    code4, stdout4 = RUN(h, [])
                    if code4 != 2:
                        ok = False
                        msg = f"noargs code={code4}"
                    elif not stdout4.startswith("usage: block_log.py add"):
                        ok = False
                        msg = f"noargs stdout={stdout4!r}"
        if ok:
            results.append("PASS 5: report + error paths + notice + no-args")
        else:
            results.append(f"FAIL 5: {msg}")

    for r in results:
        print(r)
    if all(r.startswith("PASS") for r in results):
        sys.exit(0)
    else:
        sys.exit(1)


ENTRY = _autotest
