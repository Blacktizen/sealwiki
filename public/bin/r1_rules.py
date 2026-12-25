import os
import sys
import re
import json
import shlex
import datetime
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
# 2026-12-09 (0.4.8 lot 32): a journal call may carry env assignments before python3
# (X=1, PYTHONPYCACHEPREFIX=$(mktemp -d)) and options after it (-I, -u, -B).
# 2026-12-10 (lot 42): a journal call run by a for loop ("for V in a b; do python3 .../journal_add.py
# --vault $V ...; done") is a journal call too: a command whose writing parts are all journal calls
# is never a gesture; another write beside it (sed -i, rm, git commit) stays one.
LOG_CALL = re.compile(r"(?:^|[;&|\n(]\s*|\bdo\s+)(?:[A-Za-z_][A-Za-z0-9_]*=(?:\$\([^()]*\)|\S+)\s+)*(?:\S*/)?python3?(?:\s+-\S+)*\s+\S*(?:journal_add|journal-ajout)\.py(?:\s|$)")
# 2026-12-24: one shell word, quoted parts included. A folder with a space ('/x/summer fair/vault') was cut
# at the space: no entry of that project ever settled anything, and the assistant wrote it again and again.
VAULT_ARG = re.compile(r"""--vault(?:(?:\s|\\\n)+|=)((?:"(?:[^"\\]|\\.)*"|'[^']*'|\\.|[^\s"'\\;&|])+)""")
QUOTED_ASSIGN = re.compile(r"""(?:^|[\s;&|(])([A-Za-z_][A-Za-z0-9_]*)=("[^"`]*"|'[^']*')(?=\s|;|&|\||$)""")
TILDE_ASSIGN = re.compile(r"""(?:^|[\s;&|(])([A-Za-z_][A-Za-z0-9_]*)=((?:~|\$HOME|\$\{HOME\})/[^\s;&|"'$`\\]*)(?=\s|;|&|\||$)""")
VAR_USE = re.compile(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))")
PWD_USE = re.compile(r"\$\{PWD\}|\$PWD(?![A-Za-z0-9_])")
CD_ARG = re.compile(r"(?:^|[;&|\n(]\s*|\b(?:do|then)\s+)\(?\s*cd\s+(\"[^\"]*\"|'[^']*'|(?:\\.|[^\s\\;&|)])+)")
GIT_DIR_ARG = re.compile(r"\bgit\s+-C\s+(\"[^\"]*\"|'[^']*'|\S+)")

APPENDED = re.compile(r"APPENDED entry \d+ to ([^\s\\\"]+)")

TITLE_ARG = re.compile(r"--(?:title|titre)(?:(?:\s|\\\n)+|=)")


def project_root(folder):
    """First ancestor folder (or the folder itself) holding a vault/ subfolder, or SCHEMA.md + log.md (then its parent). "" if none."""
    import vault_locate
    return vault_locate.resolve(folder)[0]


def has_vault(folder):
    return project_root(folder) != ""


def effective_command(command):
    text = shell_quotes.extract_heredocs(command)[0]
    return shell_quotes.strip_comments(shell_quotes.mask_quotes(text))


WRAP_SHELLS = ("sh", "bash", "zsh")
SHELL_SEPARATORS = ("|", ";", "&&", "||", "&")


def wrapped_payloads(command):
    """Text a wrapper hides from the command itself: the argument of each sh -c, bash -c,
    zsh -c or eval, outer quotes dropped, and the text of an echo piped into sh or bash.
    [] when shlex cannot read the command; never raises."""
    if not isinstance(command, str) or not command:
        return []
    try:
        tokens = shlex.split(command)
    except ValueError:
        return []
    payloads = []
    for i, token in enumerate(tokens):
        name = token.rsplit("/", 1)[-1]
        if name in WRAP_SHELLS and i + 2 < len(tokens) and tokens[i + 1] == "-c":
            payloads.append(tokens[i + 2])
        elif name == "eval" and i + 1 < len(tokens):
            payloads.append(tokens[i + 1])
    for i, token in enumerate(tokens):
        # echo <text> | sh : the shell runs the text the echo carries
        if token != "|" or i + 1 >= len(tokens) or tokens[i + 1].rsplit("/", 1)[-1] not in WRAP_SHELLS:
            continue
        start = i - 1
        while start >= 0 and tokens[start] not in SHELL_SEPARATORS:
            start -= 1
        segment = tokens[start + 1:i]
        if len(segment) > 1 and segment[0].rsplit("/", 1)[-1] == "echo":
            payloads.append(" ".join(segment[1:]))
    return payloads


def _tag_lists_only(match, effective):
    """True when a "git tag" match only lists tags: nothing follows it but listing options
    (-l, --list, -n, --sort, --contains) or tag-name patterns, up to the next | ; & or newline.
    git tag v1, git tag -a v1 -m x and git tag -d v1 are not listings (2026-12-09, 0.4.8 lot 28)."""
    region = re.split(r"[|;&\n]", effective[match.end():], 1)[0]
    try:
        tokens = shlex.split(region)
    except ValueError:
        return False
    listing = False
    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token in ("-l", "--list"):
            listing = True
            i += 1
        elif token == "-n" and i + 1 < len(tokens) and tokens[i + 1].lstrip("-").isdigit():
            i += 2
        elif token.startswith("-n") and len(token) > 2 and token[2:].lstrip("-").isdigit():
            i += 1
        elif token.startswith("--sort="):
            i += 1
        elif token == "--sort":
            i += 2
        elif token in ("--contains", "--no-contains"):
            i += 2
        elif listing and not token.startswith("-"):
            i += 1  # git tag -l "v1*": a pattern to list, not a tag made
        else:
            return False
    return True


def _gesture_found(command, depth=3):
    """(gesture, source): the gesture a command really runs and the raw text it was found in
    -- the command itself or a wrapped payload. None when there is no gesture."""
    if not isinstance(command, str) or not command:
        return None
    effective = effective_command(command)
    for pattern in GESTURES:
        for match in re.finditer(pattern, effective):
            if match.group(0).endswith("tag") and _tag_lists_only(match, effective):
                continue  # 2026-12-09 (0.4.8 lot 28): git tag with no tag name lists tags
            return match.group(0), command
    if depth <= 0:
        return None
    for payload in wrapped_payloads(command):
        found = _gesture_found(payload, depth - 1)
        if found:
            return found
    return None


def gesture_in(command, depth=3):
    """The gesture a command really runs, "" if none. A gesture hidden in the quoted text of
    sh -c, bash -c, zsh -c, eval or an echo piped into sh is read in the wrapped text
    (2026-12-08), three wrappings deep at most."""
    found = _gesture_found(command, depth)
    return found[0] if found else ""


def gesture_full(command):
    """(2026-12-10, lot 42) The COMPLETE text a pending gesture is named by: gesture_text
    without the 120-character cut. The settling reads the whole command: distinctive words
    taken from a text cut mid-word ("bench/memory_b") could never be named by any entry, and
    a long command stayed owed although an entry named it. The pending list and manques.jsonl
    carry this text; display keeps the 120-character cut (gesture_text, display_geste)."""
    if not isinstance(command, str) or not command:
        return ""
    tail = command
    found = _gesture_found(command)
    if found:
        gesture, source = found
        idx = source.find(gesture)
        if idx >= 0:
            tail = source[idx:]
    return " ".join(tail.split())


def display_geste(text):
    """(2026-12-10, lot 42) The display form of a pending gesture: stored and settled in
    full, shown cut at 120 characters; a write line keeps its whole list of files."""
    if not isinstance(text, str):
        return text
    return text if text.startswith("write: ") else text[:120]


QUOTED_SCRIPT = re.compile(r"""\s(["'])([^"'\n]*(?:journal_add|journal-ajout)\.py)\1(?=\s)""")


def is_log_call(command):
    # 2026-12-10 (lot 44): the variables assigned in the same command are replaced by their
    # value before the call is judged: "J=.../journal_add.py; python3 $J --vault v" is the
    # journal call it really runs. A name not assigned in the command stays as it was.
    # 2026-12-11 (lot 45): a COMPUTED value counts too: "B=$(echo .../public/bin/journal_add.py);
    # python3 "$B" --vault v" is the journal call it really runs (safe_vars.resolve_scripts).
    import safe_vars
    command = safe_vars.resolve_scripts(safe_vars.resolve(command))
    # python3 "$J" with J=.../journal_add.py: the quoted path of the script is that script (2026-12-24, 0.5.9)
    command = QUOTED_SCRIPT.sub(lambda m: " " + re.sub(r"\s", "_", m.group(2)), command)
    return bool(LOG_CALL.search(effective_command(command)))


# 2026-12-09 (0.4.8 lot 20): the closing command never counts as a gesture, whatever folder it was
# launched from. close --seal run from a copy of the plugin under another folder counted itself as a
# gesture without entry (its own tool_after line does not exist yet while it runs), which made the
# seal impossible.
CLOSE_SCRIPTS = ("sealwiki.py", "verrou.py")
PYTHON_RUNNERS = ("python", "python3")
ASSIGN_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")


def _close_segment(text):
    """True when a segment of text runs a CLOSE_SCRIPT as its EXECUTABLE -- the first word, or the
    first word after python, python3 or a path ending in python/python3 -- followed by close.
    2026-12-09 (0.4.8 lot 34): NAME=value assignments in front of the runner and python options
    (-I, -u, -B) after it are skipped: "PYTHONPYCACHEPREFIX=$(mktemp -d) python3 -I sealwiki.py
    close" is the closing too. shlex splits an unquoted $( ... ) value into several words: the
    assignment skip continues until the parentheses balance. Text where the closing is only the
    argument of another command ("echo python3 -I sealwiki.py close") stays what it was."""
    try:
        import shell_split
        pieces = shell_split.split_segments(text)
    except Exception:
        pieces = [text]
    for piece in pieces:
        try:
            words = shlex.split(piece)
        except ValueError:
            continue
        k = 0
        while k < len(words) and ASSIGN_WORD.match(words[k]):
            depth = words[k].count("(") - words[k].count(")")
            k += 1
            while k < len(words) and depth > 0:
                depth += words[k].count("(") - words[k].count(")")
                k += 1
        if k < len(words) and words[k].rsplit("/", 1)[-1] in PYTHON_RUNNERS:
            k += 1
            while k < len(words) and words[k].startswith("-"):
                k += 1
        if (k + 1 < len(words) and words[k].rsplit("/", 1)[-1] in CLOSE_SCRIPTS
                and words[k + 1] == "close"):
            return True
    return False


def is_close_command(command, depth=3):
    """True when the command runs an executable named sealwiki.py followed by close, or verrou.py
    followed by close -- the closing itself, never a gesture.
    2026-12-09 (0.4.8 lot 22): the script must be the EXECUTABLE of the segment -- the first word,
    or the first word after python, python3 or a path ending in python/python3. "git commit -m
    sealwiki.py close" names the script inside a commit message: the executable is git, the command
    is a gesture. The text wrapped in bash -c, sh -c, zsh -c or eval is judged like a direct
    command, recursively, as for the gestures."""
    if not isinstance(command, str) or not command.strip():
        return False
    # 2026-12-10 (lot 44): "S=.../sealwiki.py; python3 $S close --check" is the closing too --
    # the variables assigned in the same command are replaced by their value before the segment
    # is judged (safe_vars.resolve). A name not assigned in the command stays as it was.
    # 2026-12-11 (lot 45): a COMPUTED value counts too: "S=$(ls .../sealwiki.py ...); python3
    # \"$S\" close --check | tail -15; git status --short" is the closing it really runs
    # (safe_vars.resolve_scripts); the rest of the command is a read.
    import safe_vars
    command = safe_vars.resolve_scripts(safe_vars.resolve(command))
    if _close_segment(command):
        return True
    if depth <= 0:
        return False
    for payload in wrapped_payloads(command):
        if is_close_command(payload, depth - 1):
            return True
    return False


