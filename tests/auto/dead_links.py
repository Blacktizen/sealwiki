"""Self-tests of public/bin/dead_links.py: python3 tests/run.py dead_links"""
import sys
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


def _notice():
    print("NAME: dead_links.py")
    print("READS: fichiers .md sous le vault passe")
    print("WRITES: rien")
    print("EXAMPLE: python dead_links.py --vault ./mon_vault")
    print("PITFALLS: 2026-12-04 un lien vers une page absente passait la cloture sans un mot ; il est desormais averti, sans bloquer.")


def _usage():
    print("Usage: python dead_links.py --autotest | --vault <dossier> | --notice")


def main():
    args = sys.argv[1:]
    if not args:
        _usage()
        sys.exit(2)
    if args[0] == "--autotest":
        _run_autotest()
    elif args[0] == "--vault":
        vault_path = args[1] if len(args) > 1 else None
        for line in warnings(vault_path):
            print(line)
        sys.exit(0)
    elif args[0] == "--notice":
        _notice()
        sys.exit(0)
    else:
        _usage()
        sys.exit(2)


if __name__ == "__main__":
    main()
