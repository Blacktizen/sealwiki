#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""requests_record.py - close --seal copies every user request of a session into the vault journal."""

import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
import shutil

BIN = os.path.dirname(os.path.abspath(__file__))
if BIN not in sys.path:
    sys.path.insert(0, BIN)

import entry_scope
import session_log
import vault_locate

# 2026-12-09 (0.4.8 lot 27) : la cloture scellee enregistre les demandes de l'utilisateur,
# restees jusqu'ici dans le seul journal brut de session. Une entree par session qui porte
# des demandes nouvelles, ecrite AVANT le manifeste (seal_cmd.py) ; elle ne solde aucun
# geste ni aucune decision (entry_scope.is_requests_entry).
TITLE = entry_scope.REQUESTS_TITLE
FIELD_SESSION = "Demandes-de"
FIELD_UNTIL = "Jusqu-a"
FIELD_TEXTS = "Demandes"
SEPARATOR = " \u00b7 "  # un point median : le litteral du code reste non accentue
MAX_TEXT = 300

# Un evenement prompt n'est pas une demande de l'utilisateur quand son texte commence par
# l'un de ces marqueurs poses par l'outil (notifications, commandes, relances de hook).
NOISE_PREFIXES = (
    "<task-notification",
    "<command-",
    "<local-command",
    "This session is being continued",
    "Stop hook feedback",
    "Caveat:",
)

HEAD = re.compile(r"^## \[\d{4}-\d\d-\d\d \d\d:\d\d\] (.*)$")

USAGE_MSG = "usage: requests_record.py --notice | --autotest | --hook"
NOTICE = (
    "NAME      requests_record.py - record(project, sessions) appends one \"Demandes de la session\" entry per session that holds user requests newer than the last requests entry for that session; called by close --seal before the manifest is computed (all sessions of the project since the last sealed close); called as --hook by the SessionEnd hook, for the session that just ended; called by verrou.py start, for the project's dead sessions only (a living session is never touched).\n"
    "READS     --project vault, vault/log.md, the session journals under the sessions root (prompt events only); --hook reads the hook JSON on stdin (session_id, cwd).\n"
    "WRITES    one entry per concerned session through journal_add.py, with fields Demandes-de (full session id), Jusqu-a (seq of the last prompt event kept) and Demandes (texts, numbered, separated by a middle dot). Such an entry never settles a gesture or a decision.\n"
    "EXAMPLE   python3 requests_record.py --autotest\n"
    "PITFALLS  2026-12-09 (0.4.8 lot 27) the field is never named Session or Renvoi : those two fields settle every gap of a session (close_check.py), and a requests entry must settle nothing.\n"
    "          2026-12-11 (0.5.1 lot 52) --hook always exits 0 and prints nothing on stdout: a failing hook must never block the end of a session; errors go to stderr.\n"
)


def _clean(text):
    """One-line request text: spaces and newlines reduced to one space, cut at MAX_TEXT."""
    flat = " ".join(text.split())
    if len(flat) > MAX_TEXT:
        return flat[:MAX_TEXT] + "..."
    return flat


def _is_request(text):
    """True when a prompt text is a request of the user (non-empty, no harness marker)."""
    stripped = text.strip()
    if not stripped:
        return False
    for prefix in NOISE_PREFIXES:
        if stripped.startswith(prefix):
            return False
    return True


def _requests_of(session):
    """(seq, text) pairs of the request events of a session journal, oldest first."""
    out = []
    for line in session_log.read_lines(session_log.log_path(session)):
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if not isinstance(obj, dict) or obj.get("event") != "prompt":
            continue
        seq, body = obj.get("seq"), obj.get("text")
        if not isinstance(seq, int) or isinstance(seq, bool) or not isinstance(body, str):
            continue
        if _is_request(body):
            out.append((seq, _clean(body)))
    return out


def _written_until(log_text):
    """session id -> greatest Jusqu-a already written for that session in log.md."""
    until = {}
    session, seq, in_entry = None, None, False

    def flush():
        if in_entry and session is not None and seq is not None:
            until[session] = max(until.get(session, -1), seq)

    for line in log_text.split("\n"):
        m = HEAD.match(line)
        if m:
            flush()
            in_entry = m.group(1).strip() == TITLE
            session, seq = None, None
        elif in_entry:
            if line.startswith(FIELD_SESSION + ":"):
                session = line[len(FIELD_SESSION) + 1:].strip()
            elif line.startswith(FIELD_UNTIL + ":"):
                try:
                    seq = int(line[len(FIELD_UNTIL) + 1:].strip())
                except ValueError:
                    seq = None
    flush()
    return until


