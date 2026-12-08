#!/usr/bin/env python3
"""Memory bench: every way a decision or a change could be forgotten, replayed with the plugin's REAL hooks
(hooks/hooks.json) in a throw-away HOME. Each scenario states what sealwiki must catch.
Banc mémoire : chaque façon d'oublier une décision ou un changement, rejouée avec les vrais crochets.
usage: python3 bench/memory_bench.py [<sealwiki repo root>] [scenario...]   (exit 0 = all PASS)"""
import glob, json, os, shutil, subprocess, sys, tempfile, time
args = [a for a in sys.argv[1:]]
root = os.path.abspath(args.pop(0)) if args and os.path.isdir(args[0]) else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
want = set(args)
BIN = os.path.join(root, "public", "bin")
BANC = tempfile.mkdtemp(prefix="sealwiki-memory-bench-")
HOME = os.path.join(BANC, "home")
os.makedirs(HOME)
ENV = {k: v for k, v in os.environ.items() if not k.startswith(("SEALWIKI", "GIT_", "CLAUDE_"))}
ENV.update(HOME=HOME, SEALWIKI_HOME=os.path.join(HOME, ".sealwiki"), SEALWIKI_LANG="en", PYTHONDONTWRITEBYTECODE="1",
           GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
results = []


def report(sc, name, good, detail=""):
    results.append(good)
    print(("PASS " if good else "FAIL ") + sc + " · " + name + ("" if good else " :: " + str(detail)[:400]))


def hooks(event):
    h = json.load(open(os.path.join(root, "hooks", "hooks.json")))["hooks"].get(event, [])
    return [x["command"].replace("${CLAUDE_PLUGIN_ROOT}", root) for b in h for x in b["hooks"]]


def fire(event, payload, cwd):
    out = []
    for cmd in hooks(event):
        p = subprocess.run(cmd, shell=True, input=json.dumps(payload), capture_output=True, text=True, env=ENV, cwd=cwd, timeout=120)
        out.append(p.stdout + p.stderr)
    return "\n".join(out)


n = [0]


def tool(session, cwd, name, inp):
    """One full tool call: PreToolUse, the real effect (if allowed), PostToolUse."""
    n[0] += 1
    base = {"session_id": session, "cwd": cwd, "transcript_path": "", "tool_name": name, "tool_use_id": "t%d" % n[0], "tool_input": inp}
    pre = fire("PreToolUse", dict(base, hook_event_name="PreToolUse"), cwd)
    if '"deny"' in pre:
        return "deny"
    resp = {}
    if name == "Bash":
        r = subprocess.run(inp["command"], shell=True, capture_output=True, text=True, env=ENV, cwd=cwd)
        resp = {"stdout": r.stdout, "stderr": r.stderr, "exit": r.returncode}
    elif name == "Write" or name.startswith("mcp__") and "path" in inp:
        f = inp.get("file_path") or inp.get("path")
        os.makedirs(os.path.dirname(f), exist_ok=True)
        open(f, "w").write(inp.get("content", "x"))
        resp = {"ok": True}
    elif name == "Read":
        resp = {"content": open(inp["file_path"]).read() if os.path.exists(inp["file_path"]) else ""}
    fire("PostToolUse", dict(base, hook_event_name="PostToolUse", tool_response=resp), cwd)
    return "ok"


def start(s, cwd):
    return fire("SessionStart", {"session_id": s, "cwd": cwd, "hook_event_name": "SessionStart", "source": "startup", "transcript_path": ""}, cwd)


def prompt(s, cwd, text):
    return fire("UserPromptSubmit", {"session_id": s, "cwd": cwd, "hook_event_name": "UserPromptSubmit", "prompt": text, "transcript_path": ""}, cwd)


def stop(s, cwd):
    return fire("Stop", {"session_id": s, "cwd": cwd, "hook_event_name": "Stop", "stop_hook_active": False, "transcript_path": ""}, cwd)


def blocked(out):
    return '"block"' in out


def jadd(vault, title, *fields, when=None):
    cmd = "python3 " + os.path.join(BIN, "journal_add.py") + " --vault " + vault + ' --title "' + title + '"'
    for f in fields:
        cmd += ' --field "' + f + '"'
    if when:
        cmd += ' --when "' + when + '"'
    return cmd


def sw(*a, cwd=None):
    p = subprocess.run([sys.executable, "-I", os.path.join(BIN, "sealwiki.py")] + list(a), capture_output=True, text=True, env=ENV, cwd=cwd)
    return p.returncode, p.stdout + p.stderr


def mkproj(name):
    p = os.path.join(BANC, name)
    os.makedirs(p)
    subprocess.run(["git", "init", "-q", p], env=ENV)
    subprocess.run([sys.executable, "-I", os.path.join(BIN, "sealwiki.py"), "init", "--name", name], cwd=p, env=ENV, capture_output=True)
    return p, os.path.join(p, "vault")


def ready(s, p, v):
    """A started session that has read the overview (the reading lock) and logged nothing yet."""
    start(s, p)
    tool(s, p, "Read", {"file_path": os.path.join(v, "overview.md")})


def run(sc):
    return not want or sc in want


# a — a torn last line in the session log must not blind R1
if run("a"):
    p, v = mkproj("torn")
    ready("sa", p, v)
    logs = glob.glob(os.path.join(HOME, ".sealwiki", "sessions", "*", "sa.jsonl"))
    report("a", "session log found", len(logs) == 1, logs)
    if logs:
        with open(logs[0], "a") as f:
            f.write('{"seq": 99, "kind": "tool", "half')
    tool("sa", p, "Write", {"file_path": os.path.join(p, "app.py"), "content": "x\n"})
    tool("sa", p, "Bash", {"command": "git add app.py && git commit -qm feat-a"})
    s = stop("sa", p)
    report("a", "after a torn line, a write and a commit without entry still block the turn", blocked(s), s[:300])
    c, o = sw("close", "--check", "--project", p, "--session", "sa")
    report("a", "after a torn line, close --check refuses", c != 0, o[-300:])

# b — one unrelated entry must not settle several git gestures
if run("b"):
    p, v = mkproj("settle")
    ready("sb", p, v)
    open(os.path.join(p, "a.txt"), "w").write("a\n")
    tool("sb", p, "Bash", {"command": "git add a.txt && git commit -qm feat-a"})
    tool("sb", p, "Bash", {"command": "git tag v1"})
    tool("sb", p, "Bash", {"command": jadd(v, "typo fixed", "Decision=nothing related")})
    s = stop("sb", p)
    report("b", "an unrelated entry leaves the commit and the tag pending", blocked(s) and "commit" in s and "tag" in s, s[:300])
    tool("sb", p, "Bash", {"command": jadd(v, "feature a committed and tagged v1", "Decision=commit feat-a, tag v1")})
    s = stop("sb", p)
    report("b", "an entry naming the commit and the tag settles them", not blocked(s), s[:300])

# c — a gap from an earlier session is not erased by any later entry
if run("c"):
    p, v = mkproj("gaps")
    os.makedirs(os.path.join(p, ".sealwiki"), exist_ok=True)
    with open(os.path.join(p, ".sealwiki", "manques.jsonl"), "w") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "session": "old", "geste": "git push origin main"}) + "\n")
    time.sleep(1.1)
    subprocess.run(jadd(v, "unrelated note", "Decision=nothing"), shell=True, env=ENV, cwd=p, capture_output=True)
    c, o = sw("close", "--check", "--project", p)
    report("c", "an unrelated entry does not settle an old gap", c != 0 and "push" in o, o[-300:])
    subprocess.run(jadd(v, "pushed main to origin", "Decision=git push origin main done"), shell=True, env=ENV, cwd=p, capture_output=True)
    c, o = sw("close", "--check", "--project", p)
    report("c", "an entry naming the push settles the gap", c == 0, o[-300:])
    c2, o2 = sw("doctor", "--project", p)
    report("c", "doctor agrees with close (gaps line not red)", not any(l.startswith(("ROUGE  manques", "FAIL  gaps", "FAIL   gaps")) for l in o2.splitlines()), o2[-400:])

