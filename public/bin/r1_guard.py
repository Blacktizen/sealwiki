import os
import sys
import re
import json
import shlex
import subprocess
import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import session_log
import r1_rules
import chain_rules
import switch_read as guard_hook

HOME = os.environ.get("SEALWIKI_HOME") or os.path.expanduser("~/.sealwiki")

# Use GIT_GLOBAL from r1_rules for commit gesture matching
COMMIT = re.compile(r"\bgit" + r1_rules.GIT_GLOBAL + r"\s+commit\b")


def _other_branches(log_file, title):
    """The versions of a log committed on other branches, when the title is not in the one on disk: work noted and
    closed on a branch is still noted once the user is back on main, and a note set aside by git stash comes back with it (2026-12-24, 0.5.9)."""
    import subprocess
    try:
        with open(log_file, "r", encoding="utf-8") as handle:
            if title and any(r1_rules.title_fits(title, h) for h in re.findall(r"^## \[[^\]]*\] (.+)$", handle.read(), re.M)):
                return []
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        base = ["git", "-C", os.path.dirname(log_file)]
        tips = subprocess.run(base + ["log", "--all", "-n", "20", "--format=%H", "--not", "HEAD", "--", "log.md"],
                              capture_output=True, text=True, env=env, timeout=10).stdout.split()
        return [subprocess.run(base + ["show", c + ":./log.md"], capture_output=True, text=True, env=env, timeout=10).stdout
                for c in tips]
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


def entry_landed(command, entry, since):
    """Return True if the journal_add call actually landed an entry with the given title.

    Conditions for at least one --vault directory:
    - title (--title) exists and since is parsable (ISO, datetime.fromisoformat)
    - the log.md (find all files named log.md under this directory) has ANY sealed entry
      (not only the last one) whose header is '## [YYYY-MM-DD HH:MM] <title>' with exactly
      this title
    - this entry is dated after the gesture: its date YYYY-MM-DD HH:MM, converted to
      local minute, is >= the minute of the since field (same minute accepted)
    - chain_rules.verify(text) returns ok
    - any exception returns False
    When the session runs inside a project (a vault resolved from its cwd), only the vault
    of THAT project is considered: an entry written in another project's vault settles
    nothing here (2026-12-08, 0.4.2 lot 5) -- except the vault of a project nested under
    that project's root, which settles the gestures made in the nested project
    (2026-12-08, 0.4.6 lot 16). Outside a project, every vault named counts.
    The response output is NEVER read. The mtime is not used.
    """
    try:
        # 2026-12-09 (0.4.8 lot 31): an MCP journal_add call carries its entry as JSON; the
        # title searched is the one in that JSON, never the one cut by the shell rendering.
        mcp = r1_rules.mcp_entry(entry)
        title = mcp[0] if mcp is not None else r1_rules.title_of(command)
        if not title:
            return False

        # Parse since as ISO datetime
        try:
            since_dt = datetime.datetime.fromisoformat(since)
        except Exception:
            return False

        # Convert since to local timezone, then floor to minute (naive for comparison with log entry)
        if since_dt.tzinfo is not None:
            since_dt = since_dt.astimezone()
        since_minute = since_dt.replace(second=0, microsecond=0, tzinfo=None)

        cwd = entry.get("cwd", "")
        vaults = r1_rules.log_vaults(command, cwd)
        if not vaults:
            return False

        # 2026-12-08, 0.4.2 lot 5: an entry settles only the project it was written into.
        # Inside a project (a vault resolved from the session cwd), only the vault of that
        # project counts -- a call to another project's vault stays an ordinary call and
        # settles nothing here. Outside a project, every vault the call names counts as before.
        # 2026-12-08, 0.4.6 lot 16: a gesture whose target sits in a project NESTED inside
        # this one (a folder under the project root holding its own vault) belongs to that
        # nested project: its entry is looked for in the nested project's vault too. A vault
        # that is not this project's own, nor the vault of a project nested under its root,
        # still settles nothing (a sibling project stays out).
        import vault_locate
        project_root_dir, project_vault = vault_locate.resolve(cwd)
        if project_vault:
            wanted = os.path.realpath(project_vault)
            root_abs = os.path.realpath(project_root_dir) if project_root_dir else ""

            def counts(vault_path):
                if vault_path == wanted:
                    return True
                if not root_abs or not vault_path.startswith(root_abs + os.sep):
                    return False
                # the vault of a project nested in this one: this vault folder, or the folder
                # holding it, resolves to a project whose own vault is exactly this vault
                for probe in (vault_path, os.path.dirname(vault_path)):
                    nested_root, nested_vault = vault_locate.resolve(probe)
                    if (nested_vault
                            and os.path.realpath(nested_vault) == vault_path
                            and os.path.realpath(nested_root).startswith(root_abs + os.sep)):
                        return True
                return False

            vaults = [v for v in vaults if counts(os.path.realpath(os.path.join(cwd, v)))]
            if not vaults:
                return False

        import note_keep
        for vault in vaults:
            vault_path = vault
            if not os.path.isabs(vault_path):
                vault_path = os.path.normpath(os.path.join(cwd, vault_path))

            # Find all log.md files under this vault
            log_files = []
            for root, dirs, files in os.walk(vault_path):
                for f in files:
                    if f == "log.md":
                        log_files.append(os.path.join(root, f))

            if not log_files:
                continue

            for log_file in log_files:
                try:
                    with open(log_file, "r", encoding="utf-8") as handle:
                        content = handle.read()
                except Exception:
                    continue
                contents = [content] + _other_branches(log_file, title)

                for content in contents:
                    # Verify chain
                    ok, n, bad, reason = chain_rules.verify(content)
                    if not ok:
                        continue

                    # Scan every sealed entry, not only the last one: another session
                    # may have appended an entry after this gesture landed.
                    entries_list = chain_rules.entries(content)
                    known = note_keep.instants(os.path.dirname(log_file))
                    for sealed_entry in entries_list:
                        if sealed_entry["hash"] is None:
                            continue

                        # Parse the header of the entry: ## [YYYY-MM-DD HH:MM] <title>
                        body = sealed_entry["body"]
                        header_match = re.match(r"^## \[(\d{4}-\d{2}-\d{2} \d{2}:\d{2})\] (.+)$", body.split("\n")[0])
                        if not header_match:
                            continue

                        entry_time_str = header_match.group(1)
                        entry_title = header_match.group(2)

                        # Check exact title match
                        if not r1_rules.title_fits(title, entry_title):
                            continue

                        # Parse entry time and compare minutes (both naive local time)
                        try:
                            entry_dt = datetime.datetime.strptime(entry_time_str, "%Y-%m-%d %H:%M")
                        except Exception:
                            continue

                        entry_minute = note_keep.minute(body, known, entry_dt)  # a flight east (2026-12-25)
                        if entry_minute < since_minute:
                            continue

                        # All conditions met
                        return True

        return False
    except Exception:
        return False


