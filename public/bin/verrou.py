#!/usr/bin/env python3
"""verrou.py – verrou de demarrage / cloture d'un projet sealwiki."""

import sys, os, json, glob, re, subprocess, tempfile, datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import vault_locate
import session_log
import r1_rules
import r1_guard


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


CWD = re.compile(rb'"cwd":\s*("(?:[^"\\]|\\.)*")')


def _worked_in(path, root):
    """True if a session may have worked in this project: its folders alone are read, not each of its events. Every
    start reads every session ever kept, and was slower each month (0.7.0)."""
    try:
        with open(path, "rb") as handle:
            found = set(CWD.findall(handle.read()))
        return any(vault_locate.resolve(folder)[0] == root for folder in map(json.loads, found) if folder)
    except (OSError, ValueError):
        return True  # in doubt, the whole session is read, as before


def sessions_of(root, current):
    sroot = session_log.sessions_root()
    pattern = os.path.join(sroot, "*", "*.jsonl")
    candidates = []
    for p in glob.glob(pattern):
        name = os.path.splitext(os.path.basename(p))[0]
        if name == current or not _worked_in(p, root):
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

    if not any(genre == "write" or r1_rules.gesture_in(command) for _, genre, command in r1_rules.executed_calls(entries)):
        return None  # only talk: its requests are kept, nobody is held for it

    gestes = r1_rules.missing_log(entries, r1_guard.exempt, landed=r1_guard.entry_landed)
    # lot 39 : rien ne manque => rien a rattraper, pas de blocage pour rien
    if not gestes:
        return None

    return {"session": current, "prev": prev, "ts": now(), "gestes": gestes}


def catchup_left(rdata):
    """What the catch-up still waits for: the gestures of the session before that no entry names, the notes of this
    session counted, not its own gestures (0.6.0; before, a second closing command was the only way out)."""
    before = r1_guard.load_entries(rdata.get("prev") or "")
    mine = r1_guard.load_entries(rdata["session"])
    notes = {e.get("id") for e in mine if e.get("event") == "tool_before"
             and re.search(r"journal[-_](add|ajout)", str(e.get("tool")) + str(e.get("input")))}
    missing = lambda entries: r1_rules.missing_log(entries, r1_guard.exempt, landed=r1_guard.entry_landed)
    old = {path for item in missing(before) for path in getattr(item, "paths", ())}
    return [item for item in missing(before + [e for e in mine if e.get("id") in notes])
            if not getattr(item, "paths", ()) or old & set(item.paths)]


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
        import local_only
        import memory_copy
        home = os.environ.get("SEALWIKI_HOME") or os.path.expanduser("~/.sealwiki")
        if os.path.isdir(home):
            local_only.hide(home)  # a home folder kept in git never takes the session journals along (0.7.0)
        memory_copy.sync(cwd, full=True)
        local_only.arm(cwd)
        local_only.arm_known()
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
            lines += ["- " + r1_rules.display_geste(g) for g in c["gestes"]]
            jpath = os.path.join(os.path.dirname(os.path.abspath(__file__)), "journal_add.py")
            lines.append(
                "Aucun autre travail tant que ce n'est pas soldé : une entrée par geste avec python3 "
                + jpath + " --vault " + vault + " --title T --field Decision=D"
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
                left = catchup_left(rdata)
                if not left:
                    os.remove(rpath)
                    return
                out = {
                    "decision": "block",
                    "reason": "RATTRAPAGE non soldé : écris l'entrée qui nomme ce travail d'une session précédente ("
                        + " | ".join(r1_rules.display_geste(g) for g in left) + ") avec python3 "
                        + os.path.join(os.path.dirname(os.path.abspath(__file__)), "journal_add.py") + "."
                }
                print(json.dumps(out, ensure_ascii=False))
    except Exception as exc:
        import verrou_ferme
        active = bool(payload.get("stop_hook_active")) if isinstance(payload, dict) else False
        out = verrou_ferme.stop_error(exc, active)
        if out:
            print(out)
        sys.exit(0)


# ─── --notice ───

def _cmd_notice():
    print("NAME: verrou.py")
    print("READS: <sessions>/overview-lu/<session>.json .sealwiki/rattrapage.json vault/overview.md vault/log.md sessions/*/*.jsonl (start: the project's sessions, to tell a dead one from a living one — lot 52)")
    print("WRITES: <sessions>/overview-lu/<session>.json .sealwiki/rattrapage.json vault/log.md (start: one requests entry per dead session, through requests_record.record — lot 52; close: the closing entry)")
    print("EXAMPLE: verrou.py start | pre | stop | --notice")



USAGE = "usage: verrou.py start | pre | stop | --notice"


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
    elif cmd == "--notice":
        _cmd_notice()
        sys.exit(0)
    else:
        print(USAGE, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    import i18n
    i18n.install()  # English unless the user or the system is French (0.3.0)
    main()