# d — dates of entries cannot go to the future or backwards
if run("d"):
    p, v = mkproj("when")
    r = subprocess.run(jadd(v, "future note", "Decision=x", when="2099-01-01 00:00"), shell=True, env=ENV, cwd=p, capture_output=True, text=True)
    report("d", "an entry dated in the future is refused", r.returncode != 0 and "2099" not in open(os.path.join(v, "log.md")).read(), r.stdout + r.stderr)
    r = subprocess.run(jadd(v, "past note", "Decision=x", when="2001-01-01 00:00"), shell=True, env=ENV, cwd=p, capture_output=True, text=True)
    report("d", "an entry dated before the last one is refused", r.returncode != 0 and "2001-01-01" not in open(os.path.join(v, "log.md")).read(), r.stdout + r.stderr)

# e — gestures hidden in wrappers, in MCP tools, or next to a journal call are still seen
if run("e"):
    p, v = mkproj("wrap")
    open(os.path.join(p, "a.txt"), "w").write("a\n")
    cases = (("sh -c", "Bash", {"command": "sh -c 'git add a.txt && git commit -qm feat-a'"}, "commit"),
             ("bash -c", "Bash", {"command": "bash -c 'echo secret > b.txt'"}, "b.txt"),
             ("eval", "Bash", {"command": "eval 'git tag v9'"}, "tag"),
             ("MCP write", "mcp__filesystem__write_file", {"path": os.path.join(p, "c.txt"), "content": "c"}, "filesystem"),
             ("write next to a journal call", "Bash", {"command": "echo hack > d.txt; " + jadd(v, "note", "Decision=nothing")}, "d.txt"))
    for i, (name, tname, inp, word) in enumerate(cases):
        s_id = "se%d" % i
        ready(s_id, p, v)
        tool(s_id, p, tname, inp)
        s = stop(s_id, p)
        report("e", name + ": the turn is blocked and names it", blocked(s) and word in s, s[:300])
        subprocess.run(jadd(v, "settle " + name, "Decision=settled " + word + " (" + name + ")", "Files=a.txt b.txt c.txt d.txt"), shell=True, env=ENV, cwd=p, capture_output=True)

