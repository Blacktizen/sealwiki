import os
import sys
import re
import json
import subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shell_quotes

# Git global options pattern (repeating, optional)
GIT_GLOBAL = r"(?:\s+(?:-C\s+\S+|-c\s+\S+=\S+|--git-dir\s*=?\s*\S+|--work-tree\s*=?\s*\S+|--no-pager|--paginate|-P|--no-optional-locks|--bare))*"

GESTURES = [
    r"\bgit" + GIT_GLOBAL + r"\s+(?:commit|merge|push|rebase|reset|revert|cherry-pick|tag)\b",
    r"\bgh\s+pr\s+(?:create|merge)\b",
    r"\bsystemctl\s+(?:start|stop|restart|enable|disable|daemon-reload)\b",
    r"\blaunchctl\s+(?:load|unload|bootstrap|bootout|enable|disable)\b",
    r"\bschtasks\s+/(?:create|change|delete)\b",
    r"\bcrontab\s+-[er]\b",
]
LOG_CALL = re.compile(r"(?:^|[;&|\n(]\s*)(?:\S*/)?python3?\s+\S*(?:journal_add|journal-ajout)\.py(?:\s|$)")
VAULT_ARG = re.compile(r"--vault\s+(\S+)")
PWD_USE = re.compile(r"\$\{PWD\}|\$PWD(?![A-Za-z0-9_])")
CD_ARG = re.compile(r"(?:^|[;&|\n]\s*)cd\s+(\"[^\"]*\"|'[^']*'|\S+)")
GIT_DIR_ARG = re.compile(r"\bgit\s+-C\s+(\"[^\"]*\"|'[^']*'|\S+)")

APPENDED = re.compile(r"APPENDED entry \d+ to ([^\s\\\"]+)")

TITLE_ARG = re.compile(r'--(?:title|titre)\s+("([^"]*)"|\'([^\']*)\'|(\S+))')


def project_root(folder):
    """First ancestor folder (or the folder itself) holding a vault/ subfolder, or SCHEMA.md + log.md (then its parent). "" if none."""
    import vault_locate
    return vault_locate.resolve(folder)[0]


def has_vault(folder):
    return project_root(folder) != ""


def effective_command(command):
    text = shell_quotes.extract_heredocs(command)[0]
    return shell_quotes.strip_comments(shell_quotes.mask_quotes(text))


def gesture_in(command):
    effective = effective_command(command)
    for pattern in GESTURES:
        match = re.search(pattern, effective)
        if match:
            return match.group(0)
    return ""


def is_log_call(command):
    return bool(LOG_CALL.search(effective_command(command)))


def strip_outer_quotes(value):
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        return value[1:-1]
    return value


def landed_in(response):
    """Return the filename from an APPENDED response, or empty string if not found."""
    match = APPENDED.search(response)
    if match:
        return match.group(1)
    return ""


def title_of(command):
    """Return the --title value from a journal_add command, or empty string."""
    match = TITLE_ARG.search(command)
    if match:
        # Group 2: double-quoted content, Group 3: single-quoted content, Group 4: unquoted
        if match.group(2) is not None:
            import entry_scope  # the shell drops the backslash of \$ inside "..." (2026-12-03)
            return entry_scope.unescape_double_quoted(match.group(2))
        if match.group(3) is not None:
            return match.group(3)
        if match.group(4) is not None:
            return match.group(4)
    return ""


def log_vaults(command, cwd=""):
    if not is_log_call(command):
        return []
    import safe_vars
    # --vault $V with V=... earlier in the same command (03/12)
    command = safe_vars.resolve(command)
    if cwd:
        # $PWD and ${PWD} equal the folder the command runs in: the hook cwd,
        # moved by the cd that precede it in the same command (04/12)
        here = command_repo(command, cwd)
        command = PWD_USE.sub(lambda match: here, command)
    result = []
    for match in VAULT_ARG.finditer(command):
        value = match.group(1)
        value = strip_outer_quotes(value)
        if value.startswith("--"):
            continue
        value = os.path.normpath(value)
        if value not in result:
            result.append(value)
    return result


def command_repo(command, cwd):
    git_dirs = [strip_outer_quotes(match.group(1)) for match in GIT_DIR_ARG.finditer(command)]
    cds = [strip_outer_quotes(match.group(1)) for match in CD_ARG.finditer(command)]
    if git_dirs:
        target = git_dirs[-1]
    elif cds:
        target = cds[0]
    else:
        target = ""
    if target == "":
        return os.path.normpath(cwd)
    return os.path.normpath(os.path.join(cwd, os.path.expanduser(target)))


