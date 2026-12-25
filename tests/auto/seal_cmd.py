"""Self-tests of public/bin/seal_cmd.py: python3 tests/run.py seal_cmd"""
import tempfile
import shutil
import close_check


def _run_autotest():
    """Five proofs, each run as a real subprocess with its real exit code, inside a temporary folder."""
    tmp = tempfile.mkdtemp()
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["SEALWIKI_HOME"] = os.path.join(tmp, "home")
    env["SEALWIKI_SESSIONS"] = os.path.join(tmp, "sessions")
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
        print(("PASS" if ok else "FAIL") + " epreuve " + str(index) + " : attendu " + expected
              + ", obtenu " + got)

    def read_bytes(path):
        try:
            with open(path, "rb") as handle:
                return handle.read()
        except OSError:
            return None

    try:
        import vault_new

        proj = os.path.join(tmp, "PROJ")
        vault_new.create(proj, "demo", "2026-12-03")
        vault = os.path.join(proj, "vault")
        with open(os.path.join(vault, "raw", "a.txt"), "w", encoding="utf-8") as handle:
            handle.write("source\n")
        with open(os.path.join(vault, "sources.md"), "a", encoding="utf-8") as handle:
            handle.write("- raw/a.txt\n")  # a raw file must be cited: the seal runs vault_check since 2026-12-03
        log_path = os.path.join(vault, "log.md")
        manifest_path = os.path.join(proj, ".sealwiki", "manifest.json")

        # 1: seal on a fresh vault with the raw fixture: code 0, manifest.json holding raw a.txt,
        #    last journal entry titled clôture with Manifeste = sha256 of the manifest file.
        r = run(me, ["seal", "--project", proj])
        data = read_bytes(manifest_path)
        stored = None
        try:
            stored = json.loads(data.decode("utf-8"))
        except (AttributeError, ValueError, UnicodeDecodeError):
            pass
        sha_file = _sha(data) if data is not None else ""
        log_text = (read_bytes(log_path) or b"").decode("utf-8")
        ents = chain_rules.entries(log_text)
        last = ents[-1]["body"] if ents else ""
        ok1 = (r.returncode == 0 and isinstance(stored, dict)
               and stored.get("raw", {}).get("a.txt") == _sha(b"source\n")
               and "clôture" in last and "Manifeste: " + sha_file in last)
        report(1, ok1, "code 0, manifest.json avec raw a.txt, derniere entree cloture avec Manifeste=sha du fichier",
               "code " + str(r.returncode)
               + " raw=" + repr(stored.get("raw") if isinstance(stored, dict) else None)
               + " Manifeste=" + str("Manifeste: " + sha_file in last))

        # 2: a second seal: code 0, DÉJÀ SCELLÉ, log.md unchanged byte for byte.
        before2 = read_bytes(log_path)
        r = run(me, ["seal", "--project", proj])
        after2 = read_bytes(log_path)
        ok2 = r.returncode == 0 and "DÉJÀ SCELLÉ" in r.stdout and before2 == after2
        report(2, ok2, "code 0, DÉJÀ SCELLÉ, log.md inchangé octet pour octet",
               "code " + str(r.returncode) + " stdout=" + repr(r.stdout)
               + " inchangé=" + str(before2 == after2))

        # 3: a.txt modified: verify_manifest returns code 7 with the rouge line.
        with open(os.path.join(vault, "raw", "a.txt"), "w", encoding="utf-8") as handle:
            handle.write("modifié\n")
        r = run(me, ["verify", "--project", proj])
        ok3 = r.returncode == 7 and "CHECK ROUGE : raw modifié : a.txt" in r.stdout
        report(3, ok3, "code 7 avec CHECK ROUGE : raw modifié : a.txt",
               "code " + str(r.returncode) + " stdout=" + repr(r.stdout))

        # 4: with the manque fixture: seal returns 6, log.md unchanged.
        ts4 = (datetime.datetime.now() + datetime.timedelta(minutes=5)).isoformat()
        with open(os.path.join(proj, ".sealwiki", "manques.jsonl"), "w", encoding="utf-8") as handle:
            handle.write(json.dumps({"ts": ts4, "session": "s9", "geste": "git commit -m x"}) + "\n")
        before4 = read_bytes(log_path)
        r = run(me, ["seal", "--project", proj])
        after4 = read_bytes(log_path)
        ok4 = (r.returncode == 6 and before4 == after4
               and "SCEAU REFUSÉ : clôture non faite" in r.stdout)
        report(4, ok4, "code 6 avec SCEAU REFUSÉ, log.md inchangé octet pour octet",
               "code " + str(r.returncode) + " stdout=" + repr(r.stdout)
               + " inchangé=" + str(before4 == after4))

        # 5: sealwiki.py close --seal --project run as a subprocess: code 0.
        proj5 = os.path.join(tmp, "PROJ5")
        vault_new.create(proj5, "cinq", "2026-12-03")
        with open(os.path.join(proj5, "vault", "raw", "a.txt"), "w", encoding="utf-8") as handle:
            handle.write("source\n")
        with open(os.path.join(proj5, "vault", "sources.md"), "a", encoding="utf-8") as handle:
            handle.write("- raw/a.txt\n")
        r = run(sealwiki, ["close", "--seal", "--project", proj5])
        ok5 = r.returncode == 0 and "SCEAU POSÉ" in r.stdout
        report(5, ok5, "sealwiki.py close --seal --project : code 0",
               "code " + str(r.returncode) + " stdout=" + repr(r.stdout))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0 if failures == 0 else 1


ENTRY = _run_autotest
