"""Self-tests of public/bin/subject_rules.py: python3 tests/run.py subject_rules"""
import shutil
import subprocess
import tempfile
import vault_new


BIN = os.path.dirname(os.path.abspath(__file__))


NOTICE = (
    "NAME      subject_rules.py - reads the log.md text and says which subjects are still active: an entry is active when it has a Sujet field and no later entry Remplaces its title.\n"
    "READS     nothing: pure module; the caller passes the log text.\n"
    "WRITES    nothing; titles(text) lists entry titles, fields(body) the entry fields, active_by_subject(text) sujet to active titles, duplicates(text) the (sujet, count) pairs with more than one active entry.\n"
    "EXAMPLE   python3 subject_rules.py --notice\n"
    "PITFALLS  2026-12-03 two live entries for one subject left the reader unsure which decision stands; the check now goes red on that.\n"
    "          A subject is only replaced by an entry whose Remplace names the active title, never by a similar title.\n"
)


USAGE = "usage: subject_rules.py --notice | --autotest\n"


def _fixture(tmp, name):
    """Vault made by vault_new plus two active entries of subject x, per the given fixture. Return the project path."""
    proj = os.path.join(tmp, name)
    os.makedirs(proj)
    vault_new.create(proj, name, "2026-12-03")
    log_path = os.path.join(proj, "vault", "log.md")
    with open(log_path, "r", encoding="utf-8") as handle:
        text = handle.read()
    for when, title in (("2026-12-03 10:01", "x1"), ("2026-12-03 10:02", "x2")):
        prev = chain_rules.entries(text)[-1]["hash"]
        text += chain_rules.render(prev, when, title, [("Décision", "d"), ("Sujet", "x")])
    with open(log_path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return proj


def _autotest():
    """Run the five proofs; print one PASS/FAIL line per proof; return 0 only if all pass."""
    import tempfile as _temp
    os.environ.setdefault("SEALWIKI_HOME", os.path.join(_temp.mkdtemp(), "home"))  # never the real one
    tmp = tempfile.mkdtemp()
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["PYTHONPYCACHEPREFIX"] = os.path.join(tmp, "pycache")
    failures = 0

    def run(script, args):
        return subprocess.run([sys.executable, "-I", script] + args, capture_output=True, text=True,
                              env=env, cwd=tmp)

    def report(index, ok, expected, got):
        nonlocal failures
        if not ok:
            failures += 1
        print(("PASS" if ok else "FAIL") + " epreuve " + str(index) + " : attendu " + expected + ", obtenu " + got)

    try:
        # 1: active_by_subject and duplicates on the fixture.
        text = open(os.path.join(_fixture(tmp, "FIX1"), "vault", "log.md"), "r", encoding="utf-8").read()
        act = active_by_subject(text)
        dup = duplicates(text)
        report(1, act == {"x": ["x1", "x2"]} and dup == [("x", 2)],
               "active_by_subject={'x': ['x1', 'x2']}, duplicates=[('x', 2)]",
               "active_by_subject=" + repr(act) + " duplicates=" + repr(dup))

        # 2: journal_add --sujet port, then --sujet port without --remplace: codes 0 then 5, log.md unchanged.
        proj2 = os.path.join(tmp, "PROJ2")
        os.makedirs(proj2)
        vault_new.create(proj2, "port", "2026-12-03")
        log2 = os.path.join(proj2, "vault", "log.md")
        r2a = run(os.path.join(BIN, "journal_add.py"),
                  ["--vault", os.path.join(proj2, "vault"), "--title", "port", "--field", "Decision=a", "--sujet", "port"])
        with open(log2, "rb") as handle:
            before2 = handle.read()
        r2b = run(os.path.join(BIN, "journal_add.py"),
                  ["--vault", os.path.join(proj2, "vault"), "--title", "port2", "--field", "Decision=b", "--sujet", "port"])
        with open(log2, "rb") as handle:
            after2 = handle.read()
        ok2 = (r2a.returncode == 0 and r2b.returncode == 5 and before2 == after2
               and "REFUS : sujet déjà actif : port (port) ; ajoute --remplace" in r2b.stderr)
        report(2, ok2, "codes 0 puis 5, log.md inchangé, REFUS : sujet déjà actif en stderr",
               "codes " + str(r2a.returncode) + " puis " + str(r2b.returncode)
               + " inchangé=" + str(before2 == after2) + " stderr=" + repr(r2b.stderr))

        # 3: journal_add --sujet port --remplace port: code 0, then check: code 0.
        r3 = run(os.path.join(BIN, "journal_add.py"),
                 ["--vault", os.path.join(proj2, "vault"), "--title", "port3", "--field", "Decision=c",
                  "--sujet", "port", "--remplace", "port"])
        c3 = run(os.path.join(BIN, "sealwiki.py"), ["check", "--project", proj2])
        report(3, r3.returncode == 0 and c3.returncode == 0, "code 0 puis check code 0",
               "codes " + str(r3.returncode) + " puis " + str(c3.returncode))

        # 4: journal_add --remplace inexistant: code 5.
        with open(log2, "rb") as handle:
            before4 = handle.read()
        r4 = run(os.path.join(BIN, "journal_add.py"),
                 ["--vault", os.path.join(proj2, "vault"), "--title", "t4", "--field", "Decision=d",
                  "--remplace", "inexistant"])
        with open(log2, "rb") as handle:
            after4 = handle.read()
        ok4 = (r4.returncode == 5 and before4 == after4
               and "REFUS : --remplace introuvable : inexistant" in r4.stderr)
        report(4, ok4, "code 5, log.md inchangé, REFUS : --remplace introuvable en stderr",
               "code " + str(r4.returncode) + " inchangé=" + str(before4 == after4) + " stderr=" + repr(r4.stderr))

        # 5: check on the fixture: code 5.
        proj5 = _fixture(tmp, "FIX5")
        c5 = run(os.path.join(BIN, "sealwiki.py"), ["check", "--project", proj5])
        ok5 = c5.returncode == 5 and "CHECK ROUGE : sujet x : 2 entrées actives" in c5.stdout
        report(5, ok5, "check code 5 avec CHECK ROUGE : sujet x : 2 entrées actives",
               "code " + str(c5.returncode) + " stdout=" + repr(c5.stdout))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0 if failures == 0 else 1


def main():
    if sys.argv[1:] == ["--notice"]:
        print(NOTICE)
        return 0
    if sys.argv[1:] == ["--autotest"]:
        return _autotest()
    sys.stderr.write(USAGE)
    return 2


if __name__ == "__main__":
    sys.exit(main())
