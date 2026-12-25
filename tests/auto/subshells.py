"""Self-tests of public/bin/subshells.py: python3 tests/run.py subshells"""
import subprocess


def _autotest():
    F1 = 'echo "a $(echo "b $(echo \'c"\')")" x'
    S1 = ['|echo "a __SUB__" x|', '|echo "b $(echo \'c"\')"|']
    F2 = 'echo $((1 + $(tee a.py))) z'
    S2 = ['|echo __SUB__ z|', '|(1 + $(tee a.py))|']
    F3 = 'diff <(ls a) `cat b` c'
    S3 = ['|diff __SUB__ __SUB__ c|', '|ls a|', '|cat b|']
    F4 = "echo '$(no)' \"`x`\""
    S4 = ['|echo \'$(no)\' "__SUB__"|', '|x|']
    F5 = 'echo "$(a'
    S5 = ['UNBALANCED']

    tests = [
        (F1, S1, 0),
        (F2, S2, 0),
        (F3, S3, 0),
        (F4, S4, 0),
        (F5, S5, 1),
    ]

    all_pass = True
    for idx, (fixture, expected, expected_rc) in enumerate(tests, 1):
        result = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "--split", fixture],
            capture_output=True,
            text=True,
        )
        got_lines = result.stdout.splitlines()
        got_rc = result.returncode
        if got_lines == expected and got_rc == expected_rc:
            print("PASS test {}: expected {} rc={} got {} rc={}".format(
                idx, expected, expected_rc, got_lines, got_rc))
        else:
            all_pass = False
            print("FAIL test {}: expected {} rc={} got {} rc={}".format(
                idx, expected, expected_rc, got_lines, got_rc))

    sys.exit(0 if all_pass else 1)


ENTRY = _autotest
