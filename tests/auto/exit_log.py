"""Self-tests of public/bin/exit_log.py: python3 tests/run.py exit_log"""
import tempfile


def _says(text, end, err=""):
    def tool():
        print(text)
        sys.stderr.write(err)
        if isinstance(end, Exception):
            raise end
        if isinstance(end, tuple):
            sys.exit(end[0])
        return end
    return tool


def _with_argv(argv):
    print("ARGV=" + repr(argv))
    return 5


def _autotest():
    os.environ["SEALWIKI_HOME"] = tempfile.mkdtemp()
    path = os.path.join(os.environ["SEALWIKI_HOME"], "blocks", "t.jsonl")
    # name, tool, exit expected (None: comes back), rule logged (None: nothing), words the reason keeps
    cases = [("a refusal", _says("NO RULES: x", (4,)), 4, "exit_4", ["NO RULES: x"]),
             ("exit 0", _says("ok", (0,)), 0, None, []),
             ("no exit", _says("done", None), None, None, []),
             ("a message", _says("", ("message text",)), "message text", "exit_1", ["message text"]),
             ("both streams", _says("OUT line", (3,), "ERR line\n"), 3, "exit_3", ["OUT line", "ERR line"]),
             ("main(argv) returns a code", _with_argv, 5, "exit_5", ["['--x', 'y']"]),
             ("a returned code", _says("TWO", 2), 2, "exit_2", ["TWO"]),
             ("a returned True", _says("yes", True), None, None, []),
             ("a crash", _says("crashing", ValueError("boom")), "crash", "exit_1", ["crashing", "ValueError: boom"])]
    failures, count = 0, 0
    for name, tool, expected, rule, words in cases:
        got = None
        try:
            run(tool, "t", ["--x", "y"])
        except SystemExit as stop:
            got = stop.code
        except ValueError:
            got = "crash"
        lines = open(path, encoding="utf-8").readlines() if os.path.exists(path) else []
        count += rule is not None
        ok = got == expected and len(lines) == count
        if ok and rule:
            last = json.loads(lines[-1])
            ok = (last["rule"] == rule and last["tool"] == "t" and last["input"] == {"argv": ["--x", "y"], "cwd": os.getcwd()}
                  and all(w in last["reason"] for w in words))
        failures += not ok
        print(("PASS " if ok else "FAIL ") + name + ("" if ok else ": exit " + repr(got) + ", lines " + str(len(lines))))
    # a log that cannot be written never changes the exit
    os.environ["SEALWIKI_HOME"] = "/dev/null/x"
    try:
        run(_says("NO", (4,)), "t", [])
        ok = False
    except SystemExit as stop:
        ok = stop.code == 4
    print(("PASS " if ok else "FAIL ") + "unwritable log")
    return 1 if failures or not ok else 0


ENTRY = _autotest
