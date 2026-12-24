#!/usr/bin/env python3
"""verrou.py – verrou de demarrage / cloture d'un projet sealwiki."""

import sys, os, json, glob, re, subprocess, tempfile, datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import vault_locate
import session_log
import r1_rules
import r1_guard
import cloture_preuve
import journal_add


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def overview_path(vault):
    return os.path.join(vault, "overview.md")


def _sealwiki(root):
    d = os.path.join(root, ".sealwiki")
    os.makedirs(d, exist_ok=True)
    return d


def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)


def _overview_lu_path(session):
    # lot 51 (11/12): the read mark is stored per VAULT, in one file per session, next to the
    # session journals — a read done from any folder attached to the vault counts for every folder
    # attached to the same vault (two worktrees, a banc folder, .memoire pointing at the vault).
    return os.path.join(session_log.sessions_root(), "overview-lu", session + ".json")


def read_marked(vault, session):
    d = _read_json(_overview_lu_path(session))
    return d is not None and os.path.realpath(vault) in d


def mark_read(vault, session):
    d = _read_json(_overview_lu_path(session)) or {}
    d[os.path.realpath(vault)] = now()
    _write_json(_overview_lu_path(session), d)


def clear_read(vault, session):
    d = _read_json(_overview_lu_path(session)) or {}
    d.pop(os.path.realpath(vault), None)
    _write_json(_overview_lu_path(session), d)


ALIVE_MINUTES = 30


def sessions_of(root, current):
    sroot = session_log.sessions_root()
    pattern = os.path.join(sroot, "*", "*.jsonl")
    candidates = []
    for p in glob.glob(pattern):
        name = os.path.splitext(os.path.basename(p))[0]
        if name == current:
            continue
        entries = r1_guard.load_entries(name)
        if any(
            e.get("cwd") and vault_locate.resolve(e["cwd"])[0] == root
            for e in entries
        ):
            mtime = os.path.getmtime(p)
            # vivante : pas d'evenement end dans son journal, et journal touche il y a moins de ALIVE_MINUTES minutes
            # 2026-12-17 : une session reprise après un "end" (compaction, reprise) est vivante :
            # seul un "end" en DERNIER la dit finie.
            alive = not (entries and entries[-1].get("event") == "end")
            alive = alive and (datetime.datetime.now().timestamp() - mtime) < ALIVE_MINUTES * 60
            candidates.append((mtime, name, alive))
    candidates.sort(key=lambda x: -x[0])
    return candidates


def catchup(root, vault, current):
    # une session vivante n'est jamais rattrapee : elle soldera ses propres gestes
    prev_list = [t for t in sessions_of(root, current) if not t[2]]
    if not prev_list:
        return None
    prev = prev_list[0][1]
    entries = r1_guard.load_entries(prev)

    last_gesture_entry = None
    for entry, genre, commande in r1_rules.executed_calls(entries):
        is_gesture = (genre == "write") or (genre == "bash" and r1_rules.gesture_in(commande))
        if is_gesture:
            last_gesture_entry = entry

    if last_gesture_entry is None:
        return None

    idx = entries.index(last_gesture_entry)
    for e in entries[idx + 1:]:
        if e.get("event") == "close_sealed":
            return None

    gestes = r1_rules.missing_log(entries, r1_guard.exempt, landed=r1_guard.entry_landed)
    # lot 39 : rien ne manque => rien a rattraper, pas de blocage pour rien
    if not gestes:
        return None

    since = None
    for e in entries:
        if "ts" in e:
            since = e["ts"]
            break

    pages = cloture_preuve.changed_pages(root, vault, since)

    return {"session": current, "prev": prev, "ts": now(), "gestes": gestes, "pages": pages}


def targets_vault(payload, vault):
    if not vault:
        return False
    tool_name = payload.get("tool_name", "")
    tool_input = payload.get("tool_input", {})
    cwd = payload.get("cwd", "")
    vault_real = os.path.realpath(vault)

    if tool_name in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        raw_path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
        if not raw_path:
            return False
        abs_path = os.path.join(cwd, raw_path) if not os.path.isabs(raw_path) else raw_path
        abs_real = os.path.realpath(abs_path)
        return abs_real == vault_real or abs_real.startswith(vault_real + os.sep)

    if tool_name == "Bash":
        cmd = tool_input.get("command", "")
        # 2026-12-24 (0.5.9): the files the command really writes; a text that quotes "vault/" and ">" writes nothing
        import journal_guard
        import r1_rules
        hit = [t for t in journal_guard.write_targets("Bash", {"command": cmd}, cwd) if t != "<unknown>"]
        hit += r1_rules.log_vaults(cmd, cwd)
        reals = [os.path.realpath(os.path.join(cwd, t)) for t in hit]
        return any(t == vault_real or t.startswith(vault_real + os.sep) for t in reals)

    return False


# ─── sous-commandes crochet ───

