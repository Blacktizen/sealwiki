"""Self-tests of public/bin/close_scope.py: python3 tests/run.py close_scope"""



def session_for_project(project: str) -> str | None:
    """
    Retourne le nom (sans .jsonl) du fichier de session le plus récent qui concerne le projet,
    ou None si aucun.
    """
    root = r1_rules.project_root(project)
    if root is None:
        return None
    root = os.path.abspath(root)

    vault_tuple = vault_locate.resolve(project)
    vault = os.path.abspath(vault_tuple[1])

    sessions_root = session_log.sessions_root()
    pattern = os.path.join(sessions_root, "*", "*.jsonl")
    candidates = glob.glob(pattern)

    relevant = []
    for filepath in candidates:
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue

                    # Critères d'appartenance
                    if obj.get("vault") and os.path.abspath(obj["vault"]) == vault:
                        relevant.append(filepath)
                        break
                    cwd = obj.get("cwd")
                    if cwd:
                        cwd_abs = os.path.abspath(cwd)
                        if cwd_abs == root or cwd_abs.startswith(root + os.sep):
                            if not nested_project(root, cwd_abs):
                                # a session run inside a nested project (a folder under root
                                # holding its own vault) is not the parent's to judge
                                # (2026-12-08, lot 13)
                                relevant.append(filepath)
                                break
                    inp = obj.get("input")
                    if isinstance(inp, str) and vault in inp:
                        relevant.append(filepath)
                        break
        except OSError:
            continue

    if not relevant:
        return None

    # Le plus récent par mtime
    latest = max(relevant, key=os.path.getmtime)
    name = os.path.basename(latest)
    if name.endswith(".jsonl"):
        name = name[:-6]
    return name