def strip_outer_quotes(value):
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        return value[1:-1]
    return value


def shell_word(text, i=0):
    """(value, end) of the shell word starting at i: 'a'\\''b', "say \\"hi\\"", $'x', 'a '"b" are one word each
    (2026-12-24, 0.5.9: a title written that way was cut at its first quote, and its entry settled nothing)."""
    out, n = [], len(text)
    while i < n:
        c = text[i]
        if c.isspace() or c in ";&|)":
            break
        if c == "'" or text.startswith("$'", i):
            ansi = c == "$"
            i += 2 if ansi else 1
            while i < n and text[i] != "'":
                if ansi and text[i] == "\\" and i + 1 < n:
                    i += 1
                    out.append({"n": "\n", "t": "\t"}.get(text[i], text[i]))
                else:
                    out.append(text[i])
                i += 1
            i += 1
        elif c == '"':
            i += 1
            depth = 0
            while i < n and (text[i] != '"' or depth):
                if text[i] == "\\" and i + 1 < n:
                    out.append(text[i + 1] if text[i + 1] in '$`"\\' else text[i:i + 2])
                    i += 2
                    continue
                if text.startswith("$(", i):
                    depth += 1
                elif text[i] == ")" and depth:
                    depth -= 1
                out.append(text[i])
                i += 1
            i += 1
        elif c == "\\" and i + 1 < n:
            out.append(text[i + 1])
            i += 2
        else:
            out.append(c)
            i += 1
    return "".join(out), i


def title_of(command):
    """Return the --title value from a journal_add command, or empty string."""
    match = TITLE_ARG.search(command)
    return shell_word(command, match.end())[0] if match else ""


FIELD_ARG = re.compile(r"--(?:field|champ)(?:(?:\s|\\\n)+|=)")


def entry_text(command):
    """What a journal_add call actually writes as an entry: its title and its field values.
    An entry settles only what THIS text names: when a journal call sits in a longer command,
    the other pieces of that command are not named by the entry (2026-12-08)."""
    if not isinstance(command, str):
        return ""
    return " ".join(p for p in [title_of(command)] + [shell_word(command, m.end())[0] for m in FIELD_ARG.finditer(command)] if p)


def entry_named(entry, command):
    """What the entry of a journal call actually names (2026-12-09, 0.4.8 lot 24).

    When the end-of-turn guard wrote the entry itself, it recorded the entry on the session log
    line with its own title and field values (entry_title, entry_fields): those are what the
    entry names -- the command string is only a rendering of them. For an MCP journal_add call
    the text is what mcp_entry reads out of the call's JSON input (2026-12-09, lot 31): the
    shell rendering mcp_log_command writes an apostrophe as '\"'\"' and the command readers
    cut it at the first apostrophe. For every other journal call the text stays what entry_text
    reads out of the command (title and field values). Never an exception."""
    mcp = mcp_entry(entry)
    if mcp is not None:
        parts = [mcp[0]]
        for _key, value in mcp[1]:
            if value.strip():
                parts.append(value)
        return " ".join(parts)
    if isinstance(entry, dict):
        title = entry.get("entry_title")
        fields = entry.get("entry_fields")
        if isinstance(title, str) and title.strip() and isinstance(fields, list):
            parts = [title]
            for field in fields:
                if isinstance(field, (list, tuple)) and len(field) == 2 and str(field[1]).strip():
                    parts.append(str(field[1]))
            return " ".join(parts)
    text = entry_text(command)
    if isinstance(entry, dict) and ("$" in text or "`" in text):
        text += " " + written_text(entry, command)
    return text


def title_fits(asked, written):
    """True when a title of log.md is the one the command gave; "$H" and "$(...)" stand for whatever the shell put
    there (2026-12-24, 0.5.9: an entry titled "commit $H" was never found again)."""
    if asked == written:
        return True
    parts = re.split(r"\$\([^)]*\)|`[^`]*`|\$\{[^}]*\}|\$\w+", asked)
    return len(parts) > 1 and any(p.strip() for p in parts) and bool(re.fullmatch(".*".join(re.escape(p) for p in parts), written))


def written_text(entry, command):
    """What log.md really holds for a journal call whose text the shell expanded, "" when not found.

    2026-12-16 (lot 58): an entry given as --field "Decision=$(cat note.txt)" named every file in
    log.md, but the command only showed "$(cat note.txt)": the same gestures were asked again at
    every turn. Read by its title, in the vaults the call names, dated within 10 minutes of it."""
    try:
        import chain_rules
        start = datetime.datetime.fromisoformat(entry["ts"])
        start = (start.astimezone() if start.tzinfo else start).replace(second=0, microsecond=0, tzinfo=None)
        title, found = title_of(command), []
        for vault in log_vaults(command, entry.get("cwd", "")):
            with open(os.path.join(entry.get("cwd", ""), vault, "log.md"), encoding="utf-8") as handle:
                sealed = chain_rules.entries(handle.read())
            import note_keep
            known = note_keep.instants(os.path.join(entry.get("cwd", ""), vault))
            for item in sealed:
                head = re.match(r"## \[(\d{4}-\d\d-\d\d \d\d:\d\d)\] (.*)\n", item["body"])
                if head and item["hash"] and title_fits(title, head.group(2)):
                    late = note_keep.minute(item["body"], known, datetime.datetime.fromisoformat(head.group(1))) - start
                    if datetime.timedelta(0) <= late <= datetime.timedelta(minutes=10):
                        found.append(item["body"])
        return " ".join(found)
    except Exception:
        return ""


def log_vaults(command, cwd=""):
    if not is_log_call(command):
        return []
    import safe_vars
    # --vault $V with V=... earlier in the same command (03/12)
    command = safe_vars.resolve(command)
    # $PWD and ${PWD} equal the folder the command runs in: the hook cwd,
    # moved by the cd that precede it in the same command (04/12)
    here = command_repo(command, cwd) if cwd else ""
    # P="/x/summer fair" then --vault "$P/vault": a quoted value may hold a space (2026-12-24). Trusting it is
    # safe: an entry counts only if log.md of that vault really holds it.
    # ~ and $HOME are the user's folder (2026-12-24, 0.5.8): "--vault ~/p/vault" was looked for in a folder named
    # "~", so an entry really written settled nothing.
    known = {"HOME": os.path.expanduser("~")}
    for match in QUOTED_ASSIGN.finditer(command):
        known[match.group(1)] = strip_outer_quotes(match.group(2))
    for match in TILDE_ASSIGN.finditer(command):
        known.setdefault(match.group(1), match.group(2))

    def expand(value):
        for _turn in range(3):
            if here:
                value = PWD_USE.sub(lambda match: here, value)
            value = VAR_USE.sub(lambda match: known.get(match.group(1) or match.group(2), match.group(0)), value)
        return value

    result = []
    for match in VAULT_ARG.finditer(command):
        value = match.group(1)
        try:
            value = "".join(shlex.split(value))
        except ValueError:
            value = strip_outer_quotes(value)
        value = expand(value)
        if not value or value.startswith("--"):
            continue
        value = os.path.expanduser(value)
        if os.path.isabs(cwd or "") and not os.path.isabs(value):
            # "cd ../beta && journal_add --vault vault": from the folder the command has moved to (2026-12-24, 0.5.9)
            place = cwd
            for moved in CD_ARG.finditer(command[:match.start()]):
                place = os.path.join(place, os.path.expanduser(strip_outer_quotes(moved.group(1)).replace("\\ ", " ")))
            # "(cd web && ls) && ...", "cd -", cd "$(git rev-parse ...)": when that folder holds no such memory, the one
            # the command started in, then the root of its project
            import vault_locate
            tried = [os.path.join(p, value) for p in (place, cwd, vault_locate.resolve(cwd)[0]) if p]
            value = next((p for p in tried if os.path.isfile(os.path.join(p, "log.md"))), tried[0])
        value = os.path.normpath(value)
        if value not in result:
            result.append(value)
    return result


def command_repo(command, cwd):
    git_dirs = [strip_outer_quotes(match.group(1)) for match in GIT_DIR_ARG.finditer(command)]
    cds = [strip_outer_quotes(match.group(1)).replace("\\ ", " ") for match in CD_ARG.finditer(command)]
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


def mcp_entry(entry):
    """The entry an MCP journal_add call carries, read from its JSON input (2026-12-09, lot 31).

    For a tool_before line of the sealwiki MCP journal_add tool (the same filter as
    mcp_log_command): (title, [(key, value), ...]) -- title the string, fields the list of
    key/value pairs as text, in order. None for every other line. The shell rendering
    mcp_log_command builds writes an apostrophe as '\"'\"' and TITLE_ARG/FIELD_ARG then cut
    the value at its first apostrophe: the JSON input is what the entry really is.
    Never an exception."""
    if not isinstance(entry, dict):
        return None
    tool = str(entry.get("tool", ""))
    if entry.get("event") != "tool_before" or "sealwiki" not in tool or not tool.endswith("__journal_add"):
        return None
    try:
        args = json.loads(entry.get("input", ""))
    except (json.JSONDecodeError, TypeError, ValueError):
        return None
    if not isinstance(args, dict) or not isinstance(args.get("vault"), str) or not isinstance(args.get("title"), str):
        return None
    fields = []
    raw = args.get("fields")
    if isinstance(raw, dict):
        for key, value in raw.items():
            fields.append((str(key), str(value)))
    return (args["title"], fields)


APPENDED_N = re.compile(r"APPENDED entry (\d+) to ")


def _minutes(entry):
    return _event_minute(entry.get("ts"))


def written_entries(entry, after, logs):
    """The journal_add calls, written plainly, of the entries a Bash call really added to a memory (2026-12-24, 0.5.9).
    A shell function, a loop or a script hides them from any reading of the command: the log itself says what was
    written. An entry counts when the call answered its number and the log holds it at the minutes of the call."""
    import shlex
    import chain_rules
    import vault_locate
    numbers = [int(n) for n in APPENDED_N.findall(str(after.get("response")))]
    start, end = _minutes(entry), _minutes(after)
    if not numbers or start is None or end is None:
        return []
    vaults = [vault_locate.resolve(entry.get("cwd") or "")[1]]
    try:
        import personal
        import projets_connus
        vaults += [p.get("vault") for p in projets_connus.known()] + [personal.vault()]
    except Exception:
        pass
    out = []
    for vault in dict.fromkeys(os.path.realpath(v) for v in vaults if v):
        if vault not in logs:
            try:
                with open(os.path.join(vault, "log.md"), "r", encoding="utf-8") as handle:
                    text = handle.read()
                found = chain_rules.entries(text)
                logs[vault] = (found, len(found) - chain_rules.verify(text)[1])
            except (OSError, UnicodeDecodeError):
                logs[vault] = ([], 0)
        found, shift = logs[vault]
        import note_keep
        for number in numbers:
            place = number + shift  # journal_add answers the number of entries before this one
            lines = found[place]["body"].split("\n") if 0 <= place < len(found) else [""]
            head = re.match(r"^## \[(\d{4}-\d\d-\d\d \d\d:\d\d)\] (.+)$", lines[0])
            if head and start <= note_keep.minute(found[place]["body"], note_keep.instants(vault), datetime.datetime.strptime(head.group(1), "%Y-%m-%d %H:%M")) <= end:
                fields = [line.replace(": ", "=", 1) for line in lines[1:] if re.match(r"^\S[^:]*: ", line)]
                out.append(shlex.join(["python3", "journal_add.py", "--vault", vault, "--title", head.group(2)]
                                      + [part for field in fields for part in ("--field", field)]))
    return out


