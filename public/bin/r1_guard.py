import os
import sys
import re
import json
import shlex
import tempfile
import shutil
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


USAGE = "usage: r1_guard.py [--session SESSION] | --notice | --autotest   (no argument: Stop hook mode, reads the hook payload on stdin)"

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


def placed(missing, folder, entries):
    """[(vault, kind, text)] for each file, commit and decision still to note: one project, its own memory. A file or a
    commit made in beta from a session open in alpha belongs to beta; what is said outside any project is personal
    (2026-12-24, 0.5.9)."""
    import vault_locate
    here = vault_locate.resolve(folder)[1] if folder else ""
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
    here = vault_locate.resolve(folder)[1] if folder else ""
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


LOG = "python3 public/bin/journal_add.py --vault /w/vault --title t --field Decision=d"


def before(ident, command, cwd):
    return {"ts": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "cwd": cwd, "event": "tool_before", "tool": "Bash", "id": ident, "input": json.dumps({"command": command})}


def after(ident, response=""):
    entry = {"event": "tool_after", "tool": "Bash", "id": ident}
    if response:
        entry["response"] = response
    return entry


def autotest():
    base = tempfile.mkdtemp()
    os.environ["SEALWIKI_SESSIONS"] = os.path.join(base, "sessions")
    os.environ["SEALWIKI_ANCHORS"] = os.path.join(base, "anchors")
    # No git environment variable may leak into the autotest's git subprocesses
    # or into the tool re-runs: they must measure the product, not the caller's git state.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    # Hook mode reads the switch from SEALWIKI_HOME/preferences.json: pin it to a
    # temporary active home so the tests measure the product, not the machine's settings.
    home_dir = os.path.join(base, "home")
    os.makedirs(home_dir, exist_ok=True)
    with open(os.path.join(home_dir, "preferences.json"), "w", encoding="utf-8") as handle:
        handle.write(json.dumps({"switch": {"enabled": True, "mode": "active"}}))
    env["SEALWIKI_HOME"] = home_dir
    results = []

    try:
        repo = os.path.join(base, "repo")
        os.makedirs(os.path.join(repo, "vault"))
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True, env=env)
        subprocess.run(["git", "config", "user.email", "t@t"], cwd=repo, check=True, env=env)
        subprocess.run(["git", "config", "user.name", "t"], cwd=repo, check=True, env=env)

        s1_ok = True
        try:
            # The push runs in the repo (a folder with a vault): the hook mode only
            # blocks where a vault exists.
            session_log.append("s1", before("b1", "git push", repo))
            session_log.append("s1", after("b1"))
        except Exception:
            s1_ok = False

        # Test 1
        if not s1_ok:
            results.append(("FAIL", "test1 exempt trace/trace+push", "s1 log missing"))
        else:
            with open(os.path.join(repo, "vault", "log.md"), "w") as handle:
                handle.write("x\n")
            subprocess.run(["git", "add", "vault/log.md"], cwd=repo, check=True, env=env)
            subprocess.run(["git", "commit", "-q", "-m", "trace"], cwd=repo, check=True, env=env)
            r1 = exempt("git commit -m trace", before("a1", "git commit -m trace", repo))
            r2 = exempt("git commit -m trace && git push", before("a2", "git commit -m trace && git push", repo))
            if r1 is True and r2 is False:
                results.append(("PASS", "test1 exempt trace=True trace+push=False", "True/False"))
            else:
                results.append(("FAIL", "test1 exempt trace=True trace+push=False", "got " + str(r1) + "/" + str(r2)))

        # Test 2
        if not s1_ok:
            results.append(("FAIL", "test2 exempt code=False", "s1 log missing"))
        else:
            with open(os.path.join(repo, "code.py"), "w") as handle:
                handle.write("y\n")
            subprocess.run(["git", "add", "code.py"], cwd=repo, check=True, env=env)
            subprocess.run(["git", "commit", "-q", "-m", "code"], cwd=repo, check=True, env=env)
            r3 = exempt("git commit -m code", before("a3", "git commit -m code", repo))
            if r3 is False:
                results.append(("PASS", "test2 exempt code=False", "False"))
            else:
                results.append(("FAIL", "test2 exempt code=False", "got " + str(r3)))

        # Test 3
        if not s1_ok:
            results.append(("FAIL", "test3 hook block + r1-missing.log", "s1 log missing"))
        else:
            payload_a = json.dumps({"session_id": "s1"})
            proc_a = subprocess.run([sys.executable, __file__], input=payload_a, capture_output=True, text=True, env=env)
            payload_b = json.dumps({"session_id": "s1", "stop_hook_active": True})
            proc_b = subprocess.run([sys.executable, __file__], input=payload_b, capture_output=True, text=True, env=env)
            miss_log_path = os.path.join(base, "sessions", "r1-missing.log")
            line_count = 0
            if os.path.exists(miss_log_path):
                with open(miss_log_path) as handle:
                    line_count = len(handle.readlines())
            ok_a = proc_a.returncode == 0 and '"decision": "block"' in proc_a.stdout and "R1 MISSING: 1 gesture(s)" in proc_a.stdout
            ok_b = proc_b.returncode == 0 and proc_b.stdout == "" and line_count == 1
            if ok_a and ok_b:
                results.append(("PASS", "test3 hook block + r1-missing.log 1 line", "0/block/0//1"))
            else:
                results.append(("FAIL", "test3 hook block + r1-missing.log 1 line",
                                "a:" + str(proc_a.returncode) + " b:" + str(proc_b.returncode) + " lines:" + str(line_count)))

        # Test 4
        if not s1_ok:
            results.append(("FAIL", "test4 session 6 then 0 then hook empty", "s1 log missing"))
        else:
            proc_4a = subprocess.run([sys.executable, __file__, "--session", "s1"], capture_output=True, text=True, env=env)
            ok_4a = proc_4a.returncode == 6 and "R1 MISSING: 1" in proc_4a.stdout

            # Create a valid vault with a proper log.md for the real journal_add.py call
            valid_vault = os.path.join(base, "valid_vault")
            os.makedirs(os.path.join(valid_vault, "vault"))
            # Write a genesis entry to log.md so journal_add.py can append to it
            genesis_entry = chain_rules.render(chain_rules.GENESIS, "2026-09-26 00:00", "setup", [("Decision", "created")])
            with open(os.path.join(valid_vault, "vault", "log.md"), "w") as handle:
                handle.write("# Log\n\n" + genesis_entry)

            # Run REAL journal_add.py to the valid vault and capture its output
            journal_add_path = os.path.join(os.path.dirname(__file__), "journal_add.py")
            proc_journal = subprocess.run(
                [sys.executable, journal_add_path, "--vault", os.path.join(valid_vault, "vault"), "--title", "push t1", "--field", "Decision=d"],
                capture_output=True, text=True, env=env
            )
            journal_output = proc_journal.stdout.strip()

            session_log.append("s1", before("b2", "python3 " + journal_add_path + " --vault " + os.path.join(valid_vault, "vault") + " --title \"push t1\" --field Decision=d", base))
            session_log.append("s1", after("b2", journal_output))

            # noted in the memory of another project: still claimed (one memory per project, 2026-12-24)
            proc_4w = subprocess.run([sys.executable, __file__, "--session", "s1"], capture_output=True, text=True, env=env)
            own = os.path.join(base, "repo", "vault")
            kept = open(os.path.join(own, "log.md")).read() if os.path.isfile(os.path.join(own, "log.md")) else None
            with open(os.path.join(own, "log.md"), "w") as handle:
                handle.write("# Log\n\n" + genesis_entry)
            subprocess.run([sys.executable, journal_add_path, "--vault", own, "--title", "push t1", "--field", "Decision=git push"], capture_output=True, text=True, env=env)
            session_log.append("s1", before("b3", "python3 " + journal_add_path + " --vault " + own + " --title \"push t1\" --field \"Decision=git push\"", base))
            session_log.append("s1", after("b3", journal_output))
            proc_4b = subprocess.run([sys.executable, __file__, "--session", "s1"], capture_output=True, text=True, env=env)
            ok_4b = proc_4w.returncode == 6 and proc_4b.returncode == 0 and "R1 OK s1" in proc_4b.stdout
            proc_4c = subprocess.run([sys.executable, __file__], input=json.dumps({"session_id": "s1"}), capture_output=True, text=True, env=env)
            ok_4c = proc_4c.returncode == 0 and proc_4c.stdout == ""
            if kept is not None:
                with open(os.path.join(own, "log.md"), "w") as handle:
                    handle.write(kept)
            if ok_4a and ok_4b and ok_4c:
                results.append(("PASS", "test4 session 6->0 hook empty", "6/0/empty"))
            else:
                results.append(("FAIL", "test4 session 6->0 hook empty",
                                "4a:" + str(proc_4a.returncode) + " 4b:" + str(proc_4b.returncode) + " 4c:" + str(proc_4c.returncode)))

        # Test 5
        if not s1_ok:
            results.append(("FAIL", "test5 notice/bogus/bad-json", "s1 log missing"))
        else:
            proc_5a = subprocess.run([sys.executable, __file__, "--notice"], capture_output=True, text=True, env=env)
            ok_5a = proc_5a.returncode == 0 and proc_5a.stdout.startswith("NAME      r1_guard.py")
            proc_5b = subprocess.run([sys.executable, __file__, "--bogus"], capture_output=True, text=True, env=env)
            ok_5b = proc_5b.returncode == 2 and "usage: r1_guard.py" in proc_5b.stdout
            proc_5c = subprocess.run([sys.executable, __file__], input="not json", capture_output=True, text=True, env=env)
            ok_5c = proc_5c.returncode == 1 and "block" in proc_5c.stdout and "R1 GUARD DOWN: " in proc_5c.stderr
            if ok_5a and ok_5b and ok_5c:
                results.append(("PASS", "test5 notice/bogus/bad-json", "0/2/1"))
            else:
                results.append(("FAIL", "test5 notice/bogus/bad-json",
                                "5a:" + str(proc_5a.returncode) + " 5b:" + str(proc_5b.returncode) + " 5c:" + str(proc_5c.returncode)))

        # Test 6: entry_landed with explicit true/false scenarios
        # Create a vault with a genesis entry and a sealed entry
        test_vault = os.path.join(base, "test_vault")
        os.makedirs(os.path.join(test_vault, "vault"))
        genesis_entry = chain_rules.render(chain_rules.GENESIS, "2026-09-26 00:00", "setup", [("Decision", "created")])
        entry1 = chain_rules.render(chain_rules.entry_hash(chain_rules.GENESIS, genesis_entry.split("<!--")[0]), "2026-09-26 10:00", "my title", [("Decision", "d")])
        with open(os.path.join(test_vault, "vault", "log.md"), "w") as handle:
            handle.write("# Log\n\n" + genesis_entry + "\n" + entry1)

        # entry_landed should return True for matching title and time
        # log.md headers are local wall-clock minutes, so the test instants are
        # local too; an explicit offset made the test depend on the machine time zone.
        test_entry = {"ts": "2026-09-26T09:59:00", "cwd": base}
        test_command = "python3 journal_add.py --vault " + os.path.join(test_vault, "vault") + " --title \"my title\" --field Decision=d"
        r6a = entry_landed(test_command, test_entry, "2026-09-26T09:59:00")

        # entry_landed should return False for non-matching title
        test_command2 = "python3 journal_add.py --vault " + os.path.join(test_vault, "vault") + " --title \"other title\" --field Decision=d"
        r6b = entry_landed(test_command2, test_entry, "2026-09-26T09:59:00")

        # entry_landed should return False for time before gesture
        test_entry3 = {"ts": "2026-09-26T10:01:00", "cwd": base}
        r6c = entry_landed(test_command, test_entry3, "2026-09-26T10:01:00")

        if r6a is True and r6b is False and r6c is False:
            results.append(("PASS", "test6 entry_landed true/false/false", "True/False/False"))
        else:
            results.append(("FAIL", "test6 entry_landed true/false/false", "got " + str(r6a) + "/" + str(r6b) + "/" + str(r6c)))

        # Test 7: git global options in exempt (commit gesture recognition)
        # Wait to ensure previous commits are outside the 5-second time window
        import time
        time.sleep(6)
        # These should be recognized as commit gestures (exempt checks trace_only)
        with open(os.path.join(repo, "vault", "log.md"), "w") as handle:
            handle.write("y\n")
        subprocess.run(["git", "add", "vault/log.md"], cwd=repo, check=True, env=env)
        subprocess.run(["git", "commit", "-q", "-m", "trace2"], cwd=repo, check=True, env=env)

        r7a = exempt("git -c commit.gpgsign=false commit -m trace", before("a7a", "git -c commit.gpgsign=false commit -m trace", repo))
        r7b = exempt("git --no-pager commit -m trace", before("a7b", "git --no-pager commit -m trace", repo))
        # This should NOT be a commit gesture
        r7c = exempt("git -c k=v status", before("a7c", "git -c k=v status", repo))

        if r7a is True and r7b is True and r7c is False:
            results.append(("PASS", "test7 exempt git globals", "True/True/False"))
        else:
            results.append(("FAIL", "test7 exempt git globals", "got " + str(r7a) + "/" + str(r7b) + "/" + str(r7c)))

        # Test 8: has_vault / project_root climb to the parent folders
        t8 = tempfile.mkdtemp()
        try:
            clean = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
            proj8 = os.path.join(t8, "proj")
            deep8 = os.path.join(proj8, "a", "b")
            os.makedirs(os.path.join(proj8, "vault"))
            os.makedirs(deep8)
            subprocess.run(["git", "init", "-q"], cwd=proj8, check=True, env=clean)
            solo8 = os.path.join(t8, "solo")
            vault8 = os.path.join(solo8, "wiki")
            os.makedirs(vault8)
            for name in ("SCHEMA.md", "log.md"):
                with open(os.path.join(vault8, name), "w") as handle:
                    handle.write("x\n")
            got8 = [has_vault(deep8), project_root(deep8) == proj8, project_root(vault8) == solo8, has_vault(os.path.join(t8, "nowhere"))]
            exp8 = [True, True, True, False]
            if got8 == exp8:
                results.append(("PASS", "test8 has_vault climbs to parents", repr(got8)))
            else:
                results.append(("FAIL", "test8 has_vault climbs to parents", "expected " + repr(exp8) + " got " + repr(got8)))
        finally:
            shutil.rmtree(t8, ignore_errors=True)

        # Test 9: Edit/Write are gestures, one single "write:" gesture
        t9 = tempfile.mkdtemp()
        try:
            proj9 = os.path.join(t9, "proj")
            os.makedirs(os.path.join(proj9, "vault"))

            def wcall(ident, tool, path, cwd=proj9, raw=None):
                entry = {"event": "tool_before", "tool": tool, "id": ident, "cwd": cwd,
                         "ts": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                         "input": raw if raw is not None else json.dumps({"file_path": path})}
                return [entry, after(ident)]

            ev9 = wcall("w1", "Write", os.path.join(proj9, "alpha.py")) + wcall("w2", "Edit", os.path.join(proj9, "beta.py"))
            ev9 += wcall("w3", "Edit", os.path.join(proj9, "alpha.py"))
            ev9 += wcall("w4", "Write", os.path.join(proj9, "vault", "log.md"))
            ev9 += wcall("w5", "Write", os.path.join(proj9, ".sealwiki", "manques.jsonl"))
            ev9 += wcall("w6", "Write", os.path.join(t9, "outside", "x.py"))
            cut = '{"file_path": "' + os.path.join(proj9, "gros.py") + '", "content": "' + "x" * 50
            ev9 += wcall("w7", "Write", "", raw=cut)
            ev9 += [{"event": "tool_before", "tool": "Write", "id": "w8", "cwd": proj9, "input": json.dumps({"file_path": os.path.join(proj9, "pending.py")})}]
            got9 = r1_rules.missing_log(ev9, exempt)
            # pending.py: last call, no tool_after = outcome unknown, counted since 2026-12-03 (call_outcome.py)
            exp9 = ["write: alpha.py, beta.py, gros.py, pending.py"]
            if got9 == exp9:
                results.append(("PASS", "test9 Edit/Write one write gesture", repr(got9)))
            else:
                results.append(("FAIL", "test9 Edit/Write one write gesture", "expected " + repr(exp9) + " got " + repr(got9)))
        finally:
            shutil.rmtree(t9, ignore_errors=True)

        # Test 10: second Stop persists the missing gestures in .sealwiki/manques.jsonl, no duplicates
        t10 = tempfile.mkdtemp()
        try:
            clean10 = {k: v for k, v in env.items() if not k.startswith("GIT_")}
            proj10 = os.path.join(t10, "proj")
            os.makedirs(os.path.join(proj10, "vault"))
            subprocess.run(["git", "init", "-q"], cwd=proj10, check=True, env=clean10)
            session_log.append("s10", before("m1", "git push", proj10))
            session_log.append("s10", after("m1"))
            payload10 = json.dumps({"session_id": "s10", "stop_hook_active": True, "cwd": os.path.join(proj10, "vault")})
            codes10 = []
            for _ in range(2):
                proc10 = subprocess.run([sys.executable, __file__], input=payload10, capture_output=True, text=True, env=clean10)
                codes10.append((proc10.returncode, proc10.stdout))
            rows10 = []
            target10 = os.path.join(proj10, ".sealwiki", "manques.jsonl")
            if os.path.exists(target10):
                with open(target10, encoding="utf-8") as handle:
                    rows10 = [json.loads(raw) for raw in handle if raw.strip()]
            ok10 = codes10 == [(0, ""), (0, "")] and len(rows10) == 1 and rows10[0].get("session") == "s10" \
                and rows10[0].get("geste") == "git push" and sorted(rows10[0]) == ["geste", "session", "ts"]
            if ok10:
                results.append(("PASS", "test10 manques.jsonl one line no duplicate", "1 row"))
            else:
                results.append(("FAIL", "test10 manques.jsonl one line no duplicate", "expected 1 row git push got " + repr(codes10) + " " + repr(rows10)))
        finally:
            shutil.rmtree(t10, ignore_errors=True)

        # Tests 11-13: entry_landed scans EVERY sealed entry, not only the last one.
        # Fixture: vault made by vault_new.py, journal_add "geste un", then another
        # session appends "autre session 1"; the session holds a commit gesture in a
        # repo without a vault, then the journal_add call itself.
        t11 = tempfile.mkdtemp()
        try:
            clean11 = {k: v for k, v in env.items() if not k.startswith("GIT_")}
            repoA = os.path.join(t11, "repoA")
            os.makedirs(repoA)
            subprocess.run(["git", "init", "-q"], cwd=repoA, check=True, env=clean11)
            subprocess.run(["git", "config", "user.email", "t@t"], cwd=repoA, check=True, env=clean11)
            subprocess.run(["git", "config", "user.name", "t"], cwd=repoA, check=True, env=clean11)
            with open(os.path.join(repoA, "un.py"), "w") as handle:
                handle.write("1\n")
            subprocess.run(["git", "add", "un.py"], cwd=repoA, check=True, env=clean11)

            vault_root = os.path.join(t11, "proj")
            os.makedirs(vault_root)
            bin_dir = os.path.dirname(os.path.abspath(__file__))
            vault_new_path = os.path.join(bin_dir, "vault_new.py")
            journal_add_path = os.path.join(bin_dir, "journal_add.py")
            subprocess.run([sys.executable, vault_new_path, "--root", vault_root, "--name", "proj"],
                           check=True, env=clean11)
            vault11 = os.path.join(vault_root, "vault")
            subprocess.run([sys.executable, journal_add_path, "--vault", vault11,
                            "--title", "commit un", "--field", "Decision=d"], check=True, env=clean11)
            subprocess.run([sys.executable, journal_add_path, "--vault", vault11,
                            "--title", "autre session 1", "--field", "Decision=d"], check=True, env=clean11)

            # Pin the session instants to the minute of the "geste un" entry read from
            # the log itself (never from journal_add output or file mtime), so the
            # fixture does not depend on where the minute boundary falls.
            with open(os.path.join(vault11, "log.md"), encoding="utf-8") as handle:
                log11 = handle.read()
            minute11 = ""
            for sealed11 in chain_rules.entries(log11):
                head11 = re.match(r"^## \[(\d{4}-\d{2}-\d{2} \d{2}:\d{2})\] commit un$",
                                  sealed11["body"].split("\n")[0])
                if head11:
                    minute11 = head11.group(1)
            ts11 = datetime.datetime.strptime(minute11, "%Y-%m-%d %H:%M").isoformat(timespec="seconds")

            cmd_commit11 = "git commit -qm un"
            cmd_un11 = "python3 " + journal_add_path + " --vault " + vault11 + " --title \"commit un\" --field Decision=d"

            ev11 = [{"ts": ts11, "cwd": repoA, "event": "tool_before", "tool": "Bash", "id": "g1",
                     "input": json.dumps({"command": cmd_commit11})}]
            subprocess.run(["git", "commit", "-qm", "un"], cwd=repoA, check=True, env=clean11)
            ev11.append(after("g1"))
            ev11.append({"ts": ts11, "cwd": repoA, "event": "tool_before", "tool": "Bash", "id": "g2",
                         "input": json.dumps({"command": cmd_un11})})
            ev11.append(after("g2"))
            for ev in ev11:
                session_log.append("s11", ev)

            # Test 11: the entry still counts after another session appended one
            r11 = entry_landed(cmd_un11, ev11[2], ts11)
            if r11 is True:
                results.append(("PASS", "test11 entry_landed True after other session entry", "True"))
            else:
                results.append(("FAIL", "test11 entry_landed True after other session entry", "got " + str(r11)))

            # Test 12: hook mode on this session issues no block decision
            proc12 = subprocess.run([sys.executable, __file__],
                                    input=json.dumps({"session_id": "s11", "cwd": repoA}),
                                    capture_output=True, text=True, env=clean11)
            if proc12.returncode == 0 and proc12.stdout == "":
                results.append(("PASS", "test12 hook no block on fixture session", "0/empty"))
            else:
                results.append(("FAIL", "test12 hook no block on fixture session",
                                "code " + str(proc12.returncode) + " out " + repr(proc12.stdout)))

            # Test 13: same title but entry dated before since (since one hour later)
            since13 = (datetime.datetime.strptime(minute11, "%Y-%m-%d %H:%M")
                       + datetime.timedelta(hours=1)).isoformat()
            r13 = entry_landed(cmd_un11, ev11[2], since13)
            if r13 is False:
                results.append(("PASS", "test13 entry_landed False when entry older than since", "False"))
            else:
                results.append(("FAIL", "test13 entry_landed False when entry older than since", "got " + str(r13)))
        finally:
            shutil.rmtree(t11, ignore_errors=True)

        # Test 14: an entry written in another project's vault settles nothing here
        # (2026-12-08, 0.4.2 lot 5). Two temporary projects A and B: a commit in A, an
        # entry naming it in B's vault -- the gesture of A stays pending; the same entry
        # in A's own vault settles it.
        t14 = tempfile.mkdtemp()
        try:
            clean14 = {k: v for k, v in env.items() if not k.startswith("GIT_")}
            bin14 = os.path.dirname(os.path.abspath(__file__))
            vault_new14 = os.path.join(bin14, "vault_new.py")
            journal14 = os.path.join(bin14, "journal_add.py")
            projA = os.path.join(t14, "projA")
            projB = os.path.join(t14, "projB")
            os.makedirs(projA)
            os.makedirs(projB)
            subprocess.run(["git", "init", "-q"], cwd=projA, check=True, env=clean14)
            subprocess.run(["git", "config", "user.email", "t@t"], cwd=projA, check=True, env=clean14)
            subprocess.run(["git", "config", "user.name", "t"], cwd=projA, check=True, env=clean14)
            for proj14, name14 in ((projA, "projA"), (projB, "projB")):
                subprocess.run([sys.executable, vault_new14, "--root", proj14, "--name", name14],
                               check=True, env=clean14)
            vaultA = os.path.join(projA, "vault")
            vaultB = os.path.join(projB, "vault")
            with open(os.path.join(projA, "a14.py"), "w") as handle:
                handle.write("1\n")
            subprocess.run(["git", "add", "a14.py"], cwd=projA, check=True, env=clean14)

            ts14 = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
            cmd_commit14 = "git commit -qm feat14"
            cmd_other14 = "python3 " + journal14 + " --vault " + vaultB + ' --title "commit feat14" --field Decision=d'
            cmd_own14 = "python3 " + journal14 + " --vault " + vaultA + ' --title "commit feat14 in A" --field Decision=d'

            ev14 = [{"ts": ts14, "cwd": projA, "event": "tool_before", "tool": "Bash", "id": "c1",
                     "input": json.dumps({"command": cmd_commit14})}]
            subprocess.run(["git", "commit", "-qm", "feat14"], cwd=projA, check=True, env=clean14)
            ev14.append(after("c1"))
            subprocess.run(cmd_other14, shell=True, check=True, cwd=projA, env=clean14)
            ev14.append({"ts": ts14, "cwd": projA, "event": "tool_before", "tool": "Bash", "id": "c2",
                         "input": json.dumps({"command": cmd_other14})})
            ev14.append(after("c2"))

            # the entry landed in B's vault, but it settles nothing in A
            r14a = entry_landed(cmd_other14, ev14[2], ts14)
            r14b = r1_rules.missing_log(ev14, exempt, landed=entry_landed)
            ok14a = r14a is False and r14b == [cmd_commit14]

            # the same entry in A's own vault settles the commit of A
            subprocess.run(cmd_own14, shell=True, check=True, cwd=projA, env=clean14)
            ev14.append({"ts": ts14, "cwd": projA, "event": "tool_before", "tool": "Bash", "id": "c3",
                         "input": json.dumps({"command": cmd_own14})})
            ev14.append(after("c3"))
            r14c = entry_landed(cmd_own14, ev14[4], ts14)
            r14d = r1_rules.missing_log(ev14, exempt, landed=entry_landed)
            ok14c = r14c is True and r14d == []

            if ok14a and ok14c:
                results.append(("PASS", "test14 entry in another project's vault settles nothing", "False/pending then True/[]"))
            else:
                results.append(("FAIL", "test14 entry in another project's vault settles nothing",
                                "expected False then pending " + repr(cmd_commit14) + ", then True/[] got "
                                + str(r14a) + "/" + repr(r14b) + "/" + str(r14c) + "/" + repr(r14d)))
        finally:
            shutil.rmtree(t14, ignore_errors=True)

    finally:
        for status, expected, got in results:
            print(status + " " + expected + " [" + got + "]")
        shutil.rmtree(base, ignore_errors=True)

    all_pass = all(status == "PASS" for status, _, _ in results)
    sys.exit(0 if all_pass else 1)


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

    if args[0] == "--autotest":
        autotest()
        return

    print(USAGE)
    sys.exit(2)


if __name__ == "__main__":
    if "--autotest" not in sys.argv:
        import i18n
        i18n.install()  # English unless the user or the system is French (0.3.0)
    import exit_log
    exit_log.run(main, "r1_guard", sys.argv[1:])