def record(project, sessions=None):
    """Append one requests entry per session of project holding new user requests.
    `sessions` (2026-12-11, lot 52): an explicit list of session ids — only those sessions
    are recorded, whatever the age of their journal (the SessionEnd hook and start-up pass
    it; the cutoff of sessions_for_project would skip a session dead since long). Without
    it, nothing changes: the sessions of the project since the last sealed close.
    Return the number of entries written."""
    project = os.path.abspath(project)
    vault = vault_locate.resolve(project)[1]
    if not vault:
        return 0
    log_text = ""
    try:
        with open(os.path.join(vault, "log.md"), "r", encoding="utf-8") as handle:
            log_text = handle.read()
    except OSError:
        log_text = ""
    until = _written_until(log_text)
    written = 0
    if sessions is None:
        import close_scope  # lazy import: close_scope never imports this module
        candidates = close_scope.sessions_for_project(project)
    else:
        candidates = list(sessions)
    for session in candidates:
        fresh = [(seq, body) for (seq, body) in _requests_of(session)
                 if seq > until.get(session, -1)]
        if not fresh:
            continue
        last_seq = max(seq for (seq, _body) in fresh)
        joined = SEPARATOR.join(
            "%d. %s" % (rank, body) for rank, (_seq, body) in enumerate(fresh, 1))
        proc = subprocess.run(
            [sys.executable, "-I", os.path.join(BIN, "journal_add.py"),
             "--vault", vault, "--title", TITLE,
             "--field", FIELD_SESSION + "=" + session,
             "--field", FIELD_UNTIL + "=" + str(last_seq),
             "--field", FIELD_TEXTS + "=" + joined],
            capture_output=True, text=True)
        if proc.returncode == 0:
            written += 1
    return written