def executed_commands(entries):
    import call_outcome
    done = call_outcome.finished_ids(entries)
    result, logs = [], {}
    answered = {e.get("id"): e for e in entries if e.get("event") == "tool_after" and "APPENDED entry" in str(e.get("response"))}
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
            after = answered.get(entry.get("id"))
            if after is not None and (not is_log_call(command) or "$" in entry_text(command)):
                command = "\n".join(written_entries(entry, after, logs) + [command])  # first: its title is the real one
            result.append((entry, command))
    return result


WRITE_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
PATH_RE = re.compile(r'"(file_path|notebook_path)"\s*:\s*"((?:[^"\\]|\\.)*)"')

MCP_WRITE_WORDS = ("write", "edit", "create", "delete", "remove", "move", "rename", "push",
                   "commit", "merge", "update", "upload", "publish", "apply", "insert", "patch",
                   "execute", "exec", "send", "post", "put", "set", "add", "append", "save",
                   "submit", "drop", "deploy", "trigger", "archive", "run", "import", "reply",
                   "comment", "share", "schedule")

# An action whose name starts with one of these words only reads: it is not a gesture even
# when a write word sits inside it ("get_settings", "list_runs") (2026-12-08, 0.4.2 lot 4).
MCP_READ_PREFIXES = ("get", "list", "read", "search", "find", "fetch", "query", "describe",
                     "show", "view")

# 2026-12-08 lot 13: a mutating verb is read as a WHOLE WORD of the action name -- words are
# cut on "_", "-" and a case change -- never as a substring: "compute_stats" holds "put"
# inside "compute" and is not a gesture.
MCP_WORD_RE = re.compile(r"[A-Z]+(?![a-z])|[A-Z][a-z0-9]*|[a-z0-9]+")

# A SQL call that only reads is not a gesture (2026-12-08, lot 13). The statement is judged
# after quoted text and comments are removed: its first word must be a read head and no whole
# word of it may be a SQL write verb.
SQL_READ_HEADS = ("select", "with", "explain", "show", "values", "describe", "desc")
SQL_WRITE_WORDS = ("insert", "update", "delete", "drop", "create", "alter", "truncate",
                   "merge", "upsert", "grant", "revoke", "replace", "vacuum", "refresh",
                   "copy", "call", "execute", "exec", "commit", "rollback", "savepoint",
                   "begin", "set", "lock", "into", "load", "restore", "attach", "detach")
# The action words that mean "run this SQL": only such a call is judged by its statement.
SQL_EXEC_WORDS = ("sql", "query", "statement", "execute", "exec", "run")


# 2026-12-08 lot 10 : the query of an MCP call is its target too — two execute_sql calls
# with two different queries are two gestures, each settled by its own arguments.
MCP_TARGET_KEYS = ("path", "file_path", "file", "name", "id", "query")


def mcp_target(entry):
    """Target an MCP call names: the value of its path/file_path/file/name/id/query key,
    the basename for a path. "" when the entry has none or is not a dict."""
    if not isinstance(entry, dict):
        return ""
    try:
        payload = json.loads(entry.get("input", ""))
    except (json.JSONDecodeError, TypeError):
        return ""
    if not isinstance(payload, dict):
        return ""
    for key in MCP_TARGET_KEYS:
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            value = value.strip()
            if "/" in value or "\\" in value:
                value = os.path.basename(value.rstrip("/\\"))
            if value:
                return value
    return ""


def _mcp_action_words(tool):
    """(server, action, whole lowercased words of the action) for a tool named
    mcp__<server>__<action>; None for a name that is not an MCP tool, is a sealwiki tool, or
    belongs to one of the app's own servers (2026-12-08)."""
    if not isinstance(tool, str) or not tool.startswith("mcp__") or "sealwiki" in tool:
        return None
    rest = tool[len("mcp__"):]
    if "__" not in rest:
        return None
    server = rest[:rest.rindex("__")]
    action = rest[rest.rindex("__") + 2:]
    if not server or not action:
        return None
    if server.startswith("ccd_") or server.startswith("Claude_"):
        # the app's own tools (turn, plan, browser UI) are not writes (2026-12-08)
        return None
    return server, action, [w.lower() for w in MCP_WORD_RE.findall(action)]


def sql_read_only(text):
    """True when a SQL statement only reads (2026-12-08, lot 13): after quoted text and
    comments are removed, its first word is a read head (select, with...select, explain,
    show, values, describe) and no whole word of it is a SQL write verb."""
    if not isinstance(text, str) or not text.strip():
        return False
    cleaned = re.sub(r"'(?:[^']|'')*'", " ", text)
    cleaned = re.sub(r'"(?:[^"]|"")*"', " ", cleaned)
    cleaned = re.sub(r"`[^`]*`", " ", cleaned)
    cleaned = re.sub(r"/\*.*?\*/", " ", cleaned, flags=re.S)
    cleaned = re.sub(r"--[^\n]*", " ", cleaned)
    words = re.findall(r"[a-z_]+", cleaned.lower())
    if not words or words[0] not in SQL_READ_HEADS:
        return False
    return not any(word in SQL_WRITE_WORDS for word in words)


def mcp_read_only(entry):
    """True when an MCP call's payload names a SQL statement that only reads: the value of its
    query/sql/statement key is read-only SQL (2026-12-08, lot 13)."""
    if not isinstance(entry, dict):
        return False
    try:
        payload = json.loads(entry.get("input", ""))
    except (json.JSONDecodeError, TypeError):
        return False
    if not isinstance(payload, dict):
        return False
    for key in ("query", "sql", "statement"):
        value = payload.get(key)
        if isinstance(value, str) and sql_read_only(value):
            return True
    return False


def mcp_read_only_call(entry):
    """True when a finished MCP call only reads: its action name is a SQL executor (one whole
    word is sql, query, statement, execute, exec or run) and its payload is a read-only SQL
    statement (2026-12-08, lot 13). Such a call is not a gesture."""
    if not isinstance(entry, dict):
        return False
    parts = _mcp_action_words(str(entry.get("tool", "")))
    if parts is None:
        return False
    if not any(word in SQL_EXEC_WORDS for word in parts[2]):
        return False
    return mcp_read_only(entry)


def mcp_gesture(tool, entry=None):
    """Gesture text of an MCP call that writes: "<server> <action>" read out of
    mcp__<server>__<action> (e.g. "filesystem write_file"). "" for a tool that only reads,
    for a sealwiki tool (its journal_add settles itself), and for a name that is not MCP.
    With `entry`, the call's target joins the text ("filesystem write_file two.txt",
    2026-12-08 lot 1): two write_file calls on different files are two gestures.
    A mutating verb counts as a whole word of the action name -- cut on "_", "-" and a case
    change -- never as a substring: "compute_stats" holds "put" inside "compute" and is not a
    gesture (2026-12-08, lot 13). An action whose first whole word only reads ("get_settings",
    "list_runs") is not a gesture either (2026-12-08, 0.4.2 lot 4), and neither is a SQL call
    whose statement only reads (2026-12-08, lot 13)."""
    parts = _mcp_action_words(tool)
    if parts is None:
        return ""
    server, action, words = parts
    if words and words[0] in MCP_READ_PREFIXES:
        # an action whose first whole word only reads is not a gesture (2026-12-08, lot 4)
        return ""
    if not any(word in MCP_WRITE_WORDS for word in words):
        # no whole word of the action is a mutating verb: not a gesture (2026-12-08, lot 13)
        return ""
    if entry is not None and mcp_read_only_call(entry):
        # a SQL call whose statement only reads is not a gesture (2026-12-08, lot 13)
        return ""
    gesture = server + " " + action
    target = mcp_target(entry) if entry is not None else ""
    if target:
        gesture += " " + target
    return gesture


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
    if os.path.basename(full) in ("overview.md", "todo.md") and os.path.isfile(full) and os.path.getsize(full):
        # 2026-12-24 (0.5.9): these two pages ARE the memory; an entry saying they were written adds nothing to it
        import vault_locate
        vault = vault_locate.resolve(os.path.dirname(full))[1]
        if vault and os.path.realpath(os.path.dirname(full)) == os.path.realpath(vault):
            return False
    return has_vault(os.path.dirname(full))


UNKNOWN_TARGET = "<cible inconnue>"


def write_display(path):
    """Name shown for a written path: an unresolved target names the folder the entry must cite."""
    name = os.path.basename(path)
    if name == UNKNOWN_TARGET:
        return "<cible inconnue> (nomme le dossier %s dans l'entrée)" % os.path.basename(os.path.dirname(path))
    return name


BULK = 20  # as many files left under one folder BY COMMANDS are one gesture: node_modules, venv, a generated site
INSTALLED = ("node_modules", "venv", ".venv", "site-packages", "__pycache__", "bower_components")


def bulk_folders(paths):
    """{folder: [files under it]} for every folder of a project that holds at least BULK of these paths."""
    import vault_locate
    held, roots = {}, {}
    for path in paths:
        folder = os.path.dirname(path)
        if folder not in roots:
            roots[folder] = os.path.realpath(vault_locate.resolve(folder)[0] or os.sep)
        root, real = roots[folder], os.path.realpath(folder)
        while root != os.sep and real != root and real.startswith(root + os.sep):
            held.setdefault((root, real), []).append(path)
            real = os.path.dirname(real)
    return {(root, f): p for (root, f), p in held.items() if len(p) >= BULK}


def settle_bulk(paths, made, named):
    """Files that commands made by the dozen in one folder are settled by the name of that folder, written "folder/"
    (2026-12-24, 0.5.9: sixty files in venv/ had to be named one by one). Naming one of its files, or saying the word
    in a sentence, settles nothing else; a file written by hand is always named itself."""
    every, made = made, [p for p in paths if p in made]
    if len(made) < BULK or not isinstance(named, str):
        return paths
    import entry_scope
    if entry_scope.is_requests_entry(named):
        return paths
    gone, big = set(), bulk_folders(made)
    others = {f for _r, f in big}  # and every folder of the other files: a small api/dist counts too
    for folder in {os.path.realpath(os.path.dirname(path)) for path in every}:
        while folder not in others and len(folder) > 1:
            others.add(folder)
            folder = os.path.dirname(folder)
    for (root, folder), files in big.items():
        name, parts, size = os.path.basename(folder), folder.split(os.sep), 1
        # web/dist and api/dist: "dist/" says neither, the path that tells them apart is asked for
        while name not in INSTALLED and size < len(parts) and any(
                f != folder and f.startswith(root + os.sep) and f.split(os.sep)[-size:] == parts[-size:] for f in others):
            size += 1
        name = "/".join(parts[-size:])
        after = r"(?![A-Za-z0-9_/-]|\.\w)|" if name in INSTALLED else ""
        # the path from the project, as the message shows it, always counts: "dist/" beside "web/dist/"
        shown = r"(?<![A-Za-z0-9_./-])(?:\./)?" + re.escape(os.path.relpath(folder, root))
        if re.search("(?:(?<![A-Za-z0-9_.-])" + re.escape(name) + "|" + shown + ")(?:" + after + r"/(?![\w.*-]))", named):
            gone.update(files)
    return [p for p in paths if p not in gone]


