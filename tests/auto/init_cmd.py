"""Self-tests of public/bin/init_cmd.py: python3 tests/run.py init_cmd"""
import shutil
import tempfile


def _run_autotest():
    """Five proofs, each run as a real subprocess with its real exit code, inside a temporary folder."""
    tmp = tempfile.mkdtemp()
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["PYTHONPYCACHEPREFIX"] = os.path.join(tmp, "pycache")
    me = os.path.abspath(__file__)
    sealwiki = os.path.join(BIN, "sealwiki.py")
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
        proj = os.path.join(tmp, "PROJ")
        os.makedirs(proj)
        log_path = os.path.join(proj, "vault", "log.md")
        hook_path = os.path.join(proj, ".sealwiki", "hooks", "pre-commit")

        # 1: init in a fresh folder: code 0, log.md, .memoire, hooksPath, executable hook.
        r = run(me, ["init", "--project", proj, "--name", "demo"])
        memoire = ""
        try:
            with open(os.path.join(proj, ".memoire"), "r", encoding="utf-8") as handle:
                memoire = handle.read()
        except OSError:
            pass
        cfg = subprocess.run(["git", "-C", proj, "config", "core.hooksPath"],
                             capture_output=True, text=True, env=env, cwd=tmp)
        ok1 = (r.returncode == 0 and os.path.isfile(log_path) and memoire == "vault\n"
               and cfg.stdout.strip() == ".sealwiki/hooks" and os.access(hook_path, os.X_OK))
        report(1, ok1, "code 0, log.md, .memoire=vault, hooksPath=.sealwiki/hooks, pre-commit exécutable",
               "code " + str(r.returncode) + " log=" + str(os.path.isfile(log_path))
               + " memoire=" + repr(memoire) + " hooksPath=" + repr(cfg.stdout.strip())
               + " exec=" + str(os.access(hook_path, os.X_OK)))

        # 2: the given name appears in vault/overview.md.
        overview = ""
        try:
            with open(os.path.join(proj, "vault", "overview.md"), "r", encoding="utf-8") as handle:
                overview = handle.read()
        except OSError:
            pass
        report(2, "demo" in overview, "demo dans overview.md", "présent=" + str("demo" in overview))

        # 3: a second init on the same folder: code 3, log.md unchanged byte for byte.
        with open(log_path, "rb") as handle:
            before = handle.read()
        r = run(me, ["init", "--project", proj, "--name", "demo"])
        with open(log_path, "rb") as handle:
            after = handle.read()
        ok3 = r.returncode == 3 and before == after
        report(3, ok3, "code 3 et log.md inchangé octet pour octet",
               "code " + str(r.returncode) + " inchangé=" + str(before == after))

        # 4: check after init: code 0; after the broken-chain fixture: code 4.
        r = run(me, ["check", "--project", proj])
        with open(log_path, "r", encoding="utf-8") as handle:
            text = handle.read()
        with open(log_path, "w", encoding="utf-8") as handle:
            handle.write(text.replace("vault created by vault_new.py", "vault created by hand"))
        r2 = run(me, ["check", "--project", proj])
        ok4 = r.returncode == 0 and r2.returncode == 4
        report(4, ok4, "code 0 puis code 4 après la fixture chaîne cassée",
               "codes " + str(r.returncode) + " puis " + str(r2.returncode))

        # 5: sealwiki.py init then check run as subprocesses with --project: codes 0 then 0.
        proj5 = os.path.join(tmp, "PROJ5")
        os.makedirs(proj5)
        a = run(sealwiki, ["init", "--project", proj5, "--name", "five"])
        b = run(sealwiki, ["check", "--project", proj5])
        ok5 = a.returncode == 0 and b.returncode == 0
        report(5, ok5, "sealwiki.py init puis check : codes 0 puis 0",
               "codes " + str(a.returncode) + " puis " + str(b.returncode))

        # 6: check on the fixture (two active entries of subject x): code 5.
        proj6 = os.path.join(tmp, "PROJ6")
        os.makedirs(proj6)
        vault_new.create(proj6, "six", "2026-12-03")
        log6 = os.path.join(proj6, "vault", "log.md")
        with open(log6, "r", encoding="utf-8") as handle:
            text6 = handle.read()
        for when, title in (("2026-12-03 10:01", "x1"), ("2026-12-03 10:02", "x2")):
            prev = chain_rules.entries(text6)[-1]["hash"]
            text6 += chain_rules.render(prev, when, title, [("Décision", "d"), ("Sujet", "x")])
        with open(log6, "w", encoding="utf-8") as handle:
            handle.write(text6)
        c6 = run(me, ["check", "--project", proj6])
        ok6 = c6.returncode == 5 and "CHECK ROUGE : sujet x : 2 entrées actives" in c6.stdout
        report(6, ok6, "check code 5 avec CHECK ROUGE : sujet x : 2 entrées actives",
               "code " + str(c6.returncode) + " stdout=" + repr(c6.stdout))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0 if failures == 0 else 1


ENTRY = _run_autotest
