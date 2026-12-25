#!/usr/bin/env python3
"""close_check.py – vérifie la clôture d'une session."""

import os
import shlex
import sys
import glob
import json
import re
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import r1_rules  # noqa: E402
import r1_guard  # noqa: E402
import session_log  # noqa: E402
import entry_scope  # noqa: E402


def latest_session():
    root = session_log.sessions_root()
    pattern = os.path.join(root, "*", "*.jsonl")
    files = glob.glob(pattern)
    if not files:
        return None
    best = max(files, key=os.path.getmtime)
    return os.path.splitext(os.path.basename(best))[0]


def last_entry_time(log_path):
    if not os.path.isfile(log_path):
        return None
    pattern = re.compile(r"^## \[(\d{4}-\d\d-\d\d \d\d:\d\d)\]")
    last = None
    try:
        with open(log_path, "r", encoding="utf-8") as f:
            for line in f:
                m = pattern.match(line)
                if m:
                    last = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M")
    except OSError:
        return None
    return last


def log_entries(log_path):
    """Entries of a log.md as (minute, text): the title plus the field lines up to the
    next '## [YYYY-MM-DD HH:MM]' header. [] when the file is missing or unreadable."""
    if not log_path or not os.path.isfile(log_path):
        return []
    pattern = re.compile(r"^## \[(\d{4}-\d\d-\d\d \d\d:\d\d)\]\s*(.*)$")
    entries = []
    current = None
    try:
        with open(log_path, "r", encoding="utf-8") as f:
            for line in f:
                m = pattern.match(line)
                if m:
                    if current is not None:
                        entries.append(current)
                    try:
                        minute = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M")
                    except ValueError:
                        current = None
                        continue
                    current = [minute, m.group(2)]
                elif current is not None:
                    current[1] += "\n" + line
        if current is not None:
            entries.append(current)
    except OSError:
        return []
    import note_keep
    known = note_keep.instants(os.path.dirname(os.path.abspath(log_path)))  # written here: the real instant is known
    if known:
        import chain_rules
        with open(log_path, "r", encoding="utf-8") as f:
            real = [known.get(e["body"]) for e in chain_rules.entries(f.read())]
        if len(real) == len(entries):
            for entry, at in zip(entries, real):
                if at:
                    entry[0] = datetime.fromtimestamp(at).replace(second=0, microsecond=0)
    return entries


def open_gaps(root, since, log_path=None):
    """Gaps noted in .sealwiki/manques.jsonl that no journal entry has settled.

    Since 2026-12-08 a gap is settled only when an entry dated at the minute of the gap
    or after names its gesture (entry_scope.names_gesture on the title and fields of the
    entry). Since 2026-12-09 (0.4.8 lot 21) it settles the gap too when a FIELD of the entry
    named Renvoi (or Session) carries the FULL id of the session the gap was noted for
    (entry_scope.names_session): the renvoi of a whole session settles every gap of that
    session — an id met by chance in the title or another field, or an 8-hex prefix, settles nothing.
    `since` is kept for the callers; settling no longer depends on the last entry.
    A JSON line that is not an object is ignored. A gap without a readable date stays open.
    """
    path = os.path.join(root, ".sealwiki", "manques.jsonl")
    if not os.path.isfile(path):
        return []
    entries = log_entries(log_path)
    gaps = []
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except (json.JSONDecodeError, ValueError):
                    continue
                if not isinstance(obj, dict):
                    continue
                ts_str = obj.get("ts")
                minute = None
                if ts_str is not None:
                    try:
                        ts = datetime.fromisoformat(ts_str)
                        ts = ts.astimezone().replace(tzinfo=None) if ts.tzinfo else ts
                        minute = ts.replace(second=0, microsecond=0)
                    except (ValueError, TypeError):
                        minute = None
                if minute is None:
                    gaps.append(obj)  # no date to settle against: the gap stays open
                    continue
                settled = False
                for entry_minute, text in entries:
                    if entry_minute >= minute and (
                            entry_scope.names_gesture(str(obj.get("geste", "")), text)
                            or entry_scope.names_session(obj.get("session"), text)):
                        settled = True
                        break
                if not settled:
                    gaps.append(obj)
    except OSError:
        return []
    return gaps


