#!/usr/bin/env python3
"""journal_guard.py — the short shell rule (0.5, 2026-12-10).

Replaces ~6 000 lines that tried to guess every write a shell command could make: 49 refusals
from 04/12 to 10/12, about 46 of them false, no real damage ever stopped (approved by the maintainer on 10/12).
Only the obvious writes are read: > >> &> | tee, rm, mv, cp, ln, install, rsync, touch, truncate,
sed -i. A target built from a variable the command assigned itself is resolved (lot 41); anything
else (python -c, a script, an unassigned variable) is left to the snapshots of session_log,
which see what really changed in a git project. The guard never refuses what it cannot read.
"""
import os
import re
import shlex
import shutil
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import quote_mask
import shell_quotes

SETTINGS_FILES = ("preferences.json", "models.json", "engines.json", "anonymization.json",
                  "model_notes.json", "memory_declined.json")
FILE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
READER_HEADS = {"cat", "head", "tail", "less", "more", "wc", "grep", "egrep", "fgrep", "rg", "jq",
                "ls", "stat", "file", "du", "diff", "cmp", "shasum", "sha256sum", "md5", "md5sum",
                "readlink", "realpath", "basename", "dirname", "test", "[", "echo", "printf", "cut",
                "sort", "tr", "comm", "join", "paste", "uniq", "pwd", "date", "which", "true", "false", "seq",
                # 2026-12-24 (0.5.8): waiting and leaving a loop change nothing
                "sleep", "break", "continue", ":", "read", "pgrep", "ps"}
GIT_READERS = {"add", "commit", "diff", "log", "status", "show", "rev-parse", "blame", "shortlog",
               "describe", "ls-files", "branch",
               # 2026-12-11 (lot 47): git archive hands its archive to a pipe and writes nothing here
               "archive"}
# what gh only shows (2026-12-24, 0.5.8); "gh api" and every other subcommand may act and stay out
GH_READERS = {"pr": {"checks", "view", "list", "diff", "status"}, "run": {"list", "view", "watch"},
              "issue": {"list", "view", "status"}, "release": {"list", "view"}}
ALL_ARGS = {"rm", "unlink", "touch", "truncate", "tee", "mv"}   # every operand is written
MODE_FIRST = {"chmod", "chown", "chgrp"}                        # the first operand is a mode
LAST_ARG = {"cp", "ln", "install", "rsync"}                     # the destination is written
# the line of a heredoc whose body a shell runs: bash <<E, or cat <<E | sh
_SH = r"\s*(?:\w+=\S*\s+|sudo\s+)*(?:\S*/)?(?:ba|z|da)?sh(?:\s+(?:-s\b[^|;&]*|-\S*|\d?>+\s*\S+))*\s*"
SHELL_READS = re.compile(r"(?:^|[|;&(])" + _SH + r"<<|<<.*\|" + _SH + r"(?:$|[;&|)])")
VARREF = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)")
ASSIGN_WORD = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", re.S)


def protected_paths(home, settings):
    """The sealwiki state files, the session logs, Claude's settings and the guard's own code."""
    paths = []
    names = ["delegations.jsonl", "guard.json", "blocks", "setup-manifest.json", "setup-backups",
             "sessions", "sessions-anchors", *SETTINGS_FILES,
             os.path.join("~", ".claude", "settings.json"), os.path.dirname(os.path.abspath(__file__))]
    if shutil.which("sealwiki"):
        names.append(os.path.realpath(shutil.which("sealwiki")))
    for extra in (settings.get("delegation_logs") or [], [settings.get("audit_log") or ""]):
        names += [extra] if isinstance(extra, str) else list(extra)
    for p in names:
        if p:
            p = os.path.expanduser(p)
            p = p if os.path.isabs(p) else os.path.join(home, p)
            if p not in paths:
                paths.append(p)
    return paths


def normal(path, cwd):
    path = re.sub(r"^\$\{?HOME\}?/", "~/", path)
    path = os.path.expanduser(path)
    return os.path.realpath(path if os.path.isabs(path) else os.path.join(cwd or os.getcwd(), path))


