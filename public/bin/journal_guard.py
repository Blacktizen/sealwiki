#!/usr/bin/env python3
"""journal_guard.py — the short shell rule (0.5, 2026-12-10).

Replaces ~6 000 lines that tried to guess every write a shell command could make: 49 refusals
from 04/12 to 10/12, about 46 of them false, no real damage ever stopped (Michel said yes on 10/12).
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

SETTINGS_FILES = ("preferences.json", "models.json", "engines.json", "anonymization.json",
                  "model_notes.json", "memory_declined.json")
FILE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
READER_HEADS = {"cat", "head", "tail", "less", "more", "wc", "grep", "egrep", "fgrep", "rg", "jq",
                "ls", "stat", "file", "du", "diff", "cmp", "shasum", "sha256sum", "md5", "md5sum",
                "readlink", "realpath", "basename", "dirname", "test", "[", "echo", "printf", "cut",
                "sort", "tr", "comm", "join", "paste", "uniq", "pwd", "date", "which", "true"}
GIT_READERS = {"add", "commit", "diff", "log", "status", "show", "rev-parse", "blame", "shortlog",
               "describe", "ls-files", "branch",
               # 2026-12-11 (lot 47): git archive hands its archive to a pipe and writes nothing here
               "archive"}
ALL_ARGS = {"rm", "unlink", "touch", "truncate", "tee", "mv"}   # every operand is written
MODE_FIRST = {"chmod", "chown", "chgrp"}                        # the first operand is a mode
LAST_ARG = {"cp", "ln", "install", "rsync"}                     # the destination is written
REDIRECT = re.compile(r"^\d*(>>?|&>>?|>\|)$")
SEP = {";", "&&", "||", "|", "&", "\n", "(", ")"}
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


def segments(command):
    """Token lists cut on ; && || | & and newlines. An unreadable command gives []."""
    lex = shlex.shlex(command.replace("\n", " ; "), posix=False, punctuation_chars=";&|()<>")
    lex.whitespace_split = True
    try:
        tokens = list(lex)
    except ValueError:
        return []
    out, cur = [], []
    for t in tokens:
        if t in SEP:
            out, cur = out + [cur] * bool(cur), []
        else:
            cur.append(t)
    return out + [cur] * bool(cur)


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
    if head == "git":
        return bool(args) and args[0] in GIT_READERS and not any(a.startswith(("-o", "--output")) for a in args)
    return False


_strict_reader = strict_reader  # the name r1_rules used before 0.5


def _targets(tokens):
    """The raw write targets of one segment (cd handled by the caller)."""
    found, rest, i = [], [], 0
    while i < len(tokens):
        t = tokens[i]
        if (REDIRECT.match(t) or t in (">", ">>")) and i + 1 < len(tokens):
            nxt = tokens[i + 1]
            if nxt in (">", "|"):       # >> and >| arrive as two tokens
                i += 1
                nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
            nxt = uq(nxt)
            if nxt and not nxt.startswith("&") and nxt != "/dev/null":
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
            here = normal(uq(seg[1]), here)
            continue
        for t in _targets(seg):
            t = resolve(t, assigns)
            t = "<unknown>" if ("$" in t and not t.startswith(("$HOME/", "${HOME}/"))) or "`" in t else normal(t, here)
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
        ("a variable target is unknown", W('echo x > "$OUT"') == ["<unknown>"]),
        ("S=/tmp/x names the scratch target", W("S=/tmp/x; printf 'y' > $S/f")
         == [os.path.join(os.path.realpath("/tmp/x"), "f")]),
        ("unreadable quote writes nothing", W("echo 'oops") == []),
        ("tee -a under sessions refused", B("echo x | tee -a " + os.path.join(d, "home", "sessions", "a.jsonl")) != []),
        ('grep ">" a.txt writes nothing', W('grep ">" a.txt') == []),
        ("chmod +x run.sh names run.sh", W("chmod +x run.sh") == [os.path.join(d, "run.sh")]),
        ("sed -n is a reader", strict_reader("sed", ["-n", "1p", "f"])),
        ("sed -i is not", not strict_reader("sed", ["-i", "s/a/b/", "f"])),
        ("git status is a reader", strict_reader("git", ["status"])),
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
