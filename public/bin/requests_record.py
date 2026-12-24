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
import textwrap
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
FIELD_SAID = "Dites-le"  # when the last one was said: the entry may be written days later
SAID = {}
SEPARATOR = " \u00b7 "  # un point median : le litteral du code reste non accentue
MAX_ENTRY = 60000  # 2026-12-24 (0.5.9): a request is kept WHOLE; a longer one goes on in the next entry (Linux
#                   refuses a command argument over 128 KB). It was cut at 300 characters: half of them lost their end.

# Un evenement prompt n'est pas une demande de l'utilisateur quand son texte commence par
# l'un de ces marqueurs poses par l'outil (notifications, commandes, relances de hook).
NOISE_PREFIXES = (
    "<task-notification",
    "<command-",
    "<local-command",
    "This session is being continued",
    "Stop hook feedback:",
    "Caveat: The messages below were generated",  # a user may well write "Caveat: ..." (2026-12-24)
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
    """One-line request text: spaces and newlines reduced to one space, never cut."""
    text = text.encode("utf-8", "replace").decode("utf-8")  # half an emoji, a null byte: the whole session was lost
    return " ".join("".join(" " if ord(c) < 32 or 127 <= ord(c) < 160 else c for c in text).split())


def _is_request(text):
    """True when a prompt text is a request of the user (non-empty, no harness marker)."""
    stripped = text.strip()
    if not stripped:
        return False
    for prefix in NOISE_PREFIXES:
        if stripped.startswith(prefix):
            return False
    return True


QUOTED = re.compile(r"""(["'])(/[^"'\n]+)\1""")
PATHS = re.compile(r"/[^\s\"'\\;|&()<>=,`]+")


def _vault_at(path, seen):
    """Real path of the vault a path belongs to, "" when it belongs to no project (cached)."""
    if path not in seen:
        found = vault_locate.resolve(path)[1]
        seen[path] = os.path.realpath(found) if found else ""
    return seen[path]


def _touched(obj, seen, projects):
    """(vaults a call writes to, vaults it names)."""
    raw = obj.get("input")
    if not isinstance(raw, str):
        return set(), set()
    home = os.path.expanduser("~")
    raw = raw.replace("${HOME}/", home + "/").replace("$HOME/", home + "/").replace("~/", home + "/")
    paths = set(PATHS.findall(raw))
    try:
        fields = json.loads(raw)
    except ValueError:  # a very long input is kept cut in the session journal
        fields = {}
    if obj.get("tool") in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        # the file written says where the work is, never what the text written in it talks about
        target = (fields.get("file_path") or fields.get("notebook_path")) if isinstance(fields, dict) else None
        if not isinstance(target, str):
            cut = re.search(r'"(?:file_path|notebook_path)"\s*:\s*"([^"]+)"', raw)
            target = cut.group(1) if cut else ""
        if target and not os.path.isabs(target):
            target = os.path.join(obj.get("cwd") or home, target)
        found = {_vault_at(target, seen)} - {""} if target else set()
        return found, found
    for value in fields.values() if isinstance(fields, dict) else ():
        if isinstance(value, str):  # a whole path, or a quoted one: a folder name may hold a space
            paths.update([value] if value.startswith("/") and "\n" not in value else
                         [m[1] for m in QUOTED.findall(value)])
    # the path of sealwiki itself, in every journal_add call, is not the project worked on
    named = {_vault_at(path, seen) for path in paths if path.count("/") > 1 and not os.path.realpath(path).startswith(os.path.realpath(BIN) + os.sep)}
    for root, vault in projects:  # a folder with a space in its name is cut by the pattern above
        if " " in root and root in raw:
            named.add(vault)
    named.discard("")
    if "journal_add" in raw:
        import r1_rules
        command = fields.get("command") if isinstance(fields, dict) else None
        if isinstance(command, str):
            wrote = {os.path.realpath(v) for v in r1_rules.log_vaults(command, obj.get("cwd") or "")}
        else:
            wrote = {_vault_at(str(fields.get("vault")), seen)} if isinstance(fields, dict) and fields.get("vault") else named
        return wrote - {""}, named | wrote - {""}
    return set(), named


def _lives(session):
    """{memory folder: identity of the memory it held during this session}."""
    out = {}
    for line in session_log.read_lines(session_log.log_path(session)):
        if '"memory"' in line:
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if isinstance(obj, dict) and obj.get("memory") and obj.get("vault"):
                out[os.path.realpath(obj["vault"])] = obj["memory"]
    return out


def owned_requests(session):
    """[(seq, text, set of vaults)] of a session, oldest first: one vault per project, nothing else in it (2026-12-24,
    0.5.9). A request said inside a project belongs to it. Said outside any project, it belongs to the project its own
    turn wrote to, or else to the only one its turn worked with; otherwise it is personal."""
    import personal
    import projets_connus
    projects = [(p["root"], os.path.realpath(p["vault"])) for p in projets_connus.known() if p.get("vault")]
    mine, seen, turns = os.path.realpath(personal.vault()), {}, []
    lives = _lives(session)

    def where(obj):
        """(memory of the folder, written memories, named memories, said nowhere)"""
        cwd = obj.get("cwd")
        place = _vault_at(cwd, seen) if isinstance(cwd, str) and os.path.isdir(cwd) else ""
        if not place and obj.get("vault"):
            # the folder is gone (deleted worktree, renamed project): its memory was noted then
            place = os.path.realpath(projets_connus.moved_to(obj["vault"]))
            if not os.path.isdir(place):  # a deleted project: what was said is kept in the personal memory
                place = "<gone>" if personal.temporary(cwd) else mine
        if place in lives and lives[place] != projets_connus.memory_id(place):
            # the folder was deleted and another project took its name: what was said to the old one is not for it
            place = "<gone>" if personal.temporary(cwd) else mine
        nowhere = not isinstance(cwd, str) or personal.temporary(cwd)
        return (place, set(), set(), nowhere)

    for line in session_log.read_lines(session_log.log_path(session)):
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        for question, answer in obj.get("answers") or ():
            # what the user answers to a question belongs to the same turn, and to the same project
            if isinstance(obj.get("seq"), int) and answer.strip():
                last = turns[-1] if turns else (0, "") + where(obj)
                turns.append((obj["seq"], _clean("(à la question « " + question + " ») " + answer if question else answer)) + last[2:])
                SAID[(session, obj["seq"])] = str(obj.get("ts") or "")[:16].replace("T", " ")
        if obj.get("event") != "prompt":
            if turns and turns[-1][2] == "":
                wrote, named = _touched(obj, seen, projects)
                turns[-1][3].update(wrote)
                turns[-1][4].update(named)
            continue
        seq, body, cwd = obj.get("seq"), obj.get("text"), obj.get("cwd")
        if not isinstance(seq, int) or isinstance(seq, bool) or not isinstance(body, str) or not _is_request(body):
            continue
        turns.append((seq, _clean(body)) + where(obj))
        SAID[(session, seq)] = str(obj.get("ts") or "")[:16].replace("T", " ")
    out = []
    for seq, body, place, wrote, named, nowhere in turns:
        if place:
            owners = {place}
        elif mine in wrote:
            owners = {mine}
        elif len(wrote) == 1:
            owners = wrote
        elif wrote:  # one sentence, two projects: neither may receive what belongs to the other
            owners = {mine}
        elif len(named) == 1:
            owners = named
        else:
            owners = set() if nowhere else {mine}
        out.append((seq, body, owners))
    return out


def _requests_of(session, vault):
    """(seq, text) pairs of the requests of a session that belong to this vault, oldest first."""
    home = os.path.realpath(vault)
    return [(seq, body) for seq, body, owners in owned_requests(session) if home in owners]


def _batches(fresh):
    """Cut a list of (seq, text) into entries of at most MAX_ENTRY bytes: [(last whole seq, joined text)]."""
    out, texts, size, done = [], [], 0, fresh[0][0] - 1
    for rank, (seq, body) in enumerate(fresh, 1):
        head, rest = "%d. " % rank, body
        while True:
            piece = rest.encode("utf-8")[:MAX_ENTRY].decode("utf-8", "ignore")
            if len(piece) < len(rest) and " " in piece:
                piece = piece[:piece.rindex(" ") + 1]  # never inside a word
            weight = len((head + piece).encode("utf-8")) + len(SEPARATOR)
            if texts and size + weight > MAX_ENTRY:
                out.append((done, SEPARATOR.join(texts)))
                texts, size = [], 0
            texts.append(head + piece)
            size += weight
            rest = rest[len(piece):]
            if not rest:
                break
            head = "%d (suite). " % rank
        done = seq
    out.append((done, SEPARATOR.join(texts)))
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


FAILED = set()  # sessions whose requests could not be written this time


class _Lock:
    """One process at a time for "read what is written, then add": the hooks of a start-up run together and wrote the
    same requests twice (2026-12-24, 0.5.9). Waits 10 seconds at most."""

    def __init__(self, name):
        import hashlib
        self.path = os.path.join(tempfile.gettempdir(), "sealwiki-r-" + hashlib.sha256(name.encode("utf-8")).hexdigest()[:16] + ".lock")

    def __enter__(self):
        import fcntl
        import time
        self.handle = open(self.path, "a+", encoding="utf-8")
        for _ in range(200):
            try:
                fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                time.sleep(0.05)
        return self.handle

    def __exit__(self, *_exc):
        self.handle.close()


def catch_up(cwd, session):
    """At start-up, before anything is shown: the requests of the sessions that died reach their memories. The hooks
    of one start-up all call it: the first one works, the others wait for it and find it done."""
    import time
    import personal
    import verrou
    home = os.environ.get("SEALWIKI_HOME") or os.path.expanduser("~/.sealwiki")
    with _Lock("catch-up " + home) as handle:
        handle.seek(0)
        mark = handle.read().split("\n")
        if session and mark[0] == session and time.time() - float(mark[1]) < 60:
            return
        FAILED.clear()
        root, vault = vault_locate.resolve(cwd)
        if root:
            import note_keep
            note_keep.restore(vault)
            dead = [name for _mtime, name, alive in verrou.sessions_of(root, session) if not alive]
            if dead:
                record(root, dead)
        for name in personal.left_behind(session):
            try:
                file_session(name)
            except OSError:
                FAILED.add(name)
        if not FAILED:
            personal.looked()
        handle.seek(0)
        handle.truncate()
        handle.write(session + "\n" + str(time.time()))


def record(project, sessions=None, vault=None):
    """_record() alone on its memory."""
    vault = vault or vault_locate.resolve(os.path.abspath(project))[1]
    if not vault:
        return 0
    with _Lock(os.path.realpath(vault)):
        return _record(project, sessions, vault)


def _record(project, sessions=None, vault=None):
    """Append one requests entry per session of project holding new user requests.
    `sessions` (2026-12-11, lot 52): an explicit list of session ids — only those sessions
    are recorded, whatever the age of their journal (the SessionEnd hook and start-up pass
    it; the cutoff of sessions_for_project would skip a session dead since long). Without
    it, nothing changes: the sessions of the project since the last sealed close.
    Return the number of entries written."""
    project = os.path.abspath(project)
    vault = vault or vault_locate.resolve(project)[1]
    if not vault or not os.path.isfile(os.path.join(vault, "log.md")):
        return 0
    import note_keep
    note_keep.restore(vault)  # a requests entry lost by git comes back instead of being written twice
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
        fresh = [(seq, body) for (seq, body) in _requests_of(session, vault)
                 if seq > until.get(session, -1)]
        if not fresh:
            continue
        for last_seq, joined in _batches(fresh):
            # short lines: a grep in log.md shows the sentence, not 60,000 characters; the indent keeps a line of the
            # user from ever looking like the head or the seal of an entry
            joined = "\n  ".join(textwrap.wrap(joined, 300, break_long_words=False, break_on_hyphens=False))
            proc = subprocess.run(
                [sys.executable, "-I", os.path.join(BIN, "journal_add.py"),
                 "--vault", vault, "--title", TITLE,
                 "--field", FIELD_SESSION + "=" + session,
                 "--field", FIELD_UNTIL + "=" + str(last_seq),
                 "--field", FIELD_SAID + "=" + (SAID.get((session, last_seq)) or "?"),
                 "--field", FIELD_TEXTS + "=" + joined],
                capture_output=True, text=True)
            if proc.returncode != 0:
                FAILED.add(session)
                break  # the rest is taken again at the next recording: nothing is skipped
            written += 1
    return written


def not_yet_saved(cwd, session):
    """The last things said here in another recent session and not in the memory yet: a crash a minute ago, another
    window, or a talk in a new folder before its first file (2026-12-24, 0.5.9). "" when there is none."""
    import glob
    import time
    import accueil_guard
    root, vault = vault_locate.resolve(cwd)
    folder = "" if root else accueil_guard.without_memory(cwd)
    if not root and (not folder or accueil_guard._is_home(folder)):
        return ""
    age = 3600 if root else 30 * 86400
    until = {}
    if root:
        with open(os.path.join(vault, "log.md"), "r", encoding="utf-8") as handle:
            until = _written_until(handle.read())
    found = []
    for path in glob.glob(os.path.join(session_log.sessions_root(), "*", "*.jsonl")):
        name = os.path.splitext(os.path.basename(path))[0]
        if name == session or time.time() - os.path.getmtime(path) > age:
            continue
        if root:
            found += [(SAID.get((name, seq), ""), body) for seq, body in _requests_of(name, vault) if seq > until.get(name, -1)]
            continue
        if any(v.startswith(os.path.realpath(folder) + os.sep) for v in _lives(name)):
            continue  # a former project of the same name, deleted since
        for line in session_log.read_lines(path):
            if '"prompt"' not in line or json.dumps(folder, ensure_ascii=False)[1:-1] not in line:
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if obj.get("event") == "prompt" and _is_request(str(obj.get("text") or "")) and accueil_guard.folder_of(obj.get("cwd") or "") == folder:
                found.append((str(obj.get("ts") or "")[:16].replace("T", " "), _clean(obj["text"])))
    import note_keep
    aside = note_keep.in_stash(vault) if root else []
    asleep = "In the git stash only (git stash pop brings them back), notes: " + " ; ".join(aside[-10:]) if aside else ""
    if not found:
        return asleep
    lines = ([asleep, ""] if asleep else []) + ["- [" + when + "] " + (body if len(body) <= 600 else body[:600] + "...") for when, body in sorted(found)[-8:]]
    return "\n".join((lines[:2] if asleep else []) + ["## Said here in another recent session, not in the memory yet"] + lines[2 if asleep else 0:])


def follow(old_vaults, vault):
    """A project was renamed: record in its memory the requests of the sessions that ran under the old name."""
    import glob
    for path in glob.glob(os.path.join(session_log.sessions_root(), "*", "*.jsonl")):
        try:
            with open(path, "r", encoding="utf-8") as handle:
                text = handle.read()
        except OSError:
            continue
        if any(json.dumps(old, ensure_ascii=False) in text for old in old_vaults):
            record(os.path.dirname(vault), [os.path.splitext(os.path.basename(path))[0]], vault)


def file_session(session):
    """Give each memory its own requests of this session, the personal one included (created when first needed)."""
    import personal
    mine = os.path.realpath(personal.vault())
    owners = set()
    for _seq, _body, vaults in owned_requests(session):
        owners |= vaults
    for vault in sorted(owners):
        if vault == mine:
            personal.ensure()
            record(personal.root(), [session])
        else:
            record(os.path.dirname(vault), [session], vault)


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
                       line(7, "prompt", "Caveat: The messages below were generated by the user"),
                       line(8, "prompt", "   "),
                       line(9, "prompt", "<local-command-stdout>ok</local-command-stdout>"),
                       line(10, "prompt", "This session is being continued from a summary"))
        before4 = read_bytes(os.path.join(vault, "log.md"))
        n = record(proj)
        after4 = read_bytes(os.path.join(vault, "log.md"))
        ok4 = n == 0 and before4 == after4
        report(4, ok4, "0 entree pour des prompts bruit, log.md inchange octet pour octet",
               "n=" + str(n) + " inchange=" + str(before4 == after4))

        # 5: a 400-character request is kept whole (0.5.9).
        append_session("sreq", line(11, "prompt", "a" * 400))
        n = record(proj)
        log5 = read_log(vault)
        entry5 = last_requests_entry(log5)
        ok5 = (n == 1 and "a" * 400 in entry5
               and "Jusqu-a: 11" in entry5)
        report(5, ok5, "1 entree, la demande entiere",
               "n=" + str(n) + " whole=" + str("a" * 400 in entry5))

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
        file_session(session)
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
