#!/usr/bin/env python3
"""Claude Code hook: writes each session event as one sealed line, keeps the head apart, checks a log."""

import os
import sys
import json
import glob
import fcntl
import tempfile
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
    else:
        print(_USAGE)
        sys.exit(2)


if __name__ == "__main__":
    import exit_log
    exit_log.run(_main, "session_log", sys.argv[1:])
