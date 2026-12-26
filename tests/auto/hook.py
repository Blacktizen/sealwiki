"""Self-tests of public/bin/hook.py: python3 tests/run.py hook"""
import subprocess
import tempfile


def _autotest():
    here = os.path.dirname(os.path.abspath(__file__))
    home = tempfile.mkdtemp()
    os.environ["SEALWIKI_HOME"] = home
    failures = 0

    def report(name, ok, got=""):
        nonlocal failures
        failures += not ok
        print(("PASS " if ok else "FAIL ") + name + ("" if ok else ": " + str(got)[:300]))

    def fire(payload, *names):
        done = subprocess.run([sys.executable, "-I", os.path.join(here, "hook.py"), *names], input=json.dumps(payload),
                              capture_output=True, text=True)
        try:
            return done, json.loads(done.stdout or "{}")
        except ValueError:
            return done, None

    deny = lambda why: {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": why}}
    said = lambda text: {"hookSpecificOutput": {"hookEventName": "X", "additionalContext": text}}
    report("the first refusal wins", merge([said("a"), deny("1"), deny("2")]) == deny("1"))
    got = merge([{"decision": "block", "reason": "one"}, {"decision": "block", "reason": "two"}])
    report("two blocks are both told", got == {"decision": "block", "reason": "one\n\ntwo"}, got)
    got = merge([said("a"), {"systemMessage": "m"}, said("b")])
    report("contexts are joined, the message kept", got["hookSpecificOutput"]["additionalContext"] == "a\n\nb" and got["systemMessage"] == "m", got)

    write = {"hook_event_name": "PreToolUse", "session_id": "h1", "cwd": home, "tool_name": "Write", "tool_use_id": "1",
             "tool_input": {"file_path": os.path.join(home, "preferences.json"), "content": "x"}}
    done, got = fire(write, "session_log", "write_guard", "verrou:pre")
    report("a protected file is refused", (got or {}).get("hookSpecificOutput", {}).get("permissionDecision") == "deny" and done.returncode == 0, done)
    with open(os.path.join(here, "broken.py"), "w") as handle:
        handle.write("raise RuntimeError('boom')\n")
    done, got = fire(write, "broken", "write_guard")
    report("a broken check never silences the next", (got or {}).get("hookSpecificOutput", {}).get("permissionDecision") == "deny" and "boom" in done.stderr, done)
    for name, args in (("write_guard", ["write_guard"]), ("verrou", ["verrou:pre"]), ("r1_guard", ["r1_guard"])):
        path = os.path.join(here, name + ".py")
        kept = open(path).read()
        with open(path, "w") as handle:
            handle.write("raise RuntimeError('boom')\n")
        done, got = fire(dict(write, tool_input={"file_path": os.path.join(home, "a.txt"), "content": "x"}), *args)
        out = done.stdout
        report(name + " broken: refuses what writes, or holds the end of the turn", "deny" in out or '"block"' in out, done)
        if name == "verrou":
            done, _ = fire(dict(write, tool_name="Read", tool_input={"file_path": "/etc/hosts"}), *args)
            report("verrou broken: reading stays free", "deny" not in done.stdout, done)
        if name == "r1_guard":
            done, _ = fire({"hook_event_name": "Stop", "stop_hook_active": True}, *args)
            report("r1_guard broken: a second end of turn is let go", "block" not in done.stdout, done)
        with open(path, "w") as handle:
            handle.write(kept)
    done, _ = fire({}, "broken")
    report("alone and broken: its exit code says so", done.returncode == 1, done)
    return 1 if failures else 0


ENTRY = _autotest
