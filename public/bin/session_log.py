#!/usr/bin/env python3
"""Claude Code hook: writes each session event as one sealed line, keeps the head apart, checks a log."""

import os
import sys
import json
import glob
import fcntl
import tempfile
import shutil
import subprocess
import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import session_chain
import session_event


def sessions_root():
    val = os.environ.get("SEALWIKI_SESSIONS")
    if val:
        return val
    # SEALWIKI_HOME now routes the log; SEALWIKI_SESSIONS still wins.
    home = os.environ.get("SEALWIKI_HOME")
    if home:
        return os.path.join(home, "sessions")
    return os.path.join(os.path.expanduser("~"), ".sealwiki", "sessions")


def anchors_root():
    val = os.environ.get("SEALWIKI_ANCHORS")
    if val:
        return val
    return sessions_root().rstrip("/") + "-anchors"


def log_path(session):
    matches = sorted(glob.glob(os.path.join(sessions_root(), "*", session + ".jsonl")))
    if matches:
        return matches[0]
    return os.path.join(sessions_root(), datetime.datetime.now().strftime("%Y-%m-%d"), session + ".jsonl")


def anchor_path(session):
    return os.path.join(anchors_root(), session + ".head.json")


def read_lines(path):
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as fh:
        return [line.rstrip("\n") for line in fh]


def read_anchor(session):
    apath = anchor_path(session)
    if not os.path.exists(apath):
        return None
    with open(apath, "r", encoding="utf-8") as fh:
        return json.load(fh)


def find_vault(cwd):
    import vault_locate
    return vault_locate.resolve(cwd)[1]