def bulk_names(paths, made):
    """The names a blocking message shows: files made by the dozen are shown once, by the lowest folder that holds
    them (node_modules whole), and every other file by its name."""
    made = [p for p in paths if p in made]
    shown, hidden = [], set()
    if len(made) >= BULK:
        folders = bulk_folders(made)
        order = sorted(folders, key=lambda k: (os.path.basename(k[1]) not in INSTALLED, -k[1].count(os.sep), k[1]))
        for root, folder in order:
            files = [p for p in folders[(root, folder)] if p not in hidden]
            if len(files) >= BULK:
                hidden.update(files)
                shown.append(os.path.relpath(folder, root) + "/ (" + str(len(files)) + " files: name the folder)")
    return shown + list(dict.fromkeys(write_display(p) for p in paths if p not in hidden))


# 2026-12-11 (lot 49): the line Claude Code writes at the end of a background task's output file.
BACKGROUND_EXIT_MARK = "[exited with code "


def _ts_epoch(ts):
    try:
        import datetime
        return datetime.datetime.fromisoformat(str(ts)).timestamp()
    except (ValueError, TypeError):
        return None


def background_tasks(entries):
    """[(tool_use_id, backgroundOutputPath, ts)]: the Bash calls this session launched in the
    background (2026-12-11, lot 49). The tool_after line's response carries backgroundTaskId and
    backgroundOutputPath, exactly as real Claude Code sends them for a run_in_background call."""
    found = []
    for entry in entries:
        if entry.get("event") != "tool_after":
            continue
        response = entry.get("response")
        if not isinstance(response, str) or "backgroundOutputPath" not in response:
            continue
        try:
            payload = json.loads(response)
        except (json.JSONDecodeError, TypeError):
            continue
        if not isinstance(payload, dict):
            continue
        path = payload.get("backgroundOutputPath")
        call_id = entry.get("id")
        if isinstance(path, str) and path and call_id:
            found.append((call_id, path, entry.get("ts", "")))
    return found


def task_open(path, ts):
    """True while a background task is still OPEN for a call at time ts (2026-12-11, lot 49):
    its output file is missing, holds no "[exited with code " line yet, or was last modified at
    or after ts (the task finished during or after the call, so its writes could be in the call's
    snapshots)."""
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return True
    try:
        with open(path, "r", errors="replace") as handle:
            text = handle.read()
    except OSError:
        return True
    if BACKGROUND_EXIT_MARK not in text:
        return True
    epoch = _ts_epoch(ts)
    return epoch is None or mtime >= epoch


def task_open_for(path, launch_ts, ts):
    """True when the task launched at launch_ts is open for a call at ts (2026-12-11, lot 49):
    a task launched AFTER the call is not this call's concern."""
    e_launch, e_call = _ts_epoch(launch_ts), _ts_epoch(ts)
    if e_launch is not None and e_call is not None and e_launch > e_call:
        return False
    return task_open(path, ts)


def _named_by_command(command, path, cwd):
    """True when a command names this write itself: a redirection or a target the command text
    resolves (shell_writes.terminal_writes), or the path -- absolute or relative to cwd -- carried
    as an argument (2026-12-11, lot 49)."""
    if not isinstance(command, str) or not command:
        return False
    try:
        import shell_writes
        if path in shell_writes.terminal_writes(command, cwd):
            return True
    except Exception:
        pass
    if path in command:
        return True
    try:
        rel = os.path.relpath(path, cwd) if cwd else path
    except ValueError:
        rel = ""
    return bool(rel) and rel in command


def snapshot_writes(entries):
    """{tool_use_id: [absolute paths]}: what the two snapshots of each finished Bash call found
    (session_log + snap_writes, 2026-12-08, 0.4.2 lot 3). Only paths R1 counts as writes are kept.
    A call whose snapshots ran and saw no change keeps an EMPTY list here: membership in the dict
    says the call was framed, which is what tells an unknown target apart from a write
    (2026-12-08, 0.4.2 lot 4).
    2026-12-11 (lot 49): while a background task of the session is OPEN for a call, the paths its
    snapshots saw that the command does not name itself are RENDERED TO THE TASK: they are not
    this call's writes (the real session: a background gen.sh wrote runc-p051-dist/setup.txt and
    every short call framed around it was blamed for those files). What the command names stays
    its own. The launch itself stays a gesture, judged by its command (opaque_call, bg_launch)."""
    commands = {}
    for entry, command in executed_commands(entries):
        if entry.get("id"):
            commands[entry.get("id")] = command
    tasks = background_tasks(entries)
    found, meanwhile = {}, seen_meanwhile(entries, "snap_writes")
    for entry in entries:
        if entry.get("event") != "tool_after":
            continue
        call_id = entry.get("id")
        paths = entry.get("snap_writes")
        if not call_id or not isinstance(paths, list):
            continue
        kept = [path for path in paths
                if isinstance(path, str) and path and path not in meanwhile.get(call_id, ())
                and counts_as_write(path, entry.get("cwd", ""))]
        if kept and tasks:
            ts = entry.get("ts", "")
            if any(task_open_for(path, launch_ts, ts) for _tid, path, launch_ts in tasks):
                command = commands.get(call_id, "")
                cwd = entry.get("cwd", "")
                kept = [path for path in kept if _named_by_command(command, path, cwd)]
        found[call_id] = kept
    return found


def seen_meanwhile(entries, key):
    """{tool_use_id: what other calls that ended while this one was running already account for}: a sub-agent waiting
    45 seconds sees in its snapshots the commit and the files of everyone, claimed again once noted (2026-12-24, 0.5.9)."""
    opened, ended, out = {}, [], {}
    for entry in entries:
        event, call_id = entry.get("event"), entry.get("id")
        if event == "tool_before" and call_id:
            opened[call_id] = (len(ended), entry)
        elif event == "tool_after" and call_id in opened:
            since, before = opened.pop(call_id)
            others = ended[since:]
            if others:
                out[call_id] = set().union(*others)
            own = {t for t in entry.get(key) or () if isinstance(t, str)} if isinstance(entry.get(key), list) else set()
            if key == "snap_writes" and before.get("tool") in WRITE_TOOLS:
                own.add(os.path.normpath(os.path.join(before.get("cwd") or "", write_path(before.get("input", "")) or "")))
            ended.append(own)
    return out


def snapshot_refs(entries):
    """{tool_use_id: [gesture texts]}: what HEAD and the refs did inside each finished Bash call
    (session_log + snap_writes, 2026-12-08, lot 11). A commit, a merge or a tag made by a script
    run by its name is in none of the command words: only the two snapshots of the call see it."""
    found, meanwhile = {}, seen_meanwhile(entries, "snap_refs")
    for entry in entries:
        if entry.get("event") != "tool_after":
            continue
        call_id = entry.get("id")
        refs = entry.get("snap_refs")
        if not call_id or not isinstance(refs, list):
            continue
        kept = [text for text in refs if isinstance(text, str) and text and text not in meanwhile.get(call_id, ())]
        if kept:
            found[call_id] = kept
    return found


ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def reads_only(command):
    """True when every piece of the command is a plain reader under the rules that already exist
    (journal_guard._strict_reader: ls, cat, grep, sed -n, find without -delete, git status, ...).
    A command is cut on ; && || and newline (shell_split); a piece that only moves the shell to
    another folder (cd) is judged on nothing, and a leading assignment (FOO=1 ls) is judged on its
    reader. A command that cannot be cut is judged whole. A piece that cannot be read as a reader,
    or a command with no piece at all, is not read-only (2026-12-08, 0.4.2 lot 12)."""
    if not isinstance(command, str) or not command.strip():
        return False
    try:
        import shell_split
        pieces = shell_split.split_segments(command)
    except Exception:
        pieces = []
    if not pieces:
        pieces = [command]
    judged = False
    for piece in pieces:
        try:
            tokens = shlex.split(piece)
        except ValueError:
            tokens = piece.split()
        while tokens and ASSIGNMENT.match(tokens[0]):
            tokens = tokens[1:]
        if not tokens:
            continue
        if os.path.basename(tokens[0]) == "cd":
            continue  # a one-shot shell moves its own folder, nothing else
        judged = True
        try:
            import journal_guard
            if not journal_guard._strict_reader(os.path.basename(tokens[0]), tokens[1:]):
                return False
        except Exception:
            return False
    return judged


INLINE_CODE = {"sh": "-c", "bash": "-c", "zsh": "-c", "python": "-c", "python3": "-c",
               "perl": "-e", "node": "-e", "ruby": "-e"}
DIR_HEADS = ("mkdir", "rmdir")
# 2026-12-11 (lot 47): a shell loop cut on ; && | arrives as a header, a body, a closing word
LOOP_HEADS = ("for", "select")
CONTROL_WORDS = ("do", "done", "then", "else", "elif", "fi", "esac", "end")
# 2026-12-24 (0.5.8): these words carry the command that follows them: "until ./deploy.sh" runs deploy.sh
CARRIERS = CONTROL_WORDS + ("if", "while", "until", "!")


def _carried(tokens, in_case):
    """(the command a piece really runs, True while inside a case ... esac): assignments, control words, "!"
    and the "pattern)" of a case are set aside."""
    while tokens:
        head = tokens[0]
        if head == "case":
            in_case = True
            tokens = tokens[tokens.index("in") + 1:] if "in" in tokens else []
        elif in_case and head.endswith(")"):
            tokens = tokens[1:]
        elif head in CARRIERS or ASSIGNMENT.match(head):
            in_case = in_case and head != "esac"
            tokens = tokens[1:]
        elif in_case and len(tokens) == 1 and tokens[0].startswith("*"):
            tokens = []
        else:
            break
    return tokens, in_case


def _substitutions(command):
    """(the command with each $( ), backtick or <( ) replaced by a variable, the commands they run).
    Raises ValueError when one is not closed. A heredoc body is data: its text is left alone."""
    import journal_guard
    import subshells
    if "<<" in command:
        return command, subshells.extract_subshells(journal_guard.lift(command)[0])[1]
    outer, inner = subshells.extract_subshells(command)
    return outer.replace("__SUB__", "$__SUB__"), inner


def _substitutions_read(inner, cwd, depth):
    """True when every substituted command only reads: "s=$(./deploy.sh)" runs deploy.sh (2026-12-24, 0.5.8)."""
    for text in inner:
        if text.startswith("(") and text.endswith(")"):  # $(( 1 + 2 )) runs nothing but its own substitutions
            if not _substitutions_read(_substitutions(text)[1], cwd, depth - 1):
                return False
        elif not re.match(r"<\s*[^<>;&|]+$", text) and not transparent_call(text, cwd, depth - 1):
            return False
    return True