def check(project, session):
    root = r1_rules.project_root(project)
    if not root:
        return 3, ["pas de vault : " + project]

    import vault_locate
    log_path = os.path.join(vault_locate.resolve(project)[1], "log.md")
    since = last_entry_time(log_path)

    if session is not None:
        # 2026-12-09 (0.4.8 lot 21): an entry whose Renvoi/Session field carries the full id
        # of THIS session settles every gesture of this session dated at its minute or before
        # -- the renvoi of a whole session, never an id or a prefix met by chance.
        named_minutes = [minute for minute, text in log_entries(log_path)
                         if entry_scope.names_session(session, text)]
        entries = r1_guard.load_entries(session)
        gestes = r1_rules.missing_log(
            entries, r1_guard.exempt, landed=r1_guard.entry_landed,
            named_minutes=named_minutes
        )
    else:
        gestes = []

    gaps = open_gaps(root, since, log_path=log_path)
    manques = []
    autres = []
    for m in gaps:
        # 2026-12-09 (0.4.7): this closing knows which session it closes. Gaps noted for
        # ANOTHER session are listed as information and never block it (the home folder held
        # 102 gaps of one session and blocked every later closing from that folder); the
        # session's own gaps still block, and a gap that names no session stays its own.
        gap_session = m.get("session")
        if session is not None and isinstance(gap_session, str) and gap_session.strip() \
                and gap_session.strip() != session:
            autres.append(m)
        else:
            manques.append(m)

    lignes = []
    for g in gestes:
        # 2026-12-10 (lot 42): the full text settles, the display stays cut at 120 characters
        here = os.path.realpath(vault_locate.resolve(project)[1])
        places = {}
        for place, _kind, text in r1_guard.placed([g], project, entries):
            places.setdefault(os.path.realpath(place) if place else here, []).append(text)
        if set(places) <= {here}:
            lignes.append("GESTE SANS ENTRÉE : " + r1_rules.display_geste(g))
            continue
        for place, texts in places.items():  # one line per memory, with its own files only
            text = ("write: " if str(g).startswith("write: ") else "") + ", ".join(texts)
            lignes.append("GESTE SANS ENTRÉE : " + r1_rules.display_geste(text) + ("" if place == here else " -> --vault " + shlex.quote(place)))
    for m in manques:
        text = "MANQUE : " + r1_rules.display_geste(str(m.get("geste", m)))
        if m.get("ts"):
            text += " (" + str(m["ts"]) + ")"
        lignes.append(text)
    for m in autres:
        text = "AUTRE SESSION : " + r1_rules.display_geste(str(m.get("geste", m)))
        if m.get("ts"):
            text += " (" + str(m["ts"]) + ")"
        lignes.append(text)

    if not gestes and not manques:
        lignes.append(
            "CLÔTURE FAITE : aucun geste sans entrée, aucun manque"
        )
        return 0, lignes
    else:
        lignes.append(
            "CLÔTURE INCOMPLÈTE : "
            + str(len(gestes))
            + " geste(s) sans entrée, "
            + str(len(manques))
            + " manque(s)"
        )
        return 1, lignes


USAGE = "usage: close_check.py [--project DIR] [--session ID] | --notice | --autotest"


def _notice():
    print("NAME: close_check – clôture de session")
    print("READS: vault/log.md, sessions/*/*.jsonl, .sealwiki/manques.jsonl")
    print("WRITES: aucun")
    print("EXAMPLE: python close_check.py --project . --session s1")
    return 0


def main():
    args = sys.argv[1:]


    if "--notice" in args:
        return _notice()

    project = "."
    session = None
    i = 0
    while i < len(args):
        if args[i] == "--project" and i + 1 < len(args):
            project = args[i + 1]
            i += 2
        elif args[i] == "--session" and i + 1 < len(args):
            session = args[i + 1]
            i += 2
        else:
            print(USAGE, file=sys.stderr)
            return 2

    # 2026-12-03: the session OF this project, and the whole vault check (close_scope.py)
    import close_scope
    code, lignes = close_scope.strict_check(project, session)

    if code == 3:
        for l in lignes:
            print(l, file=sys.stderr)
    else:
        for l in lignes:
            print(l)

    return code


if __name__ == "__main__":
    import i18n
    i18n.install()  # English unless the user or the system is French (0.3.0)
    sys.exit(main())
