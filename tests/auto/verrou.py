"""Self-tests of public/bin/verrou.py: python3 tests/run.py verrou"""
import journal_add


def _cmd_close(args):
    DIR = os.getcwd()
    i = 0
    while i < len(args):
        if args[i] == "--project" and i + 1 < len(args):
            DIR = args[i + 1]
            i += 2
        else:
            i += 1

    root, vault = vault_locate.resolve(DIR)
    if not root:
        print("pas de vault : " + DIR)
        sys.exit(3)

    sroot = session_log.sessions_root()
    pattern = os.path.join(sroot, "*", "*.jsonl")
    matches = glob.glob(pattern)
    if not matches:
        print("aucune session")
        sys.exit(3)
    import close_scope
    session = close_scope.session_for_project(DIR)  # the latest one of THIS project (2026-12-24: it was of any project)
    if not session:
        print("aucune session")
        sys.exit(3)

    # etape 1
    if not read_marked(vault, session):
        print("REFUS : overview non relue dans cette session : lis " + overview_path(vault) + " avec l'outil Read.")
        sys.exit(1)

    # etape 2
    entries = r1_guard.load_entries(session)
    manque = r1_rules.missing_log(entries, r1_guard.exempt, landed=r1_guard.entry_landed)
    if manque:
        print("REFUS : geste sans entrée : " + " | ".join(r1_rules.display_geste(m) for m in manque))
        sys.exit(1)

    # etape 3
    rpath = os.path.join(_sealwiki(root), "rattrapage.json")
    if os.path.exists(rpath):
        with open(rpath, "r", encoding="utf-8") as f:
            rdata = json.load(f)
        ts_min = datetime.datetime.fromisoformat(rdata["ts"])
        ts_min = (ts_min.astimezone() if ts_min.tzinfo else ts_min).replace(tzinfo=None, second=0, microsecond=0)
        import close_check
        compte = sum(1 for minute, text in close_check.log_entries(os.path.join(vault, "log.md"))
                     if minute >= ts_min and not text.startswith(("cl\u00f4ture", "closing")))
        if compte < len(rdata["gestes"]):
            print("REFUS : rattrapage non soldé : " + str(compte) + " entrée(s) sur " + str(len(rdata["gestes"])))
            sys.exit(1)

    # etape 4
    when = now()
    pages = cloture_preuve.seal(root, vault, session, when)

    rattrapage_etat = "soldé" if os.path.exists(rpath) else "aucun"
    code, message = journal_add.append_locked(  # one writer at a time (2026-12-03)
        vault,
        None,
        "clôture scellée",
        [
            ("Etapes", "overview relue ; aucun geste sans entrée ; rattrapage " + rattrapage_etat + " ; empreintes"),
            ("Pages", "; ".join(p + "=" + pages[p] for p in sorted(pages)) if pages else "aucune"),
        ]
    )
    if code != 0:
        print(message)
        sys.exit(1)

    session_log.append(session, {
        "ts": when,
        "session": session,
        "cwd": root,
        "vault": vault,
        "event": "close_sealed",
        "etapes": ["overview", "gestes", "rattrapage", "empreintes"],
        "pages": pages,
    })

    if os.path.exists(rpath):
        os.remove(rpath)

    print("CLÔTURE SCELLÉE : " + str(len(pages)) + " page(s), entrée ajoutée à log.md")
    sys.exit(0)


def _run_sub(args, stdin_data=None, env=None):
    cmd = [sys.executable, "-I", os.path.abspath(__file__)] + args
    result = subprocess.run(
        cmd,
        input=stdin_data,
        capture_output=True,
        text=True,
        env=env,
    )
    return result.stdout, result.stderr, result.returncode


def _autotest():
    import tempfile as _temp
    os.environ.setdefault("SEALWIKI_HOME", os.path.join(_temp.mkdtemp(), "home"))  # never the real one
    tmp = tempfile.mkdtemp()
    try:
        _autotest_body(tmp)
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