def _cmd_start():
    try:
        payload = json.load(sys.stdin)
        cwd = payload.get("cwd", "")
        session_id = payload.get("session_id", "")
        import accueil_guard
        accueil_guard.at_start(cwd)  # les crochets du démarrage tournent ensemble : chacun s'en assure
        root, vault = vault_locate.resolve(cwd)
        if not root:
            return

        try:
            import projets_connus  # un projet ouvert une fois devient un projet connu (2026-12-04)
            projets_connus.record(root, vault)
        except Exception:
            pass

        clear_read(vault, session_id)  # the mark is reset at start-up, /clear and compaction (as before)

        c = catchup(root, vault, session_id)
        if c:
            _write_json(os.path.join(_sealwiki(root), "rattrapage.json"), c)

        # lot 52 (11/12) : un utilisateur parti sans dire "close" -- les demandes des
        # sessions deja mortes du projet vont au vault au demarrage suivant ; une session
        # vivante n'est jamais touchee (c'est son propre crochet SessionEnd qui l'enregistre).
        others = sessions_of(root, session_id)
        try:
            import requests_record
            requests_record.catch_up(cwd, session_id)
        except Exception:
            pass

        lines = []
        now_ts = datetime.datetime.now().timestamp()
        for mtime, name, alive in others:
            if not alive:
                continue
            n = int((now_ts - mtime) / 60)
            lines.append(
                "Une autre session est ouverte sur ce vault : " + name
                + " (active il y a " + str(n) + " min). Ne fais pas son rattrapage"
                " et n'écris pas d'entrée à sa place."
            )
        if c:
            lines.append("MODE RATTRAPAGE : la clôture de la session " + c["prev"] + " n'est pas scellée.")
            lines.append("Gestes sans entrée :")
            if c["gestes"]:
                for g in c["gestes"]:
                    lines.append("- " + r1_rules.display_geste(g))
            else:
                lines.append("- aucun")
            lines.append("Pages du vault modifiées depuis la dernière clôture scellée :")
            if c["pages"]:
                for p in c["pages"]:
                    lines.append("- " + p)
            else:
                lines.append("- aucune")
            jpath = os.path.join(os.path.dirname(os.path.abspath(__file__)), "journal_add.py")
            vpath = os.path.abspath(__file__)
            lines.append(
                "Aucun autre travail tant que ce n'est pas soldé : une entrée par geste avec python3 "
                + jpath + " --vault " + vault + " --title T --field Decision=D, relire "
                + overview_path(vault) + " avec l'outil Read, puis python3 " + vpath + " close --project " + root + "."
            )

        overview_text = ""
        try:
            with open(overview_path(vault), "r", encoding="utf-8") as f:
                overview_text = f.read()
        except FileNotFoundError:
            pass
        if overview_text and len(overview_text) <= 3000:
            # lot 51 (11/12): the whole overview is shown at start-up -> it counts as read for this session
            lines.append("OVERVIEW (" + overview_path(vault) + ") : montre en entier — la lecture est comptee, aucune relecture exigee.")
            lines.append(overview_text)
            mark_read(vault, session_id)
        else:
            # 2026-12-17 : la reprise montre déjà cette page ; la répéter coûtait 3000 caractères pour rien.
            lines.append("OVERVIEW (" + overview_path(vault) + ") : à relire avec l'outil Read avant toute écriture dans le vault.")

        texte = "\n".join(lines)
        out = {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": texte}}
        print(json.dumps(out, ensure_ascii=False))
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(0)


def _accueil(kind, payload):
    # 2026-12-24 : un dossier où l'on écrit a toujours une mémoire, sans dépendre de l'assistant.
    import accueil_guard
    out, vault = getattr(accueil_guard, kind)(payload)
    if vault:
        mark_read(vault, payload.get("session_id", ""))  # une page tout juste créée n'a rien à relire
    if out:
        print(out)


def _cmd_pre():
    payload = None
    try:
        payload = json.load(sys.stdin)
        cwd = payload.get("cwd", "")
        session_id = payload.get("session_id", "")
        root, vault = vault_locate.resolve(cwd)
        if not root:
            _accueil("pre", payload)
            return

        tool_name = payload.get("tool_name", "")
        tool_input = payload.get("tool_input", {})

        if tool_name == "Read":
            raw = tool_input.get("file_path", "")
            if raw:
                abs_p = os.path.join(cwd, raw) if not os.path.isabs(raw) else raw
                if os.path.realpath(abs_p) == os.path.realpath(overview_path(vault)):
                    mark_read(vault, session_id)
                    return

        import accueil_guard
        try:
            accueil_guard.attach_inner(tool_name, tool_input, cwd)  # a repository made inside the project is a part of it
        except (OSError, ValueError):
            pass

        import verrou_ferme  # a gap left at a second Stop blocks writes and gestures (2026-12-03)
        refus = verrou_ferme.open_gap_refusal(root, vault, tool_name, tool_input)
        if refus:
            print(refus)
            return

        if targets_vault(payload, vault) and not read_marked(vault, session_id):
            import refus_chaine  # a refused chained command says nothing of it ran (lot 55, 11/12)

            def _culprit(part):
                sub = dict(payload)
                sub_input = dict(tool_input) if isinstance(tool_input, dict) else {}
                sub_input["command"] = part
                sub["tool_input"] = sub_input
                return targets_vault(sub, vault)

            reason = refus_chaine.explain(
                "Écriture dans le vault refusée : relis d'abord "
                + overview_path(vault) + " avec l'outil Read (exigé après le démarrage, /clear ou une compaction).",
                tool_name, tool_input, _culprit)
            out = {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": reason
                }
            }
            print(json.dumps(out, ensure_ascii=False))
    except Exception as exc:
        import verrou_ferme  # fails CLOSED for writes, never for reads (2026-12-03)
        name = payload.get("tool_name") if isinstance(payload, dict) else None
        out = verrou_ferme.pre_error(name, exc)
        if out:
            print(out)
        sys.exit(0)