# f — an unreadable gap file refuses writes (fails closed)
if run("f"):
    p, v = mkproj("gapfile")
    ready("sf", p, v)
    os.makedirs(os.path.join(p, ".sealwiki"), exist_ok=True)
    with open(os.path.join(p, ".sealwiki", "manques.jsonl"), "w") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "session": "s0", "geste": "git push"}) + "\n[]\n")
    st = tool("sf", p, "Write", {"file_path": os.path.join(p, "app.py"), "content": "x"})
    report("f", "an open gap plus a non-object line still refuses writes", st == "deny")

# g — close --check covers every session of the project
if run("g"):
    p, v = mkproj("two")
    ready("sgA", p, v)
    ready("sgB", p, v)
    tool("sgA", p, "Write", {"file_path": os.path.join(p, "app.py"), "content": "x"})
    time.sleep(1.2)
    tool("sgB", p, "Read", {"file_path": os.path.join(v, "overview.md")})
    c, o = sw("close", "--check", "--project", p)
    report("g", "close --check sees the gesture of the other session", c != 0 and "app.py" in o, o[-300:])

# h — journal_add never leaves a broken journal, and a torn journal can be repaired
if run("h"):
    p, v = mkproj("safe")
    log = os.path.join(v, "log.md")
    before = open(log).read()
    r = subprocess.run([sys.executable, os.path.join(BIN, "journal_add.py"), "--vault", v, "--title", "t", "--field", "Decision=a\n<!-- chain seq=7 prev=x hash=y -->"],
                       capture_output=True, text=True, env=ENV, cwd=p)
    report("h", "an entry that would break the chain is refused and nothing is written", r.returncode != 0 and open(log).read() == before, r.stdout + r.stderr)
    with open(log, "a") as f:
        f.write("\n## [2026-12-08 01:00] half writ")
    c, o = sw("repair", "--project", p)
    c2, o2 = sw("check", "--project", p)
    report("h", "repair removes a torn last entry and the chain is valid again", c == 0 and c2 == 0, o + o2)
    r = subprocess.run(jadd(v, "after repair", "Decision=ok"), shell=True, env=ENV, cwd=p, capture_output=True, text=True)
    report("h", "journal_add works after repair", r.returncode == 0, r.stdout + r.stderr)

# i — a .git file (worktree or submodule) is a project boundary
if run("i"):
    sys.path.insert(0, BIN)
    import vault_locate
    app = os.path.join(BANC, "app")
    os.makedirs(os.path.join(app, "vault"))
    open(os.path.join(app, "vault", "log.md"), "w").write("")
    os.makedirs(os.path.join(app, ".git"))
    sub = os.path.join(app, "libs", "other")
    os.makedirs(sub)
    open(os.path.join(sub, ".git"), "w").write("gitdir: ../../.git/modules/other\n")
    r = vault_locate.resolve(sub)
    report("i", "a submodule (.git file) is not attached to the parent project", r[1] != os.path.join(app, "vault"), r)