def fold(path):
    return unicodedata.normalize("NFC", os.path.realpath(path)).casefold()


def same_path(a, b):
    if fold(a) == fold(b):
        return True
    try:
        sa, sb = os.stat(a), os.stat(b)
    except OSError:
        return False
    return (sa.st_dev, sa.st_ino) == (sb.st_dev, sb.st_ino)


def under(p, px):
    return same_path(p, px) or fold(p).startswith(fold(px) + os.sep)


def is_vault_journal(path):
    """A log.md with a SCHEMA.md or an overview.md in its folder or an ancestor (never ~ or /)."""
    if unicodedata.normalize("NFC", os.path.basename(path)).casefold() != "log.md":
        return False
    stop = {os.sep, os.path.expanduser("~"), os.path.realpath(os.path.expanduser("~"))}
    d = os.path.dirname(path)
    while d and d not in stop and os.path.dirname(d) != d:
        if any(os.path.isfile(os.path.join(d, m)) for m in ("SCHEMA.md", "overview.md")):
            return True
        d = os.path.dirname(d)
    return False


def is_protected(path, protected, cwd):
    p = normal(path, cwd)
    return os.path.basename(p) == ".reading.json" or is_vault_journal(p) \
        or any(under(p, normal(x, cwd)) for x in protected)


def lift(command):
    """(the command without its heredoc bodies, the bodies a shell runs). Any other body is data:
    JavaScript or Python held by a heredoc names no file (2026-12-16, lot 58)."""
    text, bodies = shell_quotes.extract_heredocs(command)
    return text, [b["body"] for b in bodies if SHELL_READS.search(b["line"])]


def segments(command):
    """Token lists cut on ; && || | & ( ) and newlines, read the way the shell reads them: a word
    keeps its quotes, a redirection is a lone ">" (written) or "<" (read) before its target, a file
    descriptor, a comment and a comparison are nothing (2026-12-16, lot 58). An unreadable command
    gives []."""
    text, run_bodies = lift(command)
    out, cur, word, i, n = [], [], "", 0, len(text)
    while i < n:
        c, end = text[i], 0
        if text.startswith("\\\n", i):
            i += 2
            continue
        if c == "\\":
            end = i + 2
        elif c == "'":
            end = text.find("'", i + 1) + 1 or -1
        elif c == '"':
            end = quote_mask.region_end(text, i + 1, "dquote")
        elif text.startswith("${", i):
            end = quote_mask.region_end(text, i + 2, "brace")
        elif c == "`":
            end = quote_mask.region_end(text, i + 1, "tick")
        elif text.startswith("((", i):  # (( a > b )) and $(( a > b )) compare, they write nothing
            close = quote_mask.region_end(text, i + 1, "paren")
            end = close if text[close - 2:close] == "))" else 0
        if end < 0:
            return []
        if end:
            word += text[i:end]
            i = end
            continue
        if c == "#" and not word:
            i = (text.find("\n", i) + 1 or n + 1) - 1
            continue
        if c not in " \t\n;&|()<>" or (c in "&|()<>" and "[[" in cur and "]]" not in cur):
            word += c
            i += 1
            continue
        redirect = c in "<>" or text.startswith("&>", i)
        if word and not (redirect and word.isdigit()):
            cur.append(word)
        word = ""
        if redirect:
            op = re.match(r"&>>?|>[>|&]?|<<[<-]?|<[&>]?", text[i:]).group()
            copy = re.match(r"[<>]&[\d-]", text[i:])  # 2>&1 copies a descriptor, >&file writes
            if text[i + len(op):i + len(op) + 1] != "(":  # >( ) and <( ) hold a command
                cur.append("<" if c == "<" or copy else ">")
            i += len(op)
            continue
        if c not in " \t" and cur:
            out, cur = out + [cur], []
        i += 1
    if word:
        cur.append(word)
    out += [cur] * bool(cur)
    for body in run_bodies:
        out += segments(body)
    return out