def transparent_call(command, cwd, depth=3):
    """(2026-12-10, lot 41) True when a command shows everything it runs and names no write
    inside the project: readers, cd, assignments, inline code (-c, -e) carrying no gesture, and
    writes whose targets the command itself resolves OUTSIDE the project -- a scratchpad under a
    temp folder (/tmp, $TMPDIR) is such a write. A script run by its name (bash gen.sh) hides what
    it really runs and is not transparent; neither is a target the command cannot name."""
    if not isinstance(command, str) or not command.strip() or depth <= 0:
        return False
    try:
        import journal_guard
        import shell_split
        command, inner = _substitutions(command)
        if not _substitutions_read(inner, cwd, depth):
            return False
        pieces = shell_split.split_segments(command) or [command]
        assigns = journal_guard.assignments(command)
    except Exception:
        return False
    in_case = False
    for piece in pieces:
        try:
            tokens = shlex.split(piece)
        except ValueError:
            return False
        tokens, in_case = _carried(tokens, in_case)
        if not tokens:
            continue
        head = os.path.basename(tokens[0])
        if head in LOOP_HEADS:
            # 2026-12-11 (lot 47): a loop header ("for c in a b") runs nothing by itself; a gesture
            # written inside the loop stays visible in the pieces that follow it.
            if gesture_in(piece):
                return False
            continue
        if head == "cd" or journal_guard._strict_reader(head, tokens[1:]):
            continue
        if head in INLINE_CODE:
            args = tokens[1:]
            flag = INLINE_CODE[head]
            if flag in args and args.index(flag) + 1 < len(args):
                code = args[args.index(flag) + 1]
                # the code is read RAW here: its own quotes would be masked by gesture_in, and a
                # gesture written inside them (os.system('git commit -m x')) must stay visible
                if any(re.search(pattern, code) for pattern in GESTURES):
                    return False  # the inline code runs a gesture
                if head in ("sh", "bash", "zsh") and not transparent_call(code, cwd, depth - 1):
                    return False
                continue
            # 2026-12-11 (lot 47): an interpreter run on a file is judged on the writes the piece
            # names ("python3 $c > $O" writing only the scratchpad is transparent); a run naming no
            # target ("bash gen.sh") still hides what it really runs and stays a gesture.
        if head in DIR_HEADS:
            for op in [a for a in tokens[1:] if not a.startswith("-")]:
                t = journal_guard.resolve(op, assigns)
                if "$" in t or "`" in t or counts_as_write(t, cwd):
                    return False  # a folder made inside the project stays a gesture
            continue
        if head == "tar":
            # 2026-12-11 (lot 47): "git archive HEAD | tar -x -C $T" extracts where -C says; the
            # piece names that folder, so it is judged like any other named target. An extraction
            # with no -C lands in the folder it runs in and stays a gesture.
            args = tokens[1:]
            extracting = any(a in ("--extract", "--get")
                             or (a.startswith("-") and not a.startswith("--") and "x" in a)
                             for a in args)
            if extracting:
                dest = ""
                for i, a in enumerate(args):
                    if a == "-C" and i + 1 < len(args):
                        dest = args[i + 1]
                    elif a.startswith("-C") and len(a) > 2:
                        dest = a[2:]
                    elif a.startswith("--directory="):
                        dest = a.split("=", 1)[1]
                if not dest:
                    return False  # extracted into the folder it runs in
                t = journal_guard.resolve(journal_guard.uq(dest), assigns)
                if "$" in t or "`" in t or counts_as_write(t, cwd):
                    return False
                continue
        try:
            targets = journal_guard.write_targets("Bash", {"command": piece}, cwd, assigns)
        except Exception:
            return False
        if targets and all(t != "<unknown>" and not counts_as_write(t, cwd) for t in targets):
            continue  # the piece names every write it makes, and none is inside the project
        return False  # a piece nothing reads: it could have written anything
    return True


def opaque_call(entry, command, snap, bg_launch=False):
    """A finished Bash call that nothing framed and nothing else saw (2026-12-08, 0.4.2 lot 12).

    True when: the call is not a key of snapshot_writes (its two instantanes are missing, unreadable
    or too late -- the delay is over, the project is too big, the snapshot file is gone), the command
    names no write and carries no journal entry, the folder it ran in belongs to a project that has a
    vault AND holds a git repository (a folder without git has no instantane to miss: it stays a
    silence, as before), and the existing rules do not read the command as read-only.
    Such a command is opaque: it is noted by its own name, never by a silence -- except a
    transparent one (transparent_call, 2026-12-10, lot 41): inline code carrying no gesture, or
    writes the command itself resolves outside the project, is a read, not a gesture.
    A session recorded before the snap_tried marker (2026-12-08, 0.4.6 lot 17) never attempted a
    snapshot: its commands carry no marker and are not opaque -- they stay what they were."""
    if not isinstance(command, str) or not command.strip():
        return False
    if not entry.get("snap_tried"):
        return False  # no snapshot was ever attempted for this call: an old session, not opaque
    if entry.get("vault") == "":
        # 2026-12-24 (0.5.7): the folder had no memory yet, so no snapshot could frame the call. Attaching the
        # folder later in the session must not turn every past read (git grep, curl, stat) into a gesture.
        return False
    if entry.get("id") in snap and not bg_launch:
        return False  # the two snapshots ran: they saw what the call changed
    # 2026-12-11 (lot 49): a call launched in the background hides what its task runs even when
    # framed -- the task keeps writing after the snapshots. It stays a gesture named by its command.
    if is_log_call(command):
        return False  # a call that carries a journal entry is not a gesture
    cwd = entry.get("cwd", "")
    root = project_root(cwd)
    if not root or not os.path.exists(os.path.join(root, ".git")):
        return False
    try:
        hidden = not _substitutions_read(_substitutions(command)[1], cwd, 3)
    except Exception:
        hidden = True
    if reads_only(command) and not hidden:
        return False
    try:
        import shell_writes
        if shell_writes.terminal_writes(command, cwd):
            return False  # the command text already names what it wrote
    except Exception:
        return False
    if transparent_call(command, cwd):
        # 2026-12-10 (lot 41): a command that shows everything it runs (inline code with no
        # gesture) and whose writes all land outside the project (a scratchpad under a temp
        # folder) is a read, not a gesture -- the real session paid a journal entry for each.
        return False
    return True


ONLY_STASH = re.compile(r"\s*(?:cd\s+(?:\"[^\"]*\"|'[^']*'|[^\s;&|]+)\s*&&\s*)?git" + GIT_GLOBAL + r"\s+stash\b(?:[^;&|\n>]|\d?>\s*/dev/null|\d?>&\d)*$")
GIT_BRINGS = re.compile(r"\s*git" + GIT_GLOBAL + r"\s+(?:merge|pull|rebase|cherry-pick|revert)\b(?![^\n]*\s(?:-x|--exec)\b)[^>]*$")


def git_brings(command):
    """True when a command only merges, pulls or replays commits (and reads): the files it puts on disk were noted
    where they were written, the merge is the only thing to note (2026-12-24, 0.5.9)."""
    import shell_split
    try:
        pieces = [re.sub(r"\d?>\s*/dev/null|\d?>&\d", "", p) for p in shell_split.split_segments(command)]
    except Exception:
        return False
    return any(GIT_BRINGS.match(p) for p in pieces) and all(GIT_BRINGS.match(p) or reads_only(p) for p in pieces if p.strip())


def executed_calls(entries):
    """In log order: (entry, "bash", command) and (entry, "write", absolute path) for finished calls.

    A write made by a Bash command is reported BEFORE the command itself, so that a journal
    entry written in that same command can settle a write it names (2026-12-08).
    A finished MCP call that writes is a gesture too: ("bash", "<server> <action>").
    What a Bash call really changed between its two snapshots joins those writes, without
    doubling the ones the command text already named (2026-12-08, 0.4.2 lot 3)."""
    import call_outcome
    done = call_outcome.finished_ids(entries)
    bash = {id(entry): command for entry, command in executed_commands(entries)}
    snap = snapshot_writes(entries)
    for entry in entries:
        if id(entry) in bash:
            command = bash[id(entry)]
            if ONLY_STASH.match(command):  # work set aside or taken back: nothing new to note, and a note written
                yield entry, "bash", command  # in between made "git stash pop" fail (2026-12-24, 0.5.9)
                continue
            import shell_writes  # a write made through the terminal is a write too (2026-12-03)
            call_id = entry.get("id")
            framed = call_id in snap  # the two snapshots ran for this call (lot 4)
            seen = set()
            texts = list(shell_writes.terminal_writes(command, entry.get("cwd", "")))
            found = [p for p in snap.get(call_id, ()) if p not in texts]  # "echo x > $f": the snapshots give its name
            for path in texts:
                if framed and (found or not snap[call_id]) and os.path.basename(path) == UNKNOWN_TARGET:
                    # the snapshots saw no change: a target the command text cannot name
                    # is not a write (2026-12-08, 0.4.2 lot 4)
                    continue
                seen.add(path)
                yield entry, "write", path
            for path in _not_brought(snap[call_id]) if snap.get(call_id) and git_brings(command) else snap.get(call_id, ()):
                if path not in seen:
                    seen.add(path)
                    yield entry, "write", path
            yield entry, "bash", command
        elif entry.get("event") == "tool_before" and entry.get("id") in done:
            tool = str(entry.get("tool", ""))
            gesture = "" if mcp_read_only_call(entry) else mcp_gesture(tool)
            if gesture:
                yield entry, "bash", gesture
            elif tool in WRITE_TOOLS:
                cwd = entry.get("cwd", "")
                path = write_path(entry.get("input", ""))
                if counts_as_write(path, cwd):
                    yield entry, "write", os.path.normpath(os.path.join(cwd or "", path))
            elif tool == "Bash":
                # a Bash call whose command text cannot be read still shows what it changed
                for path in snap.get(entry.get("id"), ()):
                    yield entry, "write", path


def _not_brought(paths):
    """Of the files seen during a merge, those git does not know: a hook or a program made them, git did not."""
    out = []
    for path in paths[:200]:
        try:
            known = subprocess.run(["git", "-C", os.path.dirname(path), "ls-files", "--error-unmatch", "--", path], capture_output=True, timeout=5)
            if known.returncode == 1 and os.path.exists(path):
                out.append(path)
        except (OSError, subprocess.SubprocessError):
            pass
    return out


def same_name_elsewhere(before, after, vaults):
    """Of the paths an entry has just settled, those that belong to another project than the one it was written in,
    when a file of the same name was settled there: config.json of alpha is not config.json of beta (0.5.9)."""
    import vault_locate
    gone = [p for p in before if p not in after]
    names = [os.path.basename(p) for p in gone]
    twice = [p for p in gone if names.count(os.path.basename(p)) > 1]
    if not twice or not vaults:
        return []
    mine = {os.path.realpath(v) for v in vaults}
    home = {p: os.path.realpath(vault_locate.resolve(os.path.dirname(p))[1] or os.sep) for p in twice}
    return [p for p in twice if home[p] not in mine and home[p] != os.sep
            and any(os.path.basename(q) == os.path.basename(p) and home[q] in mine for q in twice)]


class Gesture(str):
    """The text of what is still to note, with the repository a git command ran in ("wip" of alpha is not "wip" of beta)
    or the paths of the files."""
    repo, paths, names = "", (), ()


def other_vault(item, entry):
    """The memory of the project a pending commit or file was made in, when it is not the one this entry is written from; else ""."""
    if item[0] == "said" or not item[3:] or not os.path.isabs(item[3] or ""):
        return ""
    import vault_locate
    real = lambda folder: os.path.realpath(vault_locate.resolve(folder)[1] or os.sep)
    vault = real(item[3])
    return "" if vault in (os.sep, real(entry.get("cwd", "") or os.sep)) else vault


def made_elsewhere(item, entry, command):
    """True when a pending commit or file was made in another project than the one this entry is written in (0.5.9)."""
    vault = other_vault(item, entry)
    noted = [os.path.realpath(v) for v in log_vaults(command, entry.get("cwd", ""))] if vault else []
    if not noted or vault in noted:
        return False
    import vault_locate
    mine, theirs = (os.path.realpath(vault_locate.resolve(f)[0] or os.sep) for f in (entry.get("cwd", "") or os.sep, item[3]))
    return mine == os.sep or not (theirs + os.sep).startswith(mine + os.sep)  # a project inside this one may be noted here