def _autotest():
    """Seven proofs inside a temporary folder: one PASS or FAIL line each."""
    tmp = tempfile.mkdtemp()
    os.environ["SEALWIKI_HOME"] = os.path.join(tmp, "home")
    os.environ["SEALWIKI_SESSIONS"] = os.path.join(tmp, "sessions")
    failures = 0

    def report(index, ok, expected, got):
        nonlocal failures
        if not ok:
            failures += 1
        print(("PASS" if ok else "FAIL") + " epreuve " + str(index) + " : attendu " + expected
              + ", obtenu " + got)

    def read_log(vault):
        try:
            with open(os.path.join(vault, "log.md"), "r", encoding="utf-8") as handle:
                return handle.read()
        except OSError:
            return ""

    def read_bytes(path):
        try:
            with open(path, "rb") as handle:
                return handle.read()
        except OSError:
            return b""

    def last_requests_entry(log_text):
        block, keep = "", False
        for line in log_text.split("\n"):
            if line.startswith("## ["):
                keep = TITLE in line
                block = line + "\n" if keep else ""
            elif keep:
                block += line
        return block

    def count_requests(log_text):
        return sum(1 for line in log_text.split("\n")
                   if line.startswith("## [") and TITLE in line)

    try:
        import vault_new

        proj = os.path.join(tmp, "PROJ")
        vault_new.create(proj, "demo", "2026-12-09")
        vault = os.path.join(proj, "vault")
        today = datetime.datetime.now().strftime("%Y-%m-%d")
        sess_dir = os.path.join(tmp, "sessions", today)
        os.makedirs(sess_dir)

        def line(seq, event, text=None):
            obj = {"seq": seq, "ts": "2026-12-09T10:00:%02d" % (seq % 60),
                   "session": "sreq", "cwd": proj, "vault": vault, "event": event}
            if text is not None:
                obj["text"] = text
            return json.dumps(obj, ensure_ascii=False)

        def write_session(name, lines):
            with open(os.path.join(sess_dir, name + ".jsonl"), "w", encoding="utf-8") as handle:
                handle.write("\n".join(lines) + "\n")

        def append_session(name, *lines):
            with open(os.path.join(sess_dir, name + ".jsonl"), "a", encoding="utf-8") as handle:
                handle.write("".join(x + "\n" for x in lines))

        write_session("sreq", [
            line(0, "start"),
            line(1, "prompt", "Ajoute la page contact du site"),
            line(2, "prompt", "<task-notification>fini</task-notification>"),
            line(3, "prompt", "Corrige le lien\n\ndu pied   de page"),
        ])

        # 1: two requests and one noise prompt: one entry, Jusqu-a 3, both texts, no notification.
        n = record(proj)
        log1 = read_log(vault)
        entry1 = last_requests_entry(log1)
        ok1 = (n == 1 and "Demandes-de: sreq" in entry1 and "Jusqu-a: 3" in entry1
               and "1. Ajoute la page contact du site" in entry1
               and "2. Corrige le lien du pied de page" in entry1
               and "task-notification" not in log1)
        report(1, ok1, "1 entree, Demandes-de sreq, Jusqu-a 3, les deux demandes, pas la notification",
               "n=" + str(n) + " entry=" + repr(entry1[:200]))

        # 2: a second record with no new request: 0 entries, log.md unchanged byte for byte.
        before2 = read_bytes(os.path.join(vault, "log.md"))
        n = record(proj)
        after2 = read_bytes(os.path.join(vault, "log.md"))
        ok2 = n == 0 and before2 == after2
        report(2, ok2, "0 entree, log.md inchange octet pour octet",
               "n=" + str(n) + " inchange=" + str(before2 == after2))

        # 3: a new request (seq 4): one new entry holding only the new request, Jusqu-a 4.
        append_session("sreq", line(4, "prompt", "Ajoute un test du formulaire"))
        n = record(proj)
        log3 = read_log(vault)
        entry3 = last_requests_entry(log3)
        ok3 = (n == 1 and "1. Ajoute un test du formulaire" in entry3
               and "Jusqu-a: 4" in entry3 and "page contact" not in entry3
               and count_requests(log3) == 2)
        report(3, ok3, "1 entree neuve avec la seule demande neuve, Jusqu-a 4, 2 entrees au total",
               "n=" + str(n) + " entry=" + repr(entry3[:200]) + " total=" + str(count_requests(log3)))

        # 4: only noise prompts (seq 5..10): 0 entries, log.md unchanged.
        append_session("sreq",
                       line(5, "prompt", "<command-x>run</command-x>"),
                       line(6, "prompt", "Stop hook feedback: blocked"),
                       line(7, "prompt", "Caveat: x"),
                       line(8, "prompt", "   "),
                       line(9, "prompt", "<local-command-stdout>ok</local-command-stdout>"),
                       line(10, "prompt", "This session is being continued from a summary"))
        before4 = read_bytes(os.path.join(vault, "log.md"))
        n = record(proj)
        after4 = read_bytes(os.path.join(vault, "log.md"))
        ok4 = n == 0 and before4 == after4
        report(4, ok4, "0 entree pour des prompts bruit, log.md inchange octet pour octet",
               "n=" + str(n) + " inchange=" + str(before4 == after4))

        # 5: a 400-character request: the entry holds 300 characters plus "...", not more.
        append_session("sreq", line(11, "prompt", "a" * 400))
        n = record(proj)
        log5 = read_log(vault)
        entry5 = last_requests_entry(log5)
        ok5 = (n == 1 and "1. " + "a" * 300 + "..." in entry5
               and "a" * 301 not in entry5 and "Jusqu-a: 11" in entry5)
        report(5, ok5, "1 entree, la demande coupee a 300 caracteres suivie de ...",
               "n=" + str(n) + " cut=" + str("a" * 300 + "..." in entry5)
               + " over=" + str("a" * 301 in entry5))

        # 6: a second session of the same project: its own entry, Demandes-de sreq2.
        write_session("sreq2", [
            json.dumps({"seq": 0, "ts": "2026-12-09T10:05:00", "session": "sreq2",
                        "cwd": proj, "vault": vault, "event": "start"}),
            json.dumps({"seq": 1, "ts": "2026-12-09T10:05:01", "session": "sreq2",
                        "cwd": proj, "vault": vault, "event": "prompt",
                        "text": "Mets a jour README.md"}),
        ])
        n = record(proj)
        log6 = read_log(vault)
        entry6 = last_requests_entry(log6)
        ok6 = (n == 1 and "Demandes-de: sreq2" in entry6
               and "1. Mets a jour README.md" in entry6 and count_requests(log6) == 4)
        report(6, ok6, "1 entree pour sreq2 avec sa demande, 4 entrees au total",
               "n=" + str(n) + " entry=" + repr(entry6[:200]) + " total=" + str(count_requests(log6)))

        # 7: a requests entry settles nothing: it names neither a written path nor a gesture.
        unsettled = entry_scope.settle([os.path.join(proj, "README.md")], entry6)
        named = entry_scope.names_gesture("write README.md", entry6)
        ok7 = unsettled == [os.path.join(proj, "README.md")] and named is False
        report(7, ok7, "l'entree de demandes ne solde ni le chemin README.md ni le geste write",
               "unsettled=" + repr(unsettled) + " names_gesture=" + str(named))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0 if failures == 0 else 1


def _hook():
    """SessionEnd hook (2026-12-11, lot 52): record the requests of the session that just
    ended, so they reach the vault even when the user never says "close". Reads the hook
    JSON on stdin (session_id, cwd), prints nothing on stdout, errors on stderr, and always
    exits 0: a hook must never block the end of a session."""
    try:
        payload = json.loads(sys.stdin.read())
        session = payload.get("session_id") if isinstance(payload, dict) else None
        cwd = payload.get("cwd") if isinstance(payload, dict) else None
        if not isinstance(session, str) or not session.strip() \
                or not isinstance(cwd, str) or not cwd.strip():
            return 0
        record(cwd, [session])
    except Exception as exc:  # a broken hook must never block the end of a session
        sys.stderr.write("requests_record --hook: " + str(exc) + "\n")
    return 0


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if argv == ["--notice"]:
        print(NOTICE)
        return 0
    if argv == ["--autotest"]:
        return _autotest()
    if argv == ["--hook"]:
        return _hook()
    sys.stderr.write(USAGE_MSG + "\n")
    return 2


if __name__ == "__main__":
    sys.exit(main())
