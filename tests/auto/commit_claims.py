"""Self-tests of public/bin/commit_claims.py: python3 tests/run.py commit_claims"""
import subprocess


def _autotest():
    """Run the five test cases; print one line per test; return exit code."""
    failures = 0

    # Test 1
    expected = {"commits": ["3fb9ccf", "deadbeef0cafe", "f2911be"], "excluded": []}
    got = claims(T1)
    if not isinstance(got, dict):
        got = None
    ok = got == expected
    print(("PASS" if ok else "FAIL") + " Test 1: expected " + repr(expected) + ", got " + repr(got))
    if not ok:
        failures += 1

    # Test 2
    expected = {"commits": [], "excluded": [("0a1b2c3d4e5f6a7b", "qualifier sha256"), ("a1b2c3d4e5f6a7b8c9d0", "qualifier gist")]}
    got = claims(T2)
    if not isinstance(got, dict):
        got = None
    ok = got == expected
    print(("PASS" if ok else "FAIL") + " Test 2: expected " + repr(expected) + ", got " + repr(got))
    if not ok:
        failures += 1

    # Test 3
    exp_a = {"commits": ["9f8743b"], "excluded": []}
    got_a = claims(T3)
    if not isinstance(got_a, dict):
        got_a = None
    exp_b = {"commits": ["ecf74eb"], "excluded": [("5e641f9aa", "declared")]}
    got_b = claims(T4, declared=["5E641F9AA"])
    if not isinstance(got_b, dict):
        got_b = None
    exp_c = {"commits": ["0a1b2c3d4e5f6a7b", "a1b2c3d4e5f6a7b8c9d0"], "excluded": []}
    got_c = claims(T2, qualifiers=[])
    if not isinstance(got_c, dict):
        got_c = None
    ok = (got_a == exp_a) and (got_b == exp_b) and (got_c == exp_c)
    print(("PASS" if ok else "FAIL") + " Test 3: expected " + repr((exp_a, exp_b, exp_c)) + ", got " + repr((got_a, got_b, got_c)))
    if not ok:
        failures += 1

    # Test 4
    exp_a = {"commits": ["319f3ff"], "excluded": []}
    got_a = claims(T5)
    if not isinstance(got_a, dict):
        got_a = None
    exp_b = {"commits": ["9f8743b", "ecf74eb"], "excluded": []}
    got_b = claims(T6)
    if not isinstance(got_b, dict):
        got_b = None
    exp_c = {"commits": [], "excluded": []}
    got_c = claims(None)
    if not isinstance(got_c, dict):
        got_c = None
    got_d = claims("")
    if not isinstance(got_d, dict):
        got_d = None
    ok = (got_a == exp_a) and (got_b == exp_b) and (got_c == exp_c) and (got_d == exp_c)
    print(("PASS" if ok else "FAIL") + " Test 4: expected " + repr((exp_a, exp_b, exp_c, exp_c)) + ", got " + repr((got_a, got_b, got_c, got_d)))
    if not ok:
        failures += 1

    # Test 5
    proc1 = subprocess.run(
        [sys.executable, os.path.abspath(__file__), "--notice"],
        capture_output=True, text=True
    )
    proc2 = subprocess.run(
        [sys.executable, os.path.abspath(__file__)],
        capture_output=True, text=True
    )
    ok1 = proc1.returncode == 0 and proc1.stdout.startswith("NAME      commit_claims.py")
    ok2 = proc2.returncode == 2 and proc2.stdout == "usage: commit_claims.py --notice | --autotest\n"
    ok = ok1 and ok2
    print(("PASS" if ok else "FAIL") + " Test 5: expected rc=0/notice and rc=2/usage, got rc=" + str(proc1.returncode) + " and rc=" + str(proc2.returncode))
    if not ok:
        failures += 1

    return 1 if failures else 0


ENTRY = _autotest
