"""Self-tests of public/bin/dead_links.py: python3 tests/run.py dead_links"""
import tempfile
import subprocess


def _make_fixture():
    tmpdir = tempfile.mkdtemp()
    vault = os.path.join(tmpdir, "vault")
    os.makedirs(vault)
    with open(os.path.join(vault, "todo.md"), "w", encoding="utf-8") as f:
        f.write("x\n")
    with open(os.path.join(vault, "overview.md"), "w", encoding="utf-8") as f:
        f.write("[[todo]] [[todo#A]] [[todo|t]] [[absente]]\n")
        f.write("`[[code]]`\n")
        f.write("```\n")
        f.write("[[bloc]]\n")
        f.write("```\n")
        f.write("[[Todo]]\n")
        f.write("[[ ]]\n")
    return tmpdir, vault


def _run_autotest():
    tmpdir, vault = _make_fixture()
    all_pass = True

    # Epreuve 1
    expected = ["overview.md:1: [[absente]]"]
    obtained = find(vault)
    if obtained == expected:
        print("PASS Epreuve 1: attendu " + str(expected) + " obtenu " + str(obtained))
    else:
        print("FAIL Epreuve 1: attendu " + str(expected) + " obtenu " + str(obtained))
        all_pass = False

    # Epreuve 2
    expected2 = []
    obtained2a = find(None)
    obtained2b = find(os.path.join(tmpdir, "chemin_absent_xyz"))
    if obtained2a == expected2 and obtained2b == expected2:
        print("PASS Epreuve 2: attendu " + str(expected2) + " obtenu " + str(obtained2a) + " et " + str(obtained2b))
    else:
        print("FAIL Epreuve 2: attendu " + str(expected2) + " obtenu " + str(obtained2a) + " et " + str(obtained2b))
        all_pass = False

    # Epreuve 3
    expected3 = ["AVERTISSEMENT lien mort : overview.md:1: [[absente]]"]
    obtained3 = warnings(vault)
    if obtained3 == expected3:
        print("PASS Epreuve 3: attendu " + str(expected3) + " obtenu " + str(obtained3))
    else:
        print("FAIL Epreuve 3: attendu " + str(expected3) + " obtenu " + str(obtained3))
        all_pass = False

    # Epreuve 4 : relance en sous-processus
    script = os.path.abspath(__file__)
    proc = subprocess.run(
        [sys.executable, script, "--vault", vault],
        capture_output=True,
        text=True,
    )
    expected4 = "AVERTISSEMENT lien mort : overview.md:1: [[absente]]"
    obtained4 = proc.stdout.strip()
    if obtained4 == expected4 and proc.returncode == 0:
        print("PASS Epreuve 4: attendu " + expected4 + " obtenu " + obtained4)
    else:
        print("FAIL Epreuve 4: attendu " + expected4 + " obtenu " + obtained4 + " (rc=" + str(proc.returncode) + ")")
        all_pass = False

    sys.exit(0 if all_pass else 1)


ENTRY = _run_autotest