def mcp_log_command(entry):
    """For a tool_before of the sealwiki MCP journal_add tool, the equivalent journal_add.py command, else ""."""
    tool = str(entry.get("tool", ""))
    if entry.get("event") != "tool_before" or "sealwiki" not in tool or not tool.endswith("__journal_add"):
        return ""
    try:
        args = json.loads(entry.get("input", ""))
    except (json.JSONDecodeError, TypeError):
        return ""
    if not isinstance(args, dict) or not isinstance(args.get("vault"), str) or not isinstance(args.get("title"), str):
        return ""
    import shlex
    argv = ["python3", "journal_add.py", "--vault", args["vault"], "--title", args["title"]]
    fields = args.get("fields")
    if isinstance(fields, dict):
        for key, value in fields.items():
            argv += ["--field", str(key) + "=" + str(value)]
    return shlex.join(argv)


def executed_commands(entries):
    import call_outcome
    done = call_outcome.finished_ids(entries)
    result = []
    for entry in entries:
        mcp = mcp_log_command(entry)  # the MCP journal_add tool settles like the shell command (2026-12-07)
        if mcp and entry.get("id") in done:
            result.append((entry, mcp))
            continue
        if entry.get("event") == "tool_before" and entry.get("tool") == "Bash" and entry.get("id") in done:
            try:
                payload = json.loads(entry.get("input", ""))
            except (json.JSONDecodeError, TypeError):
                continue
            if not isinstance(payload, dict):
                continue
            command = payload.get("command")
            if not isinstance(command, str):
                continue
            result.append((entry, command))
    return result


WRITE_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
PATH_RE = re.compile(r'"(file_path|notebook_path)"\s*:\s*"((?:[^"\\]|\\.)*)"')


def write_path(raw):
    """Path an Edit/Write call targets, read from the (possibly truncated) JSON input; "" if none."""
    try:
        payload = json.loads(raw)
        if isinstance(payload, dict):
            for key in ("file_path", "notebook_path"):
                value = payload.get(key)
                if isinstance(value, str) and value:
                    return value
            return ""
    except (json.JSONDecodeError, TypeError):
        pass
    if not isinstance(raw, str):
        return ""
    match = PATH_RE.search(raw)
    if not match:
        return ""
    try:
        return json.loads('"' + match.group(2) + '"')
    except (json.JSONDecodeError, ValueError):
        return ""


def counts_as_write(path, cwd):
    """A written file is a gesture only inside a project with a vault, and never vault/log.md or .sealwiki/."""
    if not path:
        return False
    full = os.path.normpath(os.path.join(cwd or "", path))
    normalized = full.replace("\\", "/")
    if normalized == "vault/log.md" or normalized.endswith("/vault/log.md"):
        return False
    if ".sealwiki" in normalized.split("/")[:-1]:
        return False
    return has_vault(os.path.dirname(full))


UNKNOWN_TARGET = "<cible inconnue>"


def write_display(path):
    """Name shown for a written path: an unresolved target names the folder the entry must cite."""
    name = os.path.basename(path)
    if name == UNKNOWN_TARGET:
        return "<cible inconnue> (nomme le dossier %s dans l'entrée)" % os.path.basename(os.path.dirname(path))
    return name


def executed_calls(entries):
    """In log order: (entry, "bash", command) and (entry, "write", absolute path) for finished calls."""
    import call_outcome
    done = call_outcome.finished_ids(entries)
    bash ={id(entry): command for entry, command in executed_commands(entries)}
    for entry in entries:
        if id(entry) in bash:
            yield entry, "bash", bash[id(entry)]
            import shell_writes  # a write made through the terminal is a write too (2026-12-03)
            for path in shell_writes.terminal_writes(bash[id(entry)], entry.get("cwd", "")):
                yield entry, "write", path
        elif entry.get("event") == "tool_before" and entry.get("tool") in WRITE_TOOLS and entry.get("id") in done:
            cwd = entry.get("cwd", "")
            path = write_path(entry.get("input", ""))
            if counts_as_write(path, cwd):
                yield entry, "write", os.path.normpath(os.path.join(cwd or "", path))