USAGE = "usage: r1_guard.py [--session SESSION] | --notice   (no argument: Stop hook mode, reads the hook payload on stdin)"

NOTICE = (
    "NAME      r1_guard.py - the end-of-turn hook: blocks the end of a turn while a state-changing command ran without a vault log entry after it.\n"
    "READS     the Stop hook payload on stdin; the session log (session_log.py); git log of the repository a commit touched, for the trace-only exemption; SEALWIKI_HOME/preferences.json (the switch, read like guard_hook.read_switch).\n"
    "WRITES    a block decision on stdout in every folder (outside a vault it also says to attach the folder to a project), only when the switch is on and not observe; on a second stop in a row, one line to <sessions>/r1-missing.log instead. Exit 0 hook done or R1 OK, 1 guard down, 2 usage, 6 R1 missing.\n"
    "EXAMPLE   python3 r1_guard.py --session 4f1c2a9e\n"
    "PITFALLS  2026-09-06 55 minutes and 5 commits went by without one log entry, then 8 entries were dumped in 3 minutes.\n"
    "          A guard that crashes blocks, it never lets the turn end in silence; a commit that only carries vault/log.md is exempt, read from git.\n"
    "          2026-11-14 observe blocks nothing; a missing preferences.json means active, never off.\n"
    "          2026-12-03 a folder without a vault used to block nothing: R1 now applies everywhere, as the old guard did."
    "          2026-12-08 lot 5: an entry written in another project's vault settled this project's gestures: inside a project, an entry counts only in the vault of that project (real path); outside one, every vault named counts."
    "          2026-12-08 lot 16: a gesture made in a nested project (a folder under the project root with its own vault) was claimed by the parent's close, though its entry sat in the nested vault: the vault of a project nested under the root counts for it; a sibling vault still settles nothing."
)