def _autotest_body(tmp):
    proj = os.path.join(tmp, "proj")
    vault_dir = os.path.join(proj, "vault")
    os.makedirs(vault_dir, exist_ok=True)
    os.makedirs(os.path.join(tmp, "sess"), exist_ok=True)
    os.makedirs(os.path.join(tmp, "anch"), exist_ok=True)
    os.makedirs(os.path.join(tmp, "home"), exist_ok=True)
    os.makedirs(os.path.join(tmp, "pyc"), exist_ok=True)
    vide = os.path.join(tmp, "vide")
    os.makedirs(vide, exist_ok=True)

    with open(os.path.join(vault_dir, "overview.md"), "w", encoding="utf-8") as f:
        # lot 51 (11/12): longer than 3000 chars — the start-up does NOT mark it read (epreuve 2 stays real)
        f.write("# demo\nREPERE-AUTOTEST\n" + "ligne de demonstration. " * 200 + "\n")
    with open(os.path.join(vault_dir, "log.md"), "w", encoding="utf-8") as f:
        f.write("# Log\n")

    env = dict(os.environ)
    env["SEALWIKI_SESSIONS"] = os.path.join(tmp, "sess")
    env["SEALWIKI_ANCHORS"] = os.path.join(tmp, "anch")
    env["SEALWIKI_HOME"] = os.path.join(tmp, "home")
    env["PYTHONPYCACHEPREFIX"] = os.path.join(tmp, "pyc")
    for k in list(env):
        if k.startswith("GIT_"):
            del env[k]

    START = json.dumps({"hook_event_name": "SessionStart", "session_id": "a1", "cwd": proj, "source": "startup"})
    WRITE = json.dumps({"hook_event_name": "PreToolUse", "session_id": "a1", "cwd": proj, "tool_name": "Write", "tool_use_id": "w1", "tool_input": {"file_path": proj + "/vault/notes.md", "content": "x"}})
    READ = json.dumps({"hook_event_name": "PreToolUse", "session_id": "a1", "cwd": proj, "tool_name": "Read", "tool_use_id": "r1", "tool_input": {"file_path": proj + "/vault/overview.md"}})
    STOP = json.dumps({"hook_event_name": "Stop", "session_id": "a1", "cwd": proj, "stop_hook_active": False})

    results = []

    # Epreuve 1 : start
    out, err, code = _run_sub(["start"], stdin_data=START, env=env)
    ok1 = code == 0
    try:
        parsed = json.loads(out)
        ctx = parsed["hookSpecificOutput"]["additionalContext"]
    except Exception:
        ctx = ""
    ok1 = ok1 and "OVERVIEW (" in ctx and "REPERE-AUTOTEST" not in ctx and "MODE RATTRAPAGE" not in ctx
    results.append(("PASS" if ok1 else "FAIL", 1, "OVERVIEW a relire, sans son texte (la reprise le montre), MODE RATTRAPAGE absent", repr(ctx[:80])))

    # Epreuve 2 : pre WRITE deny, pre READ, pre WRITE allowed
    out2a, _, _ = _run_sub(["pre"], stdin_data=WRITE, env=env)
    out2b, _, _ = _run_sub(["pre"], stdin_data=READ, env=env)
    out2c, _, _ = _run_sub(["pre"], stdin_data=WRITE, env=env)
    ok2 = "deny" in out2a and out2b.strip() == "" and out2c.strip() == ""
    results.append(("PASS" if ok2 else "FAIL", 2, "deny -> empty -> empty", repr(out2a[:60]) + " / " + repr(out2b[:40]) + " / " + repr(out2c[:40])))

    # Epreuve 5 : commande inconnue
    out5b, err5b, code5b = _run_sub(["bogus"], env=env)
    ok5 = code5b == 2 and USAGE in err5b
    results.append(("PASS" if ok5 else "FAIL", 5, "code2 usage", "code5b=" + str(code5b)))

    # Epreuves 6 et 7 (lot 39, 10/12) : catchup ne se declenche que si un geste manque.
    # 6 : chaque geste a son entree, cloture scellee, un geste vient apres le sceau (page du
    #     vault modifiee, journalisee elle aussi) : catchup rend None - pas de rattrapage.
    # 7 : une ecriture sans entree : catchup garde son rattrapage et nomme le fichier.
    import session_event
    root_real, vault_real = vault_locate.resolve(proj)

    def _sess_entry(session, payload):
        ts = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        full = dict(payload)
        full["session_id"] = session
        full["cwd"] = proj
        session_log.append(session, session_event.build(full, ts, vault_real, []))

    def _sess_write(session, call_id, path):
        _sess_entry(session, {"hook_event_name": "PreToolUse", "tool_name": "Write", "tool_use_id": call_id,
                              "tool_input": {"file_path": path, "content": "x"}})
        open(path, "w").write("x\n")
        _sess_entry(session, {"hook_event_name": "PostToolUse", "tool_name": "Write", "tool_use_id": call_id,
                              "tool_response": {"ok": True}})

    def _sess_jadd(session, call_id, title, field):
        cmd = ("python3 " + os.path.join(os.path.dirname(os.path.abspath(__file__)), "journal_add.py")
               + " --vault " + vault_real + ' --title "' + title + '" --field "' + field + '"')
        _sess_entry(session, {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_use_id": call_id,
                              "tool_input": {"command": cmd}})
        key, value = field.split("=", 1)
        journal_add.append(vault_real, now()[:16].replace("T", " "), title, [(key, value)])
        _sess_entry(session, {"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_use_id": call_id,
                              "tool_response": {"stdout": "", "stderr": "", "exit": 0}})

    # Epreuve 6 : rien ne manque apres le sceau -> pas de rattrapage
    _sess_entry("z6", {"hook_event_name": "SessionStart", "source": "startup"})
    _sess_write("z6", "w6a", os.path.join(proj, "a.txt"))
    _sess_jadd("z6", "b6a", "a.txt cree", "Decision=a.txt ecrit")
    session_log.append("z6", {"ts": now(), "session": "z6", "cwd": proj, "vault": vault_real,
                              "event": "close_sealed", "pages": {}})
    _sess_write("z6", "w6b", os.path.join(vault_real, "overview.md"))
    _sess_jadd("z6", "b6b", "overview range", "Decision=overview.md range")
    _sess_entry("z6", {"hook_event_name": "Stop", "stop_hook_active": False})
    _sess_entry("z6", {"hook_event_name": "SessionEnd", "reason": "exit"})
    c6 = catchup(root_real, vault_real, "z7")
    ok6 = c6 is None
    results.append(("PASS" if ok6 else "FAIL", 6, "catchup None quand chaque geste a son entree", repr(c6)[:140]))

    # Epreuve 7 : un geste sans entree garde son rattrapage
    _sess_entry("z8", {"hook_event_name": "SessionStart", "source": "startup"})
    _sess_write("z8", "w7a", os.path.join(proj, "b.txt"))
    _sess_entry("z8", {"hook_event_name": "Stop", "stop_hook_active": False})
    _sess_entry("z8", {"hook_event_name": "SessionEnd", "reason": "exit"})
    c7 = catchup(root_real, vault_real, "z9")
    ok7 = bool(c7) and any("b.txt" in g for g in c7.get("gestes", []))
    results.append(("PASS" if ok7 else "FAIL", 7, "catchup garde le rattrapage et nomme b.txt", repr(c7)[:140]))

    # Epreuve 8 (lot 51, 11/12) : un overview montre EN ENTIER au demarrage est lu :
    # l'ecriture dans le vault est permise sans Read.
    proj8 = os.path.join(tmp, "proj8")
    vault8 = os.path.join(proj8, "vault")
    os.makedirs(vault8, exist_ok=True)
    with open(os.path.join(vault8, "overview.md"), "w", encoding="utf-8") as f:
        f.write("# court\nREPERE-COURT\n")
    with open(os.path.join(vault8, "log.md"), "w", encoding="utf-8") as f:
        f.write("# Log\n")
    START8 = json.dumps({"hook_event_name": "SessionStart", "session_id": "a8", "cwd": proj8, "source": "startup"})
    WRITE8 = json.dumps({"hook_event_name": "PreToolUse", "session_id": "a8", "cwd": proj8, "tool_name": "Write", "tool_use_id": "w8", "tool_input": {"file_path": os.path.join(vault8, "notes.md"), "content": "x"}})
    out8s, _, _ = _run_sub(["start"], stdin_data=START8, env=env)
    out8, _, _ = _run_sub(["pre"], stdin_data=WRITE8, env=env)
    ok8 = "REPERE-COURT" in out8s and out8.strip() == ""
    results.append(("PASS" if ok8 else "FAIL", 8, "start marks a whole-shown overview: write allowed without Read", repr(out8[:60])))

    all_pass = True
    for status, num, expected, obtained in results:
        print(status + " " + str(num) + ": attendu " + expected + " | obtenu " + obtained)
        if status == "FAIL":
            all_pass = False

    sys.exit(0 if all_pass else 1)


ENTRY = _autotest