def missing_log(entries, exempt=None, landed=None):
    """Return list of gesture commands still waiting for a log entry.

    For each journal_add call when gestures are pending, calls landed(command, entry, since)
    where since is the ts of the FIRST pending gesture. If landed returns True, the entry
    settles only what it names: the writes it names (entry_scope.settle) and the git gestures
    it names (entry_scope.names_gesture, 2026-12-08); every other gesture stays pending.
    Without landed, nothing is cleared.
    """
    # Build a map from tool_after id to response
    after_responses = {}
    for entry in entries:
        if entry.get("event") == "tool_after" and entry.get("tool") == "Bash":
            after_id = entry.get("id")
            if after_id:
                after_responses[after_id] = entry.get("response", "")

    pending = []  # in log order: ("git", gesture) or ("write", "") for the single write line
    pending_since = None  # ts of the first pending gesture
    write_paths = []
    for entry, kind, command in executed_calls(entries):
        if kind == "write":
            if command not in write_paths:
                write_paths.append(command)
            if not any(item[0] == "write" for item in pending):
                pending.append(("write", ""))
            if pending_since is None:
                pending_since = entry.get("ts")
            continue
        if gesture_in(command) != "" and (exempt is None or exempt(command, entry) is False):
            pending.append(("git", " ".join(command.split())[:120]))
            if pending_since is None:
                pending_since = entry.get("ts")
        if is_log_call(command):
            if pending_since is not None and landed is not None:
                if landed(command, entry, pending_since):
                    import entry_scope  # an entry settles only what it names (2026-12-03, 2026-12-08)
                    write_paths = entry_scope.settle(write_paths, command)
                    pending = [item for item in pending
                               if item[0] == "write"
                               or not entry_scope.names_gesture(item[1], command)]
                    if not write_paths:
                        pending = [item for item in pending if item[0] != "write"]
                    pending_since = pending_since if pending else None
    result = []
    write_line_done = False
    for kind, text in pending:
        if kind == "write":
            if write_paths and not write_line_done:
                names = list(dict.fromkeys(write_display(p) for p in write_paths))
                result.append("write: " + ", ".join(names))
                write_line_done = True
        else:
            result.append(text)
    return result


def executed_writes(entries):
    """Absolute paths of the finished Edit/Write calls that count as gestures."""
    return [path for _, kind, path in executed_calls(entries) if kind == "write"]


def trace_only(files):
    if not files:
        return False
    for item in files:
        normalized = item.replace("\\", "/")
        if normalized != "vault/log.md" and not normalized.endswith("/vault/log.md"):
            return False
    return True


NOTICE = (
    "NAME      r1_rules.py - finds, in a session log, the state-changing shell commands that ran without a vault log entry after them.\n"
    "READS     nothing: pure module; the caller passes the log events and the commands, with shell_quotes.py beside it.\n"
    "WRITES    nothing: missing_log() returns the commands still waiting for a log entry; trace_only() says whether a commit only carries the vault log.\n"
    "EXAMPLE   python3 r1_rules.py --notice\n"
    "PITFALLS  2026-09-06 55 minutes and 5 commits went by without one log entry.\n"
    "          2026-09-19 a grep that named the log tool disarmed the guard: only a real call counts, never a mention.\n"
    "          2026-12-04 a write to a target built from a variable showed only \"<cible inconnue>\": the message now names the folder the entry must cite.\n"
    "          2026-12-04 --vault $PWD/vault stayed text and settled nothing: $PWD now equals the folder the command runs in (the hook cwd, moved by the cd that precede it).\n"
)