def note_refused(after_response):
    """True when a line of the answer is a refusal of journal_add. Of two notes in one call, one of them refused, neither
    is trusted; the word REFUSED in a commit message is nothing."""
    return bool(re.search(r"(?:^|\\n|[\n\"'])(?:REFUSED (?:date|entry|log)|REFUS : )", str(after_response or "")))


def gesture_pieces(command):
    """The pieces of a command that are not journal calls (cut on ; && || and newline).
    [] when the command cannot be cut: the caller then judges the whole command."""
    if not isinstance(command, str) or not command:
        return []
    try:
        import shell_split
        return [piece for piece in shell_split.split_segments(command) if not is_log_call(piece)]
    except Exception:
        return []


# A decision said in the conversation (2026-12-08): the user's own words that settle a choice.
# Accents are written as escapes so the source stays ASCII; both spellings match.
# Apostrophes are ASCII 39 and may also be a space or nothing ("j'ai", "j ai", "jai").
DECISION_MARKERS = [
    r"je valide",
    r"on valide",
    "j[' ]?ai d[e\\u00e9]cid[e\\u00e9]",
    "c[' ]?est d[e\\u00e9]cid[e\\u00e9]",
    "on d[e\\u00e9]cid[e\\u00e9]",
    "je d[e\\u00e9]cid[e\\u00e9]",
    r"on part sur",
    r"on garde",
    r"on abandonne",
    r"on retient",
    "d[e\\u00e9]sormais",
    "dor[e\\u00e9]navant",
    "[a\\u00e0] partir de maintenant",
    r"ne plus jamais",
    r"ne jamais",
    "(?:on a|nous avons) d[e\\u00e9]cid[e\\u00e9]",
    r"(?:lo |ya )?(?:decidimos|hemos decidido|he decidido|decid[i\u00ed] usar)",
    r"we decided",
    r"we decide",
    r"let[' ]?s go with",
    r"we go with",
    r"from now on",
    r"never again",
    r"always use",
    r"je choisis",
    r"on prend",
    "je pr[e\u00e9]f[e\u00e9\u00e8]re finalement",
    "c'est valid[e\u00e9]",
    r"let[' ]?s keep",
    r"we(?:'ll| will) use",
    r"vamos con",
    r"nos quedamos con",
    r"we pick",
    r"we choose",
    r"i choose",
    r"i(?:'ve| have)? decided",
    r"we(?:'ll| will) go with",
    r"we(?:'re| are) going with",
    r"(?:on |j')opte pour",
    r"je pars sur",
    r"finalement,? (?:ce sera|on prend|on part|on garde)",
    "c'est act[e\u00e9]",
]
# before the marker, in its sentence: a question, a condition or an explanation asked for, not a decision (0.5.9)
# Only the few words just before the marker count: "Before lunch we decided to use Redis" is a decision.
EMBEDDED = re.compile(r"(?:^|[\s,;:('])(?:(?:si|pourquoi|comment|quand|lorsque|est-ce qu\w*|ce qu\w*|quel\w*|what|why|how|when|whether|"
                      r"if|which|where|unless|once|until|in case|check that|au cas o[u\u00f9]|tant que|cu[a\u00e1]ndo|c[o\u00f3]mo|qu[e\u00e9]|cu[a\u00e1]l\w*|d[o\u00f3]nde|cuando)(?:[\s']+[^\s,;:]+){0,3}"
                      r"|(?:bouton|button|libell[e\u00e9]|label)(?:[\s']+\w+)?|did|do|does|before|avant (?:que |qu')?|no|nunca|a[u\u00fa]n no|antes de que)[\s']*$", re.I)  # "No, on garde SQLite" decides
# these only link the sentence to the one before: what follows is said ("quand m\u00eame on garde SQLite", "as\u00ed que decidimos")
LINKS = re.compile(r"\b(?:quand m[e\u00ea]me|parce qu(?:e |')|puisqu(?:e |')|as[i\u00ed] que|porque|ya que|(?:je confirme|confirmo) qu(?:e |')|i confirm (?:that )?)", re.I)


def asked_or_denied(before, marker):
    """True when the words before a decision marker make it a question, a condition or a denial."""
    before = LINKS.sub(", ", before)
    if re.match(r"(?:we|i|on|je|j|let)\b", marker, re.I):
        before = re.sub(r"(?:^|(?<=\s))no\s*$", "", before, flags=re.I)  # "No we go with Vercel"; "no hemos decidido" denies
    return bool(EMBEDDED.search(before))


DECISION_RE = re.compile(r"(?<!\w)(?:" + "|".join(DECISION_MARKERS) + r")(?![\w-])", re.IGNORECASE)  # whole words: "son garde-fou" is not "on garde"

# What is cited between angle quotes (chr(171)/chr(187)), straight quotes "...", backticks `...`
# or typographic quotes (chr(8216)/chr(8217), chr(8220)/chr(8221)) is not said by the user
# (2026-12-08, lot 2; backticks and typographic quotes: lot 14). The quotes are built with chr():
# the source stays ASCII.
QUOTE_SPANS = re.compile(chr(171) + "[^" + chr(187) + "]*" + chr(187) + "|\"[^\"]*\""
                         + "|`[^`]*`"
                         + "|" + chr(8216) + "[^" + chr(8217) + "]*" + chr(8217)
                         + "|" + chr(8220) + "[^" + chr(8221) + "]*" + chr(8221))
SENTENCE_BREAKS = ".!?\n"  # a new line ends what was said
# a long prompt is read at its two ends, never in the middle (2026-12-08, lot 18)
NOT_SAID = re.compile(r"(?:^|\s)(?:[a\u00e0]|pour|de|comment) \|ne (?:jamais|plus)|\|(?:on prend) (?:un |une |le temps|note|mon |ma |mes |la peine)", re.I)
LONG_PROMPT_WINDOW = 1500
LONG_PROMPT_HEAD = 300  # 0.4.4 read the first 300 characters of pasted text: kept

# Words that never settle a said decision: the words making up the markers and common words
# (2026-12-08, lot 2). Accents built with chr(): the source stays ASCII.
ACCENT_E = chr(233)
STOP_WORDS = {
    "avec", "pour", "from", "with", "that", "this", "dans", "plus", "sans",
    "nous", "vous", "then", "also", "mais", "donc",
    "decided", "decide",
    "d" + ACCENT_E + "cide", "d" + ACCENT_E + "cid" + ACCENT_E,
    "d" + ACCENT_E + "sormais", "dor" + ACCENT_E + "navant",
    "valide", "garde", "abandonne", "retient", "part", "sur",
    "veux", "jamais", "maintenant", "partir",
    "choisis", "prends", "prend", "prefere", "finalement",
    "pick", "choose", "never", "again", "always",
    "opte", "pars", "going", "will", "have", "sera",
    "faisons", "allons", "parti",  # words of the lot 14 markers
}
# A sentence reporting what someone else wrote is not a decision said by the user (2026-12-08,
# lot 14): a long prompt is read whole, its reported sentences are skipped.
REPORTED_SPEECH = ("l'utilisateur " + ACCENT_E + "crit", "il a " + ACCENT_E + "crit",
                   "elle a " + ACCENT_E + "crit", "l'auteur " + ACCENT_E + "crit",
                   "the user writes", "the user wrote", "someone writes", "someone wrote")
WORD_RE = re.compile(r"\w+", re.UNICODE)


def decision_words(excerpt):
    """The distinctive words of a said decision: 4 letters at least, lowercase, punctuation
    removed, neither a marker word nor a common word (2026-12-08, lot 2)."""
    return {word for word in WORD_RE.findall(excerpt.lower()) if len(word) >= 4 and word not in STOP_WORDS}


def settles_decision(excerpt, named):
    """True when an entry's text settles a said decision: it names at least one distinctive
    word of the decision sentence (2026-12-08, lot 2). A decision with no distinctive word
    (all its words are markers or common) is settled by any accepted entry.
    2026-12-09 (0.4.8 lot 27): a requests entry ("Demandes de la session") settles no
    decision, not even a decision with no distinctive word."""
    import entry_scope  # an entry settles only what it names (2026-12-03, 2026-12-08)
    if entry_scope.is_requests_entry(named):
        return False
    wanted = decision_words(excerpt)
    if not wanted:
        return True
    named_words = {word for word in WORD_RE.findall(named.lower()) if len(word) >= 4}
    return bool(wanted & named_words)


def _sentence_bounds(body, pos):
    """(start, end) of the sentence holding position pos: the text up to the next . ! ?"""
    start = 0
    for i in range(pos - 1, -1, -1):
        if body[i] in SENTENCE_BREAKS:
            start = i + 1
            break
    end = len(body)
    for i in range(pos, len(body)):
        if body[i] in SENTENCE_BREAKS:
            end = i + 1
            break
    return start, end


def said_decision(text):
    """A decision said in the conversation: the sentence holding the first decision marker in
    the user's own words (a 60-character window, cut on word bounds, when the sentence is
    longer), "" if none (2026-12-08, lot 2). A pasted instruction (first non-empty line starts
    with NATURE:) returns ""; quoted lines (starting with >) are ignored; what sits between
    angle quotes, "...", backticks or typographic quotes is cited, not said; a long prompt is
    read at its two ends -- 1500 characters each -- never in the middle (2026-12-08, lot 14,
    bounded by lot 18), but a sentence reporting what someone else wrote
    ("l'utilisateur ecrit", "il a ecrit", "the user writes"...) is reported speech, not a
    decision said by the user; a sentence starting with "si "/"if " is a conditional, a sentence
    containing "je veux que tu"/"i want you to" is a request, and a sentence ending with "?" is a
    question: none is a decision (2026-12-11, lot 46); the other sentences of the same text are
    still read."""
    if not isinstance(text, str) or not text:
        return ""
    for line in text.splitlines():
        if line.strip():
            if line.strip().startswith("NATURE:"):
                return ""
            break
    kept = [line for line in text.splitlines() if not line.strip().startswith(">")]
    body = QUOTE_SPANS.sub(" ", "\n".join(" ".join(line.split()) for line in kept))
    body = "\n".join(" ".join(line.split()) for line in body.split("\n")).replace("\u2019", "'")
    if len(body) > LONG_PROMPT_WINDOW + LONG_PROMPT_HEAD:
        # 2026-12-08 lot 18 : un long prompt est lu a ses deux bouts (1500 caracteres
        # chacun), jamais au milieu : une phrase perdue dans un rapport colle de 26 000
        # caracteres n'est pas une decision dite. Sous 3000 caracteres les deux fenetres
        # se recouvrent, le texte est lu entier.
        body = body[:LONG_PROMPT_HEAD] + ". " + body[-LONG_PROMPT_WINDOW:]
    for match in DECISION_RE.finditer(body):
        if NOT_SAID.search(body[max(0, match.start() - 9):match.start()] + "|" + body[match.start():match.end() + 12]):
            continue  # "a file never to change" describes, "I take a coffee" decides nothing (2026-12-24, 0.5.9)
        lo, hi = _sentence_bounds(body, match.start())
        sentence = body[lo:hi].strip()
        lowered = sentence.lower()
        if sentence.endswith("?"):
            continue  # a question is not a decision said (2026-12-11, lot 46)
        if asked_or_denied(body[lo:match.start()], match.group(0)):
            continue  # "dis-moi si on garde l'ancien menu", "what did we decide"
        if lowered.startswith("si ") or lowered.startswith("if "):
            continue  # a conditional is not a decision
        if "je veux que tu" in lowered or "i want you to" in lowered:
            continue  # a request addressed to the agent is not a decision
        if any(phrase in lowered for phrase in REPORTED_SPEECH):
            continue  # reported speech: someone else wrote it, not a decision said here (lot 14)
        if len(sentence) <= 60:
            return sentence  # the whole sentence, no letter lost
        start = max(lo, match.start() - 30)
        if start > lo and body[start].isalnum() and body[start - 1].isalnum():
            while start < hi and not body[start].isspace():
                start += 1  # the window starts mid-word: move to the next word
            while start < hi and body[start].isspace():
                start += 1
        end = min(start + 60, hi)
        if end < hi and body[end].isalnum() and body[end - 1].isalnum():
            while end > start and not body[end].isspace():
                end -= 1  # the window ends mid-word: keep the whole word, lose no letter
        return body[start:end].strip()
    return ""