def uq(token):
    """A token without its quotes (tokens keep them so that a quoted > is not a redirection)."""
    try:
        return "".join(shlex.split(token)) if token else token
    except ValueError:
        return token


def assignments(command):
    """The values a command gives to its own variables (the words VAR=value), so that a target
    written $S/file can be named (2026-12-10, lot 41: a scratchpad write read as an unknown target)."""
    out = {}
    for seg in segments(command):
        for tok in seg:
            m = ASSIGN_WORD.match(uq(tok))
            if m:
                out[m.group(1)] = m.group(2)
    return out


def resolve(target, assigns):
    """A target with the variables the command assigned replaced. HOME and TMPDIR come from the
    environment; a variable the command never assigned stays exactly as it was."""
    def rep(m):
        name = m.group(1) or m.group(2)
        if name in assigns:
            return assigns[name]
        if name == "HOME":
            return os.path.expanduser("~")
        if name == "TMPDIR":
            return os.environ.get("TMPDIR") or "/tmp"
        return m.group(0)
    return VARREF.sub(rep, target)


def strict_reader(head, args):
    if head in READER_HEADS:
        return not (head == "sort" and any(a.startswith(("-o", "--output")) for a in args))
    if head == "sed":
        # 2026-12-11 (lot 47): sed without -i prints and writes nothing — it is a read even without
        # -n, even at the end of a pipe ("grep -n x f.txt | sed -E 's/a/b/'").
        return not any(a.startswith(("-i", "--in-place")) for a in args)
    if head == "awk":
        # awk reads, unless its own program redirects to a file ({print > "f"})
        return not any(">" in a for a in args)
    if head == "find":
        return not any(a in ("-delete", "-exec", "-execdir", "-ok", "-fprint") for a in args)
    if head == "gh":
        return len(args) > 1 and args[1] in GH_READERS.get(args[0], ())
    if head == "git":
        return bool(args) and args[0] in GIT_READERS and not any(a.startswith(("-o", "--output")) for a in args)
    return False


_strict_reader = strict_reader  # the name r1_rules used before 0.5


def _targets(tokens):
    """The raw write targets of one segment (cd handled by the caller)."""
    found, rest, i = [], [], 0
    while i < len(tokens):
        t = tokens[i]
        comparing = "[[" in rest and "]]" not in rest
        if t == ">" and i + 1 < len(tokens) and not comparing:
            nxt = uq(tokens[i + 1])
            if nxt and nxt != "/dev/null":
                found.append(nxt)
            i += 2
            continue
        if t == "<":
            i += 2
            continue
        rest.append(uq(t))
        i += 1
    while rest and re.match(r"^[A-Za-z_]\w*=", rest[0]):
        rest = rest[1:]
    if rest and rest[0] in ("sudo", "command", "env", "nohup", "time"):
        rest = rest[1:]
    if not rest:
        return found
    head, ops = os.path.basename(rest[0]), [a for a in rest[1:] if not a.startswith("-")]
    if head in ALL_ARGS:
        found += ops
    elif head in MODE_FIRST:
        found += ops[1:]
    elif head in LAST_ARG and len(ops) >= 2:
        found.append(ops[-1])
        if head == "rsync" and "--remove-source-files" in rest:
            found += ops[:-1]
    elif head == "sed" and any(a.startswith(("-i", "--in-place")) for a in rest[1:]):
        # 2026-12-11 (lot 53): the scripts of -e/--expression/-f/--file are arguments of the
        # option, not files. The files written are the operands left after each argument that
        # follows -e/--expression/-f/--file, after the glued -e<script>/--expression=<script>
        # forms, and — when no -e or -f is present — after the first operand (the script).
        # BSD sed -i '' leaves an empty suffix: ignored, as before.
        keep, skip_next, scripted = [], False, False
        for a in rest[1:]:
            if skip_next:
                skip_next = False
            elif a in ("-e", "--expression", "-f", "--file"):
                scripted = True
                skip_next = True
            elif a.startswith(("-e", "--expression", "-f", "--file")):
                scripted = True  # glued form: the script is inside the argument itself
            elif a and not a.startswith("-"):
                keep.append(a)
        found += keep if scripted else keep[1:]
    return found


