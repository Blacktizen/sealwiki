"""Self-tests of public/bin/sealwiki.py: python3 tests/run.py sealwiki"""
import shutil
import tempfile


def _run_autotest():
    """Seventeen proofs, each run as a real subprocess with its real exit code, inside a temporary folder."""
    SETTINGS_PLUGIN = '{"enabledPlugins": {"sealwiki@sealwiki": true}}'
    # installed from this very source folder, so the install_check line is VERT (2026-12-03)
    INSTALLED_PLUGINS = json.dumps({"version": 2, "plugins": {"sealwiki@sealwiki": [
        {"scope": "user", "installPath": REPO, "version": VERSION}]}})
    SETTINGS_PROJECT = ('{"hooks": {"Stop": [{"hooks": [{"type": "command", '
                        '"command": "python3 -I /x/r1_guard.py"}]}]}}')
    tmp = tempfile.mkdtemp()
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("GIT_") and k != "CLAUDE_CONFIG_DIR"}  # the tester's own setup stays out
    env["SEALWIKI_HOME"] = os.path.join(tmp, "home")
    env["SEALWIKI_LATEST"] = ""  # no network in the autotest
    env["HOME"] = os.path.join(tmp, "home")
    env["PYTHONPYCACHEPREFIX"] = os.path.join(tmp, "pycache")
    me = os.path.abspath(__file__)
    failures = 0

    def run(args, stdin="", extra=None):
        e = dict(env)
        if extra:
            e.update(extra)
        return subprocess.run([sys.executable, "-I", me] + args, capture_output=True, text=True,
                              input=stdin, env=e, cwd=tmp)

    def report(index, ok, expected, got):
        nonlocal failures
        if not ok:
            failures += 1
        print(("PASS" if ok else "FAIL") + " epreuve " + str(index) + " : attendu " + expected + ", obtenu " + got)

    try:
        # the plugin fixtures make R1 VERT in the proofs that need a healthy project
        os.makedirs(os.path.join(tmp, "home", ".claude", "plugins"), exist_ok=True)
        with open(os.path.join(tmp, "home", ".claude", "settings.json"), "w", encoding="utf-8") as handle:
            handle.write(SETTINGS_PLUGIN)
        with open(os.path.join(tmp, "home", ".claude", "plugins", "installed_plugins.json"), "w", encoding="utf-8") as handle:
            handle.write(INSTALLED_PLUGINS)

        proj = os.path.join(tmp, "PROJ")
        new = subprocess.run([sys.executable, "-I", os.path.join(BIN, "vault_new.py"), "--root", proj, "--name", "demo"],
                             capture_output=True, text=True, env=env, cwd=tmp)
        subprocess.run([sys.executable, "-I", os.path.join(BIN, "close_cmd.py"), "--vault", os.path.join(proj, "vault")],
                       capture_output=True, text=True, env=env, cwd=tmp)
        # the closing doctor reads: a "clôture scellée" entry in log.md, as close --seal writes it
        # — with its Manifeste line, the only proof of a sealed close (lot 7, 2026-12-08)
        subprocess.run([sys.executable, "-I", os.path.join(BIN, "journal_add.py"), "--vault", os.path.join(proj, "vault"),
                        "--title", "clôture scellée", "--field", "Décision=clôture scellée",
                        "--field", "Manifeste=empreinte-du-banc"],
                       capture_output=True, text=True, env=env, cwd=tmp)

        # 1: a healthy project gives six VERT lines (garde-fous since 2026-12-03) and exit 0.
        r = run(["doctor", "--project", proj])
        n_green = sum(1 for ln in r.stdout.splitlines() if ln.startswith("VERT"))
        report(1, new.returncode == 0 and r.returncode == 0 and n_green == 8,
               "code 0 et 8 VERT", "code " + str(r.returncode) + " et " + str(n_green) + " VERT")

        # 2: a folder without a project gives exit 1 and a ROUGE vault line.
        empty = os.path.join(tmp, "VIDE")
        os.makedirs(empty)
        r = run(["doctor", "--project", empty])
        ok2 = r.returncode == 1 and any(ln.startswith("ROUGE vault") for ln in r.stdout.splitlines())
        report(2, ok2, "code 1 et ROUGE vault", "code " + str(r.returncode))

        # 3: one pending gap gives exit 1 and the text 1 manque.
        os.makedirs(os.path.join(proj, ".sealwiki"), exist_ok=True)
        with open(os.path.join(proj, ".sealwiki", "manques.jsonl"), "w", encoding="utf-8") as handle:
            handle.write(json.dumps({"geste": "commit"}) + "\n")
        r = run(["doctor", "--project", proj])
        report(3, r.returncode == 1 and "1 manque" in r.stdout, "code 1 et 1 manque",
               "code " + str(r.returncode) + (" avec 1 manque" if "1 manque" in r.stdout else " sans 1 manque"))

        # 4: --hook prints nothing outside a project, one JSON line inside one, exit 0 both times.
        # 2026-12-24 : proj est connu dès sa création ; « aucun projet connu » se mesure avec un registre vide.
        out = run(["doctor", "--hook"], stdin=json.dumps({"cwd": empty}), extra={"SEALWIKI_HOME": os.path.join(tmp, "home-vide")})
        inn = run(["doctor", "--hook"], stdin=json.dumps({"cwd": proj}))
        try:
            msg = json.loads(inn.stdout)["systemMessage"]
        except (ValueError, KeyError):
            msg = ""
        # 2026-12-08 (lot 6) : le bandeau neuf porte le nom de l'outil ; l'épreuve suit l'interface validée
        # (même précédent qu'0.2.15, commit 6d2b2da, quand la pastille est entrée dans le bandeau).
        # 2026-12-11 (lot 50): hors projet, sans projet connu, le message donne la commande exacte
        # (vrai dossier, nom du dossier) et ne pose plus la question nouveau/existant.
        ok4 = out.returncode == 0 and "vault_new.py --root " + empty + " --name VIDE" in out.stdout and "projet existant" not in out.stdout and inn.returncode == 0 and msg.startswith(BANDEAU) and CLOTURE in msg and "manque" not in msg
        report(4, ok4, "rien hors projet, JSON dans un projet, code 0", "codes " + str(out.returncode) + "/" + str(inn.returncode))

        # 5: an unknown subcommand is refused with exit 2.
        r = run(["bogus"])
        report(5, r.returncode == 2, "code 2", "code " + str(r.returncode))

        # 6: seal-history seals an unssealed log and doctor goes green.
        OLD6 = "# Log\n\n## [2025-01-01 10:00] ancien\nDecision: a\n"
        log_path = os.path.join(proj, "vault", "log.md")
        with open(log_path, "w", encoding="utf-8") as handle:
            handle.write(OLD6)
        r1 = run(["doctor", "--project", proj])
        r2 = run(["seal-history", log_path])
        r3 = run(["doctor", "--project", proj])
        has_rouge_r2_with_seal = any(ln.startswith("ROUGE R2") and "seal-history" in ln for ln in r1.stdout.splitlines())
        seal_ok = r2.returncode == 0
        no_rouge_r2 = not any(ln.startswith("ROUGE R2") for ln in r3.stdout.splitlines())
        ok6 = has_rouge_r2_with_seal and seal_ok and no_rouge_r2
        report(6, ok6, "ROUGE R2 avec seal-history, seal-history sort 0, plus de ROUGE R2",
               "ROUGE R2+seal-history=" + str(has_rouge_r2_with_seal) + ", seal-history=" + str(r2.returncode) + ", plus ROUGE R2=" + str(no_rouge_r2))

        # 7: close --check on a folder without a vault exits 3 with "pas de vault" in stderr;
        #    close --check on a project exits 0 or 1 with "CLÔTURE" on stdout.
        ARGS7 = ["close", "--check", "--project", proj, "--session", "aucune"]
        r7a = run(["close", "--check", "--project", empty])
        r7b = run(ARGS7)
        both_empty = (r7a.stdout == "" and r7a.stderr == "") or (r7b.stdout == "" and r7b.stderr == "")
        if both_empty:
            ok7 = False
        else:
            ok7 = (r7a.returncode == 3 and "pas de vault" in r7a.stderr) and \
                  (r7b.returncode in (0, 1) and "CLÔTURE" in r7b.stdout)
        report(7, ok7, "code 3 avec pas de vault en stderr ; code 0 ou 1 avec CLÔTURE en stdout",
               "code " + str(r7a.returncode) + " stderr=" + repr(r7a.stderr) + " ; code " + str(r7b.returncode) + " stdout=" + repr(r7b.stdout))

        # 8: an empty HOME gives the exact ROUGE R1 line; the two plugin fixtures give VERT.
        home_empty = os.path.join(tmp, "home_empty")
        os.makedirs(home_empty)
        r = run(["doctor", "--project", proj], extra={"HOME": home_empty})
        line8 = next((ln for ln in r.stdout.splitlines() if "R1" in ln), "")
        rouge8 = line8 == ("ROUGE R1 : crochets non installés dans Claude Code. "
                           "Pour corriger : claude plugin install sealwiki@sealwiki")
        home_fix = os.path.join(tmp, "home_fix")
        os.makedirs(os.path.join(home_fix, ".claude", "plugins"))
        with open(os.path.join(home_fix, ".claude", "settings.json"), "w", encoding="utf-8") as handle:
            handle.write(SETTINGS_PLUGIN)
        with open(os.path.join(home_fix, ".claude", "plugins", "installed_plugins.json"), "w", encoding="utf-8") as handle:
            handle.write(INSTALLED_PLUGINS)
        r = run(["doctor", "--project", proj], extra={"HOME": home_fix})
        vert8 = any(ln.startswith("VERT  R1") for ln in r.stdout.splitlines())
        ok8 = rouge8 and vert8
        report(8, ok8, "HOME vide : ROUGE R1 exact ; fixtures plugin : VERT R1",
               "ROUGE=" + str(rouge8) + " VERT=" + str(vert8))

        # 9: the project settings.json fixture with r1_guard.py on Stop installs the hooks, empty HOME.
        proj9 = os.path.join(tmp, "PROJ9")
        os.makedirs(os.path.join(proj9, ".claude"))
        with open(os.path.join(proj9, ".claude", "settings.json"), "w", encoding="utf-8") as handle:
            handle.write(SETTINGS_PROJECT)
        r = run(["doctor", "--project", proj9], extra={"HOME": home_empty})
        vert9 = any(ln.startswith("VERT  R1") for ln in r.stdout.splitlines())
        report(9, vert9, "fixture hooks.Stop du projet : VERT R1", "VERT R1=" + str(vert9))

        # 10: a vault found in a parent is announced on the VERT vault line.
        sub10 = os.path.join(proj, "sous-dossier")
        os.makedirs(sub10, exist_ok=True)
        r = run(["doctor", "--project", sub10])
        line10 = next((ln for ln in r.stdout.splitlines() if ln.startswith("VERT  vault")), "")
        ok10 = (" (trouvé dans un parent, hors du dossier courant : " + proj + ")" in line10)
        report(10, ok10, "VERT vault avec (trouvé dans un parent, hors du dossier courant : ...)",
               "ligne=" + repr(line10))

        # 11: version prints exactly "sealwiki " + VERSION + " (format 1, api 1.0)" and exits 0.
        r = run(["version"])
        ok11 = r.returncode == 0 and r.stdout == "sealwiki " + VERSION + " (format 1, api 1.0)\n"
        report(11, ok11, "code 0 et stdout 'sealwiki " + VERSION + " (format 1, api 1.0)'",
               "code " + str(r.returncode) + " stdout=" + repr(r.stdout))

        # 12: compte.py copied into SEALWIKI_HOME/modules is listed by modules,
        #     and compte --project on a fresh vault prints "1 entrées" with exit 0.
        #     A pip install ships no examples/ folder: the proof is skipped, not failed.
        modules_dir = os.path.join(tmp, "home", "modules")
        os.makedirs(modules_dir, exist_ok=True)
        example_compte = os.path.join(REPO, "examples", "modules", "compte.py")
        if not os.path.exists(example_compte):
            print("SKIP épreuve des modules : examples/ absent (installation pip)")
        else:
            shutil.copy(example_compte, modules_dir)
            proj12 = os.path.join(tmp, "PROJ12")
            subprocess.run([sys.executable, "-I", os.path.join(BIN, "vault_new.py"), "--root", proj12, "--name", "demo12"],
                           capture_output=True, text=True, env=env, cwd=tmp)
            r = run(["modules"])
            listed = r.returncode == 0 and "MODULE compte : compte les entrées scellées du journal" in r.stdout
            r2 = run(["compte", "--project", proj12])
            ok12 = listed and r2.returncode == 0 and "1 entrées" in r2.stdout
            report(12, ok12, "modules liste compte ; compte sort 0 avec '1 entrées'",
                   "liste=" + str(listed) + " code=" + str(r2.returncode) + " stdout=" + repr(r2.stdout))

        # 13: futur.py (requires_format 99) and casse.py (raises) are ignored:
        #     modules exits 0 with two "ignoré" lines; futur exits 2 without running.
        with open(os.path.join(modules_dir, "futur.py"), "w", encoding="utf-8") as handle:
            handle.write("SEALWIKI_MODULE = {'name': 'futur', 'requires_format': 99, 'summary': 'x'}\n"
                         "def run(argv):\n    print('NE DOIT PAS TOURNER')\n    return 0\n")
        with open(os.path.join(modules_dir, "casse.py"), "w", encoding="utf-8") as handle:
            handle.write("raise RuntimeError('boum')\n")
        r = run(["modules"])
        n_ignore = r.stdout.count("ignoré")
        r2 = run(["futur"])
        ok13 = (r.returncode == 0 and n_ignore == 2
                and r2.returncode == 2 and "NE DOIT PAS TOURNER" not in r2.stdout)
        report(13, ok13, "modules code 0 avec 2 fois 'ignoré' ; futur code 2 sans s'exécuter",
               "code=" + str(r.returncode) + " ignoré=" + str(n_ignore)
               + " ; futur code=" + str(r2.returncode) + " exécuté=" + str("NE DOIT PAS TOURNER" in r2.stdout))

        # 14: vault_new writes a SCHEMA.md that starts with format_version: 1.
        proj14 = os.path.join(tmp, "PROJ14")
        r = subprocess.run([sys.executable, "-I", os.path.join(BIN, "vault_new.py"), "--root", proj14, "--name", "demo14"],
                           capture_output=True, text=True, env=env, cwd=tmp)
        first14 = ""
        try:
            with open(os.path.join(proj14, "vault", "SCHEMA.md"), "r", encoding="utf-8") as handle:
                first14 = handle.read().split("\n")[0]
        except OSError:
            pass
        ok14 = r.returncode == 0 and first14 == "format_version: 1"
        report(14, ok14, "SCHEMA.md commence par 'format_version: 1'",
               "code " + str(r.returncode) + " première ligne=" + repr(first14))

        # 15: compte without a vault prints "aucun vault" and exits 3.
        vide15 = os.path.join(tmp, "VIDE15")
        os.makedirs(vide15)
        r = run(["compte", "--project", vide15])
        ok15 = r.returncode == 3 and "aucun vault" in r.stdout
        report(15, ok15, "code 3 avec 'aucun vault'",
               "code " + str(r.returncode) + " stdout=" + repr(r.stdout))

        # 16: a torn last entry is removed by repair, saved to .sealwiki/repair-*.txt, check passes after.
        import glob
        proj16 = os.path.join(tmp, "PROJ16")
        subprocess.run([sys.executable, "-I", os.path.join(BIN, "vault_new.py"), "--root", proj16, "--name", "demo16"],
                       capture_output=True, text=True, env=env, cwd=tmp)
        with open(os.path.join(proj16, "vault", "log.md"), "a", encoding="utf-8") as handle:
            handle.write("\n## [2026-12-08 01:00] half writ")
        r = run(["repair", "--project", proj16])
        r2 = run(["check", "--project", proj16])
        saved16 = glob.glob(os.path.join(proj16, ".sealwiki", "repair-*.txt"))
        torn16 = ""
        if len(saved16) == 1:
            with open(saved16[0], "r", encoding="utf-8") as handle:
                torn16 = handle.read()
        ok16 = (r.returncode == 0 and "REPAIRED" in r.stdout and r2.returncode == 0
                and len(saved16) == 1 and "half writ" in torn16)
        report(16, ok16, "repair code 0 'REPAIRED' ; check code 0 ; un repair-*.txt contenant 'half writ'",
               "repair=" + str(r.returncode) + " check=" + str(r2.returncode)
               + " saved=" + str(saved16) + " torn=" + repr(torn16))

        # 17: init lists .sealwiki/ in .gitignore, exactly once, even after a second init.
        proj17 = os.path.join(tmp, "PROJ17")
        os.makedirs(proj17)
        r17a = run(["init", "--project", proj17, "--name", "demo17"])
        r17b = run(["init", "--project", proj17, "--name", "demo17"])
        gi17 = ""
        try:
            with open(os.path.join(proj17, ".gitignore"), "r", encoding="utf-8") as handle:
                gi17 = handle.read()
        except OSError:
            pass
        n17 = sum(1 for ln in gi17.splitlines() if ln.strip() == ".sealwiki/")
        ok17 = r17a.returncode == 0 and r17b.returncode == 3 and n17 == 1
        report(17, ok17, "init code 0 ; 2e init code 3 ; '.sealwiki/' une seule fois dans .gitignore",
               "init=" + str(r17a.returncode) + " 2e init=" + str(r17b.returncode)
               + " lignes .sealwiki/=" + str(n17))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0 if failures == 0 else 1


ENTRY = _run_autotest