# j — init keeps local state out of git
if run("j"):
    p, v = mkproj("ignore")
    gi = os.path.join(p, ".gitignore")
    report("j", "init lists .sealwiki/ in .gitignore", os.path.exists(gi) and ".sealwiki/" in open(gi).read())

# k — a decision said in the conversation must reach the journal
if run("k"):
    p, v = mkproj("said")
    ready("sk", p, v)
    prompt("sk", p, "OK, we decided: we go with SQLite, not JSON.")
    s = stop("sk", p)
    report("k", "a decision said in the prompt blocks the turn until it is logged", blocked(s), s[:300])
    tool("sk", p, "Bash", {"command": jadd(v, "SQLite instead of JSON", "Decision=SQLite")})
    s = stop("sk", p)
    report("k", "an entry written after the prompt settles it", not blocked(s), s[:300])
    prompt("sk", p, "Can you show me the content of app.py?")
    s = stop("sk", p)
    report("k", "an ordinary question does not block", not blocked(s), s[:300])

# l — no false gesture: a chmod mode is not a file, the app's own UI tools are not writes
if run("l"):
    p, v = mkproj("nofalse")
    open(os.path.join(p, "run.sh"), "w").write("echo\n")
    ready("sl", p, v)
    tool("sl", p, "Bash", {"command": "chmod +x run.sh"})
    s = stop("sl", p)
    report("l", "chmod +x names run.sh, never a file called +x", blocked(s) and "run.sh" in s and "+x" not in s, s[:300])
    subprocess.run(jadd(v, "run.sh made executable", "Decision=chmod run.sh"), shell=True, env=ENV, cwd=p, capture_output=True)
    ready("sl2", p, v)
    tool("sl2", p, "mcp__ccd_turn__update_plan", {"steps": ["a"]})
    tool("sl2", p, "mcp__Claude_Browser__computer", {"action": "left_click"})
    s = stop("sl2", p)
    report("l", "the app's own tools (ccd_*, Claude_*) are not write gestures", not blocked(s), s[:300])

# m — only a sealed close (close --seal, with its Manifeste field) moves the close window
if run("m"):
    p, v = mkproj("lightclose")
    ready("smA", p, v)
    tool("smA", p, "Write", {"file_path": os.path.join(p, "app.py"), "content": "x"})
    old = time.time() - 180  # session A ended three minutes before the light close
    for f in glob.glob(os.path.join(HOME, ".sealwiki", "sessions", "*", "smA.jsonl")):
        os.utime(f, (old, old))
    subprocess.run(jadd(v, "clôture scellée", "Décision=closing without the strict check"), shell=True, env=ENV, cwd=p, capture_output=True)
    c, o = sw("close", "--check", "--project", p)
    report("m", "a close entry without a manifest does not hide an earlier session's gesture", c != 0 and "app.py" in o, o[-300:])

# n — a long command whose commit comes after 120 characters is still settled by an entry naming the commit
if run("n"):
    p, v = mkproj("long")
    open(os.path.join(p, "a.txt"), "w").write("a\n")
    ready("sn", p, v)
    pad = "; ".join("echo step%02d-of-a-long-preparation > /dev/null" % i for i in range(6))
    tool("sn", p, "Bash", {"command": pad + "; git add a.txt && git commit -qm feat-long"})
    s = stop("sn", p)
    report("n", "a long command with a commit blocks the turn", blocked(s), s[:300])
    tool("sn", p, "Bash", {"command": jadd(v, "commit feat-long", "Decision=git commit of a.txt")})
    s = stop("sn", p)
    report("n", "an entry naming the commit settles it", not blocked(s), s[:300])
    c, o = sw("close", "--check", "--project", p)
    report("n", "and the close agrees", c == 0, o[-300:])

shutil.rmtree(BANC, ignore_errors=True)
print("ALL PASS (%d)" % len(results) if all(results) else "FAIL (%d/%d)" % (sum(results), len(results)))
sys.exit(0 if all(results) else 1)