def _cmd_stop():
    payload = None
    try:
        payload = json.load(sys.stdin)
        cwd = payload.get("cwd", "")
        root, _ = vault_locate.resolve(cwd)
        if not root:
            _accueil("stop", payload)
            return

        rpath = os.path.join(_sealwiki(root), "rattrapage.json")
        if os.path.exists(rpath) and not payload.get("stop_hook_active"):
            # 2026-12-04 : le rattrapage appartient à LA session qui l'a reçu au démarrage ;
            # une autre session ouverte sur le même projet n'est pas bloquée à son Stop.
            rdata = None
            try:
                with open(rpath, "r", encoding="utf-8") as f:
                    rdata = json.load(f)
            except (OSError, ValueError):
                rdata = None
            if isinstance(rdata, dict) and rdata.get("session") == payload.get("session_id"):
                vpath = os.path.abspath(__file__)
                out = {
                    "decision": "block",
                    "reason": "RATTRAPAGE non soldé : écris une entrée par geste, relis l'overview, puis python3 "
                        + vpath + " close --project " + root + "."
                }
                print(json.dumps(out, ensure_ascii=False))
    except Exception as exc:
        import verrou_ferme
        active = bool(payload.get("stop_hook_active")) if isinstance(payload, dict) else False
        out = verrou_ferme.stop_error(exc, active)
        if out:
            print(out)
        sys.exit(0)


# ─── sous-commande close ───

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
        ts_min = datetime.datetime.fromisoformat(rdata["ts"]).replace(tzinfo=None, second=0, microsecond=0)
        log_path = os.path.join(vault, "log.md")
        compte = 0
        try:
            with open(log_path, "r", encoding="utf-8") as f:
                for line in f:
                    m = re.match(r"^## \[(\d{4}-\d\d-\d\d \d\d:\d\d)\] (.*)$", line)
                    if m:
                        date_str, title = m.group(1), m.group(2)
                        entry_dt = datetime.datetime.strptime(date_str, "%Y-%m-%d %H:%M")
                        if entry_dt >= ts_min and not title.startswith(("cl\u00f4ture", "closing")):
                            compte += 1
        except FileNotFoundError:
            pass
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


# ─── --notice ───

def _cmd_notice():
    print("NAME: verrou.py")
    print("READS: <sessions>/overview-lu/<session>.json .sealwiki/rattrapage.json vault/overview.md vault/log.md sessions/*/*.jsonl (start: the project's sessions, to tell a dead one from a living one — lot 52)")
    print("WRITES: <sessions>/overview-lu/<session>.json .sealwiki/rattrapage.json vault/log.md (start: one requests entry per dead session, through requests_record.record — lot 52; close: the closing entry)")
    print("EXAMPLE: verrou.py start | pre | stop | close [--project DIR] | --notice | --autotest")


# ─── --autotest ───

USAGE = "usage: verrou.py start | pre | stop | close [--project DIR] | --notice | --autotest"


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


# ─── entree principale ───

def main():
    args = sys.argv[1:]
    if not args:
        print(USAGE, file=sys.stderr)
        sys.exit(2)

    cmd = args[0]

    if cmd == "start":
        _cmd_start()
        sys.exit(0)
    elif cmd == "pre":
        _cmd_pre()
        sys.exit(0)
    elif cmd == "stop":
        _cmd_stop()
        sys.exit(0)
    elif cmd == "close":
        _cmd_close(args[1:])
    elif cmd == "--notice":
        _cmd_notice()
        sys.exit(0)
    elif cmd == "--autotest":
        _autotest()
    else:
        print(USAGE, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    if "--autotest" not in sys.argv:
        import i18n
        i18n.install()  # English unless the user or the system is French (0.3.0)
    main()