def _autotest():
    def before(ident, command):
        return {"ts": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "event": "tool_before", "tool": "Bash", "id": ident, "input": json.dumps({"command": command})}

    def after(ident, response=""):
        entry = {"event": "tool_after", "tool": "Bash", "id": ident}
        if response:
            entry["response"] = response
        return entry

    import datetime

    # the entry names the commit: since 2026-12-08 an entry settles only the gestures it names
    LOG = 'python3 public/bin/journal_add.py --vault /w/vault --title "commit fix" --field Decision=d'
    LOG_SUCCESS = 'APPENDED entry 1 to log.md'
    LOG_FAIL = 'missing page: log.md'
    RUN_GESTURE = [{"event": "prompt"}, before("a1", "git commit -m fix"), after("a1")]
    GESTURE_THEN_LOG = RUN_GESTURE + [before("b2", LOG), after("b2", LOG_SUCCESS)]
    LOG_THEN_GESTURE = [before("b2", LOG), after("b2", LOG_SUCCESS), before("c3", "git push"), after("c3")]
    NOT_RUN = [before("d4", "git push")]
    MENTION = RUN_GESTURE + [before("e5", "grep -n vault public/bin/journal_add.py"), after("e5")]
    GESTURE_THEN_LOG_FAIL = RUN_GESTURE + [before("f6", LOG), after("f6", LOG_FAIL)]

    failures = 0

    # Test 1: gesture_in with basic patterns
    expected1 = ["git commit", "git -C /repo push", "", "", "", ""]
    got1 = [
        gesture_in("git commit -m x"),
        gesture_in("git -C /repo push"),
        gesture_in("git status"),
        gesture_in("cat <<EOF > notes.txt\ngit commit -m x\nEOF"),
        gesture_in('echo "git push" > f'),
        gesture_in("ls # git push"),
    ]
    if got1 == expected1:
        print("PASS 1 gesture_in: expected " + repr(expected1) + " got " + repr(got1))
    else:
        print("FAIL 1 gesture_in: expected " + repr(expected1) + " got " + repr(got1))
        failures += 1

    # Test 2: is_log_call and log_vaults
    expected2 = [True, True, False, False, ["/a/vault", "/b/vault"], [], ["/a/b/vault"]]
    got2 = [
        is_log_call(LOG),
        is_log_call("cd /p && python3 journal_add.py --vault v"),
        is_log_call("grep -n vault public/bin/journal_add.py"),
        is_log_call('python3 -c "import journal_add.py"'),
        log_vaults('python3 journal_add.py --vault "/a/vault" --title t ; python3 journal_add.py --vault /b/vault --title u'),
        log_vaults("sed -n 1p journal_add.py --vault /a/vault"),
        log_vaults("python3 journal_add.py --vault $PWD/vault", "/a/b"),
    ]
    if got2 == expected2:
        print("PASS 2 is_log_call/log_vaults: expected " + repr(expected2) + " got " + repr(got2))
    else:
        print("FAIL 2 is_log_call/log_vaults: expected " + repr(expected2) + " got " + repr(got2))
        failures += 1

    # Test 3: missing_log with basic scenarios (no landed provided = nothing clears)
    # landed function that mimics old behavior: checks APPENDED in response
    def landed_old(command, entry, since):
        after_responses = {}
        for e in entries:
            if e.get("event") == "tool_after" and e.get("tool") == "Bash":
                after_id = e.get("id")
                if after_id:
                    after_responses[after_id] = e.get("response", "")
        entry_id = entry.get("id")
        response = after_responses.get(entry_id, "")
        return bool(landed_in(response))

    # NOT_RUN: a lone call without tool_after is the last call, outcome unknown: counted since 2026-12-03
    expected3 = [["git commit -m fix"], ["git commit -m fix"], ["git push"], ["git push"], ["git commit -m fix"], [], ["git commit -m fix"]]
    got3 = [
        missing_log(RUN_GESTURE),
        missing_log(GESTURE_THEN_LOG),
        missing_log(LOG_THEN_GESTURE),
        missing_log(NOT_RUN),
        missing_log(MENTION),
        missing_log(RUN_GESTURE, exempt=lambda command, entry: True),
        missing_log(GESTURE_THEN_LOG_FAIL),
    ]
    if got3 == expected3:
        print("PASS 3 missing_log: expected " + repr(expected3) + " got " + repr(got3))
    else:
        print("FAIL 3 missing_log: expected " + repr(expected3) + " got " + repr(got3))
        failures += 1

    # Test 4: trace_only and command_repo
    expected4 = [True, True, False, False, False, False, "/w", "/w/sub", "/b"]
    got4 = [
        trace_only(["vault/log.md"]),
        trace_only(["projects/demo/vault/log.md"]),
        trace_only(["vault/log.md", "bin/x.py"]),
        trace_only([]),
        trace_only(["vault/log.md.bak"]),
        trace_only(["myvault/log.md"]),
        command_repo("git commit -m x", "/w"),
        command_repo("cd sub && git commit -m x", "/w"),
        command_repo("cd /a && git -C /b commit -m x", "/w"),
    ]
    if got4 == expected4:
        print("PASS 4 trace_only/command_repo: expected " + repr(expected4) + " got " + repr(got4))
    else:
        print("FAIL 4 trace_only/command_repo: expected " + repr(expected4) + " got " + repr(got4))
        failures += 1

    # Test 5: subprocess notice/bogus
    proc_notice = subprocess.run(
        [sys.executable, __file__, "--notice"],
        capture_output=True, text=True
    )
    proc_bogus = subprocess.run(
        [sys.executable, __file__, "--bogus"],
        capture_output=True, text=True
    )
    expected5 = True
    if proc_notice.returncode != 0:
        expected5 = False
    if not proc_notice.stdout.startswith("NAME      r1_rules.py"):
        expected5 = False
    if proc_bogus.returncode != 2:
        expected5 = False
    if "usage: r1_rules.py" not in proc_bogus.stdout:
        expected5 = False
    if expected5:
        print("PASS 5 subprocess: expected True got True")
    else:
        print("FAIL 5 subprocess: expected True got False notice_rc=" + str(proc_notice.returncode) + " bogus_rc=" + str(proc_bogus.returncode))
        failures += 1

    # Test 6: landed_in and title_of
    expected6 = ["log.md", "", "my title", ""]
    got6 = [
        landed_in('APPENDED entry 1 to log.md'),
        landed_in('missing page: log.md'),
        title_of('python3 journal_add.py --title "my title" --field x=y'),
        title_of('python3 journal_add.py --field x=y'),
    ]
    if got6 == expected6:
        print("PASS 6 landed_in/title_of: expected " + repr(expected6) + " got " + repr(got6))
    else:
        print("FAIL 6 landed_in/title_of: expected " + repr(expected6) + " got " + repr(got6))
        failures += 1

    # Test 7: missing_log with explicit landed functions (true/false)
    def landed_true(command, entry, since):
        return True
    def landed_false(command, entry, since):
        return False

    RUN_GESTURE_7 = [{"event": "prompt"}, before("g1", "git commit -m fix"), after("g1")]
    GESTURE_THEN_LOG_7 = RUN_GESTURE_7 + [before("g2", LOG), after("g2", LOG_SUCCESS)]
    expected7 = [["git commit -m fix"], []]
    got7 = [
        missing_log(RUN_GESTURE_7, landed=landed_true),
        missing_log(GESTURE_THEN_LOG_7, landed=landed_true),
    ]
    if got7 == expected7:
        print("PASS 7 missing_log landed=true: expected " + repr(expected7) + " got " + repr(got7))
    else:
        print("FAIL 7 missing_log landed=true: expected " + repr(expected7) + " got " + repr(got7))
        failures += 1

    expected7b = [["git commit -m fix"], ["git commit -m fix"]]
    got7b = [
        missing_log(RUN_GESTURE_7, landed=landed_false),
        missing_log(GESTURE_THEN_LOG_7, landed=landed_false),
    ]
    if got7b == expected7b:
        print("PASS 7b missing_log landed=false: expected " + repr(expected7b) + " got " + repr(got7b))
    else:
        print("FAIL 7b missing_log landed=false: expected " + repr(expected7b) + " got " + repr(got7b))
        failures += 1

    # Test 8: git global options in gestures
    # gesture_in returns only the matched gesture portion, not the full command
    expected8 = [
        "git -c commit.gpgsign=false commit",
        "git --no-pager commit",
        "git -C a -C b commit",
        "",
    ]
    got8 = [
        gesture_in("git -c commit.gpgsign=false commit -m x"),
        gesture_in("git --no-pager commit -m x"),
        gesture_in("git -C a -C b commit -m x"),
        gesture_in("git -c k=v status"),
    ]
    if got8 == expected8:
        print("PASS 8 gesture_in git globals: expected " + repr(expected8) + " got " + repr(got8))
    else:
        print("FAIL 8 gesture_in git globals: expected " + repr(expected8) + " got " + repr(got8))
        failures += 1

    return 0 if failures == 0 else 1


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--notice":
        sys.stdout.write(NOTICE)
        sys.exit(0)
    elif len(sys.argv) > 1 and sys.argv[1] == "--autotest":
        sys.exit(_autotest())
    else:
        sys.stdout.write("usage: r1_rules.py --notice | --autotest\n")
        sys.exit(2)


if __name__ == "__main__":
    import exit_log
    exit_log.run(main, "r1_rules", sys.argv[1:])