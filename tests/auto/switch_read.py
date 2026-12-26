"""Self-tests of public/bin/switch_read.py: python3 tests/run.py switch_read"""
import sys
import tempfile
import subprocess


def _run_subprocess(args: list) -> tuple:
    result = subprocess.run(
        [sys.executable, os.path.abspath(__file__)] + args,
        capture_output=True,
        text=True,
    )
    last_line = ""
    stripped = result.stdout.strip()
    if stripped:
        last_line = stripped.split("\n")[-1]
    return (last_line, result.returncode)


def run_autotest() -> int:
    fixtures = [
        ('{"switch": {"enabled": false, "mode": "observe"}}', "(False, 'observe')", 0),
        ('{"switch": {"enabled": false, "mode": "turbo"}}', "(True, 'active')", 0),
        ('{pas du json', "(True, 'active')", 0),
        ('{"display": {"banner": true}}', "(True, 'active')", 0),
    ]

    all_pass = True

    for i, (content, expected_out, expected_code) in enumerate(fixtures, 1):
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "preferences.json"), "w", encoding="utf-8") as f:
            f.write(content)

        got_out, got_code = _run_subprocess([d])
        ok = (got_code == expected_code and got_out == expected_out)
        tag = "PASS" if ok else "FAIL"
        print(f"{tag} epreuve {i} : attendu ({expected_out}, {expected_code}), obtenu ({got_out}, {got_code})")
        if not ok:
            all_pass = False

    d = tempfile.mkdtemp()
    got_out, got_code = _run_subprocess([d])
    ok_dir = (got_code == 0 and got_out == "(True, 'active')")

    _, got_code2 = _run_subprocess([])
    ok_noarg = (got_code2 == 2)

    ok = ok_dir and ok_noarg
    tag = "PASS" if ok else "FAIL"
    print(f"{tag} epreuve 5 : attendu ((True, 'active'), 0 / code 2 sans arg), obtenu (({got_out}, {got_code}) / code {got_code2})")
    if not ok:
        all_pass = False

    return 0 if all_pass else 1


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.stderr.write("usage: switch_read.py DOSSIER | --autotest\n")
        sys.exit(2)

    if sys.argv[1] == "--autotest":
        sys.exit(run_autotest())

    print(read_switch(sys.argv[1]))