def log_order_calls(entries):
    """executed_calls() in log order, with the decisions said in prompts interleaved:
    (entry, "said", excerpt) for a prompt event whose text says a decision (2026-12-08)."""
    calls = iter(executed_calls(entries))
    nxt = next(calls, None)
    for entry in entries:
        while nxt is not None and nxt[0] is entry:
            yield nxt
            nxt = next(calls, None)
        if entry.get("event") == "prompt":
            excerpt = said_decision(entry.get("text", ""))
            if excerpt:
                yield entry, "said", excerpt
        for answer in entry.get("answers") or ():
            excerpt = said_decision(answer[1])
            if excerpt:
                yield entry, "said", excerpt
    while nxt is not None:
        yield nxt
        nxt = next(calls, None)


def _event_minute(ts):
    """The minute of an event ts ("2026-12-09T09:00:31+01:00") on today's clock, or None when the line carries no
    readable date. Same convention as close_check.log_entries (2026-12-24: the offset was dropped, and a change of
    time zone made a note older than the work it settles)."""
    try:
        d = datetime.datetime.fromisoformat(str(ts))
        d = d.astimezone().replace(tzinfo=None) if d.tzinfo else d
        return d.replace(second=0, microsecond=0)
    except (ValueError, TypeError):
        return None


CLOSE_REFUSED = re.compile("SCEAU REFUS|SEAL REFUSED|CLÔTURE INCOMPL|CLOSE INCOMPLETE")


def _around_close(command):
    """(text up to the close call, gesture pieces after it, True when only && leads to the last of them), or None."""
    if not is_close_command(command, 0):
        return None
    import safe_vars
    import shell_split
    raw = shell_split.split_segments(command)
    seen = shell_split.split_segments(safe_vars.resolve_scripts(safe_vars.resolve(command)))
    if len(raw) != len(seen):
        return None
    last = max((i for i, piece in enumerate(seen) if _close_segment(piece)), default=None)
    if last is None:
        return None
    after = [piece for piece in raw[last + 1:] if gesture_in(piece)]
    start = command.find(raw[last])
    if not after or start < 0 or any(is_log_call(piece) for piece in raw[last + 1:]):
        return None
    end = start + len(raw[last])
    stop = command.find(after[-1], end)
    between = shell_quotes.mask_quotes(command[end:stop]) if stop >= 0 else ";"
    straight = not re.search(r"[;|\n]", between) and between.lstrip().startswith("&&")
    return command[:end], after, straight


def without_unrun(entry, command, returned, refs):
    """The command without the gestures chained after a close that have not happened (2026-12-24).

    "close --seal && git add vault && git commit": while the seal runs, that commit is still to come, yet it
    was asked for, so the seal refused itself; and once refused, the commit that never ran stayed asked for.
    Two cases only: the call is running now (not returned, less than 10 minutes old); or it returned, its
    snapshots saw no commit in this project, and nothing but that commit, or what && chains to it, follows."""
    try:
        parts = _around_close(command)
        if parts is None:
            return command
        head, after, only_and = parts
        call_id = entry.get("id")
        if call_id not in returned:
            begun = datetime.datetime.fromisoformat(entry["ts"]).timestamp()
            return head if 0 <= datetime.datetime.now().timestamp() - begun < 600 else command
        if only_and and CLOSE_REFUSED.search(str(returned[call_id])):
            return head  # the close failed: nothing && chains to it ran, snapshots or not
        if call_id not in refs or refs[call_id]:
            return command
        cwd = entry.get("cwd", "")
        root = os.path.realpath(project_root(cwd) or os.sep)
        repo = os.path.realpath(command_repo(command, cwd))
        if root == os.sep or not (repo == root or repo.startswith(root + os.sep)):
            return command
        commits = [bool(re.match(r"\s*git\b.*\bcommit\b", effective_command(piece), re.S)) for piece in after]
        return head if all(commits) or (commits[0] and only_and) else command
    except Exception:
        return command