def append(session, entry):
    path = log_path(session)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    handle = open(path, "a+", encoding="utf-8")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX)
        handle.seek(0)
        raw = handle.read()
        lines = [line for line in raw.split("\n") if line.strip()]
        last = None
        torn = None
        if lines:
            try:
                last = json.loads(lines[-1])
            except ValueError:
                torn = lines[-1]
        if torn is not None:
            # A crash left a half line at the end: it must not blind the log.
            # Keep its raw text in <log>.torn, cut the file back to the last line
            # that still reads, and chain a repair event before the new one (2026-12-08).
            with open(path + ".torn", "a", encoding="utf-8") as tf:
                tf.write(torn + "\n")
                tf.flush()
                os.fsync(tf.fileno())
            cut, pos, last = 0, 0, None
            for chunk in raw.splitlines(keepends=True):
                pos += len(chunk.encode("utf-8"))
                if not chunk.strip():
                    continue
                try:
                    last = json.loads(chunk)
                except ValueError:
                    continue  # a torn line in the middle is not touched here
                cut = pos
            handle.truncate(cut)
            handle.seek(0, 2)
            repair = session_chain.seal(last, {"kind": "repair", "torn": torn[:200]})
            handle.write(session_chain.canonical(repair) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
            last = repair
        line = session_chain.seal(last, entry)
        handle.seek(0, 2)
        handle.write(session_chain.canonical(line) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        _write_anchor(session, line)  # still under the lock: the anchor never lags the head (2026-12-03)
    finally:
        handle.close()  # closing releases the lock
    return line


def _write_anchor(session, line):
    os.makedirs(anchors_root(), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=anchors_root())
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tmpf:
            tmpf.write(json.dumps({"seq": line["seq"], "hash": line["hash"]}))
        os.replace(tmp, anchor_path(session))
    except Exception:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return line


def check(session):
    path = log_path(session)
    if not os.path.exists(path):
        return (3, "SESSION LOG MISSING " + session)
    lines = read_lines(path)
    ok, n, bad, reason = session_chain.verify(lines)
    if not ok:
        return (6, "SESSION LOG BROKEN: " + reason)
    anchor = read_anchor(session)
    if anchor is None and n > 0:
        return (6, "SESSION LOG BROKEN: anchor MISSING")
    verdict = session_chain.anchor_verdict(anchor, lines)
    if verdict in ("TRUNCATED", "REWRITTEN"):
        return (6, "SESSION LOG BROKEN: anchor " + verdict)
    return (0, "SESSION LOG OK " + str(n) + " lines, anchor " + verdict)


def run_hook(text):
    payload = json.loads(text)
    if not isinstance(payload, dict):
        raise ValueError("payload is not a JSON object")
    session = payload.get("session_id", "")
    if not session:
        raise ValueError("no session_id")
    transcript_lines = []
    if payload.get("hook_event_name") == "Stop":
        tpath = payload.get("transcript_path", "")
        if tpath and os.path.isfile(tpath):
            transcript_lines = read_lines(tpath)
    now = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    entry = session_event.build(payload, now, find_vault(payload.get("cwd", "")), transcript_lines)
    if entry.get("vault"):
        import projets_connus  # which memory it was: another project may take the same folder later (2026-12-25)
        entry["memory"] = projets_connus.memory_id(entry["vault"])
    frame_snapshots(entry, payload)
    line = append(session, entry)
    if payload.get("hook_event_name") == "Stop":
        end_of_turn(payload.get("cwd") or "", session)
    if payload.get("hook_event_name") in ("PostToolUse", "PostToolUseFailure") and payload.get("tool_name") == "Bash":
        welcome(payload, session)
    return line


def welcome(payload, session):
    """The memory of the project folder this command has just made (accueil_guard.after)."""
    home = os.environ.get("SEALWIKI_HOME") or os.path.join(os.path.expanduser("~"), ".sealwiki")
    if not os.path.exists(os.path.join(home, "accueil", os.path.basename(payload.get("tool_use_id") or "") + ".txt")):
        return
    try:
        import accueil_guard
        out, vaults = accueil_guard.after(payload)
        for vault in vaults:
            import verrou
            verrou.mark_read(vault, session)
        if out:
            print(out)
    except Exception:
        pass


def end_of_turn(cwd, session):
    """The turn is over: a Bash call that never came back never acted (it was refused at
    PreToolUse, or the session died with it). Its before-snapshot is not the trace of a gesture
    - erase it (2026-12-08, lot 9). Never blocks the turn."""
    try:
        import snap_writes
        entries = []
        for raw in read_lines(log_path(session)):
            raw = raw.strip()
            if not raw:
                continue
            try:
                obj = json.loads(raw)
            except (json.JSONDecodeError, ValueError):
                continue
            if isinstance(obj, dict):
                entries.append(obj)
        snap_writes.drop_unreturned(cwd, entries)
    except Exception:
        pass


def frame_snapshots(entry, payload):
    """A Bash call is framed by two snapshots of the project: what changed inside it is a write
    (2026-12-08, 0.4.2 lot 3). The snapshot never blocks the tool: no cwd, no git project, no vault,
    a delay over 5 s or any error leaves nothing, and the tool runs as if this hook were absent."""
    cwd = payload.get("cwd") or ""
    if not cwd or entry.get("tool") != "Bash":
        return
    # the line says the snapshot was ATTEMPTED here: a session recorded before this marker
    # never attempted one, and its commands are not opaque (2026-12-08, 0.4.6 lot 17)
    entry["snap_tried"] = True
    try:
        import snap_writes
        if entry.get("event") == "tool_before":
            snap_writes.take(cwd, entry.get("id", ""))
            snap_writes.take_others(cwd, entry.get("id", ""), str((payload.get("tool_input") or {}).get("command") or ""))
        elif entry.get("event") == "tool_after":
            found, framed, gestures = snap_writes.finish_full(cwd, entry.get("id", ""))
            if framed:
                # an empty list recorded here means "the two snapshots saw no change" -
                # the absence of the field means "never framed" (2026-12-08, 0.4.2 lot 4)
                entry["snap_writes"] = found
                # HEAD and the refs read in the same instantane: a commit, a moved ref or a
                # tag made by a script shows here and nowhere else (2026-12-08, lot 11)
                entry["snap_refs"] = gestures
            paths, refs = snap_writes.finish_others(entry.get("id", ""))
            if paths or refs:
                entry["snap_writes"] = entry.get("snap_writes", []) + paths
                entry["snap_refs"] = entry.get("snap_refs", []) + list(refs)
                entry["snap_ref_roots"] = refs
    except Exception:
        pass


_NOTICE = (
    "NAME      session_log.py - the Claude Code hook that writes every session event as one sealed line of the session log, keeps the log head apart, and checks a log.\n"
    "READS     the hook payload on stdin; its transcript on Stop; SEALWIKI_SESSIONS (default $SEALWIKI_HOME/sessions, else ~/.sealwiki/sessions) and SEALWIKI_ANCHORS (default the same path + \"-anchors\").\n"
    "WRITES    one line to <sessions>/<date>/<session>.jsonl and the head to <anchors>/<session>.head.json; errors.log on failure; around a Bash call, the before snapshot of the project in <project>/.sealwiki/instantanes/<tool_use_id>.json plus the start folder of the call in <sessions>/instantanes-index/<tool_use_id>.txt, both erased at PostToolUse. Exit 0 written or log OK, 1 hook down, 2 usage, 3 log missing, 6 log broken.\n"
    "EXAMPLE   python3 session_log.py --check 4f1c2a9e\n"
    "PITFALLS  2026-09-19 the log is the only proof of what the session did: a line rewritten, removed or cut at the end is reported, never repaired.\n"
    "          A failing hook exits 1 and writes errors.log: it never fails in silence.\n"
    "          2026-12-08 what a Bash call really changed comes from two snapshots (snap_writes), not from reading the command: the difference lands in the tool_after line as snap_writes; an empty snap_writes means the snapshots saw no change, a missing field means the call was never framed (0.4.2 lot 4).\n"
    "          2026-12-08 the same instantane reads HEAD and the refs: a commit, a moved ref or a tag made by a script run by its name lands in the tool_after line as snap_refs (lot 11).\n"
    "          2026-12-08 a Bash line records snap_tried true when the snapshot was attempted: a session recorded before this marker has no such line, and its commands are NOT opaque (0.4.6 lot 17).\n"
    "          2026-12-09 a command that cd-s into another folder returns its tool_after with that other cwd: the index under <sessions>/instantanes-index names the folder the call started in, so its two snapshots stay together (0.4.8 lot 28).\n"
)

_USAGE = "usage: session_log.py [--check SESSION] | --notice | --autotest   (no argument: hook mode, reads the hook payload on stdin)"


def _autotest():
    START = {"session_id": "s1", "cwd": "", "hook_event_name": "SessionStart", "source": "startup"}
    BEFORE = {"session_id": "s1", "cwd": "", "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_use_id": "t1", "tool_input": {"command": "git status"}}

    base = tempfile.mkdtemp()
    # HOME and SEALWIKI_HOME are pinned to base so the new block lines stay inside the temporary working folder.
    base2 = tempfile.mkdtemp()
    env = dict(os.environ, HOME=base, SEALWIKI_HOME=os.path.join(base, "home"), SEALWIKI_SESSIONS=os.path.join(base, "sessions"), SEALWIKI_ANCHORS=os.path.join(base, "anchors"))
    results = []

    try:
        # Test 1: find_vault
        os.makedirs(os.path.join(base, "proj", "vault"))
        os.makedirs(os.path.join(base, "proj", "src", "deep"))
        expected_vault = os.path.normpath(os.path.join(base, "proj", "vault"))
        got_vault = find_vault(os.path.join(base, "proj", "src", "deep"))
        got_empty = find_vault("")
        if got_vault == expected_vault and got_empty == "":
            results.append("PASS 1: find_vault")
        else:
            results.append("FAIL 1: find_vault expected vault=" + expected_vault + " empty='' got vault=" + repr(got_vault) + " empty=" + repr(got_empty))

        # Test 2: hook mode writes two sealed lines
        proc_a = subprocess.run([sys.executable, os.path.abspath(__file__)], input=json.dumps(START), capture_output=True, text=True, env=env)
        proc_b = subprocess.run([sys.executable, os.path.abspath(__file__)], input=json.dumps(BEFORE), capture_output=True, text=True, env=env)
        log_matches = glob.glob(os.path.join(base, "sessions", "*", "s1.jsonl"))
        if log_matches:
            raw_lines = read_lines(log_matches[0])
            non_empty = [l for l in raw_lines if l.strip()]
            second = json.loads(non_empty[1]) if len(non_empty) >= 2 else {}
        else:
            non_empty = []
            second = {}
        cond = (
            proc_a.returncode == 0
            and proc_b.returncode == 0
            and len(non_empty) == 2
            and second.get("seq") == 1
            and second.get("event") == "tool_before"
            and second.get("session") == "s1"
        )
        if cond:
            results.append("PASS 2: hook mode writes 2 lines, seq=1, event=tool_before")
        else:
            results.append("FAIL 2: hook mode expected rc=0/0, 2 lines, seq=1, event=tool_before, session=s1 got rc=" + str(proc_a.returncode) + "/" + str(proc_b.returncode) + " lines=" + str(len(non_empty)) + " second=" + repr(second))

        # Test 3: --check s1 passes
        proc_c = subprocess.run([sys.executable, os.path.abspath(__file__), "--check", "s1"], capture_output=True, text=True, env=env)
        expected_prefix = "SESSION LOG OK 2 lines, anchor INTACT"
        if proc_c.returncode == 0 and proc_c.stdout.startswith(expected_prefix):
            results.append("PASS 3: --check s1 exits 0 with INTACT")
        else:
            results.append("FAIL 3: --check s1 expected rc=0 stdout starts with '" + expected_prefix + "' got rc=" + str(proc_c.returncode) + " stdout=" + repr(proc_c.stdout[:80]))

        # Test 4: alteration, truncation, unknown session
        log_file = log_matches[0]
        with open(log_file, "r", encoding="utf-8") as fh:
            original = fh.read()

        # 4a: rewrite first line
        modified = original.replace("startup", "resume", 1)
        with open(log_file, "w", encoding="utf-8") as fh:
            fh.write(modified)
        proc_d1 = subprocess.run([sys.executable, os.path.abspath(__file__), "--check", "s1"], capture_output=True, text=True, env=env)
        cond_4a = proc_d1.returncode == 6 and "SESSION LOG BROKEN: line 0 was rewritten" in proc_d1.stdout

        # 4b: truncate to first line only
        first_line = original.split("\n")[0] + "\n"
        with open(log_file, "w", encoding="utf-8") as fh:
            fh.write(first_line)
        proc_d2 = subprocess.run([sys.executable, os.path.abspath(__file__), "--check", "s1"], capture_output=True, text=True, env=env)
        cond_4b = proc_d2.returncode == 6 and "anchor TRUNCATED" in proc_d2.stdout

        # 4c: unknown session
        proc_d3 = subprocess.run([sys.executable, os.path.abspath(__file__), "--check", "unknown"], capture_output=True, text=True, env=env)
        cond_4c = proc_d3.returncode == 3 and "SESSION LOG MISSING unknown" in proc_d3.stdout

        if cond_4a and cond_4b and cond_4c:
            results.append("PASS 4: rewritten=6, truncated=6, unknown=3")
        else:
            details = "4a=" + str(cond_4a) + "(rc=" + str(proc_d1.returncode) + " out=" + repr(proc_d1.stdout[:60]) + ") 4b=" + str(cond_4b) + "(rc=" + str(proc_d2.returncode) + " out=" + repr(proc_d2.stdout[:60]) + ") 4c=" + str(cond_4c) + "(rc=" + str(proc_d3.returncode) + " out=" + repr(proc_d3.stdout[:60]) + ")"
            results.append("FAIL 4: expected rewritten=6, truncated=6, unknown=3 got " + details)

        # Test 5: --notice, --bogus, invalid JSON
        proc_e1 = subprocess.run([sys.executable, os.path.abspath(__file__), "--notice"], capture_output=True, text=True, env=env)
        proc_e2 = subprocess.run([sys.executable, os.path.abspath(__file__), "--bogus"], capture_output=True, text=True, env=env)
        proc_e3 = subprocess.run([sys.executable, os.path.abspath(__file__)], input="not json", capture_output=True, text=True, env=env)
        cond_5 = (
            proc_e1.returncode == 0
            and proc_e1.stdout.startswith("NAME      session_log.py")
            and proc_e2.returncode == 2
            and "usage: session_log.py" in proc_e2.stdout
            and proc_e3.returncode == 1
            and "SESSION LOG DOWN: " in proc_e3.stderr
        )
        if cond_5:
            results.append("PASS 5: notice=0, bogus=2, bad-json=1")
        else:
            details = "notice_rc=" + str(proc_e1.returncode) + " bogus_rc=" + str(proc_e2.returncode) + " bad_rc=" + str(proc_e3.returncode) + " bad_err=" + repr(proc_e3.stderr[:60])
            results.append("FAIL 5: expected notice=0, bogus=2, bad-json=1 got " + details)

        # Test 6: SEALWIKI_HOME routes log and anchors; nothing under ~/.sealwiki; a clean hook writes no refusal line.
        home2 = os.path.join(base2, "home")
        env2 = dict(os.environ, HOME=base2, SEALWIKI_HOME=home2)
        env2.pop("SEALWIKI_SESSIONS", None)
        env2.pop("SEALWIKI_ANCHORS", None)
        proc_f = subprocess.run([sys.executable, os.path.abspath(__file__)], input=json.dumps(START), capture_output=True, text=True, env=env2)
        log2 = glob.glob(os.path.join(home2, "sessions", "*", "s1.jsonl"))
        anchor2 = glob.glob(os.path.join(home2, "sessions-anchors", "s1.head.json"))
        blocks2 = os.path.join(home2, "blocks", "session_log.jsonl")
        stray = os.path.exists(os.path.join(base2, ".sealwiki"))
        cond_6 = (
            proc_f.returncode == 0
            and len(log2) == 1
            and len(anchor2) == 1
            and not stray
            and len(read_lines(blocks2)) == 0
        )
        if cond_6:
            results.append("PASS 6: SEALWIKI_HOME routes log+anchor, no ~/.sealwiki, 0 refusal lines")
        else:
            results.append("FAIL 6: expected rc=0, 1 log under home/sessions, 1 anchor under home/sessions-anchors, no ~/.sealwiki, 0 block lines, got rc=" + str(proc_f.returncode) + " log=" + str(len(log2)) + " anchor=" + str(len(anchor2)) + " stray=" + str(stray) + " blocks=" + str(len(read_lines(blocks2))))

        # Test 7: refusals are logged exit_3, exit_2, exit_1; errors.log under home/sessions; notice stays silent.
        proc_g1 = subprocess.run([sys.executable, os.path.abspath(__file__), "--check", "unknown"], capture_output=True, text=True, env=env2)
        proc_g2 = subprocess.run([sys.executable, os.path.abspath(__file__), "--bogus"], capture_output=True, text=True, env=env2)
        proc_g3 = subprocess.run([sys.executable, os.path.abspath(__file__)], input="not json", capture_output=True, text=True, env=env2)
        proc_g4 = subprocess.run([sys.executable, os.path.abspath(__file__), "--notice"], capture_output=True, text=True, env=env2)
        rules = []
        for line in read_lines(blocks2):
            try:
                rules.append(json.loads(line).get("rule"))
            except ValueError:
                rules.append(None)
        cond_7 = (
            proc_g1.returncode == 3
            and proc_g2.returncode == 2
            and proc_g3.returncode == 1
            and proc_g4.returncode == 0
            and "SESSION LOG DOWN: " in proc_g3.stderr
            and os.path.isfile(os.path.join(home2, "sessions", "errors.log"))
            and rules == ["exit_3", "exit_2", "exit_1"]
            and "SEALWIKI_HOME" in proc_g4.stdout
        )
        if cond_7:
            results.append("PASS 7: check-unknown=3 exit_3, bogus=2 exit_2, bad-json=1 exit_1 + errors.log, notice=0 no line")
        else:
            results.append("FAIL 7: expected rc 3/2/1/0, SESSION LOG DOWN on bad-json stderr, errors.log under home/sessions, rules ['exit_3', 'exit_2', 'exit_1'], notice with SEALWIKI_HOME, got rc=" + str(proc_g1.returncode) + "/" + str(proc_g2.returncode) + "/" + str(proc_g3.returncode) + "/" + str(proc_g4.returncode) + " err=" + repr(proc_g3.stderr[:60]) + " errors.log=" + str(os.path.isfile(os.path.join(home2, "sessions", "errors.log"))) + " rules=" + repr(rules) + " notice_home=" + str("SEALWIKI_HOME" in proc_g4.stdout))

        # Test 8: a torn last line is kept in <log>.torn, cut out, and the chain resumes (repair + new event).
        torn_half = '{"seq": 9, "half'
        start8 = dict(START, session_id="s8")
        before8 = dict(BEFORE, session_id="s8", tool_use_id="t8a")
        after8 = dict(BEFORE, session_id="s8", hook_event_name="PostToolUse", tool_use_id="t8b", tool_response={"ok": True})
        proc_h1 = subprocess.run([sys.executable, os.path.abspath(__file__)], input=json.dumps(start8), capture_output=True, text=True, env=env)
        proc_h2 = subprocess.run([sys.executable, os.path.abspath(__file__)], input=json.dumps(before8), capture_output=True, text=True, env=env)
        proc_h3 = proc_h4 = None
        parsed8, torn8 = [], []
        logs8 = glob.glob(os.path.join(base, "sessions", "*", "s8.jsonl"))
        cond_8 = proc_h1.returncode == 0 and proc_h2.returncode == 0 and len(logs8) == 1
        if cond_8:
            with open(logs8[0], "a", encoding="utf-8") as fh:
                fh.write(torn_half)
            proc_h3 = subprocess.run([sys.executable, os.path.abspath(__file__)], input=json.dumps(after8), capture_output=True, text=True, env=env)
            cond_8 = cond_8 and proc_h3.returncode == 0
            valid8 = [l for l in read_lines(logs8[0]) if l.strip()]
            parsed8 = []
            try:
                parsed8 = [json.loads(l) for l in valid8]
            except ValueError:
                parsed8 = []
            torn8 = read_lines(logs8[0] + ".torn") if os.path.exists(logs8[0] + ".torn") else []
            proc_h4 = subprocess.run([sys.executable, os.path.abspath(__file__), "--check", "s8"], capture_output=True, text=True, env=env)
            cond_8 = (
                cond_8
                and len(parsed8) == 4
                and [p.get("seq") for p in parsed8] == [0, 1, 2, 3]
                and parsed8[2].get("kind") == "repair"
                and parsed8[2].get("torn") == torn_half
                and parsed8[3].get("event") == "tool_after"
                and torn8 == [torn_half]
                and proc_h4.returncode == 0
            )
        if cond_8:
            results.append("PASS 8: torn line moved to .torn, journal has 4 valid lines (repair + event), check=0")
        else:
            rc3 = proc_h3.returncode if proc_h3 is not None else "-"
            rc4 = proc_h4.returncode if proc_h4 is not None else "-"
            results.append("FAIL 8: expected rc 0/0/0, 4 valid lines seq 0..3, line 2 kind=repair torn=" + repr(torn_half) + ", line 3 event=tool_after, .torn=[" + repr(torn_half) + "], check rc=0, got rc=" + str(proc_h1.returncode) + "/" + str(proc_h2.returncode) + "/" + str(rc3) + " lines=" + str(len(parsed8)) + " torn8=" + repr(torn8) + " check_rc=" + str(rc4))

        # Test 9: a Bash call framed by two snapshots that saw no change records snap_writes []
        # on its tool_after line (2026-12-08, 0.4.2 lot 4): [] means "no change", not "no snapshot".
        proj9 = os.path.join(base, "proj9")
        os.makedirs(os.path.join(proj9, "vault"))
        with open(os.path.join(proj9, "vault", "log.md"), "w", encoding="utf-8") as fh:
            fh.write("# log\n")
        with open(os.path.join(proj9, ".memoire"), "w", encoding="utf-8") as fh:
            fh.write("vault\n")
        subprocess.run(["git", "init", "-q", proj9], capture_output=True, text=True, env=env)
        before9 = dict(BEFORE, session_id="s9", cwd=proj9, tool_use_id="t9a", tool_input={"command": "ls"})
        after9 = dict(before9, hook_event_name="PostToolUse", tool_response={"ok": True})
        proc_i1 = subprocess.run([sys.executable, os.path.abspath(__file__)], input=json.dumps(before9), capture_output=True, text=True, env=env)
        proc_i2 = subprocess.run([sys.executable, os.path.abspath(__file__)], input=json.dumps(after9), capture_output=True, text=True, env=env)
        logs9 = glob.glob(os.path.join(base, "sessions", "*", "s9.jsonl"))
        parsed9 = []
        if logs9:
            try:
                parsed9 = [json.loads(l) for l in read_lines(logs9[0]) if l.strip()]
            except ValueError:
                parsed9 = []
        after_line9 = next((p for p in parsed9 if p.get("event") == "tool_after"), {})
        cond_9 = (
            proc_i1.returncode == 0
            and proc_i2.returncode == 0
            and after_line9.get("snap_writes") == []
        )
        if cond_9:
            results.append("PASS 9: framed Bash call with no change records snap_writes [] on the tool_after line")
        else:
            results.append("FAIL 9: expected rc 0/0 and snap_writes [] on the tool_after line, got rc=" + str(proc_i1.returncode) + "/" + str(proc_i2.returncode) + " line=" + repr(after_line9.get("snap_writes")))

    finally:
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(base2, ignore_errors=True)

    for line in results:
        print(line)
    return 0 if all(r.startswith("PASS") for r in results) else 1


def _main():
    args = sys.argv[1:]
    if len(args) == 0:
        text = sys.stdin.read()
        try:
            run_hook(text)
        except Exception as exc:
            msg = "SESSION LOG DOWN: " + str(exc)
            print(msg, file=sys.stderr)
            try:
                err_path = os.path.join(sessions_root(), "errors.log")
                os.makedirs(os.path.dirname(err_path), exist_ok=True)
                with open(err_path, "a", encoding="utf-8") as ef:
                    ef.write(datetime.datetime.now().isoformat(timespec="seconds") + " " + msg + "\n")
            except Exception:
                pass
            sys.exit(1)
        sys.exit(0)
    elif args[0] == "--check":
        if len(args) < 2:
            print(_USAGE)
            sys.exit(2)
        code, message = check(args[1])
        print(message)
        sys.exit(code)
    elif args[0] == "--notice":
        print(_NOTICE, end="")
        sys.exit(0)
    elif args[0] == "--autotest":
        sys.exit(_autotest())
    else:
        print(_USAGE)
        sys.exit(2)


if __name__ == "__main__":
    import exit_log
    exit_log.run(_main, "session_log", sys.argv[1:])