def write_targets(tool, tool_input, cwd, assigns=None):
    """Absolute paths a call writes; "<unknown>" for a target built from a variable or a command.
    assigns (2026-12-10, lot 41) lets a caller pass the variables of a longer command whole;
    without it the variables of this command alone are used."""
    if tool in FILE_TOOLS:
        path = (tool_input or {}).get("file_path") or (tool_input or {}).get("notebook_path") or ""
        return [normal(path, cwd)] if path else []
    command = (tool_input or {}).get("command") if isinstance(tool_input, dict) else None
    if tool != "Bash" or not isinstance(command, str):
        return []
    out, here = [], cwd or os.getcwd()
    if assigns is None:
        assigns = assignments(command)
    for seg in segments(command):
        if seg[0] in ("cd", "pushd") and len(seg) == 2:
            there = resolve(uq(seg[1]), assigns)  # "cd $S/x" (2026-12-24: read as a folder named "$S")
            here = "" if "$" in there or "`" in there or not (here or there.startswith(("/", "~"))) else normal(there, here)
            continue
        for t in _targets(seg):
            t = resolve(t, assigns)
            t = "<unknown>" if ("$" in t and not t.startswith(("$HOME/", "${HOME}/"))) or "`" in t or not (here or t.startswith(("/", "~", "$"))) else normal(t, here)
            if t not in out:
                out.append(t)
    return out


def touched(tool, tool_input, protected, cwd, **_):
    """The protected paths a call writes. A target the rule cannot read is never refused."""
    return [t for t in write_targets(tool, tool_input, cwd)
            if t != "<unknown>" and is_protected(t, protected, cwd)]