def missing_log(entries, exempt=None, landed=None, named_minutes=None):
    """Return list of gesture commands still waiting for a log entry.

    For each journal_add call when gestures are pending, calls landed(command, entry, since)
    where since is the ts of the FIRST pending gesture. If landed returns True, the entry
    settles only what it names: the writes it names (entry_scope.settle) and the git gestures
    it names (entry_scope.names_gesture, 2026-12-08); every other gesture stays pending.
    A distinctive word shared by two distinct pending gestures settles neither alone, and an
    MCP call is named by its full target -- query included (2026-12-08, lot 10). An entry
    naming a gesture in full -- every distinctive word and the verb -- settles it even when
    its words are shared: identical pending texts are one repeated gesture, settled for all
    its copies (2026-12-08, lot 18).
    What the entry names is its own text -- title and field values -- never the command that
    carried the call (2026-12-08). A finished MCP call that writes counts like a commit.
    A finished Bash call whose text names no git gesture but whose two snapshots saw HEAD or a
    ref move (snapshot_refs, 2026-12-08, lot 11) is a pending git gesture too: a commit, a merge
    or a tag made by a script run by its name.
    A finished Bash call that was never framed by its two snapshots and that nothing else saw
    (opaque_call, 2026-12-08, 0.4.2 lot 12) is a pending git gesture too, named by the command
    itself -- never a silence. A command the existing rules read as read-only (reads_only: ls,
    cat, grep, git status, ...) and a folder that holds no git stay untouched.
    A decision said in a prompt event (said_decision) is a pending gesture too: it is settled
    only by an accepted entry that lands after it and whose text names at least one
    distinctive word of the decision sentence (2026-12-08, lot 2).
    Without landed, nothing is cleared.
    named_minutes (2026-12-09, 0.4.7; rule retouched 0.4.8 lot 21) carries the minutes of the
    log.md entries that renvoie THIS session (entry_scope.names_session: a field named
    Renvoi/Session carrying the full uuid): such an entry settles every gesture of that
    session dated at its minute or before -- the renvoi of a whole session, never an id or an
    8-hex prefix met by chance. None (every other caller) settles as before.
    """
    # Build a map from tool_after id to response
    after_responses = {}
    for entry in entries:
        if entry.get("event") == "tool_after" and entry.get("tool") == "Bash":
            after_id = entry.get("id")
            if after_id:
                after_responses[after_id] = entry.get("response", "")

    # the gesture texts the MCP write tools of this session produced (2026-12-08);
    # when the same tool+action ran on several targets, each pending gesture carries its
    # own target ("filesystem write_file two.txt"), so one entry cannot settle them all
    # (2026-12-08, lot 1)
    mcp_texts = set()
    mcp_counts = {}
    mcp_targeted = {}
    for entry in entries:
        if entry.get("event") == "tool_before":
            # a SQL call whose statement only reads never joins the pending gestures (lot 13)
            text = "" if mcp_read_only_call(entry) else mcp_gesture(str(entry.get("tool", "")))
            if text:
                mcp_texts.add(text)
                mcp_counts[text] = mcp_counts.get(text, 0) + 1
                targeted = mcp_gesture(str(entry.get("tool", "")), entry)
                if targeted != text:
                    mcp_targeted[id(entry)] = targeted

    # what the snapshots of each finished Bash call saw HEAD and the refs do (lot 11):
    # a script run by its name commits, merges or tags without a git word in the command
    snaprefs = snapshot_refs(entries)
    ref_roots = {t: root for e in entries if isinstance(e.get("snap_ref_roots"), dict) for t, root in e["snap_ref_roots"].items()}
    framed_refs = {e.get("id"): e["snap_refs"] for e in entries
                   if e.get("event") == "tool_after" and isinstance(e.get("snap_refs"), list)}
    # what the snapshots of each finished Bash call saw on the disk (lot 12): membership in this
    # dict is what says the call WAS framed -- a call that was never framed is judged by its name
    snap = snapshot_writes(entries)
    # 2026-12-11 (lot 49): a call launched in the background is judged by its command even framed:
    # its task keeps writing after the two snapshots, so the snapshots never saw what it ran
    bg_launches = {call_id for call_id, _path, _ts in background_tasks(entries)}

    # in log order: ("git", gesture, minute), ("write", "", minute) for the single write line,
    # ("said", excerpt, minute) -- the minute of the gesture's own event lets an entry naming
    # this session settle every gesture of this session dated at its minute or before
    # (2026-12-09, 0.4.7)
    pending = []
    pending_since = None  # ts of the first pending gesture
    write_paths = []
    made = set()  # those a command wrote, by its snapshots or its text
    pending_extra = {}  # 2026-12-08 lot 10: pending MCP text -> [its full target], the word
    # that names this call alone (query included) when its other words are shared with another call
    for entry, kind, command in log_order_calls(entries):
        minute = _event_minute(entry.get("ts"))
        if kind == "said":
            pending.append(("said", command, minute))
            if pending_since is None:
                pending_since = entry.get("ts")
            continue
        if kind == "write":
            waits = command in write_paths
            if not waits:
                write_paths.append(command)
            if entry.get("tool") != "Bash":
                made.discard(command)
            elif not waits or command in made:  # written by hand, then reformatted by a command: still written by hand
                made.add(command)
            if not any(item[0] == "write" for item in pending):
                pending.append(("write", "", minute))
            if pending_since is None:
                pending_since = entry.get("ts")
            continue
        if entry.get("tool") == "Bash" and command not in mcp_texts:
            command = without_unrun(entry, command, after_responses, framed_refs)
        gesture = gesture_in(command)
        text = command
        if gesture == "" and command in mcp_texts:
            gesture = command  # an MCP tool that writes is a gesture, like a commit
            if mcp_counts.get(command, 0) > 1:
                # the same tool+action ran on several targets: the pending text carries
                # this call's target, so one entry cannot settle them all (lot 1).
                # 2026-12-08 lot 10: the full target (query included) is kept as the extra
                # word that names this call alone.
                gesture = mcp_targeted.get(id(entry), command)
                text = gesture
                target = mcp_target(entry)
                if target:
                    pending_extra[gesture_full(text)] = [target.lower()]
        if gesture != "" and (exempt is None or exempt(command, entry) is False):
            # a command that carries a journal entry is judged on the piece that runs the gesture:
            # the entry it carries never names that gesture by itself (2026-12-08)
            if is_log_call(command):
                for piece in gesture_pieces(command):
                    if gesture_in(piece) != "":
                        text = piece
                        break
            pending.append(("git", gesture_full(text), minute, command_repo(command, entry.get("cwd", ""))))
            if pending_since is None:
                pending_since = entry.get("ts")
        if gesture == "" and command not in mcp_texts and not is_close_command(command):
            # no git word in the command, but the two snapshots of the call saw HEAD or a ref
            # move: a commit, a merge or a tag made by a script run by its name (2026-12-08, lot 11)
            # 2026-12-09 (0.4.8 lot 20): never the closing command itself -- while it runs, its own
            # tool_after line does not exist yet, so it looks opaque and counted itself as a gesture
            ref_texts = snaprefs.get(entry.get("id"), ())
            for ref_text in ref_texts:
                pending.append(("git", ref_text, minute, ref_roots.get(ref_text, "")))
                if pending_since is None:
                    pending_since = entry.get("ts")
            if not ref_texts and opaque_call(entry, command, snap,
                                             bg_launch=entry.get("id") in bg_launches):
                # the call was never framed by its two snapshots -- too slow, too big, the instantane
                # gone or unreadable -- and nothing else saw what it did: the command is opaque and
                # is noted by its own name, never by a silence (2026-12-08, 0.4.2 lot 12)
                pending.append(("git", gesture_full(command), minute))
                if pending_since is None:
                    pending_since = entry.get("ts")
        if is_log_call(command) and not note_refused(after_responses.get(entry.get("id"))):
            if pending_since is not None and landed is not None:
                # 2026-12-11 (lot 54, corrected by lot 54b): a written path OUTSIDE the project
                # of the journal call's cwd may ALSO be settled in the project of the PATH
                # itself: the entry counts for that path when landed() judges the call from the
                # path's own folder -- the vault of that project if it has one, any named vault
                # otherwise (measured 11/12: an entry naming tout8.sh, written in the vault of
                # the file's own project, was refused because the session cwd was another
                # project). This judgement only ADDS settlements: the ordinary settle still
                # applies to ALL written paths exactly as before lot 54 (0.4.2 lot 5); git
                # gestures untouched.
                outside = []
                if write_paths and isinstance(entry, dict):
                    import vault_locate
                    cwd_root, cwd_vault = vault_locate.resolve(entry.get("cwd", ""))
                    if cwd_vault and cwd_root:
                        cwd_abs = os.path.realpath(os.path.normpath(cwd_root))
                        outside = [p for p in write_paths
                                   if not os.path.realpath(os.path.normpath(p)).startswith(cwd_abs + os.sep)]
                if landed(command, entry, pending_since):
                    import entry_scope  # an entry settles only what it names (2026-12-03, 2026-12-08)
                    named = entry_named(entry, command)
                    # 2026-12-09 (0.4.8 lot 24): the entry the guard wrote itself at the end of the
                    # turn ("Gestes du tour (auto)") settles the gestures it lists -- never a
                    # decision said in the conversation.
                    auto = isinstance(entry, dict) and entry.get("auto_entry") is True
                    # lot 54b: the ordinary settle applies to ALL written paths, exactly as
                    # before lot 54 (no regression); the outside judgement below only ADDS a
                    # settlement for an outside path this settle left unsettled
                    waiting = write_paths
                    write_paths = settle_bulk(entry_scope.settle(write_paths, named), made, named)
                    twins = same_name_elsewhere(waiting, write_paths, log_vaults(command, entry.get("cwd", "")))
                    write_paths = [p for p in waiting if p in write_paths or p in twins
                                   or made_elsewhere(("write", p, None, os.path.dirname(p)), entry, command)]
                    # 2026-12-08 lot 10: a distinctive word carried by at least two DISTINCT
                    # pending gestures settles neither of them alone (an entry saying
                    # "auth alpha committed" must not settle the commit auth beta either).
                    # Identical pending texts stay settleable by one entry, as before.
                    distinct_git = list(dict.fromkeys(item[1] for item in pending if item[0] == "git"))
                    shared = set()
                    if len(distinct_git) > 1:
                        word_counts = {}
                        for t in distinct_git:
                            for w in set(entry_scope.distinctive_words(t)):
                                word_counts[w] = word_counts.get(w, 0) + 1
                        shared = {w for w, c in word_counts.items() if c >= 2}
                    # a decision said in the conversation is settled only by an accepted entry
                    # that lands after it and names a distinctive word of the decision
                    # (2026-12-08, lot 2)
                    pending = [item for item in pending
                               if item[0] == "write" or made_elsewhere(item, entry, command)
                               or (item[0] == "git" and not entry_scope.names_gesture(
                                       item[1], named, shared=shared,
                                       extra=pending_extra.get(item[1])))
                               or (item[0] == "said"
                                   and (auto or not settles_decision(item[1], named)))]
                    if not write_paths:
                        pending = [item for item in pending if item[0] != "write"]
                    pending_since = pending_since if pending else None
                if outside:
                    # lot 54 (kept by lot 54b as an ADDITION only): each outside path STILL
                    # UNSETTLED after the ordinary settle may settle here, judged from where
                    # the FILE lives: landed() with the cwd replaced by the nearest existing
                    # folder of the path -- the vault of that project if it has one, any named
                    # vault otherwise. The path settles only when the entry names it
                    # (entry_scope). A path the ordinary settle already settled is skipped.
                    import entry_scope
                    named = entry_named(entry, command)
                    by_folder = set(write_paths) - set(settle_bulk(write_paths, made, named))
                    for path in list(outside):
                        if path not in write_paths:
                            continue
                        folder = os.path.dirname(os.path.realpath(os.path.normpath(path)))
                        while folder and not os.path.isdir(folder):
                            parent = os.path.dirname(folder)
                            if parent == folder:
                                break
                            folder = parent
                        alt = dict(entry)
                        alt["cwd"] = folder
                        if landed(command, alt, pending_since) and (path in by_folder or not entry_scope.settle([path], named)) \
                                and not made_elsewhere(("write", path, None, folder), entry, command):
                            write_paths.remove(path)
                    if not write_paths:
                        pending = [item for item in pending if item[0] != "write"]
                        pending_since = pending_since if pending else None
                away = [item for item in pending if other_vault(item, entry)]
                if away:  # "git -C ../beta commit": the note of that commit is in the memory of beta (2026-12-24, 0.5.9)
                    import entry_scope
                    named = entry_named(entry, command)
                    for item in away:
                        alt = dict(entry, cwd=item[3])
                        if entry_scope.names_gesture(item[1], named) and landed(command, alt, pending_since):
                            pending.remove(item)
                    pending_since = pending_since if pending else None
    if named_minutes and pending:
        # 2026-12-09 (0.4.7): an entry naming this session settles every gesture of this
        # session dated at its minute or before -- the renvoi of a whole session.
        pending = [item for item in pending
                   if not (item[2] is not None and any(n >= item[2] for n in named_minutes))]
    result = []
    write_line_done = False
    for kind, text, _minute, *repo in pending:
        if kind == "write":
            if write_paths and not write_line_done:
                names = bulk_names(write_paths, made)
                result.append(Gesture("write: " + ", ".join(names)))
                result[-1].paths, result[-1].names = list(write_paths), names
                write_line_done = True
        elif kind == "said":
            result.append("decision said: " + text)
        else:
            result.append(Gesture(text))
            result[-1].repo = repo[0] if repo else ""
    return result


def executed_writes(entries):
    """Absolute paths of the finished Edit/Write calls that count as gestures."""
    return [path for _, kind, path in executed_calls(entries) if kind == "write"]


def trace_only(files):
    # 2026-12-09 (lot 33): committing the vault is tidying the memory itself, not a project
    # gesture — every file inside a vault folder counts, not only vault/log.md (the vault holds
    # its own structure: 01-context/.../raw/ each with a .keep). A stray backup like
    # vault/log.md.bak is not the memory itself: it keeps its own entry (pinned since the base).
    if not files:
        return False
    for item in files:
        normalized = item.replace("\\", "/")
        if not (normalized.startswith("vault/") or "/vault/" in normalized):
            return False
        if normalized.endswith(".bak"):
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
    "          2026-12-08 a commit hidden in sh -c, bash -c, eval or an echo piped to sh was invisible, an MCP tool that writes was never a gesture, and a journal call sitting in a longer command settled everything around it: wrapped_payloads() reads the wrapped text, mcp_gesture() names the MCP write, and an entry settles only its own text (entry_text).\n"
    "          2026-12-08 a decision said in the conversation (\"we decided\", \"on garde\") waited for no entry at all: said_decision() reads the prompt events, and the first accepted entry after it settles it.\n"
    "          2026-12-08 lot 8: a commit sitting after 120 characters of preparation was named by the head of the command (\"echo step00...\"), so no entry naming it could settle it, in the pending list and in manques.jsonl alike: gesture_text() starts the text at the gesture itself, or at the wrapped payload that carries it.\n"
    "          2026-12-08 lot 2: any accepted entry settled a said decision whatever it said, a conditional (\"si on garde...\") and a marker quoted in a report blocked the turn, and \"Je choisis PostgreSQL\" went unseen: said_decision() reads the whole sentence (no letter lost), ignores si/if sentences, requests (\"je veux que tu\"), quoted spans and pasted text over 1500 characters; an entry settles a said decision only by naming one of its distinctive words.\n"
    "          2026-12-08 lot 4: an MCP action that acts under another verb (execute_sql, send_message) passed without an entry, and a Bash call that only read was held a write to an unknown target: MCP_WRITE_WORDS names those verbs, MCP_READ_PREFIXES keeps a read-only action out, and an unknown target framed by two snapshots that saw no change is not a write.\n"
    "          2026-12-08 lot 11: bash ci.sh committing or tagging held no gesture at all - the command text holds no git word and the commit empties git status without changing a byte: snapshot_refs() reads what the two snapshots saw HEAD and the refs do (snap_refs on the tool_after line) and missing_log injects it only when the command text names no git gesture, so a text gesture is never doubled.\n"
    "          2026-12-08 lot 12: a call whose two instantanes never ran (delay over, project too big, snapshot file gone or unreadable) looked like \"nothing changed\": opaque_call() notes such a command by its own name. reads_only() keeps the commands the existing rules read as read-only (ls, cat, grep, git status, ...) a silence, and a folder without git - which has no instantane to miss - stays untouched.\n"
    "          2026-12-08 lot 14: \"faisons-le\", \"c'est parti\", \"allons-y\", \"on valide\" went unseen as decisions, a decision cited between backticks or typographic quotes blocked the turn, and a decision said after 1500 characters of prompt was cut away with the rest of the text: DECISION_MARKERS names those phrasings, QUOTE_SPANS covers backticks and typographic quotes, a long prompt is read whole, and REPORTED_SPEECH skips a sentence reporting what someone else wrote.\n"
    "          2026-12-08 lot 17: every command of a session recorded before the snapshot framing (no instantane was ever attempted there) was claimed opaque - a real close went from 3 problems to 202: opaque_call() now claims a command only when the line carries the snap_tried marker session_log writes when a snapshot is attempted; without the marker the command stays what the old rules saw.\n"
    "          2026-12-08 lot 18: a sentence sitting in the middle of a 26 000-character pasted report was taken for a decision, and the same git merge --ff-only fix/0.4.0 run twice was settled by no entry naming it (its word was shared with another pending gesture): said_decision() reads a long prompt at its two ends (1500 characters each), never in the middle, and an entry naming a repeated gesture in full - every distinctive word and the verb - settles every copy of it (entry_scope, lot 18).\n"
)


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--notice":
        sys.stdout.write(NOTICE)
        sys.exit(0)
    else:
        sys.stdout.write("usage: r1_rules.py --notice | --autotest\n")
        sys.exit(2)


if __name__ == "__main__":
    import exit_log
    exit_log.run(main, "r1_rules", sys.argv[1:])
