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


# ─── --notice ───

def _cmd_notice():
    print("NAME: verrou.py")
    print("READS: <sessions>/overview-lu/<session>.json .sealwiki/rattrapage.json vault/overview.md vault/log.md sessions/*/*.jsonl (start: the project's sessions, to tell a dead one from a living one — lot 52)")
    print("WRITES: <sessions>/overview-lu/<session>.json .sealwiki/rattrapage.json vault/log.md (start: one requests entry per dead session, through requests_record.record — lot 52; close: the closing entry)")
    print("EXAMPLE: verrou.py start | pre | stop | close [--project DIR] | --notice | --autotest")


# ─── --autotest ───

USAGE = "usage: verrou.py start | pre | stop | close [--project DIR] | --notice | --autotest"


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
    else:
        print(USAGE, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    import i18n
    i18n.install()  # English unless the user or the system is French (0.3.0)
    main()