def run_autotest():
    import tempfile
    d = os.path.realpath(tempfile.mkdtemp())
    v = os.path.join(d, "vault")
    os.makedirs(v)
    for n in ("log.md", "overview.md"):
        open(os.path.join(v, n), "w").close()
    prot = protected_paths(os.path.join(d, "home"), {})
    B = lambda c: touched("Bash", {"command": c}, prot, d)
    W = lambda c: write_targets("Bash", {"command": c}, d)
    F = lambda *names: [os.path.join(d, n) for n in names]
    cases = [
        ("echo x >> vault/log.md refused", B("echo x >> vault/log.md") == [os.path.join(v, "log.md")]),
        ("cd vault && rm log.md refused", B("cd vault && rm log.md") == [os.path.join(v, "log.md")]),
        ("Edit on log.md refused", touched("Edit", {"file_path": "vault/log.md"}, prot, d) != []),
        ("Edit on overview.md free", touched("Edit", {"file_path": "vault/overview.md"}, prot, d) == []),
        ("gh pr create with 113/113 free", B('gh pr create --body "banc 113/113, voir vault/log.md"') == []),
        ("grep in log.md free", B("grep -n x vault/log.md | head") == []),
        ("sed -i on a file is a write", W("sed -i '' s/a/b/ f.txt") == [os.path.join(d, "f.txt")]),
        ("sed -i -e names index.html only", W("sed -i '' -e 's/background: #f5f1e8;/background: #000;/' -e 's/color: #222;/color: #fff;/' index.html") == [os.path.join(d, "index.html")]),
        ("sed -i.bak names f.txt only", W("sed -i.bak 's/x/y/' f.txt") == [os.path.join(d, "f.txt")]),
        ("sed -i -e names a.txt and b.txt", W("sed -i -e 's/x/y/' a.txt b.txt") == [os.path.join(d, "a.txt"), os.path.join(d, "b.txt")]),
        ("sed -i -f names c.txt only", W("sed -i -f regles.sed c.txt") == [os.path.join(d, "c.txt")]),
        ("sed -n with a script writes nothing", W("sed -n 's/x/y/p' f.txt") == []),
        ("cp a b writes b only", W("cp a b") == [os.path.join(d, "b")]),
        ("2>/dev/null is no write", W("ls 2>/dev/null") == []),
        ("cd to a variable names the target", W("S=/tmp/x; cd $S/y; echo z > f") == [os.path.realpath("/tmp") + "/x/y/f"]),
        ("cd to an unknown variable leaves it unknown", W("cd $NOPE; echo z > f; echo z > /tmp/g") == ["<unknown>", os.path.realpath("/tmp") + "/g"]),
        ("a variable target is unknown", W('echo x > "$OUT"') == ["<unknown>"]),
        ("S=/tmp/x names the scratch target", W("S=/tmp/x; printf 'y' > $S/f")
         == [os.path.join(os.path.realpath("/tmp/x"), "f")]),
        ("unreadable quote writes nothing", W("echo 'oops") == []),
        ("tee -a under sessions refused", B("echo x | tee -a " + os.path.join(d, "home", "sessions", "a.jsonl")) != []),
        ('grep ">" a.txt writes nothing', W('grep ">" a.txt') == []),
        ("chmod +x run.sh names run.sh", W("chmod +x run.sh") == [os.path.join(d, "run.sh")]),
        ("a heredoc body is data", W("python3 - <<'E'\nf = (a) => {b}; w > innerWidth; don't\nE\nls") == []),
        ("cat > f <<'E' names f alone", W("cat > f.js <<'E'\nconst a = (x) => {y}\nE\necho z > g") == F("f.js", "g")),
        ("cat <<E > f names f alone", W("cat <<E > f.js\na > b\nE") == F("f.js")),
        ("a heredoc run by bash is shell", W("bash -s <<'E'\nrm x\necho 'a > b' > y\nE") == F("x", "y")),
        ("a heredoc piped to sh is shell", W("cat <<'E' | sh\nrm x\nE") == F("x")),
        ("a quote inside a word holds", W('tool --code="a => b > c"') == []),
        ("an escaped quote holds", W('node -e "f(\\"a\\") > b; (x) => {y}"') == []),
        ("a heredoc given to a script is data", W("bash run.sh; cat <<'E' | wc -l\na > b\nE") == []),
        ("a message by $(cat <<E) hides nothing after it",
         W("git commit -m \"$(cat <<'E'\ndon't (a > b\nE\n)\" && echo x > f") == F("f")),
        ("a comment is no command", W("ls # l'essai > b\necho x > f") == F("f")),
        ("[[ a > b ]] and $((a > b)) compare", W("[[ $a > $b ]] && echo $((a > b)) > f") == F("f")),
        ("rm f 2>/dev/null names f alone", W("rm f 2>/dev/null") == F("f")),
        ("2>&1, &> and >| ", W("a 2>&1; b &> f; c >| g; d >> h 2>&1") == F("f", "g", "h")),
        ("a write inside $( ) is seen", W("x=$(cp a b)") == F("b")),
        ("sed -n is a reader", strict_reader("sed", ["-n", "1p", "f"])),
        ("sed -i is not", not strict_reader("sed", ["-i", "s/a/b/", "f"])),
        ("git status is a reader", strict_reader("git", ["status"])),
        ("gh pr checks is a reader", strict_reader("gh", ["pr", "checks", "7"])),
        ("gh pr merge and gh api are not", not strict_reader("gh", ["pr", "merge", "7"]) and not strict_reader("gh", ["api", "x"])),
        ("python is not a reader", not strict_reader("python3", ["x.py"])),
    ]
    bad = [n for n, ok in cases if not ok]
    for n, ok in cases:
        print(("PASS " if ok else "FAIL ") + n)
    print("ALL PASS (%d)" % len(cases) if not bad else "FAILED %d" % len(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    if "--autotest" in sys.argv:
        sys.exit(run_autotest())
    print(__doc__)
