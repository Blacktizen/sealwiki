"""Self-tests of public/bin/verrou.py: python3 tests/run.py verrou"""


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

    # Epreuve 3 : rattrapage + stop block + close refuse
    sealwiki = os.path.join(proj, ".sealwiki")
    os.makedirs(sealwiki, exist_ok=True)
    rdata = {"session": "a1", "prev": "z", "ts": "2026-12-03T10:00:00+01:00", "gestes": ["git push"], "pages": []}
    with open(os.path.join(sealwiki, "rattrapage.json"), "w", encoding="utf-8") as f:
        json.dump(rdata, f, ensure_ascii=False)

    out3s, _, _ = _run_sub(["stop"], stdin_data=STOP, env=env)
    _run_sub(["pre"], stdin_data=READ, env=env)

    os.environ["SEALWIKI_SESSIONS"] = os.path.join(tmp, "sess")
    session_log.append("a1", {"ts": "2026-12-03T10:00:00+01:00", "session": "a1", "cwd": proj, "event": "start"})

    out3c, err3c, code3c = _run_sub(["close", "--project", proj], env=env)
    ok3 = "block" in out3s and code3c == 1 and "rattrapage non soldé" in out3c
    results.append(("PASS" if ok3 else "FAIL", 3, "block + code1 rattrapage non soldé", repr(out3s[:60]) + " | " + repr(out3c[:80]) + " code=" + str(code3c)))

    # Epreuve 4 : journal_add + close succes + stop vide
    journal_add.add if hasattr(journal_add, "add") else None  # noqa
    journal_add.append(vault_dir, "2026-12-03 10:05", "rattrapage", [("Decision", "d")])

    out4c, _, code4c = _run_sub(["close", "--project", proj], env=env)
    with open(os.path.join(vault_dir, "log.md"), "r", encoding="utf-8") as f:
        log_content = f.read()
    ok4_log = "clôture scellée" in log_content
    ok4_rattrapage = not os.path.exists(os.path.join(sealwiki, "rattrapage.json"))
    out4s, _, _ = _run_sub(["stop"], stdin_data=STOP, env=env)
    ok4_stop = out4s.strip() == ""
    ok4 = code4c == 0 and "CLÔTURE SCELLÉE" in out4c and ok4_log and ok4_rattrapage and ok4_stop
    results.append(("PASS" if ok4 else "FAIL", 4, "CLÔTURE SCELLÉE + log + rattrapage gone + stop empty", repr(out4c[:60])))

    # Epreuve 5 : close vide + bogus
    out5a, _, code5a = _run_sub(["close", "--project", vide], env=env)
    out5b, err5b, code5b = _run_sub(["bogus"], env=env)
    ok5 = code5a == 3 and "pas de vault" in out5a and code5b == 2 and USAGE in err5b
    results.append(("PASS" if ok5 else "FAIL", 5, "code3 + pas de vault + code2 usage", "code5a=" + str(code5a) + " " + repr(out5a[:60]) + " code5b=" + str(code5b)))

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