def _run_autotest() -> int:
    """Epreuves de la portee de la cloture : toutes les sessions du projet sont jugees,
    une exception ne fait plus planter le controle, la derniere cloture se reconnait par
    son debut de titre et sa ligne Manifeste (lot 7)."""
    import tempfile
    import time

    tmp = tempfile.mkdtemp()
    env = dict(os.environ)
    for k in list(env):
        if k.startswith("GIT_"):
            del env[k]
    env["SEALWIKI_SESSIONS"] = os.path.join(tmp, "sessions")
    env["SEALWIKI_HOME"] = os.path.join(tmp, "home")
    env["PYTHONPYCACHEPREFIX"] = os.path.join(tmp, "pycache")
    # le controle se deroule dans ce processus : les memes chemins lui sont donnes
    os.environ["SEALWIKI_SESSIONS"] = env["SEALWIKI_SESSIONS"]
    os.environ["SEALWIKI_HOME"] = env["SEALWIKI_HOME"]

    import vault_new
    proj = os.path.join(tmp, "proj")
    os.makedirs(proj)
    vault_new.create(proj, "demo", "2026-12-08")
    vault = os.path.join(proj, "vault")
    journal = os.path.join(os.path.dirname(os.path.abspath(__file__)), "journal_add.py")

    sdir = os.path.join(tmp, "sessions", "2026-12-08")
    os.makedirs(sdir, exist_ok=True)
    now = time.time()

    def session_file(name, lines, mtime):
        path = os.path.join(sdir, name + ".jsonl")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        os.utime(path, (mtime, mtime))
        return path

    # s_old : une ecriture (Write) sans entree de journal
    w_before = json.dumps({"ts": "2026-12-08T10:00:00+01:00", "cwd": proj,
                           "event": "tool_before", "tool": "Write", "id": "w1",
                           "input": json.dumps({"file_path": os.path.join(proj, "notes.md"),
                                                "content": "x"})})
    w_after = json.dumps({"ts": "2026-12-08T10:00:01+01:00", "event": "tool_after",
                          "tool": "Write", "id": "w1"})
    session_file("s_old", [w_before, w_after], now - 3600)

    # s_new : une simple relecture, rien a solder
    r_before = json.dumps({"ts": "2026-12-08T11:00:00+01:00", "cwd": proj,
                           "event": "tool_before", "tool": "Read", "id": "r1",
                           "input": json.dumps({"file_path": os.path.join(vault, "overview.md")})})
    r_after = json.dumps({"ts": "2026-12-08T11:00:01+01:00", "event": "tool_after",
                          "tool": "Read", "id": "r1"})
    session_file("s_new", [r_before, r_after], now)

    results = []

    # Epreuve 1 : les deux sessions du projet sont listees, la plus recente d'abord
    got1 = sessions_for_project(proj)
    ok1 = got1 == ["s_new", "s_old"]
    results.append("PASS 1: 2 sessions listees (recente d'abord)" if ok1
                   else "FAIL 1: attendu ['s_new', 's_old'] obtenu " + repr(got1))

    # Epreuve 2 : le geste de l'autre session est vu, le code n'est pas 0, la ligne nomme le fichier
    code2, lignes2 = strict_check(proj)
    ok2 = code2 != 0 and any("notes.md" in l for l in lignes2)
    results.append("PASS 2: close --check voit la session l'autre (notes.md)" if ok2
                   else "FAIL 2: attendu code!=0 + notes.md obtenu code=" + str(code2)
                        + " lignes=" + repr(lignes2))

    # Epreuve 3 : session_for_project garde son comportement (autres appelants)
    got3 = session_for_project(proj)
    ok3 = got3 == "s_new"
    results.append("PASS 3: session_for_project inchangee" if ok3
                   else "FAIL 3: attendu 's_new' obtenu " + repr(got3))

    # Epreuve 4 : une exception devient une ligne CLOSE CHECK ERROR, code 1, jamais un plantage
    original_check = close_check.check

    def boom(project, session):
        raise RuntimeError("banc")

    close_check.check = boom
    try:
        code4, lignes4 = strict_check(proj)
    except Exception as exc:  # le filet doit manquer : ici il doit agir
        code4, lignes4 = -1, [type(exc).__name__]
    finally:
        close_check.check = original_check
    ok4 = code4 == 1 and any(l.startswith("CLOSE CHECK ERROR: ") and "RuntimeError" in l
                             for l in lignes4)
    results.append("PASS 4: exception -> CLOSE CHECK ERROR, code 1" if ok4
                   else "FAIL 4: attendu code=1 + CLOSE CHECK ERROR obtenu code=" + str(code4)
                        + " lignes=" + repr(lignes4))

    # Epreuve 5 : apres une cloture scellee (avec Manifeste, comme close --seal), seules les
    # sessions modifiees apres restent jugees
    subprocess.run([sys.executable, "-I", journal, "--vault", vault,
                    "--title", "cl\u00f4ture scell\u00e9e", "--field", "Decision=sceau du banc",
                    "--field", "Manifeste=sceau-du-banc"],
                   capture_output=True, text=True, env=env)
    os.utime(os.path.join(sdir, "s_new.jsonl"), (now + 120, now + 120))
    os.utime(os.path.join(sdir, "s_old.jsonl"), (now - 3600, now - 3600))
    got5 = sessions_for_project(proj)
    code5, lignes5 = strict_check(proj)
    ok5 = got5 == ["s_new"] and code5 == 0
    results.append("PASS 5: la cloture scellee arrete les sessions plus anciennes" if ok5
                   else "FAIL 5: attendu ['s_new'] + code=0 obtenu " + repr(got5)
                        + " code=" + str(code5) + " lignes=" + repr(lignes5))

    # Epreuve 6 (lot 7) : une entree "clôture scellée" SANS Manifeste n'est pas une cloture
    log6 = os.path.join(tmp, "log6.md")
    with open(log6, "w", encoding="utf-8") as f:
        f.write("## [2026-12-08 10:00] cl\u00f4ture scell\u00e9e\nDecision: sceau sans manifeste\n")
    got6 = last_closing_time(log6)
    results.append("PASS 6: cloture sans Manifeste -> None" if got6 is None
                   else "FAIL 6: attendu None obtenu " + repr(got6))

    # Epreuve 7 (lot 7) : une entree "clôture" portant "Manifeste: abc" est une cloture scellee
    log7 = os.path.join(tmp, "log7.md")
    with open(log7, "w", encoding="utf-8") as f:
        f.write("## [2026-12-08 11:00] cl\u00f4ture\nManifeste: abc\n")
    got7 = last_closing_time(log7)
    ok7 = got7 == datetime.datetime(2026, 12, 8, 11, 0)
    results.append("PASS 7: cloture avec Manifeste -> sa date" if ok7
                   else "FAIL 7: attendu 2026-12-08 11:00 obtenu " + repr(got7))

    for r in results:
        print(r)
    return 0 if all(r.startswith("PASS") for r in results) else 1


_USAGE = "usage: close_scope.py --autotest"


if __name__ == "__main__":
    if "--autotest" in sys.argv:
        sys.exit(_run_autotest())
    print(_USAGE, file=sys.stderr)
    sys.exit(2)