def load_entries(session):
    entries = []
    for line in session_log.read_lines(session_log.log_path(session)):
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except (json.JSONDecodeError, ValueError):
            continue
        if not isinstance(obj, dict):
            continue
        entries.append(obj)
    return entries


def commit_files(repo, start, end, moment=None, command=""):
    """Les fichiers des commits de cette fenêtre ; avec moment (secondes), ceux du seul commit que la commande a
    fait : celui dont elle porte le titre, sinon le premier à partir de cet instant. 2026-12-24 : la fenêtre entière prenait aussi le commit suivant,
    et un commit de la mémoire seule, suivi d'un commit de code dans les deux minutes, était réclamé."""
    try:
        proc = subprocess.run(
            ["git", "-C", repo, "log", "--since=" + start, "--until=" + end, "--name-only", "--pretty=format:%x01%ct%x02%s"],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            return []
    except Exception:
        return []
    commits = []
    for block in proc.stdout.split("\x01")[1:]:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        when, subject = lines[0].split("\x02", 1)
        commits.append((int(when), lines[1:], subject.strip()))
    if moment is not None:
        after = sorted((c for c in commits if c[0] >= int(moment)), key=lambda c: c[0])
        named = [c for c in after if c[2] and c[2] in command]
        if named:
            longest = max(len(c[2]) for c in named)
            commits = [c for c in named if len(c[2]) == longest]  # « fix » est aussi dans « fix the plan »
        elif after:
            # dans la seconde même de l'appel, un commit peut être celui d'avant : le suivant compte aussi
            sure = next((c[0] for c in after if c[0] > int(moment)), after[-1][0])
            commits = [c for c in after if c[0] <= (sure if after[0][0] == int(moment) else after[0][0])]
    return [name for _when, names, _subject in commits for name in names]


def exempt(command, entry):
    try:
        effective = r1_rules.effective_command(command)
        count = 0
        for pattern in r1_rules.GESTURES:
            count += len(re.findall(pattern, effective))
        if count != 1:
            return False
        if len(COMMIT.findall(effective)) != 1:
            return False
        moment = datetime.datetime.fromisoformat(entry["ts"])
        repo = r1_rules.command_repo(command, entry.get("cwd", ""))
        files = commit_files(
            repo,
            (moment - datetime.timedelta(seconds=5)).isoformat(),
            (moment + datetime.timedelta(seconds=120)).isoformat(),
            moment.timestamp(),
            command,
        )
        return r1_rules.trace_only(files)
    except Exception:
        return False


def _here(folder, entries):
    """The memory of what is said in this folder, for a session opened where its first event says."""
    import personal
    opened = next((e["cwd"] for e in entries if isinstance(e.get("cwd"), str)), "")
    return personal.place(folder, opened) if folder else ""


def placed(missing, folder, entries):
    """[(vault, kind, text)] for each file, commit and decision still to note: one project, its own memory. A file or a
    commit made in beta from a session open in alpha belongs to beta; what is said outside any project is personal
    (2026-12-24, 0.5.9)."""
    import vault_locate
    here = _here(folder, entries)
    written, git, out = {}, {}, []
    paths = [p for item in missing for p in getattr(item, "paths", ())] or r1_rules.executed_writes(entries)
    for path in paths:
        written.setdefault(r1_rules.write_display(path), []).append(path)
    for entry, command in r1_rules.executed_commands(entries):
        if r1_rules.gesture_in(command):
            git[r1_rules.gesture_full(command)] = r1_rules.command_repo(command, entry.get("cwd", ""))
    for entry in entries:
        if isinstance(entry.get("snap_ref_roots"), dict):
            git.update(entry["snap_ref_roots"])
    for item in missing:
        repo, names, item = getattr(item, "repo", ""), getattr(item, "names", ()), str(item)
        if repo:
            git[item] = repo
        if item.startswith("write: "):
            for name in names or item[len("write: "):].split(", "):
                held = written.get(name)
                if not held:  # "web/dist/ (25 files: name the folder)"
                    held = [p for p in paths if "/" + name.split(" (")[0] in p] or [""]
                    held = list({vault_locate.resolve(os.path.dirname(p))[1]: p for p in held}.values())
                for path in held:
                    out.append((vault_locate.resolve(os.path.dirname(path))[1] or here, "write", name))
        elif item.startswith("decision said: "):
            vault = here
            if not here:
                import personal
                vault = "" if personal.temporary(folder or os.sep) else personal.ensure()
            out.append((vault, "decision" if here else "personal", item))
        else:
            out.append((vault_locate.resolve(git[item])[1] or here if item in git else here, "git", item))
    return list(dict.fromkeys(out))


LABELS = {"git": "the git command", "decision": "the decision", "personal": "what was decided outside any project"}


def memory_of(missing, folder, entries):
    """(memory the note belongs to, what belongs to other memories as {memory: names})."""
    import vault_locate
    here = _here(folder, entries)
    places = {}
    for vault, kind, text in placed(missing, folder, entries):
        label = LABELS.get(kind, text)
        if label not in places.setdefault(vault, []):
            places[vault].append(label)
    projects = [v for v, n in places.items() if n != [LABELS["personal"]]]
    main = here if here in places else (projects or list(places) or [""])[0]
    return main, {v: n for v, n in places.items() if v and v != main}


def reason(missing, folder="", entries=()):
    # 2026-12-10 (lot 43): the message names the REAL vault of the project (vault_locate.resolve,
    # the same path the close uses); "<project vault>" stays only when no vault is found. It also
    # says the entry is always allowed: at the bac (scenario vaultext, 10/12) the vault sat outside
    # the folder, the user had forbidden writing outside it, and Claude refused the entry — lost gesture.
    try:
        vault, others = memory_of(missing, folder, entries)
    except Exception:
        vault, others = "", {}
    vault = vault or (written_vaults(entries) or [""])[-1]
    elsewhere = "".join(" " + ", ".join(names) + (" goes to the personal memory" if names == ["what was decided outside any project"] else " belongs to another project") + ": note it with --vault " + shlex.quote(place) + "." for place, names in others.items())
    # 2026-12-11 (lot 46): under claude -p only the LAST message reaches the user, so the answer must be
    # given again. 2026-12-16 (lot 58): in an attended session (the app, the terminal) every message is
    # on screen, and repeating the answer showed it twice. Claude Code says which: 1 attended, 0 not.
    if os.environ.get("CLAUDE_CODE_SESSION_ATTENDED") == "1":
        ending = "then end with one short line: the user already sees your answer above, do not repeat it."
    else:
        ending = "then give your full answer again (the user sees only your last message)."
    return "R1 MISSING: " + str(len(missing)) + " gesture(s) without a log entry: " + " | ".join(
        r1_rules.display_geste(m) for m in missing[-5:]) + ". Run python3 " + os.path.join(os.path.dirname(os.path.abspath(__file__)), "journal_add.py") + " --vault " + (shlex.quote(vault) if vault else "<project vault>") + " --title T --field Decision=D, " + ending + elsewhere + " The journal entry is this project's memory: it is always allowed, even when the vault is outside the folder or writes elsewhere are forbidden."


def has_vault(folder):
    """True when the folder or one of its ancestors holds a vault: a vault/ subfolder, or SCHEMA.md + log.md."""
    return r1_rules.has_vault(folder)


def project_root(folder):
    """First ancestor (or the folder itself) holding a vault, "" if none."""
    return r1_rules.project_root(folder)


def gesture_folders(entries):
    """Folders the executed gestures ran in."""
    folders = []
    for entry, command in r1_rules.executed_commands(entries):
        if r1_rules.gesture_in(command):
            folders.append(r1_rules.command_repo(command, entry.get("cwd", "")))
    for path in r1_rules.executed_writes(entries):
        folders.append(os.path.dirname(path))
    return folders


def turn_blocks(payload, entries):
    """The end of turn may block in every folder, switch on, mode not observe.

    The switch is read exactly like the PreToolUse hook reads it (guard_hook.read_switch):
    a missing or broken preferences.json means active, never off.
    """
    folders = []
    cwd = payload.get("cwd")
    if isinstance(cwd, str) and cwd:
        folders.append(cwd)
    folders.extend(gesture_folders(entries))
    enabled, mode = guard_hook.read_switch(HOME)
    return enabled and mode != "observe"


def persist_missing(payload, entries, session, missing):
    """Append each missing gesture to <project root>/.sealwiki/manques.jsonl, once per (session, gesture)."""
    root = ""
    cwd = payload.get("cwd")
    if isinstance(cwd, str) and cwd:
        root = project_root(cwd)
    if not root:
        for folder in gesture_folders(entries):
            root = project_root(folder)
            if root:
                break
    if not root:
        return
    folder = os.path.join(root, ".sealwiki")
    os.makedirs(folder, exist_ok=True)
    target = os.path.join(folder, "manques.jsonl")
    known = set()
    if os.path.exists(target):
        with open(target, encoding="utf-8") as handle:
            for raw in handle:
                try:
                    row = json.loads(raw)
                except (json.JSONDecodeError, ValueError):
                    continue
                if isinstance(row, dict):
                    known.add((row.get("session"), row.get("geste")))
    stamp = datetime.datetime.now().astimezone().replace(tzinfo=None).isoformat(timespec="seconds")
    with open(target, "a", encoding="utf-8") as handle:
        for gesture in missing:
            if (session, gesture) in known:
                continue
            known.add((session, gesture))
            handle.write(json.dumps({"ts": stamp, "session": session, "geste": gesture}, ensure_ascii=False) + "\n")


AUTO_TITLE = "Gestes du tour (auto)"


def turn_start(entries):
    """Index of the LAST prompt event of the session log, -1 when it holds none.

    The turn R1 judges is the part of the log that follows the last prompt event (2026-12-09,
    lot 24). A log with no prompt event -- a session recorded before UserPromptSubmit existed, a
    log written by hand -- holds no turn to judge: the end of turn blocks exactly as before."""
    for i in range(len(entries) - 1, -1, -1):
        if entries[i].get("event") == "prompt":
            return i
    return -1


def turn_calls(entries, start):
    """The turn that starts at index `start`, cut in two: (gestures, log_calls).

    gestures  -- [(index, entry)]: the finished calls of the turn that R1 counts as gestures --
                 a Write/Edit/MultiEdit/NotebookEdit on a file of a project, an MCP tool that
                 writes, a Bash command carrying a git gesture or whose effect is not read-only.
    log_calls -- [(index, entry, command)]: the finished calls that carry a journal entry.
    The closing command is neither (2026-12-09, 0.4.8 lot 20). Never an exception."""
    import call_outcome
    done = call_outcome.finished_ids(entries)
    gestures, log_calls = [], []
    quiet = {e.get("id") for e in entries if e.get("event") == "tool_after" and e.get("snap_writes") == [] and not e.get("snap_refs")}
    wrote = {id(e) for e, kind, _path in r1_rules.executed_calls(entries[max(start, 0):]) if kind == "write"}
    for i in range(max(start, 0), len(entries)):
        entry = entries[i]
        if entry.get("event") != "tool_before" or entry.get("id") not in done:
            continue
        mcp_entry = r1_rules.mcp_log_command(entry)
        if mcp_entry:
            log_calls.append((i, entry, mcp_entry))
            continue
        tool = str(entry.get("tool", ""))
        if tool in r1_rules.WRITE_TOOLS:
            if r1_rules.counts_as_write(r1_rules.write_path(entry.get("input", "")), entry.get("cwd", "")):
                gestures.append((i, entry))
            continue
        if tool.startswith("mcp__"):
            if not r1_rules.mcp_read_only_call(entry) and r1_rules.mcp_gesture(tool):
                gestures.append((i, entry))
            continue
        if tool != "Bash":
            continue
        try:
            payload = json.loads(entry.get("input", ""))
        except (json.JSONDecodeError, ValueError, TypeError):
            continue
        command = payload.get("command") if isinstance(payload, dict) else None
        if not isinstance(command, str) or not command.strip():
            continue
        if r1_rules.is_log_call(command):
            log_calls.append((i, entry, command))
            if id(entry) in wrote:  # written and noted in one command, like in two (2026-12-24, 0.5.9)
                gestures.append((i, entry))
        elif r1_rules.is_close_command(command):
            continue
        elif not r1_rules.gesture_in(command) and id(entry) not in wrote and entry.get("id") in quiet:
            continue  # the snapshots saw nothing change but the memory itself: overview.md updated after the note
        elif r1_rules.gesture_in(command) or not r1_rules.reads_only(command):
            gestures.append((i, entry))  # a git gesture, or a command whose effect is not read-only
    return gestures, log_calls


def written_vaults(entries):
    """The vaults of the projects the files written by these calls belong to, first written first."""
    import vault_locate
    found = [vault_locate.resolve(os.path.dirname(path))[1] for path in r1_rules.executed_writes(entries)]
    return [v for v in dict.fromkeys(found) if v]


def auto_vault(payload, gesture_entries, turn=()):
    """The vault the auto entry belongs to: the vault of the session's project, or the vault of
    the project a gesture of the turn ran in ("" when the turn holds no project at all)."""
    import vault_locate
    folders = []
    cwd = payload.get("cwd")
    if isinstance(cwd, str) and cwd:
        folders.append(cwd)
    for entry in gesture_entries:
        folder = entry.get("cwd")
        if isinstance(folder, str) and folder and folder not in folders:
            folders.append(folder)
    written = written_vaults(turn)
    if len(written) == 1 and all(str(e.get("tool")) in r1_rules.WRITE_TOOLS for e in gesture_entries):
        return written[0]  # files of one project only: its memory, wherever the session is open (2026-12-24, 0.5.9)
    for folder in folders:
        _root, vault = vault_locate.resolve(folder)
        if vault:
            return vault
    return written[0] if len(written) == 1 else ""


def auto_entry(session, payload, entries, missing):
    """True when the guard wrote the entry that settles this turn's gestures, False when it blocks.

    2026-12-09 (0.4.8 lot 24): when a journal entry landed AFTER the last gesture of the turn, the
    gestures of that turn still without an entry do not block any more -- the guard itself appends
    ONE entry to the project vault, by the same path as journal_add.py (journal_add.append_locked),
    titled "Gestes du tour (auto)", carrying one field Gestes that lists exactly the gesture texts
    it would have shown, and no Renvoi field. The call is recorded in the session log with its own
    title and fields, so the same entry settles these gestures at the closing too.
    It never settles a decision said in the prompt; a gesture left by an EARLIER turn waits for its
    own entry; with no entry after the last gesture, no gesture in the turn, or no prompt event at
    all, the turn blocks exactly as before."""
    if any(str(text).startswith("decision said: ") for text in missing):
        return False  # a decision said in the conversation is never settled by the auto entry
    start = turn_start(entries)
    if start < 0:
        return False  # no turn to judge
    if r1_rules.missing_log(entries[:start], exempt, landed=entry_landed):
        return False  # a gesture of an earlier turn waits for its own entry
    gestures, log_calls = turn_calls(entries, start)
    if not gestures:
        return False  # the turn holds no gesture: what waits comes from before it
    last_index, last_entry = gestures[-1]
    since = last_entry.get("ts")
    if not isinstance(since, str) or not since:
        return False
    if not any((i > last_index or entry is last_entry) and entry_landed(command, entry, since) for i, entry, command in log_calls):
        return False  # no entry added after the last gesture of the turn
    fallback = auto_vault(payload, [entry for _i, entry in gestures], entries[start:])
    groups = {}  # one entry per project: what was written in beta never goes to the memory of alpha
    for vault, kind, text in placed(missing, payload.get("cwd") or "", entries):
        group = groups.setdefault(vault or fallback, {"write": [], "git": []})
        group["write" if kind == "write" else "git"].append(text)
    if not groups or not all(groups):
        return False
    import journal_add
    now = datetime.datetime.now().astimezone()
    for number, (vault, group) in enumerate(groups.items()):
        values = "; ".join((["write: " + ", ".join(group["write"])] if group["write"] else []) + group["git"])
        code, message = journal_add.append_locked(vault, None, AUTO_TITLE, [("Gestes", values)])
        if code != 0:
            return False  # the entry did not land: the turn blocks as before
        command = shlex.join([
            "python3", os.path.join(os.path.dirname(os.path.abspath(__file__)), "journal_add.py"),
            "--vault", vault, "--title", AUTO_TITLE, "--field", "Gestes=" + values])
        ident = "r1-auto-" + now.strftime("%H%M%S") + ("-" + str(number) if number else "")
        line = before(ident, command, payload.get("cwd") or "")
        line["session"] = session
        line["auto_entry"] = True  # the entry the guard wrote itself: never a decision settled by it
        line["entry_title"] = AUTO_TITLE
        line["entry_fields"] = [["Gestes", values]]
        session_log.append(session, line)
        session_log.append(session, after(ident, message))
    return not r1_rules.missing_log(load_entries(session), exempt, landed=entry_landed)  # never silent on what is still owed


def run_hook(text):
    payload = json.loads(text)
    session = payload["session_id"]
    import note_keep
    import vault_locate
    note_keep.restore(vault_locate.resolve(payload.get("cwd") or "")[1])  # what git threw away during the turn
    entries = load_entries(session)
    if not turn_blocks(payload, entries):
        return ""
    missing = r1_rules.missing_log(entries, exempt, landed=entry_landed)
    if missing and any(str(m).startswith("decision said: ") for m in missing):
        import accueil_guard
        if accueil_guard.refused_memory(payload.get("cwd") or "") and not has_vault(payload.get("cwd") or ""):
            missing = [m for m in missing if not str(m).startswith("decision said: ")]  # .memoire says none: no memory to note it in
    if not missing:
        return ""
    if auto_entry(session, payload, entries, missing):
        # 2026-12-09 (0.4.8 lot 24): the turn already wrote an entry after its last gesture --
        # the guard appends the entry that settles the gestures left, and the turn ends.
        return ""
    if payload.get("stop_hook_active"):
        os.makedirs(session_log.sessions_root(), exist_ok=True)
        stamp = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        line = stamp + " " + session + " " + reason(missing, payload.get("cwd") or "", entries) + "\n"
        target = os.path.join(session_log.sessions_root(), "r1-missing.log")
        with open(target, "a") as handle:
            handle.write(line)
        persist_missing(payload, entries, session, missing)
        return ""
    text = reason(missing, payload.get("cwd") or "", entries)
    folders = [payload.get("cwd") or ""] + gesture_folders(entries)
    if "--vault <project vault>" in text and not any(has_vault(folder) for folder in folders if folder):
        # 2026-12-11 (lot 50): the command is given EXACT — the real folder from the payload and its
        # name, never a "<folder>" placeholder nobody can run. With no known project there is nothing
        # to attach the folder to: the memory is created now, then the entry is written.
        import projets_connus
        folder = payload.get("cwd") or ""
        commande = ("python3 " + shlex.quote(os.path.join(os.path.dirname(os.path.abspath(__file__)), "vault_new.py"))
                    + " --root " + shlex.quote(folder) + " --name " + shlex.quote(os.path.basename(os.path.normpath(folder))))
        if not projets_connus.known():
            text += " No project vault here and no known project: create it now with " + commande + ", then write the entry."
        else:
            text += " No project vault here: attach this folder to a project first (rattacher : " + commande + ", or a .memoire file naming the vault)."
    return json.dumps({"decision": "block", "reason": text})


def before(ident, command, cwd):
    return {"ts": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "cwd": cwd, "event": "tool_before", "tool": "Bash", "id": ident, "input": json.dumps({"command": command})}


def after(ident, response=""):
    entry = {"event": "tool_after", "tool": "Bash", "id": ident}
    if response:
        entry["response"] = response
    return entry


def main():
    args = sys.argv[1:]

    if not args:
        text = sys.stdin.read()
        try:
            out = run_hook(text)
            if out:
                print(out)
            sys.exit(0)
        except Exception as exc:
            suppress_stdout = False
            try:
                payload = json.loads(text)
                if payload.get("stop_hook_active"):
                    suppress_stdout = True
            except Exception:
                pass
            if not suppress_stdout:
                print(json.dumps({"decision": "block", "reason": "R1 GUARD DOWN: " + str(exc)}))
            print("R1 GUARD DOWN: " + str(exc), file=sys.stderr)
            sys.exit(1)

    if args[0] == "--session":
        if len(args) < 2:
            print(USAGE)
            sys.exit(2)
        session_id = args[1]
        missing = r1_rules.missing_log(load_entries(session_id), exempt, landed=entry_landed)
        if not missing:
            print("R1 OK " + session_id)
            sys.exit(0)
        else:
            print(reason(missing))
            sys.exit(6)

    if args[0] == "--notice":
        print(NOTICE)
        sys.exit(0)


    print(USAGE)
    sys.exit(2)


if __name__ == "__main__":
    import i18n
    i18n.install()  # English unless the user or the system is French (0.3.0)
    import exit_log
    exit_log.run(main, "r1_guard", sys.argv[1:])
