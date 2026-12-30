#!/usr/bin/env python3
"""Memory bench: every way a decision or a change could be forgotten, replayed with the plugin's REAL hooks
(hooks/hooks.json) in a throw-away HOME. Each scenario states what sealwiki must catch.
Banc mémoire : chaque façon d'oublier une décision ou un changement, rejouée avec les vrais crochets.
usage: python3 bench/memory_bench.py [<sealwiki repo root>] [scenario...]   (exit 0 = all PASS)"""
import re
import time
import datetime, glob, json, os, shutil, subprocess, sys, tempfile, time
args = [a for a in sys.argv[1:]]
root = os.path.abspath(args.pop(0)) if args and os.path.isdir(args[0]) else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
want = set(args)
if not want:  # each scenario in its own process and its own home, several at once: none leans on what another left
    from concurrent.futures import ThreadPoolExecutor
    names = re.findall(r'(?m)^if run\("(\w+)"\):', open(os.path.abspath(__file__), encoding="utf-8").read())
    with ThreadPoolExecutor(min(8, (os.cpu_count() or 2) + 1)) as pool:
        done = list(pool.map(lambda name: subprocess.run([sys.executable, os.path.abspath(__file__), root, name], capture_output=True, text=True), names))
    good = bad = 0
    for name, one in zip(names, done):
        lines = one.stdout.splitlines()
        passed, failed = sum(l.startswith("PASS ") for l in lines), sum(l.startswith("FAIL ") for l in lines)
        broken = one.returncode != 0 and not failed or not passed + failed
        good, bad = good + passed, bad + failed + broken
        print("\n".join(lines[:-1]) + ("\nFAIL " + name + " · the scenario broke off :: " + (one.stdout + one.stderr)[-1500:] if broken else ""))
    print("ALL PASS (%d)" % good if not bad else "FAIL (%d/%d)" % (good, good + bad))
    sys.exit(1 if bad else 0)
BIN = os.path.join(root, "public", "bin")
BANC = tempfile.mkdtemp(prefix="sealwiki-memory-bench-")
HOME = os.path.join(BANC, "home")
os.makedirs(HOME)
ENV = {k: v for k, v in os.environ.items() if not k.startswith(("SEALWIKI", "GIT_", "CLAUDE_"))}
ENV.update(HOME=HOME, SEALWIKI_HOME=os.path.join(HOME, ".sealwiki"), SEALWIKI_LANG="en", SEALWIKI_LATEST="", PYTHONDONTWRITEBYTECODE="1",
           GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="init.defaultBranch", GIT_CONFIG_VALUE_0="main",  # the same git everywhere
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
        r = subprocess.run(inp["command"], shell=True, executable=shutil.which("bash"), capture_output=True, text=True, env=ENV, cwd=cwd)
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
    if "--commit" in a and p.returncode == 0 and scene[0] in IN_GIT:
        by_hand(a[a.index("--project") + 1])
    return p.returncode, p.stdout + p.stderr


def mkproj(name):
    p = os.path.join(BANC, name)
    os.makedirs(p)
    subprocess.run(["git", "init", "-q", p], env=ENV)
    subprocess.run([sys.executable, "-I", os.path.join(BIN, "sealwiki.py"), "init", "--name", name], cwd=p, env=ENV, capture_output=True)
    if scene[0] in IN_GIT:
        in_git(p)
    return p, os.path.join(p, "vault")


# Before 0.6.0 the memory was in git, and those projects still are: these scenarios keep playing them.
IN_GIT = {"aw", "az", "bz", "cb", "cc", "cg", "cj", "cn", "ct", "cw", "cx", "cy"}
scene = [""]


def in_git(p):
    os.remove(os.path.join(p, "vault", ".gitignore"))
    subprocess.run(["git", "-C", p, "add", "vault"], env=ENV)


def by_hand(p):
    """What the close did before 0.6.0: the memory committed, alone."""
    who = dict(ENV, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    subprocess.run(["git", "-C", p, "add", "vault"], env=who, capture_output=True)
    subprocess.run(["git", "-C", p, "commit", "-qm", "Project memory: session closed", "--", "vault"], env=who, capture_output=True)


def ready(s, p, v):
    """A started session that has read the overview (the reading lock) and logged nothing yet."""
    start(s, p)
    tool(s, p, "Read", {"file_path": os.path.join(v, "overview.md")})


def run(sc):
    scene[0] = sc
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
    report("h", "a line that looks like a seal is kept as plain text, the chain holds", r.returncode == 0 and "chain seq=7" in open(log).read() and sw("check", "--project", p)[0] == 0, r.stdout + r.stderr)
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

# o — an entry naming one commit does not settle another commit
if run("o"):
    p, v = mkproj("twocommits")
    open(os.path.join(p, "a.txt"), "w").write("a\n")
    open(os.path.join(p, "b.txt"), "w").write("b\n")
    ready("so", p, v)
    tool("so", p, "Bash", {"command": "git add a.txt && git commit -qm feat-alpha"})
    tool("so", p, "Bash", {"command": "git add b.txt && git commit -qm feat-beta"})
    tool("so", p, "Bash", {"command": jadd(v, "commit feat-alpha", "Decision=a.txt committed as feat-alpha")})
    s = stop("so", p)
    report("o", "the second commit stays pending", blocked(s) and "feat-beta" in s, s[:300])
    tool("so", p, "Bash", {"command": jadd(v, "commit feat-beta", "Decision=b.txt committed as feat-beta")})
    s = stop("so", p)
    report("o", "an entry naming the second commit settles it", not blocked(s), s[:300])

# p — an entry naming one file does not settle another file of the same folder
if run("p"):
    p, v = mkproj("samedir")
    ready("sp", p, v)
    tool("sp", p, "Write", {"file_path": os.path.join(p, "src", "alpha.py"), "content": "a"})
    tool("sp", p, "Write", {"file_path": os.path.join(p, "src", "beta.py"), "content": "b"})
    tool("sp", p, "Bash", {"command": jadd(v, "src/alpha.py written", "Files=src/alpha.py")})
    s = stop("sp", p)
    report("p", "beta.py stays pending", blocked(s) and "beta.py" in s, s[:300])

# q — a decision is settled only by an entry about it
if run("q"):
    p, v = mkproj("saidwhat")
    ready("sq", p, v)
    prompt("sq", p, "OK, we decided: we go with SQLite, not JSON.")
    tool("sq", p, "Bash", {"command": jadd(v, "README typo", "Decision=spelling fixed")})
    s = stop("sq", p)
    report("q", "an unrelated entry does not settle the decision", blocked(s), s[:300])
    tool("sq", p, "Bash", {"command": jadd(v, "storage", "Decision=SQLite instead of JSON")})
    s = stop("sq", p)
    report("q", "an entry about SQLite settles it", not blocked(s), s[:300])

# r — what a script or find -delete really changes is seen
if run("r"):
    p, v = mkproj("script")
    os.makedirs(os.path.join(p, "scripts"))
    open(os.path.join(p, "scripts", "upd.py"), "w").write("open('config.toml', 'w').write('mode = 1\\n')\n")
    open(os.path.join(p, "scripts", "rebuild.sh"), "w").write("echo built > out.txt\n")
    open(os.path.join(p, "scripts", "show.py"), "w").write("print('hello')\n")
    open(os.path.join(p, "junk.tmp"), "w").write("x\n")
    subprocess.run("git add -A && git commit -qm base", shell=True, cwd=p, env=ENV, capture_output=True)
    cases = (("python script", "python3 scripts/upd.py", "config.toml"),
             ("shell script", "bash scripts/rebuild.sh", "out.txt"),
             ("find -delete", "find . -name '*.tmp' -delete", "junk.tmp"))
    for i, (name, cmd, word) in enumerate(cases):
        ready("sr%d" % i, p, v)
        tool("sr%d" % i, p, "Bash", {"command": cmd})
        s = stop("sr%d" % i, p)
        report("r", name + ": the turn is blocked and names " + word, blocked(s) and word in s, s[:300])
        subprocess.run(jadd(v, "settle " + name, "Files=" + word), shell=True, env=ENV, cwd=p, capture_output=True)
    ready("sr9", p, v)
    tool("sr9", p, "Bash", {"command": "python3 scripts/show.py"})
    s = stop("sr9", p)
    report("r", "a script that changes nothing does not block", not blocked(s), s[:300])

# s — MCP tools: a mutating verb outside the old list is seen, and two calls are two gestures
if run("s"):
    p, v = mkproj("mcp")
    for i, tname in enumerate(("mcp__postgres__execute_sql", "mcp__chat__send_message")):
        ready("ss%d" % i, p, v)
        tool("ss%d" % i, p, tname, {"query": "INSERT INTO t VALUES (1)", "text": "hi"})
        s = stop("ss%d" % i, p)
        report("s", tname + " blocks the turn", blocked(s), s[:300])
        subprocess.run(jadd(v, "settle " + tname, "Decision=" + tname.split("__")[1] + " " + tname.split("__")[2]), shell=True, env=ENV, cwd=p, capture_output=True)
    ready("ss9", p, v)
    tool("ss9", p, "mcp__filesystem__write_file", {"path": os.path.join(p, "one.txt"), "content": "1"})
    tool("ss9", p, "mcp__filesystem__write_file", {"path": os.path.join(p, "two.txt"), "content": "2"})
    tool("ss9", p, "Bash", {"command": jadd(v, "filesystem write_file one.txt", "Files=one.txt")})
    s = stop("ss9", p)
    report("s", "the second MCP write (two.txt) stays pending", blocked(s) and "two.txt" in s, s[:300])

# t — an entry written in another project's vault is no proof for this project
if run("t"):
    pa, va = mkproj("projA")
    pb, vb = mkproj("projB")
    open(os.path.join(pa, "a.txt"), "w").write("a\n")
    ready("st", pa, va)
    tool("st", pa, "Bash", {"command": "git add a.txt && git commit -qm feature-x"})
    tool("st", pa, "Bash", {"command": jadd(vb, "git commit feature-x", "Decision=feature-x committed")})
    s = stop("st", pa)
    report("t", "an entry in project B's vault does not settle project A's commit", blocked(s), s[:300])

# u — what is not a decision does not block; plain choices do
if run("u"):
    p, v = mkproj("words")
    texts = (("conditional", "Si quelqu'un demande si on garde l'ancien format, réponds non.", False),
             ("asking to compare", "Je veux que tu compares SQLite et PostgreSQL avant de choisir. Aucune décision n'est prise.", False),
             ("quoted", "Le rapport cite « we go with… » et « je valide » comme exemples.", False),
             ("pasted report", "Voici le rapport :\n\n" + "Le banc vérifie des formulations. " * 60 + "\nL'utilisateur écrit : OK, we decided: we go with SQLite.", False),
             ("je choisis", "Je choisis PostgreSQL pour ce projet.", True),
             ("on prend", "On prend PostgreSQL.", True))
    for i, (name, text, want_block) in enumerate(texts):
        ready("su%d" % i, p, v)
        prompt("su%d" % i, p, text)
        s = stop("su%d" % i, p)
        report("u", name + (" blocks" if want_block else " does not block"), blocked(s) == want_block, s[:300])
        if blocked(s):
            subprocess.run(jadd(v, "settle " + name, "Decision=PostgreSQL SQLite format"), shell=True, env=ENV, cwd=p, capture_output=True)

# v — ordinary network commands are not file writes
if run("v"):
    p, v = mkproj("net")
    ready("sv", p, v)
    for name, cmd in (("curl --max-time", "true || curl -s --max-time 5 http://127.0.0.1:9/x"),
                      ("ssh user@host", "true || ssh -o ConnectTimeout=8 user@127.0.0.1 'echo hi'")):
        st = tool("sv", p, "Bash", {"command": cmd})
        report("v", name + " is not refused", st != "deny")
    s = stop("sv", p)
    report("v", "and does not block the turn", not blocked(s), s[:300])

# w — a commit whose message comes from a file, or run with -C and variables, is settled by naming the commit
if run("w"):
    p, v = mkproj("msgfile")
    open(os.path.join(p, "a.txt"), "w").write("a\n")
    open(os.path.join(BANC, "m1.txt"), "w").write("feat: lot one\n")
    ready("sw", p, v)
    tool("sw", p, "Bash", {"command": "W=" + p + "; git -C $W add a.txt && git -C $W commit -q -F " + os.path.join(BANC, "m1.txt") + " && git -C $W log --oneline -1 && git -C $W status --short"})
    tool("sw", p, "Bash", {"command": jadd(v, "lot one committed", "Decision=git commit of lot one")})
    s = stop("sw", p)
    report("w", "a commit -F is settled by an entry naming the commit", not blocked(s), s[:300])
    c, o = sw("close", "--check", "--project", p)
    report("w", "and the close agrees", c == 0, o[-300:])
    open(os.path.join(p, "b.txt"), "w").write("b\n")
    subprocess.run("git checkout -qb fix/9.9.9 && git add b.txt && git commit -qm b && git checkout -q -", shell=True, cwd=p, env=ENV, capture_output=True)
    tool("sw", p, "Bash", {"command": "git -C " + p + " merge --ff-only fix/9.9.9"})
    tool("sw", p, "Bash", {"command": jadd(v, "merged", "Decision=git merge --ff-only of 9.9.9 into main")})
    s = stop("sw", p)
    report("w", "a merge is settled by an entry naming its branch's last part", not blocked(s), s[:300])

# x — a call refused at PreToolUse is not a gesture; a < or > held by quotes is not a redirection
if run("x"):
    p, v = mkproj("refused")
    open(os.path.join(p, "a.txt"), "w").write("a\n<unknown>\n")
    ready("sx", p, v)
    st = tool("sx", p, "Bash", {"command": "sed -i 's/# log/log/' " + os.path.join(v, "log.md")})
    report("x", "the guard really refuses the write on vault/log.md", st == "deny", st)
    s = stop("sx", p)
    report("x", "the refused call does not block the turn", not blocked(s), s[:300])
    for f in glob.glob(os.path.join(p, ".sealwiki", "instantanes", "*")):
        os.utime(f, (time.time() - 1000, time.time() - 1000))  # 0.5.9: a recent one may belong to a sub-agent still running
    stop("sx", p)
    snaps = glob.glob(os.path.join(p, ".sealwiki", "instantanes", "*"))
    report("x", "the refused call leaves no snapshot behind", snaps == [], snaps)
    c, o = sw("close", "--check", "--project", p)
    report("x", "close --check passes with only the refused call in the session", c == 0, o[-300:])
    for sid, cmd, what, refused in (("sx2", "grep -v 'x\\|^<unknown>' a.txt", "a < inside quotes is not a write", False),
                                    ("sx3", 'grep ">" a.txt', 'a > inside double quotes is not a write', False),
                                    ("sx4", "grep '>' a.txt", "a > inside single quotes is not a write", False),
                                    ("sx5", 'grep -c ">" vault/overview.md', 'a > inside quotes is not refused', True)):
        ready(sid, p, v)
        st = tool(sid, p, "Bash", {"command": cmd})
        if refused:
            report("x", what, st != "deny", st)
        s = stop(sid, p)
        report("x", what + ", and the turn is not blocked", not blocked(s), s[:300])

# z — a commit or a tag made by a script run by its name is a gesture the two snapshots see
if run("z"):
    p, v = mkproj("scriptgit")
    open(os.path.join(p, "a.txt"), "w").write("a\n")
    open(os.path.join(p, "ci.sh"), "w").write("git add a.txt && git commit -qm 'feat: by script'\n")
    ready("sz", p, v)
    tool("sz", p, "Bash", {"command": "bash ci.sh"})
    s = stop("sz", p)
    report("z", "a commit made by ci.sh blocks the turn, and names the commit",
           blocked(s) and "feat: by script" in s, s[:300])
    tool("sz", p, "Bash", {"command": jadd(v, "commit feat: by script", "Decision=git commit feat: by script")})
    s = stop("sz", p)
    report("z", "an entry naming the commit unblocks the turn", not blocked(s), s[:300])
    open(os.path.join(p, "tag.sh"), "w").write("git tag v9.9.9\n")
    ready("sz2", p, v)
    tool("sz2", p, "Bash", {"command": "bash tag.sh"})
    s = stop("sz2", p)
    report("z", "a tag made by a script blocks the turn, and names the tag",
           blocked(s) and "v9.9.9" in s, s[:300])
    tool("sz2", p, "Bash", {"command": jadd(v, "tag v9.9.9", "Decision=git tag v9.9.9")})
    s = stop("sz2", p)
    report("z", "an entry naming the tag unblocks the turn", not blocked(s), s[:300])
    ready("sz3", p, v)
    tool("sz3", p, "Bash", {"command": "echo hello"})
    s = stop("sz3", p)
    report("z", "a Bash that touches no git does not block the turn", not blocked(s), s[:300])

# y — exact identity of a gesture: a word common to two gestures settles neither
if run("y"):
    p, v = mkproj("authpair")
    open(os.path.join(p, "a.txt"), "w").write("a\n")
    open(os.path.join(p, "b.txt"), "w").write("b\n")
    ready("sy", p, v)
    tool("sy", p, "Bash", {"command": 'git add a.txt && git commit -qm "auth alpha"'})
    tool("sy", p, "Bash", {"command": 'git add b.txt && git commit -qm "auth beta"'})
    tool("sy", p, "Bash", {"command": jadd(v, "auth alpha committed", "Decision=auth alpha committed")})
    s = stop("sy", p)
    report("y", "the turn stays blocked while auth beta has no entry naming it",
           blocked(s) and "auth beta" in s, s[:300])
    tool("sy", p, "Bash", {"command": jadd(v, "commit auth beta", "Decision=commit auth beta")})
    s = stop("sy", p)
    report("y", "an entry naming the full message of beta settles it", not blocked(s), s[:300])
    p2, v2 = mkproj("nearname")
    ready("sy2", p2, v2)
    tool("sy2", p2, "Write", {"file_path": os.path.join(p2, "app.py"), "content": "x"})
    tool("sy2", p2, "Bash", {"command": jadd(v2, "not_app.py note", "Files=not_app.py")})
    s = stop("sy2", p2)
    report("y", "an entry naming not_app.py does not settle the write to app.py",
           blocked(s) and "app.py" in s, s[:300])
    p3, v3 = mkproj("twoqueries")
    ready("sy3", p3, v3)
    tool("sy3", p3, "mcp__postgres__execute_sql", {"query": "INSERT INTO t VALUES (1)"})
    tool("sy3", p3, "mcp__postgres__execute_sql", {"query": "INSERT INTO t VALUES (2)"})
    tool("sy3", p3, "Bash", {"command": jadd(v3, "execute_sql INSERT INTO t VALUES (1)",
                                           "Decision=execute_sql INSERT INTO t VALUES (1)")})
    s = stop("sy3", p3)
    report("y", "an entry citing one query leaves the other execute_sql pending",
           blocked(s) and "(2)" in s, s[:300])

# aa — a snapshot that is missing, unreadable or too late makes the command opaque: it is named by its own name
if run("aa"):
    p, v = mkproj("snapgone")
    open(os.path.join(p, "gen.sh"), "w").write("echo made > out.txt\n")
    ENV0 = dict(ENV, SEALWIKI_SNAP_LIMIT="0")  # the snapshot delay is already over

    def fire0(event, payload, cwd, env):
        out = []
        for cmd in hooks(event):
            q = subprocess.run(cmd, shell=True, input=json.dumps(payload), capture_output=True, text=True,
                               env=env, cwd=cwd, timeout=120)
            out.append(q.stdout + q.stderr)
        return "\n".join(out)

    def tool0(session, cwd, name, inp, env):
        n[0] += 1
        base = {"session_id": session, "cwd": cwd, "transcript_path": "", "tool_name": name,
                "tool_use_id": "t%d" % n[0], "tool_input": inp}
        pre = fire0("PreToolUse", dict(base, hook_event_name="PreToolUse"), cwd, env)
        if '"deny"' in pre:
            return "deny", base
        resp = {}
        if name == "Bash":
            r = subprocess.run(inp["command"], shell=True, executable=shutil.which("bash"), capture_output=True, text=True, env=env, cwd=cwd)
            resp = {"stdout": r.stdout, "stderr": r.stderr, "exit": r.returncode}
        elif name == "Read":
            resp = {"content": open(inp["file_path"]).read() if os.path.exists(inp["file_path"]) else ""}
        fire0("PostToolUse", dict(base, hook_event_name="PostToolUse", tool_response=resp), cwd, env)
        return "ok", base

    def ready0(session, cwd, vault, env):
        fire0("SessionStart", {"session_id": session, "cwd": cwd, "hook_event_name": "SessionStart",
                               "source": "startup", "transcript_path": ""}, cwd, env)
        tool0(session, cwd, "Read", {"file_path": os.path.join(vault, "overview.md")}, env)

    def stop0(session, cwd):
        return fire0("Stop", {"session_id": session, "cwd": cwd, "hook_event_name": "Stop",
                              "stop_hook_active": False, "transcript_path": ""}, cwd, ENV)

    # (a) the snapshot delay is over: no before-snapshot was ever taken
    ready0("saa1", p, v, ENV0)
    tool0("saa1", p, "Bash", {"command": "bash gen.sh"}, ENV0)
    s = stop0("saa1", p)
    report("aa", "(a) an expired snapshot: bash gen.sh blocks the turn and is named by its command",
           blocked(s) and "gen.sh" in s, s[:300])
    tool0("saa1", p, "Bash", {"command": jadd(v, "gen.sh run", "Decision=bash gen.sh ran with no snapshot")}, ENV)
    s = stop0("saa1", p)
    report("aa", "(a) an entry naming gen.sh unblocks the turn", not blocked(s), s[:300])

    # (b) the before-snapshot is erased between PreToolUse and PostToolUse
    ready0("saa2", p, v, ENV)
    n[0] += 1
    tid = "t%d" % n[0]
    inp = {"command": "bash gen.sh"}
    base = {"session_id": "saa2", "cwd": p, "transcript_path": "", "tool_name": "Bash",
            "tool_use_id": tid, "tool_input": inp}
    fire0("PreToolUse", dict(base, hook_event_name="PreToolUse"), p, ENV)
    snap = os.path.join(p, ".sealwiki", "instantanes", tid + ".json")
    report("aa", "(b) the before-snapshot really existed before being erased", os.path.isfile(snap), snap)
    if os.path.isfile(snap):
        os.remove(snap)
    r = subprocess.run(inp["command"], shell=True, executable=shutil.which("bash"), capture_output=True, text=True, env=ENV, cwd=p)
    fire0("PostToolUse", dict(base, hook_event_name="PostToolUse",
                              tool_response={"stdout": r.stdout, "stderr": r.stderr, "exit": r.returncode}), p, ENV)
    s = stop0("saa2", p)
    report("aa", "(b) an erased snapshot: bash gen.sh blocks the turn and is named by its command",
           blocked(s) and "gen.sh" in s, s[:300])
    tool0("saa2", p, "Bash", {"command": jadd(v, "gen.sh run again",
                                              "Decision=bash gen.sh ran with its snapshot erased")}, ENV)
    s = stop0("saa2", p)
    report("aa", "(b) an entry naming gen.sh unblocks the turn", not blocked(s), s[:300])

    # (c) a command the existing rules read as read-only stays a silence, even with no snapshot
    ready0("saa3", p, v, ENV0)
    tool0("saa3", p, "Bash", {"command": "ls -la && cat gen.sh && grep -c made out.txt"}, ENV0)
    s = stop0("saa3", p)
    report("aa", "(c) ls / cat / grep with no snapshot do not block the turn", not blocked(s), s[:300])

# ab — no false blocks: a read-only SQL call is not a gesture, "put" inside "compute" is not
# a verb, and a nested project (its own vault) stays out of the parent's close
if run("ab"):
    # (a) execute_sql: a SELECT / WITH ... SELECT / EXPLAIN reads, an UPDATE writes
    p, v = mkproj("sql")
    ready("sab1", p, v)
    for q in ("select count(*) from t",
              "with recent as (select id from t) select * from recent",
              "explain select id from t"):
        tool("sab1", p, "mcp__postgres__execute_sql", {"query": q})
    s = stop("sab1", p)
    report("ab", "(a) execute_sql reading (select / with...select / explain) does not block the turn",
           not blocked(s), s[:300])
    tool("sab1", p, "mcp__postgres__execute_sql", {"query": "update t set a=1"})
    s = stop("sab1", p)
    # the gesture of a single MCP call is named by its base text ("postgres execute_sql"),
    # as the existing autotest 11 fixes it; the query joins only repeated calls (lot 1)
    report("ab", "(a) execute_sql with an UPDATE blocks the turn and names it",
           blocked(s) and "execute_sql" in s, s[:300])

    # (b) mutating verbs are whole words of the tool name: "put" inside "compute" is not one
    p2, v2 = mkproj("compute")
    ready("sab2", p2, v2)
    tool("sab2", p2, "mcp__x__compute_stats", {"table": "t"})
    s = stop("sab2", p2)
    report("ab", "(b) mcp__x__compute_stats does not block the turn", not blocked(s), s[:300])
    tool("sab2", p2, "mcp__x__put_item", {"name": "k"})
    s = stop("sab2", p2)
    report("ab", "(b) mcp__x__put_item blocks the turn and names it",
           blocked(s) and "put_item" in s, s[:300])

    # (c) a project nested in the parent, with its own vault, stays out of the parent's close
    p3, v3 = mkproj("nestparent")
    c = os.path.join(p3, "child")
    cv = os.path.join(c, "vault")
    os.makedirs(c)
    subprocess.run(["git", "init", "-q", c], env=ENV)
    subprocess.run([sys.executable, "-I", os.path.join(BIN, "sealwiki.py"), "init", "--name", "child"],
                   cwd=c, env=ENV, capture_output=True)
    ready("sab3", c, cv)
    tool("sab3", c, "Write", {"file_path": os.path.join(c, "notes.md"), "content": "x"})
    tool("sab3", c, "Bash", {"command": jadd(cv, "notes.md written in child", "Files=notes.md")})
    s = stop("sab3", c)
    report("ab", "(c) the child's gesture settled in the child's vault does not block the child's turn",
           not blocked(s), s[:300])
    ready("sab4", p3, v3)
    c4, o4 = sw("close", "--check", "--project", p3)
    report("ab", "(c) close --check of the parent passes with the child's gesture settled in its own vault",
           c4 == 0, o4[-300:])
    report("ab", "(c) close --check of the parent does not cite the child's vault",
           cv not in o4, o4[-300:])

# ac — decisions said naturally: "on garde", "on valide" block the
# turn; a decision cited between backticks or typographic quotes does not; a decision said after
# 3000 characters of neutral prompt blocks
if run("ac"):
    p, v = mkproj("natural")
    # 2026-12-24 (0.5.9): "c'est parti", "allons-y", "faisons-le" are talk, not decisions (the request is kept whole anyway)
    phrases = (("on garde", "on garde PostgreSQL.", "Decision=PostgreSQL"),
               ("on valide", "on valide le plan B.", "Decision=plan B validated"))
    for i, (name, text, field) in enumerate(phrases):
        sid = "sac%d" % i
        ready(sid, p, v)
        prompt(sid, p, text)
        s = stop(sid, p)
        report("ac", "(a) \"" + name + "\" blocks the turn", blocked(s), s[:300])
        tool(sid, p, "Bash", {"command": jadd(v, "settle " + name, field)})
        s = stop(sid, p)
        report("ac", "(a) an entry sharing a distinctive word unblocks \"" + name + "\"",
               not blocked(s), s[:300])
    p2, v2 = mkproj("natquoted")
    ready("sac4", p2, v2)
    prompt("sac4", p2, "il a \\u00e9crit `on valide le plan B`")
    s = stop("sac4", p2)
    report("ac", "(b) a decision cited between backticks does not block", not blocked(s), s[:300])
    ready("sac5", p2, v2)
    prompt("sac5", p2, "il a \\u00e9crit \\u2018on valide le plan B\\u2019")
    s = stop("sac5", p2)
    report("ac", "(b) a decision cited between typographic quotes does not block",
           not blocked(s), s[:300])
    p3, v3 = mkproj("natsaid")
    ready("sac6", p3, v3)
    filler = "This paragraph describes routine work on the project. " * 60
    prompt("sac6", p3, filler + "on valide le plan C.")
    s = stop("sac6", p3)
    report("ac", "(c) a decision said after 3000 neutral characters blocks the turn",
           blocked(s), s[:300])

# ad — files git ignores are seen by the two snapshots: the root (depth 1) and config/ only
if run("ad"):
    p, v = mkproj("ignores")
    open(os.path.join(p, ".gitignore"), "w").write(".sealwiki/\n*.env\nconfig/\nbuild/\n")
    open(os.path.join(p, "mk1.sh"), "w").write("printf 'secret\\n' > .env\n")
    ready("sad1", p, v)
    tool("sad1", p, "Bash", {"command": "bash mk1.sh"})
    s = stop("sad1", p)
    report("ad", "(a) a script writing .env at the root (git-ignored) blocks the turn",
           blocked(s), s[:300])
    open(os.path.join(p, "mk2.sh"), "w").write("mkdir -p config && printf 'a = 1\\n' > config/app.toml\n")
    tool("sad1", p, "Bash", {"command": "bash mk2.sh"})
    s = stop("sad1", p)
    report("ad", "(b) a script writing config/app.toml (git-ignored) blocks the turn",
           blocked(s), s[:300])
    open(os.path.join(p, "mk3.sh"), "w").write("mkdir -p build && printf 'obj\\n' > build/x.o\n")
    ready("sad2", p, v)
    tool("sad2", p, "Bash", {"command": "bash mk3.sh"})
    s = stop("sad2", p)
    report("ad", "(c) a script writing build/x.o (ignored, outside the root and config/) does not block the turn",
           not blocked(s), s[:300])

# ae — a gesture made in a nested project (its own vault) by a session whose cwd is the
# parent: the entry written in the nested project's vault settles it; the same writes with
# no entry anywhere are still claimed by the parent's close
if run("ae"):
    p, v = mkproj("closeparent")
    c = os.path.join(p, "sous")
    cv = os.path.join(c, "vault")
    os.makedirs(c)
    subprocess.run(["git", "init", "-q", c], env=ENV)
    subprocess.run([sys.executable, "-I", os.path.join(BIN, "sealwiki.py"), "init", "--name", "sous"],
                   cwd=c, env=ENV, capture_output=True)
    ready("sae1", p, v)
    tool("sae1", p, "Write", {"file_path": os.path.join(c, "SKILL.md"), "content": "x"})
    tool("sae1", p, "Write", {"file_path": os.path.join(cv, "overview.md"), "content": "y"})
    s = stop("sae1", p)
    report("ae", "(a) writes to sous/SKILL.md and sous/vault/overview.md block the turn",
           blocked(s) and "SKILL.md" in s, s[:300])
    tool("sae1", p, "Bash", {"command": jadd(cv, "sous SKILL.md and overview.md written",
                                            "Files=sous/SKILL.md sous/vault/overview.md")})
    s = stop("sae1", p)
    report("ae", "(a) the entry in the nested project's vault unblocks the turn",
           not blocked(s), s[:300])
    c1, o1 = sw("close", "--check", "--project", p)
    report("ae", "(a) close --check of the parent passes with the nested project's gestures settled in its vault",
           c1 == 0, o1[-300:])
    # witness: the same writes with no entry anywhere are still claimed by the parent's close
    ready("sae2", p, v)
    tool("sae2", p, "Write", {"file_path": os.path.join(c, "SKILL.md"), "content": "z"})
    tool("sae2", p, "Write", {"file_path": os.path.join(cv, "overview.md"), "content": "w"})
    c2, o2 = sw("close", "--check", "--project", p)
    report("ae", "(b) the same writes with no entry anywhere are still claimed by the parent's close",
           c2 != 0 and "SKILL.md" in o2, o2[-300:])

# af — a session from before the snapshot marker: its Bash calls were never framed by an
# instantane and never attempted one. Such a command is not opaque. The two lines of the call
# are written directly into the session log, the way an old session wrote them: same format as
# session_log, chain included, via its functions, with no snapshot trace and no marker.
if run("af"):
    p, v = mkproj("oldschool")
    open(os.path.join(p, "gen.sh"), "w").write("echo made > out.txt\n")
    ready("saf", p, v)
    subprocess.run("bash gen.sh", shell=True, capture_output=True, text=True, env=ENV, cwd=p)
    sys.path.insert(0, BIN)
    import datetime
    import session_event
    import session_log
    saved = {k: os.environ.get(k) for k in ("SEALWIKI_HOME", "SEALWIKI_SESSIONS", "SEALWIKI_ANCHORS")}
    os.environ["SEALWIKI_HOME"] = ENV["SEALWIKI_HOME"]
    os.environ.pop("SEALWIKI_SESSIONS", None)
    os.environ.pop("SEALWIKI_ANCHORS", None)
    try:
        now = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        session_log.append("saf", session_event.build(
            {"session_id": "saf", "cwd": p, "hook_event_name": "PreToolUse",
             "tool_name": "Bash", "tool_use_id": "told", "tool_input": {"command": "bash gen.sh"}},
            now, v, []))
        session_log.append("saf", session_event.build(
            {"session_id": "saf", "cwd": p, "hook_event_name": "PostToolUse",
             "tool_name": "Bash", "tool_use_id": "told",
             "tool_response": {"stdout": "made\n", "stderr": "", "exit": 0}},
            now, v, []))
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
    c, o = sw("close", "--check", "--project", p)
    report("af", "a command of a session without the snapshot marker: close --check passes",
           c == 0, o[-300:])

# ag — a repeated identical gesture is one gesture: one entry naming it settles every copy,
# even when its distinctive word is shared with another pending gesture (the real session:
# git merge --ff-only fix/0.4.0 run twice, one entry naming fix/0.4.0). And a long prompt is
# read at its two ends (1500 characters each), never in the middle.
if run("ag"):
    p, v = mkproj("repeat")
    ready("sag1", p, v)
    tool("sag1", p, "Bash", {"command": "git commit -q --allow-empty -m same"})
    tool("sag1", p, "Bash", {"command": "git commit -q --allow-empty -m same"})
    s = stop("sag1", p)
    report("ag", "(a) two identical commits block the turn", blocked(s), s[:300])
    tool("sag1", p, "Bash", {"command": jadd(v, "commit same", "Decision=commit same settled")})
    s = stop("sag1", p)
    report("ag", "(a) one entry naming the repeated commit settles both copies", not blocked(s), s[:300])
    # the real session shape: the repeated gesture's word is shared with another pending gesture
    tool("sag1", p, "Bash", {"command": "git commit -q --allow-empty -m same"})
    tool("sag1", p, "Bash", {"command": 'git commit -q --allow-empty -m "same branch"'})
    s = stop("sag1", p)
    report("ag", "(a) the repeated commit, shared with another gesture, blocks the turn",
           blocked(s), s[:300])
    tool("sag1", p, "Bash", {"command": jadd(v, "commit same settled again", "Decision=commit same settled")})
    s = stop("sag1", p)
    report("ag", "(a) the entry naming the repeated commit settles every copy of it",
           blocked(s) and "same branch" in s and "allow-empty -m same" not in s, s[:300])
    tool("sag1", p, "Bash", {"command": jadd(v, "commit same branch", "Decision=commit same branch")})
    s = stop("sag1", p)
    report("ag", "(a) naming the other commit settles it too", not blocked(s), s[:300])
    p2, v2 = mkproj("longmiddle")
    ready("sag2", p2, v2)
    neutral = "This paragraph describes routine work on the project. " * 60
    prompt("sag2", p2, neutral + "on valide le plan D." + neutral)
    s = stop("sag2", p2)
    report("ag", "(b) a decision buried in the middle of a long prompt does not block",
           not blocked(s), s[:300])
    p3, v3 = mkproj("longend")
    ready("sag3", p3, v3)
    prompt("sag3", p3, neutral + "on valide le plan E.")
    s = stop("sag3", p3)
    report("ag", "(c) a decision said at the end of a long prompt still blocks", blocked(s), s[:300])

# ah — the renvoi of a session (audit 09/12): since 0.4.7, an entry carrying even 8 hex characters
# of a session id — by chance, in unrelated text — settled ALL gaps of that session. The rule: only
# an entry FIELD named Renvoi (or Session) whose value carries the FULL id (36 chars, uuid) settles
# every gap of that session. A full id or a prefix anywhere else (title, other field) settles nothing.
# 5 manques of session S1 with 5 different commands: an entry naming ANOTHER full id settles nothing;
# S1's full id in the TITLE alone settles nothing; a Renvoi field carrying S1's full id settles them
# all; the 8-hex prefix of a second session settles nothing; a Session field carrying its full id does.
if run("ah"):
    p, v = mkproj("renvoi")
    s1 = "a1b2c3d4-5678-490a-8b1c-2d3e4f506172"
    s2 = "9fe8d7c6-0b1a-4292-8716-05e4d3c2b1a0"
    os.makedirs(os.path.join(p, ".sealwiki"), exist_ok=True)
    ts = time.strftime("%Y-%m-%dT%H:%M:%S")
    with open(os.path.join(p, ".sealwiki", "manques.jsonl"), "w") as f:
        for g in ("git commit -m renvoi1", "git push origin alpha", "scp a.txt host:/tmp",
                  "findstr settings.ini", "curl api.github.com"):
            f.write(json.dumps({"ts": ts, "session": s1, "geste": g}) + "\n")
    c, o = sw("close", "--check", "--project", p, "--session", s1)
    report("ah", "(a) five gaps of S1 block the close of S1", c != 0 and o.count("MANQUE") >= 5, o[-300:])
    subprocess.run(jadd(v, "session 1234abcd-1111-4222-8333-444444444444 renvoyee",
                        "Decision=renvoi d une autre session"), shell=True, env=ENV, cwd=p, capture_output=True)
    c, o = sw("close", "--check", "--project", p, "--session", s1)
    report("ah", "(a) an entry naming ANOTHER id settles nothing", c != 0 and o.count("MANQUE") >= 5, o[-300:])
    subprocess.run(jadd(v, "session " + s1 + " renvoyee vers son projet",
                        "Decision=renvoi de la session entiere"), shell=True, env=ENV, cwd=p, capture_output=True)
    c, o = sw("close", "--check", "--project", p, "--session", s1)
    report("ah", "(a) a full id in the title alone settles nothing", c != 0 and o.count("MANQUE") >= 5, o[-300:])
    subprocess.run(jadd(v, "renvoi de session", "Renvoi=" + s1,
                        "Decision=la session entiere est renvoyee"), shell=True, env=ENV, cwd=p, capture_output=True)
    c, o = sw("close", "--check", "--project", p, "--session", s1)
    report("ah", "(a) a Renvoi field carrying S1's full id settles every gap of S1", c == 0, o[-300:])
    with open(os.path.join(p, ".sealwiki", "manques.jsonl"), "a") as f:
        f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "session": s2,
                            "geste": "git tag v7.7.7"}) + "\n")
    subprocess.run(jadd(v, "session 9fe8d7c6 renvoyee", "Decision=renvoi par prefixe de 8 caracteres"),
                   shell=True, env=ENV, cwd=p, capture_output=True)
    c, o = sw("close", "--check", "--project", p, "--session", s2)
    report("ah", "(b) an entry naming only the 8-hex prefix settles nothing", c != 0, o[-300:])
    subprocess.run(jadd(v, "renvoi S2", "Session=" + s2,
                        "Decision=renvoi par champ Session avec l id complet"),
                   shell=True, env=ENV, cwd=p, capture_output=True)
    c, o = sw("close", "--check", "--project", p, "--session", s2)
    report("ah", "(b) a Session field carrying S2's full id settles S2's gap", c == 0, o[-300:])

# ai — gaps of ANOTHER session must not block the close of the session being closed (the real
# home folder: 102 gaps of session f1183959 blocked every later close run from that folder).
# 3 unsettled manques of S1: closing --session S2 passes and lists them as information
# (OTHER SESSION GAP); closing --session S1 is blocked; closing without a known session blocks
# as before.
if run("ai"):
    p, v = mkproj("othersession")
    s1 = "1a2b3c4d-5e6f-4708-9a0b-1c2d3e4f5060"
    s2 = "2b3c4d5e-6f70-4809-8a0b-1c2d3e4f5061"
    os.makedirs(os.path.join(p, ".sealwiki"), exist_ok=True)
    ts = time.strftime("%Y-%m-%dT%H:%M:%S")
    with open(os.path.join(p, ".sealwiki", "manques.jsonl"), "w") as f:
        for g in ("git commit -m gapai1", "git push origin beta", "git tag v8.8.8"):
            f.write(json.dumps({"ts": ts, "session": s1, "geste": g}) + "\n")
    c, o = sw("close", "--check", "--project", p, "--session", s2)
    report("ai", "(a) closing S2 is not blocked by S1's gaps, listed as OTHER SESSION GAP",
           c == 0 and "OTHER SESSION GAP" in o, o[-300:])
    c, o = sw("close", "--check", "--project", p, "--session", s1)
    report("ai", "(b) closing S1 is blocked by its own gaps", c != 0, o[-300:])
    c, o = sw("close", "--check", "--project", p)
    report("ai", "(c) closing without a known session blocks as before", c != 0, o[-300:])

# al — the closing command never counts as a gesture: sealwiki.py close --seal run from a copy of the
# plugin under another folder counted itself as a gesture without entry, which made the seal impossible.
if run("al"):
    p, v = mkproj("sealpath")
    other = os.path.join(BANC, "otherbin")
    shutil.copytree(BIN, other)
    ready("sal", p, v)

    def tool2(session, cwd, name, inp):
        n[0] += 1
        base = {"session_id": session, "cwd": cwd, "transcript_path": "", "tool_name": name,
                "tool_use_id": "t%d" % n[0], "tool_input": inp}
        pre = fire("PreToolUse", dict(base, hook_event_name="PreToolUse"), cwd)
        if '"deny"' in pre:
            return "deny", {"stdout": pre, "exit": -1}
        q = subprocess.run(inp["command"], shell=True, executable=shutil.which("bash"), capture_output=True, text=True, env=ENV, cwd=cwd)
        resp = {"stdout": q.stdout, "stderr": q.stderr, "exit": q.returncode}
        fire("PostToolUse", dict(base, hook_event_name="PostToolUse", tool_response=resp), cwd)
        return "ok", resp

    cmd = "python3 " + os.path.join(other, "sealwiki.py") + " close --seal --project " + p
    r, resp = tool2("sal", p, "Bash", {"command": cmd})
    log_txt = open(os.path.join(v, "log.md")).read()
    report("al", "(a) close --seal from a copy under another folder is not a gesture: the seal is set",
           r == "ok" and resp["exit"] == 0 and "GESTURE WITHOUT ENTRY" not in resp["stdout"]
           and "SEAL SET" in resp["stdout"] and "Manifeste:" in log_txt,
           "verdict=" + r + " exit=" + str(resp["exit"]) + " " + (resp["stdout"] + resp["stderr"])[:400])
    s = stop("sal", p)
    report("al", "(a) the closing command leaves no gesture pending: the turn is not blocked",
           not blocked(s), s[:300])

# am — a manifest that is PRESENT but unreadable, invalid JSON, or not an object must fail the check
# (audit 09/12: seal_cmd.verify_manifest returned success for all three). An absent manifest: unchanged.
if run("am"):
    p, v = mkproj("manifeste")
    mpath = os.path.join(p, ".sealwiki", "manifest.json")
    c, o = sw("check", "--project", p)
    report("am", "(a) no manifest: check unchanged", c == 0, o[-300:])
    os.makedirs(os.path.dirname(mpath), exist_ok=True)
    open(mpath, "w").write("{ not json")
    c, o = sw("check", "--project", p)
    report("am", "(b) manifest with invalid JSON: check fails with MANIFEST UNREADABLE",
           c != 0 and "MANIFEST UNREADABLE" in o, o[-300:])
    open(mpath, "w").write("[1, 2]")
    c, o = sw("check", "--project", p)
    report("am", "(c) manifest that is not an object: check fails with MANIFEST UNREADABLE",
           c != 0 and "MANIFEST UNREADABLE" in o, o[-300:])
    open(mpath, "w").write('{"raw": {}}')
    os.chmod(mpath, 0o000)
    c, o = sw("check", "--project", p)
    os.chmod(mpath, 0o644)
    report("am", "(d) manifest that cannot be read: check fails with MANIFEST UNREADABLE",
           c != 0 and "MANIFEST UNREADABLE" in o, o[-300:])
    os.remove(mpath)
    c, o = sw("check", "--project", p)
    report("am", "(e) manifest removed again: check unchanged", c == 0, o[-300:])

# an — close --check --session of another, clean session said the close was DONE while the session
# being run had gaps (audit 09/12). When --session is given, the last line must say the check is
# PARTIAL; the verdict stays that of the checked perimeter; close --seal stays global.
if run("an"):
    p, v = mkproj("partialcheck")
    s1 = "3c4d5e6f-7081-4902-8a0b-1c2d3e4f5062"
    s2 = "4d5e6f70-8192-4a03-8a0b-1c2d3e4f5063"
    os.makedirs(os.path.join(p, ".sealwiki"), exist_ok=True)
    ts = time.strftime("%Y-%m-%dT%H:%M:%S")
    with open(os.path.join(p, ".sealwiki", "manques.jsonl"), "w") as f:
        for g in ("git commit -m gapan1", "git push origin gamma"):
            f.write(json.dumps({"ts": ts, "session": s1, "geste": g}) + "\n")
    c, o = sw("close", "--check", "--project", p, "--session", s2)
    report("an", "(a) a clean session checked with --session says PARTIAL CHECK, not CLOSE DONE",
           c == 0 and "PARTIAL CHECK" in o and "CLOSE DONE" not in o, o[-300:])
    c, o = sw("close", "--check", "--project", p, "--session", s1)
    report("an", "(b) the session with its own gaps still blocks, and says PARTIAL CHECK",
           c != 0 and "PARTIAL CHECK" in o, o[-300:])
    c, o = sw("close", "--check", "--project", p)
    report("an", "(c) a check without --session blocks as before and never says PARTIAL CHECK",
           c != 0 and "PARTIAL CHECK" not in o, o[-300:])

# ao — the startup sentence carries the version; the systemMessage banner did not (audit 09/12).
# The banner must show "sealwiki " followed by VERSION, in a project and with no project open.
if run("ao"):
    c, o = sw("version")
    ver = o.split()[1] if len(o.split()) > 1 else ""
    p, v = mkproj("banner")
    q = subprocess.run([sys.executable, "-I", os.path.join(BIN, "sealwiki.py"), "doctor", "--hook"],
                       input=json.dumps({"session_id": "sao1", "cwd": p, "hook_event_name": "SessionStart",
                                         "source": "startup", "transcript_path": ""}),
                       capture_output=True, text=True, env=ENV, cwd=p)
    try:
        msg = json.loads(q.stdout).get("systemMessage", "")
    except ValueError:
        msg = q.stdout
    report("ao", "(a) the banner of a project session carries 'sealwiki ' + VERSION",
           bool(ver) and ("sealwiki " + ver) in msg, "ver=" + ver + " msg=" + msg[:300])
    q2 = subprocess.run([sys.executable, "-I", os.path.join(BIN, "sealwiki.py"), "doctor", "--hook"],
                        input=json.dumps({"session_id": "sao2", "cwd": BANC, "hook_event_name": "SessionStart",
                                          "source": "startup", "transcript_path": ""}),
                        capture_output=True, text=True, env=ENV, cwd=BANC)
    try:
        msg2 = json.loads(q2.stdout).get("systemMessage", "")
    except ValueError:
        msg2 = q2.stdout
    report("ao", "(b) the banner with no project open carries 'sealwiki ' + VERSION too",
           bool(ver) and ("sealwiki " + ver) in msg2, "ver=" + ver + " msg=" + msg2[:300])

# bt — the welcome is two plain lines (17/12): no raw command, no path, no developer detail; a guard that
# is off is still named; nothing is repeated after a compaction; the home folder never becomes a project;
# a long overview is not shown twice.
if run("bt"):
    def hello(cwd, source="startup", **env):
        q = subprocess.run([sys.executable, "-I", os.path.join(env.pop("bin", BIN), "sealwiki.py"), "doctor", "--hook"],
                           input=json.dumps({"session_id": "sbt", "cwd": cwd, "hook_event_name": "SessionStart",
                                             "source": source, "transcript_path": ""}),
                           capture_output=True, text=True, env=dict(ENV, SEALWIKI_LANG="en", **env), cwd=cwd)
        d = json.loads(q.stdout or "{}")
        return d.get("systemMessage", ""), d.get("hookSpecificOutput", {}).get("additionalContext", "")
    p, v = mkproj("welcome")
    os.makedirs(os.path.join(p, ".sealwiki"), exist_ok=True)
    with open(os.path.join(p, ".sealwiki", "manques.jsonl"), "w") as f:
        f.write(json.dumps({"session": "old", "ts": "2026-01-01T10:00:00", "geste": "git commit -q -F secret-name.txt"}) + "\n")
    msg, ctx = hello(p)
    report("bt", "(a) in a project: two lines, on and how to save", len(msg.splitlines()) == 2 and "is on ✅" in msg and "close" in msg, msg)
    report("bt", "(b) no raw command and no path in the welcome", "secret-name" not in msg and v not in msg and "python3" not in msg, msg)
    report("bt", "(c) Claude is told the same two lines and the close command", msg in ctx and "close --seal --project" in ctx and "update overview.md" in ctx
           and "n'importe" not in ctx and "utilisateur" not in ctx, ctx[:600])
    fresh = os.path.join(BANC, "fresh-bt"); os.makedirs(fresh); subprocess.run(["git", "init", "-q", fresh], env=ENV)
    new, _ = hello(fresh, SEALWIKI_HOME=os.path.join(BANC, "home-bt"))
    nv = subprocess.run([sys.executable, "-I", os.path.join(BIN, "vault_new.py"), "--root", fresh, "--name", "fresh"],
                        capture_output=True, text=True, env=ENV)
    report("bt", "(c3) a new memory in a git folder keeps .sealwiki/ out of git and says no file count",
           "12 files" not in nv.stdout and not os.path.exists(os.path.join(fresh, ".gitignore"))
           and ".sealwiki" not in subprocess.run(["git", "-C", fresh, "status", "--porcelain", "-uall"],
                                                 capture_output=True, text=True).stdout, nv.stdout)
    report("bt", "(c2) a brand-new folder: two lines, and how to save is said from the first session",
           len(new.splitlines()) == 2 and "say “close”" in new, new)
    msg, ctx = hello(p, "compact")
    report("bt", "(d) after a compaction: no welcome, the close command stays", msg == "" and "✅" not in ctx and "close --seal --project" in ctx, msg + ctx[:200])
    copy = os.path.join(BANC, "copy-bt"); shutil.copytree(os.path.dirname(os.path.dirname(BIN)), copy, ignore=shutil.ignore_patterns(".git", "node_modules"))
    hj = os.path.join(copy, "hooks", "hooks.json")
    hd = json.load(open(hj)); hd["hooks"].pop("Stop"); json.dump(hd, open(hj, "w"))
    msg, _ = hello(p, bin=os.path.join(copy, "public", "bin"))
    report("bt", "(e) a guard that is off is still named, with where to look", "to fix" in msg and "guards" in msg and "/sealwiki:doctor" in msg, msg)
    house = os.path.join(BANC, "house"); os.makedirs(house)
    msg, ctx = hello(house, HOME=house)
    report("bt", "(f) the home folder is never turned into a project", "--root " + house not in ctx and not os.path.exists(os.path.join(house, "vault")) and "save to the project memory" in msg and "open a project folder" not in msg, msg + ctx[:300])
    with open(os.path.join(v, "overview.md"), "a") as f:
        f.write("\n- MARK-SHORT the project is a tiny app\n")
    full = start("sbt3", p)
    report("bt", "(g0) a short overview reaches Claude once, not twice", full.count("MARK-SHORT") == 1, full[:300])
    with open(os.path.join(v, "overview.md"), "a") as f:
        f.write("\n- MARK-LONG " + "word " * 900 + "\n")
    q = subprocess.run([sys.executable, "-I", os.path.join(BIN, "verrou.py"), "start"],
                       input=json.dumps({"session_id": "sbt2", "cwd": p, "hook_event_name": "SessionStart", "source": "startup"}),
                       capture_output=True, text=True, env=ENV, cwd=p)
    report("bt", "(g) a long overview is asked for, not shown twice", "overview.md" in q.stdout and "MARK-LONG" not in q.stdout, q.stdout[:300])

# bu — (17/12) a session that went on after an "end" event (compaction, resume) is alive: another session
# must not catch up its gestures. Seen live: a second window settled 23 gestures of a running session.
if run("bu"):
    p, v = mkproj("alive-after-end")
    sess = os.path.join(BANC, "sess-bu", "2026-12-17"); os.makedirs(sess)
    now_ts = time.strftime("%Y-%m-%dT%H:%M:%S")
    rows = [{"cwd": p, "tool": "Write", "tool_input": {"file_path": os.path.join(p, "a.py")}, "ts": now_ts, "event": "pre", "id": "w1"},
            {"cwd": p, "event": "end", "ts": now_ts},
            {"cwd": p, "tool": "Read", "tool_input": {"file_path": os.path.join(v, "overview.md")}, "ts": now_ts, "event": "pre", "id": "r1"}]
    with open(os.path.join(sess, "running.jsonl"), "w") as f:
        for r in rows: f.write(json.dumps(r) + "\n")
    q = subprocess.run([sys.executable, "-I", os.path.join(BIN, "verrou.py"), "start"],
                       input=json.dumps({"session_id": "other", "cwd": p, "hook_event_name": "SessionStart", "source": "startup"}),
                       capture_output=True, text=True, env=dict(ENV, SEALWIKI_SESSIONS=os.path.dirname(sess)), cwd=p)
    report("bu", "(a) a session with events after its 'end' is alive: no catch-up, it is named as open",
           "CATCH-UP" not in q.stdout and "RATTRAPAGE" not in q.stdout and "running" in q.stdout, q.stdout[:400])
    with open(os.path.join(sess, "running.jsonl"), "a") as f: f.write(json.dumps({"cwd": p, "event": "end", "ts": now_ts}) + "\n")
    q = subprocess.run([sys.executable, "-I", os.path.join(BIN, "verrou.py"), "start"],
                       input=json.dumps({"session_id": "other2", "cwd": p, "hook_event_name": "SessionStart", "source": "startup"}),
                       capture_output=True, text=True, env=dict(ENV, SEALWIKI_SESSIONS=os.path.dirname(sess)), cwd=p)
    report("bu", "(b) a session whose last event is 'end' is not called open", "running (" not in q.stdout and "Another session" not in q.stdout, q.stdout[:400])

# ap — (relecture 09/12, lot 22) three holes left by the lot 20-21 work: (a) a git wipe wrapped in
# bash -c / sh -c / zsh -c / eval passed write_guard -- the text handed to a shell must be judged
# like a direct command, recursively; (b) is_close_command matched sealwiki.py followed by close
# anywhere in the words -- "git commit -m sealwiki.py close" must stay a gesture, while the closing
# command itself never is one; (c) a manifest object without a raw object (or whose raw is not an
# object) was read as "no manifest": check said OK.
if run("ap"):
    p, v = mkproj("wrapped")
    os.makedirs(os.path.join(p, "src"), exist_ok=True)
    open(os.path.join(p, "src", "a.py"), "w").write("a\n")
    subprocess.run("git add -A && git commit -qm base", shell=True, cwd=p, env=ENV, capture_output=True)
    ready("sap1", p, v)
    r = tool("sap1", p, "Bash", {"command": "git commit -m sealwiki.py close"})
    report("ap", "(b) git commit -m sealwiki.py close passes as a command", r == "ok", r)
    s = stop("sap1", p)
    report("ap", "(b) git commit -m sealwiki.py close stays a gesture: the turn blocks", blocked(s), s[:300])
    p2, v2 = mkproj("closecmd")
    other = os.path.join(BANC, "otherbin2")
    shutil.copytree(BIN, other)
    ready("sap2", p2, v2)
    cmd = "python3 " + os.path.join(other, "sealwiki.py") + " close --seal --project " + p2
    r = tool("sap2", p2, "Bash", {"command": cmd})
    log2 = open(os.path.join(v2, "log.md")).read()
    report("ap", "(b) python3 <copy>/sealwiki.py close --seal is not a gesture: the seal is set",
           r == "ok" and "Manifeste:" in log2, "verdict=" + r + " log=" + log2[-200:])
    s = stop("sap2", p2)
    report("ap", "(b) the closing command leaves no gesture pending: the turn is not blocked",
           not blocked(s), s[:300])
    p3, v3 = mkproj("noraw")
    mpath = os.path.join(p3, ".sealwiki", "manifest.json")
    os.makedirs(os.path.dirname(mpath), exist_ok=True)
    open(mpath, "w").write('{"log": "abc"}')
    c, o = sw("check", "--project", p3)
    report("ap", '(c) manifest {"log": "abc"}: check fails with MANIFEST UNREADABLE',
           c != 0 and "MANIFEST UNREADABLE" in o, o[-300:])
    open(mpath, "w").write('{"raw": "abc"}')
    c, o = sw("check", "--project", p3)
    report("ap", "(c) manifest whose raw is not an object: check fails with MANIFEST UNREADABLE",
           c != 0 and "MANIFEST UNREADABLE" in o, o[-300:])
    open(mpath, "w").write('{"raw": {}}')
    c, o = sw("check", "--project", p3)
    report("ap", "(c) manifest with an empty raw object: check unchanged", c == 0, o[-300:])

# aq — (lot 24, 09/12) a turn that already wrote an entry after its last gesture is not blocked again:
# r1_guard appends itself ONE entry "Gestes du tour (auto)" naming each gesture left without one, and the
# turn ends. With no entry after the last gesture, or when only a decision said in the prompt is left,
# the turn blocks exactly as before.
def aq_turn(name, session, words):
    """A started session whose turn opens on a prompt: (project, vault)."""
    p, v = mkproj(name)
    ready(session, p, v)
    prompt(session, p, words)
    return p, v


def aq_auto(log_text):
    """Text of the "Gestes du tour (auto)" entry in a log.md ("" when the journal holds none)."""
    block, keep = "", False
    for line in log_text.split("\n"):
        if line.startswith("## ["):
            keep = "Gestes du tour (auto)" in line
            block = line + "\n" if keep else ""
        elif keep:
            block += line
    return block


if run("aq"):
    # (a) a Write of README.md, then an entry that does not name it: no block, the auto entry names it
    p, v = aq_turn("autoentry", "saq1", "Update the readme of this project, then seal the turn.")
    tool("saq1", p, "Write", {"file_path": os.path.join(p, "README.md"), "content": "notes\n"})
    tool("saq1", p, "Bash", {"command": jadd(v, "readme touched", "Decision=the readme was updated")})
    s = stop("saq1", p)
    log = open(os.path.join(v, "log.md")).read()
    auto = aq_auto(log)
    report("aq", "(a) an entry after the last gesture: the turn is not blocked", not blocked(s), s[:300])
    report("aq", '(a) the journal holds a "Gestes du tour (auto)" entry naming README.md',
           "write: README.md" in auto, "auto=" + auto[:300] + " log=" + log[-300:])
    report("aq", "(a) the auto entry carries no Renvoi field", auto != "" and "Renvoi" not in auto, auto[:200])

    # (b) a Write of README.md and no entry at all: blocks exactly as before
    p, v = aq_turn("noentry", "saq2", "Update the readme of this project, then seal the turn.")
    tool("saq2", p, "Write", {"file_path": os.path.join(p, "README.md"), "content": "notes\n"})
    s = stop("saq2", p)
    log = open(os.path.join(v, "log.md")).read()
    report("aq", "(b) no entry after the last gesture: the turn blocks", blocked(s) and "README.md" in s, s[:300])
    report("aq", "(b) no auto entry was written", aq_auto(log) == "", log[-300:])

    # (c) a decision said in the prompt and an unrelated entry: blocks exactly as before
    p, v = aq_turn("saidonly", "saq3", "OK, we decided: we go with SQLite, not JSON.")
    tool("saq3", p, "Bash", {"command": jadd(v, "README typo", "Decision=spelling fixed")})
    s = stop("saq3", p)
    log = open(os.path.join(v, "log.md")).read()
    report("aq", "(c) an unrelated entry never settles a decision said in the prompt", blocked(s), s[:300])
    report("aq", "(c) no auto entry was written", aq_auto(log) == "", log[-300:])

    # (d) the entry is written BEFORE the Write: blocks exactly as before
    p, v = aq_turn("beforewrite", "saq4", "Update the readme of this project, then seal the turn.")
    tool("saq4", p, "Bash", {"command": jadd(v, "readme touched", "Decision=the readme was updated")})
    tool("saq4", p, "Write", {"file_path": os.path.join(p, "README.md"), "content": "notes\n"})
    s = stop("saq4", p)
    log = open(os.path.join(v, "log.md")).read()
    report("aq", "(d) an entry written before the gesture does not settle it", blocked(s) and "README.md" in s, s[:300])
    report("aq", "(d) no auto entry was written", aq_auto(log) == "", log[-300:])

# ar — (lot 27, 09/12) every request of the user reaches the vault at the sealed close: close --seal
# appends one "Demandes de la session" entry per session holding new requests (requests_record.py),
# before the manifest is computed; such an entry never settles a gesture or a decision.
def ar_requests(log_text):
    """Text of the last "Demandes de la session" entry in a log.md ("" when the journal holds none)."""
    blocks, cur = [], None
    for line in log_text.split("\n"):
        if line.startswith("## ["):
            if cur is not None:
                blocks.append(cur)
            cur = line + "\n" if "Demandes de la session" in line else None
        elif cur is not None:
            cur += line
    if cur is not None:
        blocks.append(cur)
    return blocks[-1] if blocks else ""


def ar_count(log_text):
    """Number of "Demandes de la session" entries in a log.md."""
    return sum(1 for line in log_text.split("\n")
               if line.startswith("## [") and "Demandes de la session" in line)


if run("ar"):
    p, v = mkproj("requests")
    other = os.path.join(BANC, "otherbin3")
    shutil.copytree(BIN, other)
    ready("sar1", p, v)

    def ar_tool2(session, cwd, name, inp):
        n[0] += 1
        base = {"session_id": session, "cwd": cwd, "transcript_path": "", "tool_name": name,
                "tool_use_id": "t%d" % n[0], "tool_input": inp}
        pre = fire("PreToolUse", dict(base, hook_event_name="PreToolUse"), cwd)
        if '"deny"' in pre:
            return "deny", {"stdout": pre, "exit": -1}
        q = subprocess.run(inp["command"], shell=True, executable=shutil.which("bash"), capture_output=True, text=True, env=ENV, cwd=cwd)
        resp = {"stdout": q.stdout, "stderr": q.stderr, "exit": q.returncode}
        fire("PostToolUse", dict(base, hook_event_name="PostToolUse", tool_response=resp), cwd)
        return "ok", resp

    def ar_seal(session, proj):
        cmd = "python3 " + os.path.join(other, "sealwiki.py") + " close --seal --project " + proj
        return ar_tool2(session, proj, "Bash", {"command": cmd})

    # (a) two requests, a Write of app.py and an entry naming it: the seal records both requests
    prompt("sar1", p, "Ajoute la page contact du site")
    prompt("sar1", p, "Corrige le lien du pied de page")
    tool("sar1", p, "Write", {"file_path": os.path.join(p, "app.py"), "content": "x\n"})
    tool("sar1", p, "Bash", {"command": jadd(v, "contact page added", "Decision=wrote app.py", "Files=app.py")})
    r, resp = ar_seal("sar1", p)
    log = open(os.path.join(v, "log.md")).read()
    entry = ar_requests(log)
    report("ar", "(a) close --seal sets the seal",
           r == "ok" and resp["exit"] == 0 and "SEAL SET" in resp["stdout"],
           "verdict=" + r + " exit=" + str(resp["exit"]) + " " + (resp["stdout"] + resp["stderr"])[:300])
    report("ar", '(a) log.md holds a "Demandes de la session" entry with both requests and the full id',
           "Ajoute la page contact du site" in entry and "Corrige le lien du pied de page" in entry
           and "Demandes-de: sar1" in entry, "entry=" + entry[:400])

    # (b) a second close --seal with no new request: already sealed, still one requests entry
    r, resp = ar_seal("sar1", p)
    log = open(os.path.join(v, "log.md")).read()
    report("ar", "(b) a second close --seal with no new request says ALREADY SEALED",
           r == "ok" and resp["exit"] == 0 and "SEALED" in resp["stdout"],
           "verdict=" + r + " exit=" + str(resp["exit"]) + " " + (resp["stdout"] + resp["stderr"])[:300])
    report("ar", "(b) log.md still holds exactly one requests entry",
           ar_count(log) == 1, "count=" + str(ar_count(log)))

    # (c) a new request, a Write of b.py and an entry naming it: the new entry holds only the new request
    prompt("sar1", p, "Ajoute un test du formulaire")
    tool("sar1", p, "Write", {"file_path": os.path.join(p, "b.py"), "content": "y\n"})
    tool("sar1", p, "Bash", {"command": jadd(v, "form test added", "Note=wrote b.py", "Files=b.py")})
    r, resp = ar_seal("sar1", p)
    log = open(os.path.join(v, "log.md")).read()
    entry = ar_requests(log)
    report("ar", "(c) the new requests entry holds the new request and not the old ones",
           "Ajoute un test du formulaire" in entry and "page contact" not in entry
           and "Jusqu-a: " in entry, "entry=" + entry[:400])
    report("ar", "(c) log.md now holds two requests entries",
           ar_count(log) == 2, "count=" + str(ar_count(log)))

    # (d) a task-notification prompt is not a request: it appears in no requests entry
    prompt("sar1", p, "<task-notification>fini</task-notification>")
    r, resp = ar_seal("sar1", p)
    log = open(os.path.join(v, "log.md")).read()
    report("ar", "(d) a task-notification prompt appears in no requests entry",
           "task-notification" not in log and ar_count(log) == 2,
           "count=" + str(ar_count(log)) + " " + (resp["stdout"] + resp["stderr"])[:200])

    # (e) a requests entry settles nothing: a later Write of README.md without entry still blocks
    p2, v2 = mkproj("reqblock")
    ready("sar2", p2, v2)
    prompt("sar2", p2, "Mets a jour README.md")
    r, resp = ar_seal("sar2", p2)
    log2 = open(os.path.join(v2, "log.md")).read()
    entry2 = ar_requests(log2)
    report("ar", "(e) the seal records the request of the session",
           r == "ok" and "SEAL SET" in resp["stdout"] and "Mets a jour README.md" in entry2,
           "verdict=" + r + " entry=" + entry2[:300])
    prompt("sar2", p2, "Now write the readme")
    tool("sar2", p2, "Write", {"file_path": os.path.join(p2, "README.md"), "content": "notes\n"})
    s = stop("sar2", p2)
    report("ar", "(e) a later Write without entry still blocks on README.md: the requests entry settles nothing",
           blocked(s) and "README.md" in s, s[:300])

# as — a Bash call that starts in one project and cd-s into another keeps its two snapshots
# and still names what it really wrote (0.4.8 lot 28); git tag with no tag name lists tags
if run("as"):
    p, v = mkproj("snapcd")
    p2, v2 = mkproj("snapcd2")

    def as_tool(session, cwd, after, inp):
        """One Bash call whose PostToolUse payload carries the folder reached by the cd,
        exactly as real Claude Code sends it after a command that starts with cd."""
        n[0] += 1
        base = {"session_id": session, "cwd": cwd, "transcript_path": "", "tool_name": "Bash",
                "tool_use_id": "t%d" % n[0], "tool_input": inp}
        pre = fire("PreToolUse", dict(base, hook_event_name="PreToolUse"), cwd)
        if '"deny"' in pre:
            return "deny", {"stdout": pre, "exit": -1}
        r = subprocess.run(inp["command"], shell=True, executable=shutil.which("bash"), capture_output=True, text=True, env=ENV, cwd=cwd)
        resp = {"stdout": r.stdout, "stderr": r.stderr, "exit": r.returncode}
        fire("PostToolUse", dict(base, hook_event_name="PostToolUse", tool_response=resp, cwd=after), after)
        return "ok", resp

    # (a) a read-only call that cd-s into another project: the turn does not block
    ready("sas1", p, v)
    as_tool("sas1", p, p2, {"command": "cd " + p2 + " && ls && git log --oneline | head -1"})
    s = stop("sas1", p)
    report("as", "(a) a read-only call that cd-s into another project does not block the turn",
           not blocked(s), s[:300])
    logs = glob.glob(os.path.join(HOME, ".sealwiki", "sessions", "*", "sas1.jsonl"))
    framed = any('"snap_writes"' in line for line in open(logs[0])) if logs else False
    report("as", "(a) the tool_after line carries snap_writes: the two snapshots stayed together across the cd",
           framed, "logs=" + str(logs))

    # (b) the same call writes a file of the STARTING project: it still blocks and names it
    ready("sas2", p, v)
    as_tool("sas2", p, p2, {"command": "cd " + p2 + " && echo x > " + p + "/made.txt"})
    s = stop("sas2", p)
    report("as", "(b) a call that cd-s elsewhere but writes made.txt still blocks and names it",
           blocked(s) and "made.txt" in s, s[:300])

    # (c) git tag with no tag name lists tags: no gesture, the turn does not block
    ready("sas3", p, v)
    as_tool("sas3", p, p, {"command": "git tag"})
    as_tool("sas3", p, p, {"command": "git tag -l"})
    as_tool("sas3", p, p, {"command": "git tag | tail -5"})
    s = stop("sas3", p)
    report("as", "(c) git tag / git tag -l / git tag | tail -5 list tags: no gesture, no block",
           not blocked(s), s[:300])

    # (d) git tag v1 makes a tag: a gesture, the turn blocks
    ready("sas4", p, v)
    as_tool("sas4", p, p, {"command": "git tag v1"})
    s = stop("sas4", p)
    report("as", "(d) git tag v1 is a gesture: the turn blocks", blocked(s), s[:300])

# at — (lot 29, 09/12) the END of a sealed log gone since the seal must be seen: the manifest holds
# log_bytes (the byte length of the log whose sha it records); check, close --check and the resume fail
# when the current log no longer starts with those bytes. An old manifest without log_bytes falls back
# to its entries count. A log that GREW since the seal is normal.
if run("at"):
    p, v = mkproj("amput")
    ready("sat1", p, v)
    tool("sat1", p, "Write", {"file_path": os.path.join(p, "note1.txt"), "content": "a\n"})
    tool("sat1", p, "Bash", {"command": jadd(v, "note one", "Decision=wrote note1.txt")})
    tool("sat1", p, "Write", {"file_path": os.path.join(p, "note2.txt"), "content": "b\n"})
    tool("sat1", p, "Bash", {"command": jadd(v, "note two", "Decision=wrote note2.txt")})
    c, o = sw("close", "--seal", "--project", p)
    report("at", "(a) close --seal sets the seal", c == 0 and "SEAL SET" in o,
           "code=" + str(c) + " " + o[:300])

    # (a) one entry added after the seal: the log grew — normal, nothing is amputated
    tool("sat1", p, "Bash", {"command": jadd(v, "note three", "Note=added after the seal")})
    c, o = sw("check", "--project", p)
    report("at", "(a) one entry added after the seal: check says CHECK OK",
           c == 0 and "CHECK OK" in o, "code=" + str(c) + " " + o[:300])
    c, o = sw("close", "--check", "--project", p)
    report("at", "(a) close --check does not say JOURNAL AMPUTÉ", "JOURNAL AMPUT" not in o,
           "code=" + str(c) + " " + o[-300:])

    # (b) the same log cut: only its first bytes, up to the start of the LAST sealed entry
    # (the entry before the closing entry): the seal covered two entries, one is left.
    log_path = os.path.join(v, "log.md")
    text = open(log_path, encoding="utf-8").read()
    cut = text.find("## [", text.find("## [") + 1)
    open(log_path, "w", encoding="utf-8").write(text[:cut])
    c, o = sw("close", "--check", "--project", p)
    report("at", "(b) the end of the log cut: the copies bring it back", "JOURNAL CUT" not in o and "note two" in open(log_path).read(), o[-300:])
    shutil.rmtree(os.path.join(ENV["SEALWIKI_HOME"], "notes"))  # ... and with no copy left, it is said
    open(log_path, "w", encoding="utf-8").write(text[:cut])
    c, o = sw("check", "--project", p)
    report("at", "(b) log cut before its last sealed entry: check exits 9 and says JOURNAL AMPUTÉ",
           c == 9 and "JOURNAL CUT" in o, "code=" + str(c) + " " + o[:300])
    c, o = sw("close", "--check", "--project", p)
    report("at", "(b) close --check fails and says JOURNAL AMPUTÉ",
           c != 0 and "JOURNAL CUT" in o, "code=" + str(c) + " " + o[-300:])
    s = start("sat2", p)
    report("at", "(b) the resume says LOG CUT", "LOG CUT" in s, s[:300])

    # (c) an old manifest without log_bytes whose entries exceed the current count: check exits 9
    p3, v3 = mkproj("amput3")
    subprocess.run(jadd(v3, "old seal one", "Decision=first old entry"), shell=True, env=ENV, cwd=p3, capture_output=True)
    subprocess.run(jadd(v3, "old seal two", "Decision=second old entry"), shell=True, env=ENV, cwd=p3, capture_output=True)
    mpath = os.path.join(p3, ".sealwiki", "manifest.json")
    os.makedirs(os.path.dirname(mpath), exist_ok=True)
    open(mpath, "w").write('{"format_version": 1, "log_sha256": "' + "0" * 64 + '", "entries": 99, "raw": {}}')
    c, o = sw("check", "--project", p3)
    report("at", "(c) old manifest without log_bytes, entries 99 > 2: check exits 9",
           c == 9 and "JOURNAL CUT" in o, "code=" + str(c) + " " + o[:300])

    # (d) the same manifest with entries 1 <= 2: check exits 0
    open(mpath, "w").write('{"format_version": 1, "log_sha256": "' + "0" * 64 + '", "entries": 1, "raw": {}}')
    c, o = sw("check", "--project", p3)
    report("at", "(d) old manifest without log_bytes, entries 1 <= 2: check exits 0",
           c == 0 and "CHECK OK" in o, "code=" + str(c) + " " + o[:300])

# au — (lot 31, 09/12) an entry written by the plugin's MCP tool journal_add settles the gestures
# it names even when its title or fields carry an apostrophe: the guard must read the JSON input
# of the call, not the shell rendering where shlex writes an apostrophe as '"'"' (which the
# title/field readers cut at the first apostrophe). The bench runs no MCP server: the entry lands
# in log.md by journal_add.py itself, then the tool call is recorded as the plugin records it.
def au_mcp_entry(session, proj, vault, title, decision):
    subprocess.run([sys.executable, "-I", os.path.join(BIN, "journal_add.py"), "--vault", vault,
                    "--title", title, "--field", "Decision=" + decision],
                   env=ENV, capture_output=True)
    return tool(session, proj, "mcp__plugin_sealwiki_sealwiki__journal_add",
                {"project": proj, "vault": vault, "title": title, "fields": {"Decision": decision}})


if run("au"):
    # (a) title and field carry apostrophes: the gestures they name are settled, no block
    p, v = mkproj("mcpquote")
    ready("sau1", p, v)
    tool("sau1", p, "Write", {"file_path": os.path.join(p, "notes.txt"), "content": "suite\n"})
    tool("sau1", p, "Bash", {"command": "git add notes.txt && git commit -q -m suite"})
    au_mcp_entry("sau1", p, v, "notes.txt : ligne 'suite' ajoutee et commitee",
                 "ligne 'suite' ajoutee a notes.txt ; commit git 'suite' ; interdit d'ecrire ailleurs")
    s = stop("sau1", p)
    report("au", "(a) an MCP entry with apostrophes settles the gestures it names", not blocked(s), s[:300])

    # (b) title and field carry double quotes: the gestures they name are settled, no block
    p2, v2 = mkproj("mcpdouble")
    ready("sau2", p2, v2)
    tool("sau2", p2, "Write", {"file_path": os.path.join(p2, "notes.txt"), "content": "suite\n"})
    tool("sau2", p2, "Bash", {"command": "git add notes.txt && git commit -q -m suite"})
    au_mcp_entry("sau2", p2, v2, 'commit "suite" et notes.txt',
                 'notes.txt recoit "suite" ; commit "suite"')
    s = stop("sau2", p2)
    report("au", "(b) an MCP entry with double quotes settles the gestures it names", not blocked(s), s[:300])

    # (c) an MCP entry that names no gesture: the gestures stay pending, the turn blocks
    p3, v3 = mkproj("mcpunnamed")
    ready("sau3", p3, v3)
    tool("sau3", p3, "Write", {"file_path": os.path.join(p3, "notes.txt"), "content": "suite\n"})
    tool("sau3", p3, "Bash", {"command": "git add notes.txt && git commit -q -m suite"})
    au_mcp_entry("sau3", p3, v3, "reunion d'equipe", "rien d'autre qu'une reunion")
    s = stop("sau3", p3)
    report("au", "(c) an MCP entry that names no gesture leaves the turn blocked", blocked(s), s[:300])

# av — (lot 32, 09/12) a journal call launched with an env-var assignment in front of python3
# (PYTHONPYCACHEPREFIX=$(mktemp -d) python3 ..., X=1 python3 ...) or with a python3 option
# (python3 -I ...) writes its entry all the same: LOG_CALL must recognize it, or the turn blocks
# for nothing. "echo X=1 python3 journal_add.py ..." stays the argument of echo: nothing is written.
if run("av"):
    # (a) env prefix with a $(...) value: the entry lands, the turn is not blocked
    p, v = mkproj("envprefix")
    ready("sav1", p, v)
    tool("sav1", p, "Write", {"file_path": os.path.join(p, "notes.txt"), "content": "suite\n"})
    tool("sav1", p, "Bash", {"command": "git add notes.txt && git commit -q -m suite"})
    tool("sav1", p, "Bash", {"command": "PYTHONPYCACHEPREFIX=$(mktemp -d) " + jadd(v, "commit suite et notes.txt", "Decision=notes.txt commit suite")})
    s = stop("sav1", p)
    report("av", "(a) a journal call with an env prefix settles the gestures it names", not blocked(s), s[:300])

    # (b) python3 -I: the entry lands, the turn is not blocked
    p2, v2 = mkproj("pyopt")
    ready("sav2", p2, v2)
    tool("sav2", p2, "Write", {"file_path": os.path.join(p2, "notes.txt"), "content": "suite\n"})
    tool("sav2", p2, "Bash", {"command": "git add notes.txt && git commit -q -m suite"})
    tool("sav2", p2, "Bash", {"command": jadd(v2, "commit suite et notes.txt", "Decision=notes.txt commit suite").replace("python3 ", "python3 -I ", 1)})
    s = stop("sav2", p2)
    report("av", "(b) a journal call run with python3 -I settles the gestures it names", not blocked(s), s[:300])

    # (c) env prefix, an entry that names no gesture: the turn blocks
    p3, v3 = mkproj("envunnamed")
    ready("sav3", p3, v3)
    tool("sav3", p3, "Write", {"file_path": os.path.join(p3, "notes.txt"), "content": "suite\n"})
    tool("sav3", p3, "Bash", {"command": "git add notes.txt && git commit -q -m suite"})
    tool("sav3", p3, "Bash", {"command": "X=1 " + jadd(v3, "reunion d equipe", "Decision=rien d autre")})
    s = stop("sav3", p3)
    report("av", "(c) an entry that names no gesture leaves the turn blocked", blocked(s), s[:300])

    # (d) echo X=1 python3 journal_add.py: nothing is written to the journal, the turn blocks
    p4, v4 = mkproj("echovar")
    ready("sav4", p4, v4)
    tool("sav4", p4, "Write", {"file_path": os.path.join(p4, "notes.txt"), "content": "suite\n"})
    tool("sav4", p4, "Bash", {"command": "git add notes.txt && git commit -q -m suite"})
    tool("sav4", p4, "Bash", {"command": "echo X=1 " + jadd(v4, "commit suite et notes.txt", "Decision=notes.txt commit suite")})
    s = stop("sav4", p4)
    logtxt = open(os.path.join(v4, "log.md")).read() if os.path.exists(os.path.join(v4, "log.md")) else ""
    report("av", "(d) a journal call hidden as an echo argument writes nothing and blocks",
           blocked(s) and "commit suite et notes.txt" not in logtxt, s[:300])

# aw — (lot 33, 09/12) committing the vault is tidying the memory itself, not a project gesture:
# trace_only must exempt every file inside a vault folder, not only vault/log.md. Without it the
# close loops forever (commit the vault -> entry -> the entry dirties log.md -> commit again...).
# The vault pages written stay tracked apart: the write line keeps its own rule.
if run("aw"):
    # (a) a commit carrying the whole vault (log.md + overview.md): the turn is not blocked
    p, v = mkproj("vaultcommit")
    ready("saw1", p, v)
    tool("saw1", p, "Write", {"file_path": os.path.join(v, "overview.md"), "content": "# o\n- decision x\n"})
    tool("saw1", p, "Bash", {"command": jadd(v, "overview.md mise a jour", "Decision=overview.md porte la decision x")})
    tool("saw1", p, "Bash", {"command": "git add vault && git commit -q -m vault"})
    s = stop("saw1", p)
    report("aw", "(a) a commit carrying only the vault is not a project gesture", not blocked(s), s[:300])

    # (b) the same commit also carries notes.txt, a project file outside the vault: the turn blocks
    p2, v2 = mkproj("vaultmixed")
    ready("saw2", p2, v2)
    tool("saw2", p2, "Write", {"file_path": os.path.join(p2, "notes.txt"), "content": "n\n"})
    tool("saw2", p2, "Write", {"file_path": os.path.join(v2, "overview.md"), "content": "# o\n- decision y\n"})
    tool("saw2", p2, "Bash", {"command": jadd(v2, "overview.md mise a jour", "Decision=overview.md porte la decision y")})
    tool("saw2", p2, "Bash", {"command": "git add -A && git commit -q -m vault"})
    s = stop("saw2", p2)
    report("aw", "(b) a commit carrying a project file outside the vault blocks", blocked(s), s[:300])

    # (c) today's case kept: an entry, then a commit carrying only vault/log.md: not blocked
    p3, v3 = mkproj("vaulttrace")
    ready("saw3", p3, v3)
    tool("saw3", p3, "Bash", {"command": jadd(v3, "entree seule", "Decision=une entree")})
    tool("saw3", p3, "Bash", {"command": "git add vault/log.md && git commit -q -m trace"})
    s = stop("saw3", p3)
    report("aw", "(c) a commit carrying only vault/log.md stays exempt", not blocked(s), s[:300])

# ax — (lot 34, 09/12) the closing command run with a python3 option (python3 -I ...) or with an
# env-var assignment in front (PYTHONPYCACHEPREFIX=$(mktemp -d) python3 ...) is still the closing:
# _close_segment must recognize it, or it counts itself as a gesture without entry and the turn
# blocks. "echo python3 -I sealwiki.py close ..." stays the argument of echo, never the closing.
if run("ax"):
    # (a) python3 -I ... close --check: the turn is not blocked
    p, v = mkproj("closeopt")
    ready("sax1", p, v)
    tool("sax1", p, "Bash", {"command": "python3 -I " + os.path.join(BIN, "sealwiki.py") + " close --check --project " + p})
    s = stop("sax1", p)
    report("ax", "(a) close --check run with python3 -I is not a gesture: the turn is not blocked",
           not blocked(s), s[:300])

    # (b) PYTHONPYCACHEPREFIX=$(mktemp -d) python3 -I ... close --check: the turn is not blocked
    p2, v2 = mkproj("closeenv")
    ready("sax2", p2, v2)
    tool("sax2", p2, "Bash", {"command": "PYTHONPYCACHEPREFIX=$(mktemp -d) python3 -I " + os.path.join(BIN, "sealwiki.py") + " close --check --project " + p2})
    s = stop("sax2", p2)
    report("ax", "(b) close --check run with an env prefix and python3 -I is not a gesture: the turn is not blocked",
           not blocked(s), s[:300])

    # (c) witness (the task fallback: (a) and (b) were already green before the fix, the false
    # gesture lives inside close --check itself: while it runs, its own tool_before line is open
    # in the journal and it counts itself). The closing command run as a tool call must exit 0
    # and say no missing gesture.
    p3, v3 = mkproj("closewitness")
    ready("sax3", p3, v3)
    n[0] += 1
    cmd3 = "python3 -I " + os.path.join(BIN, "sealwiki.py") + " close --check --project " + p3
    base3 = {"session_id": "sax3", "cwd": p3, "transcript_path": "", "tool_name": "Bash",
             "tool_use_id": "t%d" % n[0], "tool_input": {"command": cmd3}}
    fire("PreToolUse", dict(base3, hook_event_name="PreToolUse"), p3)
    q3 = subprocess.run(cmd3, shell=True, capture_output=True, text=True, env=ENV, cwd=p3)
    fire("PostToolUse", dict(base3, hook_event_name="PostToolUse",
                             tool_response={"stdout": q3.stdout, "stderr": q3.stderr, "exit": q3.returncode}), p3)
    out3 = q3.stdout + q3.stderr
    report("ax", "(c) close --check run with python3 -I as a tool call exits 0 and says no missing gesture",
           q3.returncode == 0 and "GESTE SANS ENTR" not in out3 and "GESTURE WITHOUT ENTRY" not in out3,
           "exit=" + str(q3.returncode) + " " + out3[:300])

    # (d) the task's witness: close --check called via sw() says no missing gesture
    c4, o4 = sw("close", "--check", "--project", p3)
    report("ax", "(d) close --check called via sw() says no missing gesture",
           "GESTE SANS ENTR" not in o4 and "GESTURE WITHOUT ENTRY" not in o4, o4[-300:])

# the temp dirs are removed even when a case below raises (lot 35 rule: cleanup in a finally)
import atexit
atexit.register(shutil.rmtree, BANC, ignore_errors=True)

# ay — (lot 35, 09/12) a field written --field Decision="write a.txt, b.txt" is read whole by
# entry_text (quotes dropped): the entry names the files it lists, so the turn is not blocked.
# The same writes with --field Decision="rien" stay pending: the entry names neither file.
if run("ay"):
    # (a) the quoted value names a.txt and b.txt: the turn is not blocked
    p, v = mkproj("fieldvalue")
    ready("say1", p, v)
    tool("say1", p, "Bash", {"command": "printf 'un\\n' > a.txt && printf 'deux\\n' > b.txt"})
    tool("say1", p, "Bash", {"command": "python3 " + os.path.join(BIN, "journal_add.py") + " --vault " + v + " --title \"create files\" --field Decision=\"write a.txt, b.txt\" --field Why=\"demande\""})
    s = stop("say1", p)
    report("ay", "(a) --field Decision=\"write a.txt, b.txt\" names the files: the turn is not blocked",
           not blocked(s), s[:300])

    # (b) same writes, an entry naming neither file: the turn IS blocked
    p2, v2 = mkproj("fieldvalue2")
    ready("say2", p2, v2)
    tool("say2", p2, "Bash", {"command": "printf 'un\\n' > a.txt && printf 'deux\\n' > b.txt"})
    tool("say2", p2, "Bash", {"command": "python3 " + os.path.join(BIN, "journal_add.py") + " --vault " + v2 + " --title \"create files\" --field Decision=\"rien\" --field Why=\"demande\""})
    s2 = stop("say2", p2)
    report("ay", "(b) --field Decision=\"rien\" names no file: the turn stays blocked",
           blocked(s2), s2[:300])

# az — (lot 36, 09/12) changing branch (git checkout main, git switch) is not a commit: HEAD
# moving back to a commit a ref already held is not a gesture, so the turn is not blocked.
if run("az"):
    p, v = mkproj("branchswitch")
    ready("saz1", p, v)
    # main must hold a commit first (the state of the proof): mkproj commits nothing, and
    # "git checkout -" would then fail with no previous branch to go back to.
    tool("saz1", p, "Bash", {"command": "git add vault && git commit -q -m init"})
    tool("saz1", p, "Bash", {"command": "git checkout -q -b essai"})
    tool("saz1", p, "Write", {"file_path": os.path.join(p, "essai.txt"), "content": "essai\n"})
    tool("saz1", p, "Bash", {"command": "git add essai.txt && git commit -q -m essai"})
    tool("saz1", p, "Bash", {"command": jadd(v, "essai.txt cree et commit essai", "Decision=essai.txt ecrit, git commit essai sur la branche essai")})
    tool("saz1", p, "Bash", {"command": "git checkout -q -"})
    s = stop("saz1", p)
    report("az", "going back to the previous branch is not a commit: the turn is not blocked",
           not blocked(s), s[:300])

# ba — (lot 37, 10/12) a beginner must read the banner and understand that the close SAVES the
# session in the project memory; a folder without memory must create it without asking when the
# request already says it is a new project. The assertions are French, so this case runs the
# SessionStart hook with SEALWIKI_LANG=fr (the bench default is en).
if run("ba"):
    p, v = mkproj("accueil")
    g = os.path.join(BANC, "accueil-sans-vault")
    os.makedirs(g)
    subprocess.run(["git", "init", "-q", g], env=ENV)  # a git folder with no vault (the bac scenario)
    old_lang = ENV.get("SEALWIKI_LANG")
    ENV["SEALWIKI_LANG"] = "fr"
    try:
        s1 = start("sba1", p)
        report("ba", "(a) in a project, the banner says the close saves the session in the project memory",
               "« clôture » pour enregistrer" in s1 and "mémoire du projet" in s1, s1[:300])
        s2 = start("sba2", g)
        report("ba", "(b) in a git folder without a vault, a new project gets its memory without asking",
               ("sans rien demander" in s2 or "ne pose aucune question" in s2) and "Avant tout autre geste" not in s2, s2[:300])
    finally:
        if old_lang is None:
            ENV.pop("SEALWIKI_LANG", None)
        else:
            ENV["SEALWIKI_LANG"] = old_lang

# bb — (lot 38, 10/12) the resume must carry the titles of ALL journal entries, not only the
# recent ones: measured at the comparative bench (compare/v2), a decision sitting in entry 2 of
# 21 was invisible at start-up (sealwiki 0/5, a plain CLAUDE.md 5/5). 25 entries written with
# jadd, the second one being the decision to find, then a closing entry that must not appear
# as a "- [...]" title line.
if run("bb"):
    p, v = mkproj("alltitles")
    ready("sbb1", p, v)
    for t in ["Client Durand Logistique, sans cloud"] + ["etape %d" % i for i in range(1, 25)]:
        subprocess.run(jadd(v, t, "Decision=" + t), shell=True, env=ENV, cwd=p, capture_output=True)
    subprocess.run(jadd(v, "cl\u00f4ture scell\u00e9e", "Decision=close of the bench session"),
                   shell=True, env=ENV, cwd=p, capture_output=True)
    s = start("sbb2", p)
    report("bb", "(a) the resume carries the title of entry 2, not only the recent entries",
           "Client Durand Logistique, sans cloud" in s, s[:300])
    report("bb", "(b) the resume says to search the log before saying it does not know",
           "grep -n -i" in s, s[:300])
    report("bb", "(c) the titles section does not list the closing entry",
           not any(l.startswith("- [") and "] cl\u00f4ture scell\u00e9e" in l for l in s.splitlines()),
           s[:300])

# bc — (lot 39, 10/12) no catch-up when nothing is missing: measured 09/12 at the comparative
# bench (compare/v2) — a session whose every gesture had its entry and whose close was sealed
# still announced MODE RATTRAPAGE ("Gestes sans entrée : - aucun") because one gesture came
# after the seal and changed vault pages; the agent did the close instead of answering.
# French assertions ⇒ SEALWIKI_LANG=fr (the bench default is en), like case ba.
if run("bc"):
    old_lang = ENV.get("SEALWIKI_LANG")
    ENV["SEALWIKI_LANG"] = "fr"
    try:
        # (a) every gesture has its entry, the close is sealed, then a vault page is written
        # after the seal (with its own entry): nothing to catch up — no RATTRAPAGE at the next start
        p, v = mkproj("nocatchup")
        ready("sbc1", p, v)
        tool("sbc1", p, "Write", {"file_path": os.path.join(p, "a.txt"), "content": "a\n"})
        tool("sbc1", p, "Bash", {"command": jadd(v, "a.txt cree", "Decision=a.txt ecrit")})
        sw("close", "--seal", "--project", p)
        tool("sbc1", p, "Write", {"file_path": os.path.join(v, "overview.md"), "content": "# overview range\n"})
        tool("sbc1", p, "Bash", {"command": jadd(v, "overview range", "Decision=overview.md range")})
        stop("sbc1", p)
        fire("SessionEnd", {"session_id": "sbc1", "cwd": p, "hook_event_name": "SessionEnd",
                            "reason": "exit", "transcript_path": ""}, p)
        s2 = start("sbc2", p)
        report("bc", "(a) every gesture has its entry and the close was sealed: the next start says no RATTRAPAGE",
               "RATTRAPAGE" not in s2.upper(), s2[:300])

        # (b) a write with no entry: the next start keeps its RATTRAPAGE and names b.txt
        p2, v2 = mkproj("catchup")
        ready("sbc3", p2, v2)
        tool("sbc3", p2, "Write", {"file_path": os.path.join(p2, "b.txt"), "content": "b\n"})
        stop("sbc3", p2)
        fire("SessionEnd", {"session_id": "sbc3", "cwd": p2, "hook_event_name": "SessionEnd",
                            "reason": "exit", "transcript_path": ""}, p2)
        s3 = start("sbc4", p2)
        report("bc", "(b) a gesture without entry keeps its RATTRAPAGE, naming b.txt",
               "RATTRAPAGE" in s3.upper() and "b.txt" in s3, s3[:300])
        # (c) 0.6.0: noting it is enough, no second command to run
        x = stop("sbc4", p2)
        report("bc", "(c) the session told to catch up is held, b.txt named", blocked(x) and "b.txt" in x, x[:300])
        tool("sbc4", p2, "Bash", {"command": jadd(v2, "b.txt repris", "Decision=b.txt ecrit la veille")})
        x = stop("sbc4", p2)
        report("bc", "(c) one entry naming it sets the session free", not blocked(x), x[:300])
        fire("SessionEnd", {"session_id": "sbc4", "cwd": p2, "hook_event_name": "SessionEnd",
                            "reason": "exit", "transcript_path": ""}, p2)
        s5 = start("sbc5", p2)
        report("bc", "(c) and the next session is not told again", "RATTRAPAGE" not in s5.upper(), s5[:300])
        # (d) two files left, one noted; the new session writes a file of its own: the other one still waits
        p3, v3 = mkproj("catchtwo")
        ready("sbc6", p3, v3)
        for name in ("d1.txt", "d2.txt"):
            tool("sbc6", p3, "Write", {"file_path": os.path.join(p3, name), "content": "b\n"})
        stop("sbc6", p3)
        fire("SessionEnd", {"session_id": "sbc6", "cwd": p3, "hook_event_name": "SessionEnd", "reason": "exit", "transcript_path": ""}, p3)
        start("sbc7", p3)
        catch = lambda: subprocess.run([sys.executable, "-I", os.path.join(BIN, "verrou.py"), "stop"], capture_output=True, text=True, env=ENV, cwd=p3,
                                       input=json.dumps({"session_id": "sbc7", "cwd": p3, "hook_event_name": "Stop", "stop_hook_active": False})).stdout
        tool("sbc7", p3, "Write", {"file_path": os.path.join(p3, "d3.txt"), "content": "b\n"})
        x = catch()
        report("bc", "(d) a file of the new session does not hide the two of the old one", "d1.txt" in x and "d2.txt" in x and "d3.txt" not in x, x[:300])
        tool("sbc7", p3, "Bash", {"command": jadd(v3, "d1.txt repris", "Decision=d1.txt et d3.txt")})
        x = catch()
        report("bc", "(d) one of two noted: the other one still waits, alone", "d2.txt" in x and "d1.txt" not in x, x[:300])
        tool("sbc7", p3, "Bash", {"command": jadd(v3, "d2.txt repris", "Decision=d2.txt")})
        x = catch()
        report("bc", "(d) both noted: free", x.strip() == "", x[:300])
        # (e) a dead session with a decision said and nothing done holds nobody
        p4, v4 = mkproj("catchsaid")
        ready("sbc8", p4, v4)
        prompt("sbc8", p4, "On garde sqlite pour toujours, c'est décidé.")
        fire("SessionEnd", {"session_id": "sbc8", "cwd": p4, "hook_event_name": "SessionEnd", "reason": "exit", "transcript_path": ""}, p4)
        s9 = start("sbc9", p4)
        report("bc", "(e) only a decision said: its request is kept, no RATTRAPAGE", "RATTRAPAGE" not in s9.upper() and "sqlite" in open(os.path.join(v4, "log.md")).read(), s9[:300])
    finally:
        if old_lang is None:
            ENV.pop("SEALWIKI_LANG", None)
        else:
            ENV["SEALWIKI_LANG"] = old_lang

# bd — (lot 40, 10/12) close --seal must judge the same session as close --check --session:
# measured 10/12 on a real folder — close --seal refused --session and judged every session of
# the day: a gesture of ANOTHER session (write: memory_bench.py, verrou.py) blocked the seal and
# no entry of the current session could settle it: the close became impossible.
if run("bd"):
    p, v = mkproj("sealsession")
    # (a) session sbd1 writes x.txt with NO entry; session sbd2 writes y.txt with an entry
    # naming y.txt: close --seal --session sbd2 must seal (sbd1's gap is another session's:
    # listed for information, never blocking — the 0.4.7 rule).
    ready("sbd1", p, v)
    tool("sbd1", p, "Write", {"file_path": os.path.join(p, "x.txt"), "content": "x\n"})
    ready("sbd2", p, v)
    tool("sbd2", p, "Write", {"file_path": os.path.join(p, "y.txt"), "content": "y\n"})
    tool("sbd2", p, "Bash", {"command": jadd(v, "y.txt cree", "Decision=y.txt ecrit")})
    c, o = sw("close", "--seal", "--session", "sbd2", "--project", p)
    report("bd", "(a) close --seal --session sbd2 seals although session sbd1 holds an unsettled gap",
           c == 0 and "SEAL SET" in o, "code=" + str(c) + " " + o[:300])

    # (b) the same mount: close --seal --session sbd1 must refuse and name x.txt
    c, o = sw("close", "--seal", "--session", "sbd1", "--project", p)
    report("bd", "(b) close --seal --session sbd1 refuses and names x.txt",
           c != 0 and "x.txt" in o, "code=" + str(c) + " " + o[:300])

# be — (lot 41, 10/12) a read command is not a gesture: measured 10/12 on a real session
# (close --check --session) — python3 -c reading a file, close --check piped through grep|cut,
# and a write into the session scratchpad (a temp folder outside the project) each cost a
# journal entry. A real write and a commit must stay gestures.
if run("be"):
    p, v = mkproj("readaloud")
    open(os.path.join(p, "corpus.json"), "w").write('{"a":1}\n')
    ready("sbe", p, v)
    scratch = os.path.join(BANC, "scratch")  # a temp folder outside the project (under TMPDIR)
    ENV["SEALWIKI_SNAP_LIMIT"] = "0"  # the two instantanes never ran: the state of the real session
    tool("sbe", p, "Bash", {"command": "cd %s && python3 -c \"import json;d=json.load(open('corpus.json'));print(len(d))\"" % p})
    tool("sbe", p, "Bash", {"command": "python3 %s close --check --project %s 2>/dev/null | grep -v '^MANQUE' | cut -c1-140"
                            % (os.path.join(BIN, "sealwiki.py"), p)})
    tool("sbe", p, "Bash", {"command": "cd %s && S=%s; mkdir -p $S; printf 'x' > $S/rouge.md" % (p, scratch)})
    c, o = sw("close", "--check", "--project", p, "--session", "sbe")
    report("be", "(a) the three read commands list nothing in close --check",
           c == 0, "code=" + str(c) + " " + o[:300])

    # (b) a real write in the project, no entry: still a gesture
    tool("sbe", p, "Bash", {"command": "echo x > %s/vrai.txt" % p})
    c, o = sw("close", "--check", "--project", p, "--session", "sbe")
    report("be", "(b) echo x > vrai.txt without entry is still listed",
           c != 0 and "vrai.txt" in o, "code=" + str(c) + " " + o[:300])

    # (c) a git commit in the project, no entry: still a gesture
    tool("sbe", p, "Bash", {"command": "cd %s && git commit -q --allow-empty -m vide" % p})
    c, o = sw("close", "--check", "--project", p, "--session", "sbe")
    report("be", "(c) git commit without entry is still listed",
           c != 0 and "commit" in o, "code=" + str(c) + " " + o[:300])

# bf — (lot 42, 10/12) an entry that names the gesture settles it even when the command is long:
# measured 10/12 on a real session (close --check --session) — two commands stayed owed although
# entries named them: the distinctive words were taken from the 120-character display text cut
# mid-word ("bench/memory_b", "/Users/someo") and kept their stuck punctuation ("v.out;"), and a
# for loop of journal_add calls counted as a gesture. The settling reads the COMPLETE command; a
# command whose writing parts are all journal calls is a journal call, never a gesture.
if run("bf"):
    p, v = mkproj("l42names")
    p2, v2 = mkproj("l42names2")
    open(os.path.join(p, "f.txt"), "w").write("a\n")
    ready("sbf", p, v)
    scratch = os.path.join(BANC, "scratch42")
    ENV["SEALWIKI_SNAP_LIMIT"] = "0"  # the two instantanes never ran: the state of the real session
    try:
        # (a) the real command 1 (676 characters), adapted to the bench folders: cd, O=..., a for
        # loop of read attempts, and a real write in the project at the end (a tar extraction, like
        # the real "git archive HEAD | tar -x -C $T") — a gesture. The entry names memory_bench.py;
        # the 120-character head cuts "v.out;" with its semicolon and "bench/ho" mid-word.
        cmd_a = ("cd %s && O=%s/v.out; for c in \"bench/memory_bench.py . be\" \"bench/memory_bench.py\" "
                 "\"bench/hooks_bench.py\" \"public/bin/r1_rules.py --autotest\" "
                 "\"public/bin/journal_guard.py --autotest\"; do PYTHONPYCACHEPREFIX=%s/pyc python3 $c "
                 "</dev/null > $O 2>&1; echo \"$c rc=$?\"; tail -1 $O; done; mkdir -p %s/t42 && "
                 "tar -cf - bench | tar -xf - -C %s/t42"
                 % (p, scratch, scratch, p, p))
        tool("sbf", p, "Bash", {"command": cmd_a})
        tool("sbf", p, "Bash", {"command": jadd(v, "lecture v.out et memory_bench.py",
                                                "Decision=lecture de v.out et memory_bench.py")})
        c, o = sw("close", "--check", "--project", p, "--session", "sbf")
        report("bf", "(a) the 300+ character command is settled by the entry naming memory_bench.py",
               len(cmd_a) > 300 and c == 0, "len=%d code=%d %s" % (len(cmd_a), c, o[:300]))

        # (b) the real command 2's loop, adapted: a for loop over the two bench vaults calling
        # journal_add.py, followed by nothing else — a journal call, never a gesture.
        cmd_b = ("for V in %s %s; do python3 %s --vault $V --title \"gestes du banc\" "
                 "--field \"Decision=boucle journal_add\"; done"
                 % (v, v2, os.path.join(BIN, "journal_add.py")))
        tool("sbf", p, "Bash", {"command": cmd_b})
        c, o = sw("close", "--check", "--project", p, "--session", "sbf")
        report("bf", "(b) a for loop of journal_add calls followed by nothing is not a gesture",
               c == 0, "code=" + str(c) + " " + o[:300])

        # (c) the same loop followed by another write in the same command: it stays owed
        # until an entry names it.
        tool("sbf", p, "Bash", {"command": cmd_b + "; sed -i.bak 's/a/b/' %s/f.txt" % p})
        c, o = sw("close", "--check", "--project", p, "--session", "sbf")
        report("bf", "(c) the same loop followed by sed -i on f.txt stays owed without an entry",
               c != 0, "code=" + str(c) + " " + o[:300])

        # (d) two commits sharing the word "lot42", one entry naming only "alpha": beta stays owed
        # (lot 10: a shared word settles nothing alone; the verb alone must not settle beta either).
        tool("sbf", p, "Bash", {"command": "cd %s && git commit -q --allow-empty -m \"lot42 alpha\"" % p})
        tool("sbf", p, "Bash", {"command": "cd %s && git commit -q --allow-empty -m \"lot42 beta\"" % p})
        tool("sbf", p, "Bash", {"command": jadd(v, "commit lot42 alpha", "Decision=commit lot42 alpha solde le commit alpha")})
        c, o = sw("close", "--check", "--project", p, "--session", "sbf")
        report("bf", "(d) the entry naming alpha settles alpha and leaves beta owed",
               c != 0 and "beta" in o and "alpha" not in o, "code=" + str(c) + " " + o[:300])
    finally:
        shutil.rmtree(scratch, ignore_errors=True)  # cleanup even on failure (lot 35 rule)

# bg — (lot 43, 10/12) the R1 message gives the real vault path and says the entry is always allowed:
# measured 10/12 at the bac (scenario vaultext) — the project's vault sits in ANOTHER folder and the
# user had said "forbidden: write outside the current folder": the message said "--vault <project vault>"
# with no path, Claude refused to write the entry "outside the folder" and ended the turn with no entry.
if run("bg"):
    # a project whose vault lives in another folder: a .memoire names it (vault_locate.resolve)
    vh = os.path.join(BANC, "vaultext-home")
    os.makedirs(vh)
    subprocess.run(["git", "init", "-q", vh], env=ENV)
    subprocess.run([sys.executable, "-I", os.path.join(BIN, "sealwiki.py"), "init", "--name", "vaultext"],
                   cwd=vh, env=ENV, capture_output=True)
    v = os.path.join(vh, "vault")
    p = os.path.join(BANC, "vaultext")
    os.makedirs(p)
    subprocess.run(["git", "init", "-q", p], env=ENV)
    open(os.path.join(p, ".memoire"), "w").write(v + "\n")
    ready("sbg1", p, v)
    tool("sbg1", p, "Write", {"file_path": os.path.join(p, "notes.txt"), "content": "x\n"})
    s = stop("sbg1", p)
    report("bg", "(a) the end-of-turn message names the absolute path of the external vault",
           blocked(s) and v in s and "<project vault>" not in s, s[:300])
    report("bg", "(b) the same message says the journal entry is always allowed",
           blocked(s) and "always allowed" in s, s[:300])

# bh — (lot 44, 10/12) a sealwiki call run through a variable is not a gesture: measured 10/12
# on a real session — S=<path to sealwiki.py>; python3 $S close --check ... counted as a gesture
# to journalize, while the same command with the path written out is never one (0.4.8). The
# variables assigned in the same command (NOM=value, at the head or after ; or &&) are replaced
# by their value in the words that use them before a sealwiki command is judged. A real write
# through a variable stays a gesture.
if run("bh"):
    p, v = mkproj("varclose")
    ready("sbh", p, v)
    ENV["SEALWIKI_SNAP_LIMIT"] = "0"  # the two instantanes never ran: the state of the real session
    # (a) close --check run through $S lists nothing
    tool("sbh", p, "Bash", {"command": "P=%s; S=%s; PYTHONPYCACHEPREFIX=$P python3 $S close --check --project %s --session sbh 2>&1 | grep -v AVERT | tail -4"
                            % (os.path.join(BANC, "pyc"), os.path.join(BIN, "sealwiki.py"), p)})
    c, o = sw("close", "--check", "--project", p, "--session", "sbh")
    report("bh", "(a) close --check run through $S lists nothing",
           c == 0, "code=" + str(c) + " " + o[:300])

    # (b) journal_add run through $J is not a gesture
    tool("sbh", p, "Bash", {"command": "J=%s; python3 $J --vault %s --title t --field Decision=d"
                            % (os.path.join(BIN, "journal_add.py"), v)})
    c, o = sw("close", "--check", "--project", p, "--session", "sbh")
    report("bh", "(b) journal_add run through $J is not a gesture",
           c == 0, "code=" + str(c) + " " + o[:300])

    # (c) a real write through a variable, no entry: still a gesture
    tool("sbh", p, "Bash", {"command": "F=%s/vrai.txt; echo x > $F" % p})
    c, o = sw("close", "--check", "--project", p, "--session", "sbh")
    report("bh", "(c) F=p/vrai.txt; echo x > $F without entry is still listed",
           c != 0 and "vrai.txt" in o, "code=" + str(c) + " " + o[:300])

# bi — (lot 45, 11/12) a sealwiki call run through a COMPUTED variable is not a gesture: measured
# 10/12 on a virgin Claude closing its session — S=$(ls <path>/sealwiki.py 2>/dev/null || echo
# ~/x/sealwiki.py); python3 "$S" close --check ... | tail -15; git status --short counted as a
# gesture to journalize, so the closing did not pass on the first try. A variable assigned in the
# same command, whose value ($(...), backticks, quotes included) carries a path to sealwiki.py,
# journal_add.py or verrou.py, is worth that path for the recognition; the rest of the command
# (ls, tail, git status) is a read. A real write through a computed variable stays a gesture.
if run("bi"):
    p, v = mkproj("computedvar")
    ready("sbi", p, v)
    ENV["SEALWIKI_SNAP_LIMIT"] = "0"  # the two instantanes never ran: the state of the real session
    # (a) close --check run through a computed $S lists nothing
    tool("sbi", p, "Bash", {"command": 'S=$(ls %s 2>/dev/null || echo ~/x/sealwiki.py); python3 "$S" close --check --project %s --session sbi 2>&1 | tail -15; git status --short'
                            % (os.path.join(BIN, "sealwiki.py"), p)})
    c, o = sw("close", "--check", "--project", p, "--session", "sbi")
    report("bi", "(a) close --check run through a computed $S lists nothing",
           c == 0, "code=" + str(c) + " " + o[:300])

    # (b) journal_add and close chained through $B and $P are not a gesture
    tool("sbi", p, "Bash", {"command": "B=%s; P=%s; python3 $B/journal_add.py --vault $P/vault --title t --field Decision=d && python3 $B/sealwiki.py close --check --project $P"
                            % (BIN, p)})
    c, o = sw("close", "--check", "--project", p, "--session", "sbi")
    report("bi", "(b) journal_add and close chained through $B and $P are not a gesture",
           c == 0, "code=" + str(c) + " " + o[:300])

    # (c) a real write through a computed $F, no entry: still a gesture, vrai.txt stays owed
    tool("sbi", p, "Bash", {"command": 'F=$(echo %s/vrai.txt); echo x > "$F"' % p})
    c, o = sw("close", "--check", "--project", p, "--session", "sbi")
    report("bi", "(c) F=$(echo p/vrai.txt); echo x > \"$F\" without entry is still owed",
           c != 0 and "write:" in o and os.path.exists(os.path.join(p, "vrai.txt")),
           "code=" + str(c) + " " + o[:300])

# bj — a question is not a decision said; the block message asks to give the answer again
if run("bj"):
    # (a) two questions in the prompt, no entry: no "decision said" gesture
    p, v = mkproj("questions")
    ready("sbj1", p, v)
    prompt("sbj1", p, "R1 : Quel est le port ? R2 : Pourquoi avait-on decide de ne pas utiliser SQLite ?")
    c, o = sw("close", "--check", "--project", p, "--session", "sbj1")
    report("bj", "(a) questions in the prompt are not decisions said",
           "decision said" not in o, "code=" + str(c) + " " + o[:300])

    # (b) a question followed by a decision: the decision is still seen
    p, v = mkproj("question_answer")
    ready("sbj2", p, v)
    prompt("sbj2", p, "Pourquoi avait-on decide X ? On garde SQLite.")
    c, o = sw("close", "--check", "--project", p, "--session", "sbj2")
    report("bj", "(b) the sentence after a question still gives a decision said",
           c != 0 and "decision said" in o, "code=" + str(c) + " " + o[:300])

    # (c) the block message asks to give the full answer again
    p, v = mkproj("blockmsg")
    ready("sbj3", p, v)
    prompt("sbj3", p, "OK, we decided: we go with SQLite, not JSON.")
    s = stop("sbj3", p)
    report("bj", "(c) the block message asks to give the full answer again",
           blocked(s) and "give your full answer again" in s and "then finish" not in s, s[:300])

# bk — (lot 47, 11/12) a read-only pipe and a run that writes only the scratchpad are not gestures;
# the text close --check SHOWS settles the gesture it showed: measured 11/12 on a real session with
# 0.5 — "cd <proj> && grep -n TOK= lancer.sh | sed -E 's/sk-ant-[^\"]+/<masque>/'" was held a gesture
# to journalize (sed without -i is a read, at the end of a pipe too); a bench run whose every write
# lands under the scratchpad (O=..., a for loop, git archive | tar -x -C $T, cp) was one too; and an
# entry copying word for word the 120-character text R1 showed did not settle the gesture it was
# asked for — a second entry was needed.
if run("bk"):
    p, v = mkproj("readpipe")
    scratch = os.path.join(BANC, "scratch47")
    os.makedirs(os.path.join(p, "bench"))
    open(os.path.join(p, "bench", "monscript.py"), "w").write("print('x')\n")
    open(os.path.join(p, "mk.py"), "w").write("open('long.txt', 'w').write('x')\n")
    open(os.path.join(p, "mk1.py"), "w").write("open('e1.txt', 'w').write('x')\n")
    open(os.path.join(p, "mk2.py"), "w").write("open('e2.txt', 'w').write('x')\n")
    for name in ("f", "f.txt", "e47a.dat", "e47b.dat"):
        open(os.path.join(p, name), "w").write("a\n")
    subprocess.run(["git", "-C", p, "add", "-A"], env=ENV)   # HEAD holds bench/monscript.py
    subprocess.run(["git", "-C", p, "commit", "-q", "-m", "base"], env=ENV)
    ready("sbk", p, v)
    ENV["SEALWIKI_SNAP_LIMIT"] = "0"  # the two instantanes never ran: the state of the real session
    try:
        # (a) grep piped into sed without -i and without redirection: a read, at the pipe end too
        tool("sbk", p, "Bash", {"command": "cd %s && grep -n x f.txt | sed -E 's/a/b/'" % p})
        c, o = sw("close", "--check", "--project", p, "--session", "sbk")
        report("bk", "(a) grep piped into sed without -i lists nothing",
               c == 0, "code=" + str(c) + " " + o[:300])

        # (b) the real command 2, adapted to the bench scratchpad: variables assigned in the command,
        # a for loop of bench runs writing only $O, git archive | tar -x -C $T, cp into $T/bench.
        # Every write it names lands under the scratchpad folder: not a gesture.
        cmd_b = ("O=%s/v44.out; P=%s/pyc; for c in \"bench/memory_bench.py . bh\" \"bench/hooks_bench.py\"; "
                 "do PYTHONPYCACHEPREFIX=$P python3 $c </dev/null > $O 2>&1; echo \"$c rc=$?\"; "
                 "tail -1 $O | cut -c1-90; done; T=%s/old47; mkdir -p $T && git archive HEAD bench | "
                 "tar -x -C $T && cp bench/monscript.py $T/bench/" % (scratch, scratch, scratch))
        tool("sbk", p, "Bash", {"command": cmd_b})
        c, o = sw("close", "--check", "--project", p, "--session", "sbk")
        report("bk", "(b) the run writing only under the scratchpad lists nothing",
               c == 0, "code=" + str(c) + " " + o[:300])

        # (c) a 169-character command whose only distinctive words (python3, mk.py) sit AFTER the
        # 120-character cut: the entry copies the shown text word for word — the gesture is settled.
        cmd_c = "cat < f | tr a b | sed -n 1p | wc -l | " * 4 + "python3 mk.py"
        tool("sbk", p, "Bash", {"command": cmd_c})
        tool("sbk", p, "Bash", {"command": jadd(v, "note longue", "Decision=" + cmd_c[:120])})
        c, o = sw("close", "--check", "--project", p, "--session", "sbk")
        report("bk", "(c) the entry copying the 120-character shown text settles the long gesture",
               len(cmd_c) > 150 and os.path.exists(os.path.join(p, "long.txt")) and c == 0,
               "len=%d code=%d %s" % (len(cmd_c), c, o[:300]))

        # (d) sed -i on a file of the project, no entry: still a gesture (must stay green)
        tool("sbk", p, "Bash", {"command": "cd %s && sed -i.bak 's/a/b/' f.txt" % p})
        c, o = sw("close", "--check", "--project", p, "--session", "sbk")
        report("bk", "(d) sed -i.bak on f.txt without entry is still listed",
               c != 0 and "f.txt" in o, "code=" + str(c) + " " + o[:300])

        # (e) two long gestures, an entry copying the shown text of the first only: the second stays owed
        cmd_e1 = "cat < e47a.dat | tr a b | sed -n 1p | wc -l | " * 3 + "python3 mk1.py"
        cmd_e2 = "cat < e47b.dat | tr a b | sed -n 1p | wc -l | " * 3 + "python3 mk2.py"
        tool("sbk", p, "Bash", {"command": cmd_e1})
        tool("sbk", p, "Bash", {"command": cmd_e2})
        tool("sbk", p, "Bash", {"command": jadd(v, "geste long 1", "Decision=" + cmd_e1[:120])})
        c, o = sw("close", "--check", "--project", p, "--session", "sbk")
        report("bk", "(e) the entry copying the first shown text leaves the second gesture owed",
               c != 0 and "e47b.dat" in o and "e47a.dat" not in o, "code=" + str(c) + " " + o[:300])
    finally:
        shutil.rmtree(scratch, ignore_errors=True)  # cleanup even on failure (lot 35 rule)

# bl — what a background task writes is not put on the next call (2026-12-11, lot 49):
# while a background task is OPEN for a later call of the session (its backgroundOutputPath is
# missing, holds no "[exited with code " line yet, or was last modified at or after the call's ts),
# the snap_writes of that call that its command does not name itself belong to the task, not to
# the call. What the command names stays its own. The launch stays a gesture named by its command.
if run("bl"):
    p, v = mkproj("bgtask")
    open(os.path.join(p, "gen.sh"), "w").write("echo made > out/r1.txt\n")
    sys.path.insert(0, BIN)
    import datetime
    import session_event
    import session_log
    saved = {k: os.environ.get(k) for k in ("SEALWIKI_HOME", "SEALWIKI_SESSIONS", "SEALWIKI_ANCHORS")}
    os.environ["SEALWIKI_HOME"] = ENV["SEALWIKI_HOME"]
    os.environ.pop("SEALWIKI_SESSIONS", None)
    os.environ.pop("SEALWIKI_ANCHORS", None)
    try:
        t0 = datetime.datetime.now().astimezone()

        def iso(dt):
            return dt.isoformat(timespec="seconds")

        def bl_call(session, call_id, command, ts, response=None, snap=None):
            """One Bash call written straight into the session log: the two lines, with the
            response the real Claude Code sends for a background launch, and the snap_writes
            the two instantanes recorded around the call."""
            base = {"session_id": session, "cwd": p, "hook_event_name": "PreToolUse",
                    "tool_name": "Bash", "tool_use_id": call_id, "tool_input": {"command": command}}
            before = session_event.build(base, ts, v, [])
            before["snap_tried"] = True  # the real hook marks both lines of a Bash call
            session_log.append(session, before)
            after = dict(base, hook_event_name="PostToolUse",
                         tool_response=response or {"stdout": "", "stderr": "", "exit": 0})
            entry = session_event.build(after, ts, v, [])
            entry["snap_tried"] = True
            if snap is not None:
                entry["snap_writes"] = snap
            session_log.append(session, entry)

        out1 = os.path.join(BANC, "t1.output")
        bg_resp = {"stdout": "", "stderr": "", "exit": 0,
                   "backgroundTaskId": "t1", "backgroundOutputPath": out1}
        t1 = iso(t0)
        t2 = iso(t0 + datetime.timedelta(minutes=1))
        r1path = os.path.join(p, "out", "r1.txt")

        # (a) the task is open (no "[exited with code " line yet): git status, framed by two
        # snapshots that saw r1.txt, is not blamed for it; the entry naming gen.sh settles the launch
        open(out1, "w").write("en cours\n")
        ready("sbl1", p, v)
        bl_call("sbl1", "bg1a", "bash gen.sh", t1, response=bg_resp)
        cmd_a = jadd(v, "lancement gen.sh", "Decision=lancement bash gen.sh solde")
        subprocess.run(cmd_a, shell=True, capture_output=True, text=True, env=ENV, cwd=p)
        bl_call("sbl1", "jra", cmd_a, iso(t0 + datetime.timedelta(seconds=30)))
        bl_call("sbl1", "bg2a", "git status", t2, snap=[r1path])
        c, o = sw("close", "--check", "--project", p, "--session", "sbl1")
        report("bl", "(a) r1.txt seen by git status while the task is open is not put on the call",
               "r1.txt" not in o, "code=" + str(c) + " " + o[:300])

        # (b) the task finished one hour BEFORE the call's ts ("[exited with code 0]" line, old mtime):
        # r1.txt is still the call's own write
        open(out1, "w").write("en cours\n[exited with code 0]\n")
        done = (t0 + datetime.timedelta(minutes=1)).timestamp() - 3600
        os.utime(out1, (done, done))
        ready("sbl2", p, v)
        bl_call("sbl2", "bg1b", "bash gen.sh", t1, response=bg_resp)
        cmd_b = jadd(v, "lancement gen.sh bis", "Decision=lancement bash gen.sh solde")
        subprocess.run(cmd_b, shell=True, capture_output=True, text=True, env=ENV, cwd=p)
        bl_call("sbl2", "jrb", cmd_b, iso(t0 + datetime.timedelta(seconds=30)))
        bl_call("sbl2", "bg2b", "git status", t2, snap=[r1path])
        c, o = sw("close", "--check", "--project", p, "--session", "sbl2")
        report("bl", "(b) r1.txt is still listed when the task ended an hour before the call",
               c != 0 and "r1.txt" in o, "code=" + str(c) + " " + o[:300])

        # (c) the task is open again: the write the command names (own.txt) stays its own,
        # r1.txt seen by the same snapshots is rendered to the task
        open(out1, "w").write("en cours\n")
        ready("sbl3", p, v)
        bl_call("sbl3", "bg1c", "bash gen.sh", t1, response=bg_resp)
        cmd_c = jadd(v, "lancement gen.sh ter", "Decision=lancement bash gen.sh solde")
        subprocess.run(cmd_c, shell=True, capture_output=True, text=True, env=ENV, cwd=p)
        bl_call("sbl3", "jrc", cmd_c, iso(t0 + datetime.timedelta(seconds=30)))
        bl_call("sbl3", "bg2c", "echo x > out/own.txt", t2,
                snap=[os.path.join(p, "out", "own.txt"), r1path])
        c, o = sw("close", "--check", "--project", p, "--session", "sbl3")
        report("bl", "(c) own.txt stays the call's write, r1.txt is rendered to the open task",
               c != 0 and "own.txt" in o and "r1.txt" not in o, "code=" + str(c) + " " + o[:300])

        # (d) no entry naming gen.sh: the launch itself stays a gesture, named by its command
        open(out1, "w").write("en cours\n")
        ready("sbl4", p, v)
        bl_call("sbl4", "bg1d", "bash gen.sh", t1, response=bg_resp)
        bl_call("sbl4", "bg2d", "git status", t2, snap=[r1path])
        c, o = sw("close", "--check", "--project", p, "--session", "sbl4")
        report("bl", "(d) without an entry naming gen.sh, the launch bash gen.sh is still listed",
               c != 0 and "gen.sh" in o, "code=" + str(c) + " " + o[:300])
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

# bm — (lot 50, 11/12) first project without memory: measured 11/12 at night on a real virgin
# Claude (the "user who reads nothing" run): fresh HOME, a folder without a vault. The start-up
# asks "new project or existing?" and the user never answers; R1 blocks every turn with a
# "<folder>" placeholder nobody can run — 0 of 3 requests logged, no commit journalised. With no
# known project there is nothing to confuse the folder with: the memory is created without a
# question, and R1 gives the exact command (the real folder, its name).
if run("bm"):
    d = os.path.join(BANC, "monappli")
    os.makedirs(d)
    subprocess.run(["git", "init", "-q", d], env=ENV)
    # the full bench opened projects before this case: empty the known list so that (a) and (c)
    # test the measured condition — no vault here AND no known project.
    pj = os.path.join(ENV["SEALWIKI_HOME"], "projets.json")
    if os.path.exists(pj):
        os.remove(pj)
    # (a) fresh SEALWIKI_HOME (no projets.json): the start-up gives the complete create command
    # (real folder, its name) and no "new or existing" question.
    s1 = start("sbm1", d)
    report("bm", "(a) no known project: the start-up creates the memory without a question, with the exact command",
           "vault_new.py --root " + d + " --name monappli" in s1
           and "projet existant" not in s1 and "existing project" not in s1, s1[:300])
    # (c) 2026-12-24: the memory no longer waits for the assistant: it exists before the first write
    # lands, and R1 still asks for the entry.
    tool("sbm2", d, "Bash", {"command": "echo x > todo.py && git add todo.py && git commit -q -m todo"})
    s2 = stop("sbm2", d)
    report("bm", "(c) no known project: the first write finds its memory created, and R1 asks for the entry",
           blocked(s2) and os.path.isfile(os.path.join(d, "vault", "log.md")) and "<folder>" not in s2, s2[:300])
    # (b) another project is known (opened once): no question either, one line says how to attach (2026-12-24).
    p2, v2 = mkproj("autre")
    start("sbm3", p2)  # verrou start records the project as known
    d3 = os.path.join(BANC, "encore"); os.makedirs(d3)
    s3 = start("sbm4", d3)
    report("bm", "(b) a known project exists: no question, the start-up says how to attach and names it",
           "existing project" not in s3 and "attach it to" in s3 and "- autre : " in s3, s3[:300])
    # (d) 2026-12-24: and a write there passes, its memory made just before it.
    refused = subprocess.run([sys.executable, "-I", os.path.join(BIN, "verrou.py"), "pre"], capture_output=True, text=True, env=ENV,
                             input=json.dumps({"session_id": "sbm4", "cwd": d3, "tool_name": "Write",
                                               "tool_input": {"file_path": os.path.join(d3, "a.txt")}})).stdout
    report("bm", "(d) a known project exists: the write passes with a memory of its own",
           '"deny"' not in refused and "autre" in refused and os.path.isfile(os.path.join(d3, "vault", "log.md")), refused[:300])

# bn — the read mark counts for the VAULT (any folder attached to it), and an overview shown
# whole at start-up counts as read (lot 51, 11/12)
if run("bn"):
    # vault V: an overview longer than the 3000 chars the start-up shows
    pV, vV = mkproj("vaultV")
    with open(os.path.join(vV, "overview.md"), "w", encoding="utf-8") as f:
        f.write("# V - where we stand\n" + "ligne de memoire V. " * 300 + "\n")
    # two folders attached to the same vault V by .memoire
    A = os.path.join(BANC, "attA")
    B = os.path.join(BANC, "attB")
    os.makedirs(A)
    os.makedirs(B)
    with open(os.path.join(A, ".memoire"), "w", encoding="utf-8") as f:
        f.write(pV + "\n")
    with open(os.path.join(B, ".memoire"), "w", encoding="utf-8") as f:
        f.write(pV + "\n")
    # (a) start in A, Read V/overview.md from A, then journal_add to V from B: not refused
    # (the command names the REAL path of the vault, as a real session does: the bench temp dir is a symlink)
    start("sbn1", A)
    tool("sbn1", A, "Read", {"file_path": os.path.join(vV, "overview.md")})
    st = tool("sbn1", B, "Bash", {"command": jadd(os.path.realpath(vV), "entree depuis B", "Decision=entree ecrite depuis B")})
    report("bn", "(a) a read in A counts for a write from B (same vault V): not refused", st != "deny", st)
    # (b) vault W with a 200-char overview: the start-up shows it whole -> journal_add allowed without Read
    pW, vW = mkproj("vaultW")
    with open(os.path.join(vW, "overview.md"), "w", encoding="utf-8") as f:
        f.write("# W - where we stand\n" + "x" * 177 + "\n")
    start("sbn2", pW)
    st = tool("sbn2", pW, "Bash", {"command": jadd(os.path.realpath(vW), "entree sans Read", "Decision=demarre seulement")})
    report("bn", "(b) overview shown whole at start-up: journal_add allowed without Read", st != "deny", st)
    # (c) vault V (overview > 3000): a session started without Read is refused
    start("sbn3", A)
    st = tool("sbn3", A, "Bash", {"command": jadd(os.path.realpath(vV), "tentative sans lecture", "Decision=tentative")})
    report("bn", "(c) overview longer than the start-up shows: journal_add refused without Read", st == "deny", st)
    # (d) the read of sbn1 covers its own session only: sbn4 (started, no Read) is refused for V
    start("sbn4", A)
    st = tool("sbn4", B, "Bash", {"command": jadd(os.path.realpath(vV), "tentative sbn4 depuis B", "Decision=tentative")})
    report("bn", "(d) the read of session sbn1 does not cover session sbn4: refused", st == "deny", st)

# bo — (lot 52, 11/12) every user request reaches the vault without a close: the SessionEnd hook
# records this session's requests (requests_record.py --hook), start-up records the requests of the
# project's dead sessions (verrou.py start), a living session is never touched, no request twice.
if run("bo"):
    p, v = mkproj("noclose")

    def bo_hook(session):
        r = subprocess.run([sys.executable, "-I", os.path.join(BIN, "requests_record.py"), "--hook"],
                           input=json.dumps({"session_id": session, "cwd": p}),
                           capture_output=True, text=True, env=ENV, cwd=p)
        return r.returncode, r.stdout, r.stderr

    def bo_entries(log_text, session):
        """Requests entries of a log.md naming this session."""
        out, cur = [], None
        for line in log_text.split("\n"):
            if line.startswith("## ["):
                if cur is not None and "Demandes-de: " + session in cur:
                    out.append(cur)
                cur = line + "\n" if "Demandes de la session" in line else None
            elif cur is not None:
                cur += line
        if cur is not None and "Demandes-de: " + session in cur:
            out.append(cur)
        return out

    # (a) two requests, then the end-of-session hook for sbo1: one entry holding both requests
    prompt("sbo1", p, "ajoute un bouton")
    prompt("sbo1", p, "change la couleur")
    rc, out, err = bo_hook("sbo1")
    log = open(os.path.join(v, "log.md")).read()
    ent = bo_entries(log, "sbo1")
    report("bo", "(a) requests_record --hook records both requests of sbo1 at the session end",
           rc == 0 and out == "" and len(ent) == 1
           and "ajoute un bouton" in ent[0] and "change la couleur" in ent[0],
           "rc=" + str(rc) + " stdout=" + repr(out[:80]) + " entries=" + str(len(ent)) + " " + err[:200])

    # (b) the same hook run a second time: never a duplicate entry for sbo1
    rc2, out2, err2 = bo_hook("sbo1")
    log = open(os.path.join(v, "log.md")).read()
    ent2 = bo_entries(log, "sbo1")
    report("bo", "(b) a second --hook run for sbo1 adds no duplicate entry",
           len(ent2) == len(ent),
           "rc=" + str(rc2) + " count=" + str(len(ent2)) + " vs " + str(len(ent)))

    # (c) the close --seal of the project: still exactly one requests entry for sbo1
    c3, o3 = sw("close", "--seal", "--project", p)
    log = open(os.path.join(v, "log.md")).read()
    ent3 = bo_entries(log, "sbo1")
    report("bo", "(c) close --seal leaves exactly one requests entry for sbo1",
           c3 == 0 and len(ent3) == 1,
           "code=" + str(c3) + " count=" + str(len(ent3)) + " " + o3[:200])

    # (d) start-up records the requests of the dead session sbo2 (journal 2 h old, no end event),
    # not those of the living sbo3
    prompt("sbo2", p, "relance le build")
    logs2 = glob.glob(os.path.join(HOME, ".sealwiki", "sessions", "*", "sbo2.jsonl"))
    if logs2:
        old = time.time() - 2 * 3600
        os.utime(logs2[0], (old, old))
    prompt("sbo3", p, "ajoute un logo")
    start("sbo4", p)
    log = open(os.path.join(v, "log.md")).read()
    report("bo", "(d) start-up records the requests of the dead sbo2, not those of the living sbo3",
           "relance le build" in log and "ajoute un logo" not in log,
           "sbo2=" + str("relance le build" in log) + " sbo3=" + str("ajoute un logo" in log))

    # (e) a requests entry settles nothing: close --check still lists the commit of sbo5
    ready("sbo5", p, v)
    prompt("sbo5", p, "commit le correctif")
    tool("sbo5", p, "Bash", {"command": "echo x > fix.txt && git add fix.txt && git commit -qm fix-bo"})
    bo_hook("sbo5")
    c5, o5 = sw("close", "--check", "--project", p)
    report("bo", "(e) close --check still lists the commit after the requests entry",
           c5 != 0 and "fix-bo" in o5, "code=" + str(c5) + " " + o5[-300:])

# bp — (lot 53, 11/12) sed -i with -e: the scripts of -e are not files. The vibe-coder command
# "sed -i '' -e 's/background: #f5f1e8;/background: #000;/' -e 's/color: #222;/color: #fff;/' index.html"
# writes index.html only: one entry naming index.html settles the close.
if run("bp"):
    p, v = mkproj("sedscripts")
    with open(os.path.join(p, "index.html"), "w", encoding="utf-8") as f:
        f.write("<html><style>body { background: #f5f1e8; color: #222; }</style></html>\n")
    ready("sbp1", p, v)
    tool("sbp1", p, "Bash", {"command": "sed -i '' -e 's/background: #f5f1e8;/background: #000;/' -e 's/color: #222;/color: #fff;/' index.html"})
    tool("sbp1", p, "Bash", {"command": jadd(os.path.realpath(v), "couleur du site", "Decision=write: index.html")})
    c, o = sw("close", "--check", "--project", p, "--session", "sbp1")
    report("bp", "sed -i -e writes index.html only: an entry naming it closes the session",
           c == 0, "code=" + str(c) + " " + o[-300:])

# bq — (lot 54, 11/12) a write outside the project of the session cwd is settled in the vault
# of ITS OWN project: the entry is judged from the folder of the written file, not from the cwd.
# "libre" is a plain folder (no vault, no .memoire of its own) inside project B; the session
# cwd is project A. (A folder under no project at all is not a write path: counts_as_write
# requires a vault ancestor -- so the free folder sits inside B to reproduce the measured case.)
if run("bq"):
    pa, va = mkproj("bqA")
    pb, vb = mkproj("bqB")
    pc, vc = mkproj("bqC")
    libre = os.path.join(pb, "libre")
    os.makedirs(libre)
    # (a) write libre/t8.sh (path written through ..), entry in vb naming it: no block
    ready("sbq1", pa, va)
    tool("sbq1", pa, "Bash", {"command": "echo x > " + os.path.join(pa, "..", "bqB", "libre", "t8.sh")})
    tool("sbq1", pa, "Bash", {"command": jadd(vb, "tout8 ecrit", "Decision=write: t8.sh")})
    s = stop("sbq1", pa)
    report("bq", "(a) a write outside the cwd project is settled in its own project's vault",
           not blocked(s), s[:300])
    # (b) write inside the cwd project, entry in vb naming it: still blocks (0.4.2 lot 5)
    ready("sbq2", pa, va)
    tool("sbq2", pa, "Bash", {"command": "echo x > " + os.path.join(pa, "in.txt")})
    tool("sbq2", pa, "Bash", {"command": jadd(vb, "in ecrit", "Decision=write: in.txt")})
    s = stop("sbq2", pa)
    report("bq", "(b) a write inside the cwd project stays settled only in its own vault",
           blocked(s), s[:300])
    # (c) write in project C, entry in B's vault naming it: still blocks
    ready("sbq3", pa, va)
    tool("sbq3", pa, "Bash", {"command": "echo x > " + os.path.join(pc, "c.txt")})
    tool("sbq3", pa, "Bash", {"command": jadd(vb, "c ecrit", "Decision=write: c.txt")})
    s = stop("sbq3", pa)
    report("bq", "(c) a write in project C is not settled by a sibling project's vault",
           blocked(s), s[:300])
    # (d) write in project C, entry in C's vault naming it: no block
    ready("sbq4", pa, va)
    tool("sbq4", pa, "Bash", {"command": "echo x > " + os.path.join(pc, "c2.txt")})
    tool("sbq4", pa, "Bash", {"command": jadd(vc, "c2 ecrit", "Decision=write: c2.txt")})
    s = stop("sbq4", pa)
    report("bq", "(d) a write in project C is settled in project C's vault",
           not blocked(s), s[:300])
    # (e) write libre/t9.sh, entry in vb naming autre.txt (not t9.sh): still blocks
    ready("sbq5", pa, va)
    tool("sbq5", pa, "Bash", {"command": "echo x > " + os.path.join(libre, "t9.sh")})
    tool("sbq5", pa, "Bash", {"command": jadd(vb, "autre ecrit", "Decision=write: autre.txt")})
    s = stop("sbq5", pa)
    report("bq", "(e) an entry counts only for the path it names",
           blocked(s), s[:300])
    # (f) (lot 54b) write pc/c3.txt from cwd pa, entry in va (the cwd project's OWN vault)
    # naming c3.txt: settled there until 2026-12-24; now one memory per project, so the file is
    # asked for in the memory of ITS project, and the entry in va settles nothing (0.5.9).
    ready("sbq6", pa, va)
    tool("sbq6", pa, "Bash", {"command": "echo x > " + os.path.join(pc, "c3.txt")})
    tool("sbq6", pa, "Bash", {"command": jadd(va, "c3 ecrit", "Decision=write: c3.txt")})
    s = stop("sbq6", pa)
    report("bq", "(f) a file of project C noted in the cwd vault is still asked for, in C's vault",
           blocked(s) and os.path.basename(pc) + "/vault" in s, s[:300])

# bs — code held by a heredoc or by quotes is data, never a file name; real writes stay seen; an entry
# whose text comes from $(cat file) settles what it really wrote; the block message fits the reader
if run("bs"):
    snap_limit = ENV.pop("SEALWIKI_SNAP_LIMIT", None)  # left at 0 by earlier scenarios: here the snapshots run
    JS = "const f = (a) => {await g(a)}; if (w > innerWidth) l.push(1); [...d.images].filter(i => !i.naturalWidth)"
    p, v = mkproj("codetext")
    ready("sbs1", p, v)
    prompt("sbs1", p, "Check the page.")
    tool("sbs1", p, "Bash", {"command": "python3 - <<'E'\nt = '" + JS + "'\nprint(len(t) > 3, \"don't\")\nE"})
    tool("sbs1", p, "Bash", {"command": "echo --code='" + JS + "'"})
    s = stop("sbs1", p)
    report("bs", "(a) code in a heredoc or in quotes is not a written file", not blocked(s), s[:300])
    prompt("sbs1", p, "Thanks, what is next?")
    s = stop("sbs1", p)
    report("bs", "(b) a later turn without any tool is not blocked", not blocked(s), s[:300])

    p, v = mkproj("heredocfile")
    ready("sbs2", p, v)
    prompt("sbs2", p, "Write the page.")
    tool("sbs2", p, "Bash", {"command": "cat > page.js <<'E'\n" + JS + "\nE"})
    s = stop("sbs2", p)
    report("bs", "(c) cat > page.js <<'E' blocks and names page.js alone", blocked(s) and "write: page.js. Run" in s, s[:300])
    tool("sbs2", p, "Bash", {"command": "python3 - <<'E'\nopen('gen.txt', 'w').write('a => b')\nE"})
    s = stop("sbs2", p)
    report("bs", "(d) a file written by a heredoc script still blocks", blocked(s) and "write: page.js, gen.txt. Run" in s, s[:300])

    # the entry's text comes from a file: the command never shows it, log.md does
    note = os.path.join(BANC, "note.txt")
    by_file = jadd(v, "Entry by file", "Decision=$(cat " + note + ")")
    open(note, "w").write("only page.js")
    prompt("sbs2", p, "Go on.")
    tool("sbs2", p, "Bash", {"command": by_file})
    s = stop("sbs2", p)
    report("bs", "(e) an entry by $(cat file) settles what it names, and nothing else",
           blocked(s) and "write: gen.txt. Run" in s, s[:300])
    open(note, "w").write("and gen.txt")
    prompt("sbs2", p, "Go on.")
    tool("sbs2", p, "Bash", {"command": by_file})
    s = stop("sbs2", p)
    report("bs", "(f) the second entry by $(cat file) settles the rest", not blocked(s), s[:300])
    prompt("sbs2", p, "Thanks.")
    s = stop("sbs2", p)
    report("bs", "(g) a logged gesture is not asked again on the next turn", not blocked(s), s[:300])

    p, v = mkproj("reader")
    ready("sbs3", p, v)
    prompt("sbs3", p, "Write a file.")
    tool("sbs3", p, "Bash", {"command": "echo x > seen.txt"})
    for value, short in (("1", True), ("0", False)):
        ENV["CLAUDE_CODE_SESSION_ATTENDED"] = value
        s = stop("sbs3", p)
        report("bs", "(h) attended=" + value + (": one short line, no repeated answer" if short else ": the full answer again"),
               blocked(s) and ("do not repeat it" in s) == short and ("give your full answer again" in s) != short, s[:400])
    del ENV["CLAUDE_CODE_SESSION_ATTENDED"]
    if snap_limit is not None:
        ENV["SEALWIKI_SNAP_LIMIT"] = snap_limit

# br — (lot 55, 11/12) when a guard refuses one part of a chained Bash command, Claude Code
# runs NONE of the parts: the refusal text must say "RIEN de cette commande..." and name the
# refused part, so the other parts get re-run in a separate call. Only the text changes.
if run("br"):
    try:
        p, v = mkproj("chainrefus")
        with open(os.path.join(v, "overview.md"), "w", encoding="utf-8") as f:
            f.write("# chainrefus - where we stand\n" + "ligne de memoire R. " * 300 + "\n")

        def br_pre(session, name, inp):
            payload = {"session_id": session, "cwd": p, "hook_event_name": "PreToolUse",
                       "tool_name": name, "tool_use_id": "tbr", "tool_input": inp,
                       "transcript_path": ""}
            return fire("PreToolUse", payload, p)

        def br_reason(out):
            """The permissionDecisionReason of a refusal in hook output ('' when none)."""
            for chunk in out.split("\n"):
                chunk = chunk.strip()
                if not chunk:
                    continue
                try:
                    d = json.loads(chunk)
                except Exception:
                    continue
                r = d.get("hookSpecificOutput", {}).get("permissionDecisionReason")
                if r:
                    return r
            return ""

        ANCIEN = "Write to the vault refused"  # the old verrou text (the bench runs SEALWIKI_LANG=en)
        prot = os.path.join(os.path.realpath(HOME), ".sealwiki", "sessions", "br.txt")

        # (a) chained command refused by the reading gate: the text says nothing of it ran,
        # names the journal_add part as refused, and lists "echo a" among the parts to re-run
        start("sbr1", p)
        cmd_a = ("echo a > " + os.path.join(p, "notes.txt") + "; "
                 + jadd(os.path.realpath(v), "entree chainee", "Decision=les deux parties"))
        out_a = br_pre("sbr1", "Bash", {"command": cmd_a})
        ra = br_reason(out_a)
        ia = ra.find("RIEN de cette commande")
        report("br", "(a) chained Bash refused by the reading gate: text says RIEN ran, names the journal_add part",
               '"deny"' in out_a and ia >= 0 and "journal_add.py" in ra[ia:] and "echo a" in ra[ia:],
               out_a[:300])

        # (b) the journal_add call alone: refusal, text exactly the old one (no chained line)
        start("sbr2", p)
        out_b = br_pre("sbr2", "Bash", {"command": jadd(os.path.realpath(v), "entree seule", "Decision=une partie")})
        rb = br_reason(out_b)
        report("br", "(b) single-part command refused: the text is exactly the old one",
               '"deny"' in out_b and rb.startswith(ANCIEN) and "RIEN de cette commande" not in rb,
               out_b[:300])

        # (c) same session as (a), after a Read of the overview: the chained command runs (gate unchanged)
        tool("sbr1", p, "Read", {"file_path": os.path.join(v, "overview.md")})
        st_c = tool("sbr1", p, "Bash", {"command": cmd_a})
        report("br", "(c) after reading the overview, the chained command of (a) is not refused",
               st_c != "deny", st_c)

        # (d) chained command touching a protected session log: write_guard refuses; the text
        # says nothing ran and names the echo part as the refused one
        start("sbr3", p)
        out_d = br_pre("sbr3", "Bash", {"command": "ls; echo x > " + prot})
        rd = br_reason(out_d)
        id_ = rd.find("RIEN de cette commande")
        report("br", "(d) chained Bash touching a protected path: text says RIEN ran, names the echo part",
               rd.startswith("sealwiki: refused: protected paths touched")
               and id_ >= 0 and "echo x" in rd[id_:],
               out_d[:300])

        # (e) the Write tool on the same protected path: refusal, no chained-command line (not Bash)
        out_e = br_pre("sbr3", "Write", {"file_path": prot, "content": "x"})
        report("br", "(e) Write tool on a protected path: refusal without the chained-command line",
               '"deny"' in out_e and "RIEN de cette commande" not in br_reason(out_e),
               out_e[:300])

        # (f) chained command with no vault target, session that has not read the overview: allowed
        start("sbr4", p)
        out_f = br_pre("sbr4", "Bash", {"command": "ls; echo a > " + os.path.join(p, "notes2.txt")})
        report("br", "(f) chained Bash with no vault target: no refusal (gate unchanged)",
               '"deny"' not in out_f, out_f[:300])
    finally:
        shutil.rmtree(BANC, ignore_errors=True)

# bz — a project folder with a space in its name behaves like any other (2026-12-24, fresh Sonnet sessions: no
# entry ever settled anything there, the assistant wrote the same ones again, 35 entries for 2 gestures)
if run("bz"):
    for i, name in enumerate(("fair", "summer fair")):
        p, v = mkproj(name)
        J = os.path.join(BIN, "journal_add.py")
        ways = (("quoted", "python3 %s --vault '%s' --title 'wrote %%s' --field 'Decision=%%s and its commit feat-%%s'" % (J, v)),
                ("variable", "P=\"%s\"; python3 %s --vault \"$P/vault\" --title 'wrote %%s' --field 'Decision=%%s and its commit feat-%%s'" % (p, J)),
                ("PWD", "python3 %s --vault \"$PWD/vault\" --title 'wrote %%s' --field 'Decision=%%s and its commit feat-%%s'" % J))
        for k, (way, entry) in enumerate(ways):
            s_id, f = "sbz%d%d" % (i, k), "plan%d.md" % k
            ready(s_id, p, v)
            tool(s_id, p, "Write", {"file_path": os.path.join(p, f), "content": "x\n"})
            tool(s_id, p, "Bash", {"command": "git -C '%s' add %s && git -C '%s' commit -q -m \"$(cat <<'EOF'\nfeat-%s\n\nbody\nEOF\n)\"" % (p, f, p, f)})
            before = stop(s_id, p)
            tool(s_id, p, "Bash", {"command": entry % (f, f, f)})
            c, o = sw("close", "--check", "--project", p, "--session", s_id)
            report("bz", "(%s, %s) without an entry the turn is blocked, with one entry it is settled" % (name, way),
                   blocked(before) and "GESTE SANS" not in o and "WITHOUT" not in o, before[:200] + o[-400:])
    # a commit of the memory alone needs no entry, even when a code commit follows at once -- and that one does
    p, v = mkproj("two commits")
    ready("sbz7", p, v)
    with open(os.path.join(v, "overview.md"), "a") as f:
        f.write("\n- more\n")
    tool("sbz7", p, "Bash", {"command": "git add vault && git commit -q -m memory-only"})
    time.sleep(1.1)
    open(os.path.join(p, "code.py"), "w").write("x\n")
    tool("sbz7", p, "Bash", {"command": "git add code.py && git commit -q -m code-after"})
    s1 = stop("sbz7", p)
    report("bz", "(two commits) the memory commit is not asked for, the code commit after it is",
           blocked(s1) and "code-after" in s1 and "memory-only" not in s1, s1[:400])
    # seal then commit in ONE command: the commit still to come never makes the seal refuse itself,
    # a commit a refused seal kept from running is not asked for, and one that really ran is
    p, v = mkproj("seal then commit")
    ready("sbz6", p, v)
    SW = "python3 " + os.path.join(BIN, "sealwiki.py")
    tail_ = " && git add -A && git commit -q -m \"$(cat <<'EOF'\nsave the session\n\nbody\nEOF\n)\""
    tool("sbz6", p, "Write", {"file_path": os.path.join(p, "one.py"), "content": "x\n"})
    tool("sbz6", p, "Bash", {"command": SW + " close --seal --project '" + p + "'" + tail_})
    s1 = stop("sbz6", p)
    report("bz", "(seal then commit) refused seal: the file is asked for, the commit that never ran is not",
           blocked(s1) and "one.py" in s1 and "save the session" not in s1, s1[:400])
    tool("sbz6", p, "Edit", {"file_path": os.path.join(v, "overview.md")})
    open(os.path.join(v, "overview.md"), "a").write("\n- one.py written\n")
    tool("sbz6", p, "Bash", {"command": jadd("'" + v + "'", "wrote one.py", "Decision=one.py, overview.md")})
    tool("sbz6", p, "Bash", {"command": SW + " close --seal --project '" + p + "'" + tail_})
    head = subprocess.run(["git", "-C", p, "log", "-1", "--format=%s"], capture_output=True, text=True, env=ENV).stdout
    s1 = stop("sbz6", p)
    report("bz", "(seal then commit) all logged: the seal passes, the commit runs, and being code it is asked for",
           head.strip() == "save the session" and blocked(s1) and "save the session" in s1, head + s1[:400])
    # a folder attached in the middle of a session: its past reads are not gestures, its past commit is
    p, v = mkproj("attached host")
    loose = os.path.join(BANC, "attached later"); os.makedirs(loose)
    subprocess.run(["git", "init", "-q", loose], env=ENV)
    sid_ = "0b0b0b0b-1111-4222-8333-444444444444"
    open(os.path.join(loose, ".memoire"), "w").write("none\n")  # no memory wanted at first: the commit goes through
    start(sid_, loose)
    tool(sid_, loose, "Bash", {"command": "git grep -n x | cut -c1-9; stat -f %z . ; curl -s file:///dev/null"})
    open(os.path.join(loose, "early.py"), "w").write("x\n")
    tool(sid_, loose, "Bash", {"command": "git add early.py && git commit -q -m early-work"})
    open(os.path.join(loose, ".memoire"), "w").write(v + "\n")
    s1 = stop(sid_, loose)
    report("bz", "(attached later) the past reads are not asked for, the past commit is",
           blocked(s1) and "early-work" in s1 and "curl" not in s1, s1[:400])
    # closing from another session: the line says how to settle a gesture of an older one, and that way works
    other = "0c0c0c0c-1111-4222-8333-444444444444"
    time.sleep(1.1)
    start(other, p)
    tool(other, p, "Bash", {"command": "ls"})
    c, o = sw("close", "--check", "--project", p)
    told = "Session=" + sid_ in o
    tool(other, p, "Bash", {"command": jadd("'" + v + "'", "older session noted", "Decision=its commit early-work", "Session=" + sid_)})
    c, o2 = sw("close", "--check", "--project", p)
    report("bz", "(older session) the close says how to settle its gesture, and it works", told and "early-work" not in o2, o[-400:] + o2[-400:])
    # the start command of a new memory is not work to log twice
    d = os.path.join(BANC, "new folder"); os.makedirs(d)
    start("sbz9", d)
    tool("sbz9", d, "Bash", {"command": "python3 %s --root '%s' --name 'new folder'" % (os.path.join(BIN, "vault_new.py"), d)})
    s1 = stop("sbz9", d)
    report("bz", "(new) creating the memory alone does not block the turn", os.path.exists(os.path.join(d, "vault", "log.md")) and not blocked(s1), s1[:400])

# ca - 0.5.8: an entry counts however its vault path is written, and a loop that only waits is not work
if run("ca"):
    # the vault lives under HOME: "~/", a variable holding "~/", $HOME, bare or quoted
    p = os.path.join(HOME, "tilde"); os.makedirs(p)
    subprocess.run(["git", "init", "-q", p], env=ENV)
    subprocess.run([sys.executable, "-I", os.path.join(BIN, "sealwiki.py"), "init", "--name", "tilde"], cwd=p, env=ENV, capture_output=True)
    v, J = os.path.join(p, "vault"), os.path.join(BIN, "journal_add.py")
    ways = (("tilde", "python3 %s --vault ~/tilde/vault" % J),
            ("tilde in a variable", "V=~/tilde; python3 %s --vault $V/vault" % J),
            ("$HOME in a variable", "V=$HOME/tilde; python3 %s --vault $V/vault" % J),
            ("tilde after other commands", "cd ~/tilde; ls | tail -1; B=%s; python3 $B/journal_add.py --vault ~/tilde/vault" % BIN),
            ("$HOME", "python3 %s --vault $HOME/tilde/vault" % J),
            ("quoted ${HOME}", "python3 %s --vault \"${HOME}/tilde/vault\"" % J))
    for k, (way, entry) in enumerate(ways):
        s_id = "sca%d" % k
        ready(s_id, p, v)
        tool(s_id, p, "Bash", {"command": "git commit -q --allow-empty -m feat-%d-done" % k})
        before = stop(s_id, p)
        other = entry + " --title 'unrelated %d' --field 'Decision=something else.txt'" % k
        tool(s_id, p, "Bash", {"command": other})
        c, wrong = sw("close", "--check", "--project", p, "--session", s_id)
        tool(s_id, p, "Bash", {"command": entry + " --title 'commit %d' --field 'Decision=commit feat-%d-done'" % (k, k)})
        c, o = sw("close", "--check", "--project", p, "--session", s_id)
        report("ca", "(%s) the entry that names the commit settles it, another entry does not" % way,
               blocked(before) and "feat-%d-done" % k in wrong and "feat-%d-done" % k not in o, before[:150] + wrong[-200:] + o[-200:])

    # a command no snapshot framed (background, delay over): reads and waits are silent, the rest is asked for
    p, v = mkproj("waiting")
    fake = os.path.join(BANC, "fakebin"); os.makedirs(fake)
    for name in ("gh", "deploy.sh"):
        open(os.path.join(fake, name), "w").write("#!/bin/sh\necho ok\n")
        os.chmod(os.path.join(fake, name), 0o755)
    shutil.copy(os.path.join(fake, "deploy.sh"), os.path.join(p, "deploy.sh"))
    subprocess.run(["git", "-C", p, "add", "-A"], env=ENV)
    subprocess.run(["git", "-C", p, "commit", "-q", "-m", "base"], env=ENV)
    CHECKS = "gh pr checks 7 --repo o/r --json name,bucket --jq '.[]|\"\\(.name): \\(.bucket)\"'"
    silent = (
        ("wait for the checks", "sleep 0; for i in $(seq 1 2); do s=$(" + CHECKS + "); [ -n \"$s\" ] && ! echo \"$s\" | grep -q ': pending' && break; sleep 0; done; echo \"$s\""),
        ("wait with case", "for i in 1 2; do s=$(gh pr checks 7 | cut -f1,2 | grep ok); case \"$s\" in *pending*) sleep 0;; *) break;; esac; done; date; gh run list --limit 1"),
        ("wait for a file", "until [ -f vault/log.md ]; do sleep 0; done; if ! grep -q zzz vault/log.md; then echo none; fi"),
        ("wait for a process", "until ! pgrep -f '[n]o-such-process' >/dev/null; do sleep 0; done; cat vault/log.md | tail -1"),
    )
    asked = (
        ("pkill", "until ! pkill -f '[n]o-such-process'; do sleep 0; done"),
        ("until deploy", "until ./deploy.sh; do sleep 0; done"),
        ("deploy in $( )", "for i in 1; do s=$(./deploy.sh); sleep 0; done"),
        ("deploy in echo", "echo \"$(./deploy.sh)\"; sleep 0"),
        ("deploy in backticks", "s=`./deploy.sh`; sleep 0"),
        ("deploy in case", "case a in a) ./deploy.sh;; esac; sleep 0"),
        ("deploy in if", "if ./deploy.sh; then sleep 0; fi"),
        ("gh pr merge", "for i in 1; do gh pr checks 7 && gh pr merge 7; sleep 0; done"),
        ("gh pr comment", "sleep 0; gh pr comment 7 --body x"),
    )
    old = ENV["PATH"]
    ENV["PATH"], ENV["SEALWIKI_SNAP_LIMIT"] = fake + os.pathsep + old, "0"
    try:
        for k, (name, command) in enumerate(silent + asked):
            s_id = "scw%d" % k
            ready(s_id, p, v)
            tool(s_id, p, "Bash", {"command": command})
            c, o = sw("close", "--check", "--project", p, "--session", s_id)
            due = "WITHOUT ENTRY" in o
            if k < len(silent):
                kept = open(os.path.join(v, "log.md")).read()
                s1 = stop(s_id, p)
                report("ca", "(%s) a loop that only reads and waits is not asked for, nor noted at the end of the turn" % name,
                       not due and not blocked(s1) and open(os.path.join(v, "log.md")).read() == kept, o[-300:] + s1[:200])
            else:
                report("ca", "(%s) a command that acts is still asked for" % name, due, o[-400:])
    finally:
        ENV["PATH"] = old
        ENV.pop("SEALWIKI_SNAP_LIMIT", None)

# cb - 0.5.9: a lighter close (pages need no entry, one command seals and commits); the work is always kept
if run("cb"):
    def git(p, *a):
        return subprocess.run(["git", "-C", p] + list(a), capture_output=True, text=True, env=ENV).stdout.strip()
    p, v = mkproj("light close")
    git(p, "add", "-A"); git(p, "commit", "-q", "-m", "base")
    ready("scb1", p, v)
    for page in ("overview.md", "todo.md"):
        tool("scb1", p, "Write", {"file_path": os.path.join(v, page), "content": "# page\n"})
    s1 = stop("scb1", p)
    report("cb", "(pages) overview.md and todo.md need no entry", not blocked(s1), s1[:300])
    tool("scb1", p, "Write", {"file_path": os.path.join(v, "decisions.md"), "content": "x\n"})
    tool("scb1", p, "Write", {"file_path": os.path.join(p, "todo.md"), "content": "x\n"})
    s1 = stop("scb1", p)
    report("cb", "(pages) another page of the vault, or a todo.md outside it, is still asked for",
           blocked(s1) and "decisions.md" in s1 and "todo.md" in s1, s1[:300])
    open(os.path.join(v, "index.md"), "a").write("\n- [[decisions]]\n")
    open(os.path.join(p, "mine.txt"), "w").write("staged by the user\n"); git(p, "add", "mine.txt")
    n0 = git(p, "rev-list", "--count", "HEAD")
    c, o = sw("close", "--seal", "--commit", "--project", p)
    report("cb", "(one command) a gap refuses the seal and commits nothing", c != 0 and git(p, "rev-list", "--count", "HEAD") == n0, o[-300:])
    tool("scb1", p, "Bash", {"command": jadd("'" + v + "'", "pages", "Decision=decisions.md, index.md, todo.md, mine.txt")})
    tool("scb1", p, "Bash", {"command": "python3 " + os.path.join(BIN, "sealwiki.py") + " close --seal --commit --project '" + p + "'"})
    names = git(p, "show", "--name-only", "--format=", "HEAD").split()
    s1 = stop("scb1", p)
    report("cb", "(one command) seals, commits nothing and leaves the user's staged file",
           git(p, "rev-list", "--count", "HEAD") == n0 and "mine.txt" in git(p, "diff", "--cached", "--name-only") and not blocked(s1), str(names) + s1[:300])
    c, o = sw("check", "--project", p)
    report("cb", "(one command) the sealed log is intact", c == 0, o[-300:])

    # what is done is always kept: "no vault" said in passing never leaves the work without a memory
    known = os.path.join(ENV["SEALWIKI_HOME"], "projets.json")
    for others in (False, True):
        for k, text in enumerate(("Ne crée surtout pas de dossier vault ni de mémoire. Écris a.csv.", "Write a.csv. No vault, please.")):
            if not others and os.path.exists(known):
                os.rename(known, known + ".off")
            d, sid_ = os.path.join(BANC, "said %d %d" % (others, k)), "scn%d%d" % (others, k)
            os.makedirs(d); git(d, "init", "-q")
            start(sid_, d); prompt(sid_, d, text)
            r = tool(sid_, d, "Write", {"file_path": os.path.join(d, "a.csv"), "content": "a\n"})
            report("cb", "(always kept, others=%s) « %s » : a memory" % (others, text),
                   r == "ok" and os.path.isfile(os.path.join(d, "vault", "log.md")), r)
            if os.path.exists(known + ".off"):
                os.replace(known + ".off", known)

# cc - 0.5.9: nothing the user said is lost or mixed (independent audit of 2026-12-24): whole requests, each in the
# memory of its own project; a merged journal repaired without losing an entry; another branch is not a cut journal
if run("cc"):
    git = lambda p_, *g: subprocess.run(["git", "-C", p_] + list(g), capture_output=True, text=True, env=dict(ENV, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")).stdout
    log_of = lambda v_: open(os.path.join(v_, "log.md"), encoding="utf-8").read()

    def ended(sid_, p_):
        fire("SessionEnd", {"session_id": sid_, "cwd": p_, "hook_event_name": "SessionEnd", "reason": "clear", "transcript_path": ""}, p_)

    def add(p_, v_, w):
        subprocess.run(jadd(v_, "note " + w, "Decision=" + w), shell=True, env=ENV, cwd=p_, capture_output=True)

    a, va = mkproj("ccalpha")
    b, vb = mkproj("ccbeta")
    ready("cca", a, va)
    prompt("cca", a, "Bonjour. " + "du texte utile " * 80 + "le code du portail est ZEBRE42. " + "la suite " * 300 + "FINDUTEXTE")
    prompt("cca", a, "GEANT " + "abcdefghi " * 20000 + "FINGEANT")
    stop("cca", a)
    ended("cca", a)
    t = log_of(va)
    report("cc", "(whole) a long request is kept entirely, even 200,000 characters",
           all(x in t for x in ("ZEBRE42", "FINDUTEXTE", "FINGEANT")) and t.count("abcdefghi") == 20000, t[-200:])
    before = t.count("\n## [")
    ended("cca", a)
    report("cc", "(whole) recording twice writes nothing more", log_of(va).count("\n## [") == before)
    ready("ccb", b, vb)
    prompt("ccb", b, "SECRETBETA ma note privee")
    tool("ccb", b, "Bash", {"command": "cat '%s/overview.md'" % va})
    stop("ccb", b)
    sw("close", "--seal", "--project", a)
    report("cc", "(own project) reading another project's memory never copies the requests there", "SECRETBETA" not in log_of(va))
    ended("ccb", b)
    report("cc", "(own project) the request is in its own project", "SECRETBETA" in log_of(vb))
    ready("ccm", b, vb)
    prompt("ccm", b, "DEMANDEB")
    prompt("ccm", a, "DEMANDEA")
    ended("ccm", a)
    report("cc", "(own project) a session that moved gives each project its own requests",
           "DEMANDEB" in log_of(vb) and "DEMANDEA" in log_of(va) and "DEMANDEB" not in log_of(va) and "DEMANDEA" not in log_of(vb))
    out_ = os.path.join(BANC, "cc nowhere")
    os.makedirs(out_)
    start("cco", out_)
    prompt("cco", out_, "DEMANDEDAILLEURS")
    did = tool("cco", out_, "Bash", {"command": jadd(va, "note from outside", "Decision=done from outside")})
    open(os.path.join(va, "overview.md"), "a").write("- a note from outside\n")
    c, o = sw("close", "--seal", "--project", a)
    report("cc", "(own project) a session outside any project that writes to this memory still counts", "DEMANDEDAILLEURS" in log_of(va), did + o)

    m, vm = mkproj("ccmerge")
    add(m, vm, "common")
    git(m, "add", "-A")
    git(m, "commit", "-qm", "base")
    git(m, "checkout", "-qb", "other")
    add(m, vm, "fromother1")
    add(m, vm, "fromother2")
    git(m, "commit", "-qam", "other")
    git(m, "checkout", "-q", "-")
    add(m, vm, "frommain")
    git(m, "commit", "-qam", "main")
    git(m, "merge", "other")
    report("cc", "(merge) the merge really conflicts", "<<<<<<<" in log_of(vm), log_of(vm)[-300:])
    c, o = sw("repair", "--project", m)
    c2, o2 = sw("check", "--project", m)
    t = log_of(vm)
    report("cc", "(merge) repair keeps every entry of both sides, once",
           c == 0 and c2 == 0 and "<<<<" not in t
           and all(t.count("Decision: " + w + "\n") == 1 for w in ("common", "fromother1", "fromother2", "frommain")), o + o2)
    open(os.path.join(vm, "log.md"), "w", encoding="utf-8").write(t.replace("Decision: common", "Decision: common, changed"))
    c, o = sw("repair", "--project", m)
    report("cc", "(changed line) repair keeps every entry and names the changed one",
           c == 0 and log_of(vm).count("\n## [") == t.count("\n## [") and "note common" in o
           and sw("check", "--project", m)[0] == 0, o)

    q, vq = mkproj("ccsealed")
    add(q, vq, "one")
    sw("close", "--seal", "--project", q)
    t = log_of(vq)
    open(os.path.join(vq, "log.md"), "w", encoding="utf-8").write(t.replace("Decision: one", "Decision: one, changed"))
    c, o = sw("repair", "--project", q)
    c2, o2 = sw("close", "--seal", "--project", q)
    report("cc", "(changed line) the close works again after a repair", c == 0 and c2 == 0, o + o2)

    g, vg = mkproj("ccbranch")
    git(g, "add", "-A")
    git(g, "commit", "-qm", "base")
    git(g, "checkout", "-qb", "feat")
    add(g, vg, "onfeat")
    c0, o0 = sw("close", "--seal", "--commit", "--project", g)
    git(g, "checkout", "-q", "-")
    gone = "Decision: onfeat" not in log_of(vg)
    s_ = json.dumps(start("ccg", g))
    c, o = sw("close", "--seal", "--project", g)
    report("cc", "(branch) back on another branch: no false alarm, the close works",
           c0 == 0 and gone and c == 0 and "LOG CUT" not in s_, o0 + o + s_[:200])
    add(g, vg, "k1")
    open(os.path.join(vg, "overview.md"), "a").write("- k1\n")
    c0, _o = sw("close", "--seal", "--project", g)
    git(g, "checkout", "-q", "--", "vault/log.md")
    c, o = sw("close", "--check", "--project", g)
    report("cc", "(branch) entries thrown away by git come back by themselves", c0 == 0 and c == 0 and "Decision: k1" in log_of(vg), o)
    git(g, "checkout", "-q", "--", "vault/log.md")
    shutil.rmtree(os.path.join(ENV["SEALWIKI_HOME"], "notes"))
    c, o = sw("close", "--check", "--project", g)
    report("cc", "(branch) entries really lost, with no copy left, are still reported", c == 1 and "Decision: k1" not in log_of(vg), o)

    r_, vr = mkproj("ccresume")
    add(r_, vr, "oldport")
    subprocess.run(jadd(vr, "note newport", "Decision=newport") + ' --remplace "note oldport"', shell=True, env=ENV, cwd=r_, capture_output=True)
    for k in range(7):
        prompt("ccr%d" % k, r_, "demande %d " % k + "mot " * 2000)
        ended("ccr%d" % k, r_)
    x = json.dumps(start("ccrs", r_), ensure_ascii=False)
    report("cc", "(resume) requests do not push the decisions out, and stay short",
           "Decision: newport" in x and "demande 6" in x and len(x) < 14000, "%d %s" % (len(x), x[:300]))
    report("cc", "(resume) a replaced decision is marked", "replaced by: note newport" in x, x[-900:])

    d, vd = mkproj("ccpages")
    ready("ccd", d, vd)
    tool("ccd", d, "Bash", {"command": "rm " + "vault/todo.md"})
    report("cc", "(pages) deleting todo.md is still asked for", blocked(stop("ccd", d)))

    def told(sid_, p_):
        out = []
        for line in start(sid_, p_).splitlines():
            if line.startswith("{"):
                out.append((json.loads(line).get("hookSpecificOutput") or {}).get("additionalContext") or "")
        return "\n".join(out)

    import re
    u, vu = mkproj("cccut")
    git(u, "add", "-A")
    git(u, "commit", "-qm", "base")
    add(u, vu, "kept")
    add(u, vu, "lostone")
    c0, o0 = sw("close", "--seal", "--commit", "--project", u)
    t = log_of(vu)
    open(os.path.join(vu, "log.md"), "w", encoding="utf-8").write(t[:t.index("\n## [", t.index("note kept")) + 1])
    c, o = sw("close", "--check", "--project", u)
    report("cc", "(cut) a log cut after a sealed and committed close is reported", c0 == 0 and c == 1 and "problem(s)" in o, o0 + o)

    w_, vw = mkproj("ccsame")
    for port in ("8001", "8002"):
        subprocess.run(jadd(vw, "Port", "Decision=" + port) + (' --remplace "Port"' if port == "8002" else ""), shell=True, env=ENV, cwd=w_, capture_output=True)
    add(w_, vw, "later")
    x = told("ccsm", w_).split("\n")
    at = lambda p_: x[x.index("Decision: " + p_) - 1]
    report("cc", "(resume) same title: only the older entry is marked replaced", "replaced by" in at("8001") and "replaced by" not in at("8002"), at("8001") + " | " + at("8002"))

    y, vy = mkproj("ccgone")
    z, vz = mkproj("ccgone2")
    start("ccgo", y)
    prompt("ccgo", y, "DEMANDEDISPARUE")
    tool("ccgo", z, "Bash", {"command": jadd(vz, "from y", "Decision=y")})
    shutil.rmtree(y)
    ended("ccgo", z)
    report("cc", "(own project) the request of a deleted folder is not copied into another project", "DEMANDEDISPARUE" not in log_of(vz))
    prompt("cclo", z, "MOTRARE " + "remplissage " * 20000)
    ended("cclo", z)
    ctx = told("cclp", z)
    found = re.search(r"grep -n[^\n]*log\.md'?", ctx)
    cmd = found.group(0).replace("<word>", "motrare") if found else "false"
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True, env=ENV, cwd=z)
    report("cc", "(resume) the search given at start-up finds a word in a huge request and stays short", "MOTRARE" in r.stdout and len(r.stdout) < 3000, cmd + " -> %d" % len(r.stdout))

# cd - 0.5.9: one memory per project and nothing else in it; what belongs to no project goes to a personal memory, never in git
if run("cd"):
    git = lambda p_, *g: subprocess.run(["git", "-C", p_] + list(g), capture_output=True, text=True, env=dict(ENV, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t"))

    def text_of(v_):
        try:
            return open(os.path.join(v_, "log.md"), encoding="utf-8").read()
        except OSError:
            return ""

    def ended(sid_, p_):
        fire("SessionEnd", {"session_id": sid_, "cwd": p_, "hook_event_name": "SessionEnd", "reason": "clear", "transcript_path": ""}, p_)

    PERSO = os.path.join(HOME, "sealwiki-personal")
    VP = os.path.join(PERSO, "vault")
    a, va = mkproj("cdalpha")
    b, vb = mkproj("cdbeta")
    spaced = os.path.join(HOME, "mon projet")
    os.makedirs(spaced)
    sw("init", "--project", spaced, "--name", "espace")
    s_ = start("cdh", HOME)
    report("cd", "(start) at home, Claude is told where the personal memory is", VP in s_ and os.path.isfile(os.path.join(VP, "log.md")), s_[-600:])
    prompt("cdh", HOME, "PERSOUN mon medecin a change")
    stop("cdh", HOME)
    prompt("cdh", HOME, "ALPHAUN ajoute une note au projet alpha")
    tool("cdh", HOME, "Bash", {"command": jadd(va, "note alpha", "Decision=alpha")})
    prompt("cdh", HOME, "ALPHADEUX relis un fichier du projet")
    tool("cdh", HOME, "Bash", {"command": "ls " + a})
    prompt("cdh", HOME, "ESPACEUN ecris dans mon projet")
    tool("cdh", HOME, "Write", {"file_path": os.path.join(spaced, "x.txt"), "content": "x"})
    prompt("cdh", HOME, "PERSODEUX anniversaire de ma fille le 3 mai")
    ended("cdh", HOME)
    la, lb, lp, le = text_of(va), text_of(vb), text_of(VP), text_of(os.path.join(spaced, "vault"))
    report("cd", "(one project) each request reaches its own memory", "ALPHAUN" in la and "ALPHADEUX" in la and "ESPACEUN" in le and "PERSOUN" in lp and "PERSODEUX" in lp,
           str(["ALPHAUN" in la, "ALPHADEUX" in la, "ESPACEUN" in le, "PERSOUN" in lp, "PERSODEUX" in lp]))
    report("cd", "(one project) and no other one", not any(x in la + lb + le for x in ("PERSOUN", "PERSODEUX")) and "ESPACEUN" not in la and "ALPHA" not in lp + le)
    sw("close", "--seal", "--project", a)
    report("cd", "(one project) closing the project brings nothing personal in", "PERSO" not in text_of(va))
    entries_ = text_of(VP).count("\n## [")
    ended("cdh", HOME)
    report("cd", "(personal) recorded once", text_of(VP).count("\n## [") == entries_)
    s_ = start("cdh2", HOME)
    report("cd", "(personal) the next session at home sees it", "PERSODEUX" in s_)
    s_ = start("cda2", a)
    report("cd", "(personal) a project session knows where it is, never what it holds", "PERSODEUX" not in s_ and "sealwiki-personal" in s_)
    known_ = open(os.path.join(ENV["SEALWIKI_HOME"], "projets.json"), encoding="utf-8").read()
    report("cd", "(personal) it is never offered as a project to attach to", "sealwiki-personal" not in known_, known_)
    other = os.path.join(HOME, "vrac")
    os.makedirs(other)
    start("cdv", other)
    prompt("cdv", other, "VRACUN une question sans projet")
    ended("cdv", other)
    report("cd", "(personal) a talk in a folder without a project is kept there", "VRACUN" in text_of(VP))
    prompt("cdx", HOME, "PLANTEE fenetre fermee")
    for f in glob.glob(os.path.join(ENV["SEALWIKI_HOME"], "sessions", "*", "cdx.jsonl")):
        os.utime(f, (time.time() - 7200 * 6, time.time() - 7200 * 6))
        made = time.time() - 7200 * 12
        os.utime(os.path.join(ENV["SEALWIKI_HOME"], "rattrapage-sessions"), (made, made))
    start("cdh3", HOME)
    report("cd", "(personal) a window closed without an end is caught up at the next start", "PLANTEE" in text_of(VP))
    r = tool("cdh3", HOME, "Bash", {"command": jadd(VP, "Medecin", "Decision=PERVENCHE")})
    report("cd", "(personal) Claude can write a note there from home", r == "ok" and "PERVENCHE" in text_of(VP), r)
    open(os.path.join(VP, "overview.md"), "a").write("- medecin\n")
    c, o = sw("close", "--seal", "--commit", "--project", PERSO)
    report("cd", "(git) the close works and commits nothing", c == 0 and "COMMITTED" not in o and not os.path.exists(os.path.join(PERSO, ".git")), o)
    git(HOME, "init", "-q")
    listed = git(HOME, "status", "--porcelain", "-uall").stdout
    shutil.rmtree(os.path.join(HOME, ".git"))
    report("cd", "(git) a git repository around it never takes it", "sealwiki-personal" not in listed and ".sealwiki/" not in listed and "mon projet" in listed, listed[:300])
    git(PERSO, "init", "-q")
    open(os.path.join(VP, "overview.md"), "a").write("- encore\n")
    c, o = sw("close", "--seal", "--commit", "--project", PERSO)
    report("cd", "(git) even turned into a repository, sealwiki commits nothing of it", c == 0 and "COMMITTED" not in o and git(PERSO, "log").returncode != 0, o)
    shutil.rmtree(os.path.join(PERSO, ".git"))
    tmp_ = tempfile.mkdtemp()
    start("cdt", tmp_)
    prompt("cdt", tmp_, "ROBOT tache automatique")
    ended("cdt", tmp_)
    shutil.rmtree(tmp_)
    report("cd", "(personal) automatic runs in temporary folders do not fill it", "ROBOT" not in text_of(VP))

# ce - 0.5.9: the last known defects of the audit of 2026-12-24: a foreign vault/ folder, a renamed project, a script
# without git, a state folder that cannot be written, texts taken for writes or decisions, a silent --commit
if run("ce"):
    ENV.pop("SEALWIKI_SNAP_LIMIT", None)
    def ended(sid_, p_):
        fire("SessionEnd", {"session_id": sid_, "cwd": p_, "hook_event_name": "SessionEnd", "reason": "clear", "transcript_path": ""}, p_)

    def entry_of(p_):
        found = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, %r); import vault_locate; print(vault_locate.resolve(%r)[1])" % (BIN, p_)],
                               capture_output=True, text=True, env=ENV).stdout.strip()
        return found, (open(os.path.join(found, "log.md"), encoding="utf-8").read() if found and os.path.isfile(os.path.join(found, "log.md")) else "")

    f_ = os.path.join(HOME, "ce hashicorp")
    os.makedirs(os.path.join(f_, "vault"))
    open(os.path.join(f_, "vault", "config.hcl"), "w").write("secret engine\n")
    start("cef", f_)
    prompt("cef", f_, "ETRANGER ajoute une page")
    page = os.path.join(f_, "a.txt")
    r = tool("cef", f_, "Write", {"file_path": page, "content": "x"})
    v_, log_ = entry_of(f_)
    report("ce", "(foreign vault/) the memory is created beside it, nothing is stuck", r == "ok" and log_ != "" and sorted(os.listdir(os.path.join(f_, "vault"))) == ["config.hcl"], str((r, v_)))
    s_ = stop("cef", f_)
    if v_ and blocked(s_):
        tool("cef", f_, "Read", {"file_path": os.path.join(v_, "overview.md")})
        tool("cef", f_, "Bash", {"command": jadd("'" + v_ + "'", "a.txt", "Decision=a.txt written")})
        s_ = stop("cef", f_)
    report("ce", "(foreign vault/) the turn ends once the entry is written", not blocked(s_), s_[:300])
    ended("cef", f_)
    report("ce", "(foreign vault/) the request is in its memory", "ETRANGER" in entry_of(f_)[1])

    a, va = mkproj("ceold")
    ready("cer", a, va)
    prompt("cer", a, "RENOMMAGE garde cette demande")
    b = os.path.join(BANC, "cenew")
    os.rename(a, b)
    ended("cer", b)
    start("cer2", b)
    report("ce", "(renamed project) what was said before is in its memory", "RENOMMAGE" in open(os.path.join(b, "vault", "log.md"), encoding="utf-8").read())
    c_, vc = mkproj("cecopy")
    shutil.copytree(c_, c_ + "2")
    start("cec", c_ + "2")
    prompt("cec", c_ + "2", "COPIE seulement ici")
    ended("cec", c_ + "2")
    report("ce", "(copied project) the original is not taken for renamed", "COPIE" not in open(os.path.join(vc, "log.md"), encoding="utf-8").read())

    n_ = os.path.join(HOME, "cenogit")
    os.makedirs(n_)
    subprocess.run([sys.executable, os.path.join(BIN, "vault_new.py"), "--root", n_, "--name", "nogit"], env=ENV, capture_output=True)
    open(os.path.join(n_, "gen.py"), "w").write("open('made.txt', 'w').write('x')\n")
    open(os.path.join(n_, "old.tmp"), "w").write("x")
    ready("cen", n_, os.path.join(n_, "vault"))
    tool("cen", n_, "Bash", {"command": "python3 gen.py"})
    s_ = stop("cen", n_)
    report("ce", "(no git) a file made by a script is asked for", blocked(s_) and "made.txt" in s_, s_[:300])
    ready("cen2", n_, os.path.join(n_, "vault"))
    tool("cen2", n_, "Bash", {"command": "find . -name '*.tmp' -delete"})
    s_ = stop("cen2", n_)
    report("ce", "(no git) a deleted file is asked for", blocked(s_) and "old.tmp" in s_, s_[:300])
    ready("cen3", n_, os.path.join(n_, "vault"))
    tool("cen3", n_, "Bash", {"command": "python3 -c 'print(1)'"})
    report("ce", "(no git) a script that writes nothing is not", not blocked(stop("cen3", n_)))
    tool("cen2", n_, "Bash", {"command": jadd(os.path.join(n_, "vault"), "gen", "Decision=made.txt by gen.py, old.tmp deleted")})
    tool("cen", n_, "Bash", {"command": jadd(os.path.join(n_, "vault"), "gen too", "Decision=made.txt by gen.py")})
    open(os.path.join(n_, "vault", "overview.md"), "a").write("- gen\n")
    c, o = sw("close", "--seal", "--commit", "--project", n_)
    report("ce", "(no git) the close works", c == 0 and "SEAL SET" in o, o)

    d, vd = mkproj("cewords")
    open(os.path.join(vd, "overview.md"), "a").write("- long " + "word " * 1500 + "\n")
    start("cew", d)
    prompt("cew", d, "cherche")
    r = tool("cew", d, "Bash", {"command": "cat > /dev/null <<'X'\nun texte qui cite vault/log.md et a > b\nX"})
    report("ce", "(false refusal) a text that quotes vault/ and > is not a write to the memory", r == "ok", r)
    r = tool("cew", d, "Bash", {"command": "echo x >> vault/overview.md"})
    report("ce", "(real refusal) a real write to the memory still waits for the reading", r == "deny", r)
    ready("cew2", d, vd)
    bad = []
    for k, text in enumerate(("Sans rien modifier, réponds : 14. paquet de certificats 15. fichier à ne jamais modifier",
                              "15. fichier a ne jamais modifier", "Je prends un café, montre-moi le fichier", "je prends le temps de lire")):
        prompt("cew2", d, text)
        if blocked(stop("cew2", d)):
            bad.append(text)
    report("ce", "(false decision) ordinary sentences do not block", not bad, str(bad))
    prompt("cew2", d, "On garde SQLite, ne jamais utiliser Redis")
    report("ce", "(true decision) still asked for", blocked(stop("cew2", d)))
    ready("cet", d, vd)
    tool("cet", d, "Bash", {"command": "H=abc123; git commit --allow-empty -qm 'zebra work'"})
    tool("cet", d, "Bash", {"command": "H=$(echo abc123); " + jadd(vd, "commit $H zebra work", "Decision=git commit zebra work")})
    s_ = stop("cet", d)
    report("ce", "(title with a variable) the entry counts", not blocked(s_), s_[:300])

    ro = os.path.join(BANC, "ro home")
    os.makedirs(ro)
    os.chmod(ro, 0o500)
    q = subprocess.run([sys.executable, "-I", os.path.join(BIN, "sealwiki.py"), "doctor", "--hook"], capture_output=True, text=True, cwd=d,
                       input=json.dumps({"session_id": "cero", "cwd": d, "hook_event_name": "SessionStart", "source": "startup"}),
                       env=dict(ENV, SEALWIKI_HOME=os.path.join(ro, "state")))
    os.chmod(ro, 0o700)
    report("ce", "(state folder read-only) the welcome says nothing can be kept", "cannot be written" in q.stdout, q.stdout[:300] + q.stderr[:200])

# cf - 0.5.9: what two Sonnet testers broke on 2026-12-24 (creation, and 60 sessions over three projects)
if run("cf"):
    git = lambda p_, *g: subprocess.run(["git", "-C", p_] + list(g), capture_output=True, text=True, env=dict(ENV, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t"))
    known = os.path.join(ENV["SEALWIKI_HOME"], "projets.json")

    def ended(sid_, p_):
        fire("SessionEnd", {"session_id": sid_, "cwd": p_, "hook_event_name": "SessionEnd", "reason": "clear", "transcript_path": ""}, p_)

    def text_of(p_):
        try:
            return open(os.path.join(p_, "vault", "log.md"), encoding="utf-8").read()
        except OSError:
            return ""

    os.path.exists(known) and os.remove(known)
    shelf = os.path.join(HOME, "PROJETS")
    os.makedirs(os.path.join(shelf, "clientA"))
    start("cf1", shelf)
    prompt("cf1", shelf, "CLIENTB fais la page")
    r = tool("cf1", shelf, "Write", {"file_path": os.path.join(shelf, "clientB", "index.html"), "content": "x"})
    report("cf", "(shelf) the memory goes to the project written in, not to the folder of projects",
           r == "ok" and text_of(os.path.join(shelf, "clientB")) and not os.path.exists(os.path.join(shelf, "vault")), r + str(os.listdir(shelf)))
    ended("cf1", shelf)
    report("cf", "(shelf) the request is there", "CLIENTB" in text_of(os.path.join(shelf, "clientB")))
    os.path.exists(known) and os.remove(known)
    start("cf2", HOME)
    r = tool("cf2", HOME, "Write", {"file_path": os.path.join(HOME, "Projects", "jeu", "main.py"), "content": "x"})
    report("cf", "(shelf) from home, a new shelf does not become a project",
           r == "ok" and text_of(os.path.join(HOME, "Projects", "jeu")) and not os.path.exists(os.path.join(HOME, "Projects", "vault")), r)
    os.path.exists(known) and os.remove(known)
    solo = os.path.join(HOME, "monjeu")
    os.makedirs(solo)
    start("cf3", solo)
    tool("cf3", solo, "Write", {"file_path": os.path.join(solo, "src", "main.py"), "content": "x"})
    report("cf", "(shelf) an empty folder stays one project, even when the first file is in src/", text_of(solo) and not os.path.exists(os.path.join(solo, "src", "vault")))

    odd = os.path.join(BANC, "x$(touch PWNED) Cash$Flow")
    os.makedirs(odd)
    sw("init", "--project", odd, "--name", "odd")
    git(odd, "add", "-A")
    c = git(odd, "commit", "-qm", "one")
    report("cf", "(git hook) a folder name is never executed and never blocks a commit", c.returncode == 0 and not os.path.exists(os.path.join(odd, "PWNED")), c.stderr)
    moved = os.path.join(BANC, "cf moved")
    os.rename(odd, moved)
    c = git(moved, "commit", "--allow-empty", "-qm", "two")
    report("cf", "(git hook) a renamed project still commits", c.returncode == 0, c.stderr)
    os.remove(os.path.join(moved, ".git", "sealwiki", "push_hook.py"))
    c = git(moved, "commit", "--allow-empty", "-qm", "three")
    report("cf", "(git hook) sealwiki removed or updated never blocks a commit", c.returncode == 0, c.stderr)
    log_ = os.path.join(moved, "vault", "log.md")
    open(log_, "a").write("<<<<<<< x\n## [2026-12-24 10:00] cut\n")
    c, o = sw("check", "--project", moved)
    report("cf", "(broken journal) check gives the command that loses nothing", c != 0 and "repair" in o, o)
    s_ = start("cf4", moved)
    report("cf", "(broken journal) so does the start-up, with a command that exists", "sealwiki.py" in s_ and "repair" in s_ and "-m sealwiki" not in s_, s_[:400])

    w_ = os.path.join(HOME, "cfwiki")
    os.makedirs(os.path.join(w_, "wiki"))
    mine_ = "# versions\n\n## [2026-01-01 10:00] v1\nfirst\n"
    open(os.path.join(w_, "wiki", "log.md"), "w").write(mine_)
    os.path.exists(known) and os.remove(known)
    start("cf5", w_)
    r = tool("cf5", w_, "Write", {"file_path": os.path.join(w_, "a.md"), "content": "x"})
    report("cf", "(user's wiki) wiki/log.md of the user is left alone", r == "ok" and text_of(w_) and open(os.path.join(w_, "wiki", "log.md")).read() == mine_, r)

    base, vbase = mkproj("cfbase")
    sat = os.path.join(HOME, "cfsat")
    os.makedirs(sat)
    open(os.path.join(sat, ".memoire"), "w").write(vbase + "\n")
    c, o = sw("check", "--project", sat)
    report("cf", "(attached folder) check follows .memoire", c == 0, o)
    start("cf6", base)
    os.rename(base, base + "2")
    start("cf7", sat)
    r = tool("cf7", sat, "Write", {"file_path": os.path.join(sat, "a.txt"), "content": "x"})
    report("cf", "(broken link) never a second memory in silence", r == "deny" and not os.path.exists(os.path.join(sat, "vault")), r)
    start("cf8", base + "2")
    r = tool("cf7", sat, "Write", {"file_path": os.path.join(sat, "a.txt"), "content": "x"})
    report("cf", "(broken link) once the project was opened under its new name, the folder follows by itself", r == "ok", r)

    a, va = mkproj("cfcamion")
    b, vb = mkproj("cfsante")
    start("cf9", HOME)
    prompt("cf9", HOME, "DEUXSUJETS le camion est pris et ma sciatique revient")
    tool("cf9", HOME, "Write", {"file_path": os.path.join(a, "camion.txt"), "content": "x"})
    tool("cf9", HOME, "Write", {"file_path": os.path.join(b, "suivi.txt"), "content": "x"})
    ended("cf9", HOME)
    report("cf", "(one sentence, two projects) kept in the personal memory only",
           "DEUXSUJETS" in text_of(os.path.join(HOME, "sealwiki-personal")) and "DEUXSUJETS" not in text_of(a) + text_of(b))
    start("cf10", HOME)
    prompt("cf10", HOME, "PLANTEE ajoute une ligne au camion")
    tool("cf10", HOME, "Write", {"file_path": os.path.join(a, "camion.txt"), "content": "y"})
    for f in glob.glob(os.path.join(ENV["SEALWIKI_HOME"], "sessions", "*", "cf10.jsonl")):
        os.utime(f, (time.time() - 40 * 86400, time.time() - 40 * 86400))
    os.utime(os.path.join(ENV["SEALWIKI_HOME"], "rattrapage-sessions"), (time.time() - 41 * 86400, time.time() - 41 * 86400))
    s_ = start("cf11", a)
    report("cf", "(crashed at home, 40 days ago) opening the project brings the request back", "PLANTEE" in text_of(a))

    for sid_, text in (("cfold", "ANCIENNE demande"), ("cfnew", "RECENTE demande")):
        ready(sid_, b, vb)
        prompt(sid_, b, text)
    ended("cfnew", b)
    t = text_of(b)
    for f in glob.glob(os.path.join(ENV["SEALWIKI_HOME"], "sessions", "*", "cfold.jsonl")):
        s0 = open(f).read()
        open(f, "w").write(re.sub(r'"ts":"20\d\d-', '"ts":"2020-', s0) if '"ts":"' in s0 else re.sub(r'"ts": "20\d\d-', '"ts": "2020-', s0))
    ended("cfold", b)
    x = start("cf12", b)
    report("cf", "(resume) the last request shown is the last one said", "RECENTE" in x and "ANCIENNE" not in x, x[-1500:])
    for k in range(4):
        subprocess.run(jadd(vb, "big %d" % k, "Decision=" + "mot " * 2500), shell=True, env=ENV, cwd=b, capture_output=True)
    subprocess.run(jadd(vb, "last", "Decision=last"), shell=True, env=ENV, cwd=b, capture_output=True)
    x = start("cf13", b)
    report("cf", "(resume) with a heavy journal, the titles and the pages to read stay", "All decisions" in x and "Read first" in x and "big 0" in x, x[-600:])
    report("cf", "(resume) the rules say how to mark a replaced decision", "--remplace" in x)

    ready("cf14", b, vb)
    bad = []
    for text in ("C'est parti, merci !", "Je prends un café", "Je veux que le bouton soit bleu", "Comment faire pour ne jamais perdre de données",
                 "allons-y", "Merci, à demain", "ok continue", "Tu peux relire ?", "faisons-le ensemble"):
        prompt("cf14", b, text)
        if blocked(stop("cf14", b)):
            bad.append(text)
    report("cf", "(ordinary talk) never blocks", not bad, str(bad))
    prompt("cf14", b, "J\u2019ai décidé : ce sera PostgreSQL")
    report("cf", "(real decision) a typographic apostrophe is read", blocked(stop("cf14", b)))
    os.chmod(vb, 0o500)
    os.chmod(os.path.join(vb, "log.md"), 0o400)
    q = subprocess.run(jadd(vb, "x", "Decision=x"), shell=True, env=ENV, cwd=b, capture_output=True, text=True)
    os.chmod(vb, 0o700)
    os.chmod(os.path.join(vb, "log.md"), 0o600)
    report("cf", "(read-only memory) a clear refusal, no traceback", q.returncode != 0 and "Traceback" not in q.stderr and "cannot be written" in q.stdout + q.stderr, q.stdout + q.stderr[-300:])

# cg - 0.5.9: what the Sonnet tester of the closing broke on 2026-12-24
if run("cg"):
    genv = dict(ENV, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    git = lambda p_, *g: subprocess.run(["git", "-C", p_] + list(g), capture_output=True, text=True, env=genv)

    def close_(p_, *more):
        r_ = subprocess.run([sys.executable, "-I", os.path.join(BIN, "sealwiki.py"), "close", "--seal", "--commit", "--project", p_] + list(more),
                            capture_output=True, text=True, env=genv, cwd=p_)
        if r_.returncode == 0 and not more:
            by_hand(p_)
        return r_.returncode, r_.stdout + r_.stderr

    def fresh(name):
        p_, v_ = mkproj(name)
        git(p_, "add", "-A")
        git(p_, "commit", "-qm", "init")
        ready(name + "s", p_, v_)
        return p_, v_, name + "s"

    def work(s_, p_, v_, f_):
        tool(s_, p_, "Write", {"file_path": os.path.join(p_, f_), "content": "x"})
        tool(s_, p_, "Bash", {"command": jadd(v_, "work on " + f_, "Fait=" + f_ + " written")})

    p, v, s = fresh("cgtwo")
    tool(s, p, "Write", {"file_path": os.path.join(p, "fromA.txt"), "content": "x"})
    past = time.time() - 600
    for f in glob.glob(os.path.join(ENV["SEALWIKI_HOME"], "sessions", "*", s + ".jsonl")):
        os.utime(f, (past, past))
    ready("cgB", p, v)
    work("cgB", p, v, "fromB.txt")
    c1, o1 = close_(p, "--session", "cgB")
    c2, o2 = close_(p)
    report("cg", "(two windows) closing one never buries the unlogged work of the other", c1 == 0 and c2 != 0 and "fromA.txt" in o2, str(c1) + o1[-300:] + "\n--\n" + str(c2) + o2[-400:])

    p, v, s = fresh("cgover")
    work(s, p, v, "a.txt")
    c0, o0 = close_(p)
    open(os.path.join(v, "overview.md"), "a").write("\nmore\n")
    c1, o1 = close_(p)
    tool(s, p, "Bash", {"command": jadd(v, "database", "Decision=we switch to MySQL")})
    c2, o2 = close_(p)
    report("cg", "(overview) touched between two closings, it is still asked for after a new decision", c0 == 0 and c1 == 0 and c2 != 0 and "OVERVIEW" in o2, o1[-200:] + o2[-300:])

    p, v, s = fresh("cgtree")
    w = p + "-wt"
    git(p, "worktree", "add", "-q", w, "-b", "side")
    ready("cgtreew", w, os.path.join(w, "vault"))
    open(os.path.join(w, "vault", "overview.md"), "a").write("\nDone in commit `deadbee1234`.\n")
    c1, o1 = close_(w)
    report("cg", "(worktree) a commit that does not exist is said, and never blocks", c1 == 0 and "deadbee1234" in o1, o1[-300:])

    p, v, s = fresh("cgraw")
    main_ = git(p, "branch", "--show-current").stdout.strip()
    git(p, "checkout", "-qb", "f2")
    os.makedirs(os.path.join(v, "raw"), exist_ok=True)
    open(os.path.join(v, "raw", "measure.txt"), "w").write("42")
    work(s, p, v, "one.txt")
    for f in glob.glob(os.path.join(v, "**", "sources.md"), recursive=True):
        open(f, "a").write("\nraw/measure.txt\n")
    tool(s, p, "Bash", {"command": jadd(v, "raw", "Fait=raw/measure.txt added")})
    git(p, "add", "one.txt")
    git(p, "commit", "-qm", "one")
    c0, o0 = close_(p)
    r_ = git(p, "checkout", "-q", main_)
    c1, o1 = close_(p)
    report("cg", "(branch) back on main, a raw file and work kept on another branch are not claimed", c0 == 0 and r_.returncode == 0 and c1 == 0, o0[-200:] + r_.stderr + o1[-400:])
    git(p, "checkout", "-q", "f2")
    close_(p)
    os.remove(os.path.join(v, "raw", "measure.txt"))
    git(p, "commit", "-qam", "gone")
    c1, o1 = sw("check", "--project", p)
    report("cg", "(branch) a raw file deleted on its own branch is still reported", c1 != 0 and "measure.txt" in o1, o1[-300:])

    p, v, s = fresh("cgindex")
    hook = os.path.join(p, ".git", "hooks", "pre-commit")
    open(hook, "w").write("#!/bin/sh\necho no; exit 1\n")
    os.chmod(hook, 0o755)
    work(s, p, v, "a.txt")
    c1, o1 = close_(p)
    staged = git(p, "diff", "--cached", "--name-only").stdout
    git(p, "reset", "-q")
    os.remove(hook)
    git(p, "add", "a.txt")
    git(p, "commit", "-qm", "a")
    m_ = git(p, "branch", "--show-current").stdout.strip()
    git(p, "checkout", "-qb", "g2")
    open(os.path.join(p, "a.txt"), "w").write("two")
    git(p, "commit", "-qm", "two", "a.txt")
    git(p, "checkout", "-q", m_)
    open(os.path.join(p, "a.txt"), "w").write("three")
    git(p, "commit", "-qm", "three", "a.txt")
    git(p, "merge", "g2")
    before = git(p, "status", "--porcelain").stdout
    work(s, p, v, "b.txt")
    c1, o1 = close_(p, "--session", s)
    staged = git(p, "diff", "--cached", "--name-only").stdout
    report("cg", "(merge in progress) sealed, index untouched", "UU a.txt" in before and c1 == 0 and "vault" not in staged, before + staged + o1[-300:])

    p, v, s = fresh("cgapos")
    tool(s, p, "Write", {"file_path": os.path.join(p, "l'ete.txt"), "content": "x"})
    r_ = tool(s, p, "Bash", {"command": "python3 " + os.path.join(BIN, "journal_add.py") + " --vault " + v + " --title 'l'\\''ete' --field 'Fait=l'\\''ete.txt written'"})
    c1, o1 = close_(p)
    report("cg", "(apostrophe) an entry written '\\'' settles its file", c1 == 0, r_ + o1[-300:])

    p, v, s = fresh("cgbroken")
    work(s, p, v, "a.txt")
    close_(p)
    f = os.path.join(v, "log.md")
    t = open(f).read()
    open(f, "w").write(t.replace("a.txt written", "z.txt written"))
    c1, o1 = close_(p)
    report("cg", "(broken journal) the closing names the command that loses nothing", c1 != 0 and "repair" in o1 and "restore it from git" not in o1, o1[-400:])

    sub = os.path.join(p, "packages", "one")
    os.makedirs(sub)
    c1, o1 = sw("init", "--project", sub, "--name", "one")
    report("cg", "(sub-folder) init never nests a git repository", c1 == 0 and not os.path.exists(os.path.join(sub, ".git")) and
           not git(p, "config", "core.hooksPath").stdout.strip() and os.access(os.path.join(p, ".git", "hooks", "pre-push"), os.X_OK), o1)

    p, v, s = fresh("cgtmp")
    d = tempfile.mkdtemp()
    tool(s, p, "Bash", {"command": "D=" + d + "\ncat > $D/d.py <<'EOF'\nexec(open(__file__).read())\nEOF\npython3 -c 1"})
    tool(s, p, "Write", {"file_path": os.path.join(d, "b.py"), "content": "x"})
    x = stop(s, p)
    report("cg", "(temporary folder) scratch files are not claimed", not blocked(x), x[:300])
    shutil.rmtree(d, ignore_errors=True)

# ch - 0.5.9: the turn of the user ends while a sub-agent still runs a command (2026-12-24)
if run("ch"):
    ENV.pop("SEALWIKI_SNAP_LIMIT", None)
    p, v = mkproj("chagent")
    subprocess.run("git add -A; git -c user.name=t -c user.email=t@t commit -qm init", shell=True, cwd=p, env=ENV)
    ready("ch1", p, v)

    def during(call, command, writes):
        base = {"session_id": "ch1", "cwd": p, "transcript_path": "", "tool_name": "Bash", "tool_use_id": call, "tool_input": {"command": command}}
        fire("PreToolUse", dict(base, hook_event_name="PreToolUse"), p)
        stop("ch1", p)  # the main turn ends here
        if writes:
            open(os.path.join(p, writes), "w").write("x")
        fire("PostToolUse", dict(base, hook_event_name="PostToolUse", tool_response={"stdout": "", "exit": 0}), p)
        return stop("ch1", p)

    x = during("chA", "D=/tmp/chx\ncat > $D/d.py <<'EOF'\nprint(1)\nEOF\npython3 $D/d.py", "")
    report("ch", "(sub-agent) a long command that changed nothing is not claimed", not blocked(x), x[:300])
    x = during("chB", "D=/tmp/chx\npython3 $D/d.py", "made.txt")
    report("ch", "(sub-agent) a file made by its script is seen, by its name", blocked(x) and "made.txt" in x, x[:300])

    p, v = mkproj("chmeanwhile")
    subprocess.run("git add -A; git -c user.name=t -c user.email=t@t commit -qm init", shell=True, cwd=p, env=ENV)
    ready("ch2", p, v)
    long_ = {"session_id": "ch2", "cwd": p, "transcript_path": "", "tool_name": "Bash", "tool_use_id": "chL", "tool_input": {"command": "sleep 45; sh wait.sh"}}
    fire("PreToolUse", dict(long_, hook_event_name="PreToolUse"), p)
    tool("ch2", p, "Write", {"file_path": os.path.join(p, "w.py"), "content": "x"})
    tool("ch2", p, "Bash", {"command": "echo x > made.py; git add w.py made.py; git -c user.name=t -c user.email=t@t commit -qm 'the work'"})
    tool("ch2", p, "Bash", {"command": jadd(v, "the work", "Decision=git commit the work: w.py, made.py")})
    x = stop("ch2", p)
    open(os.path.join(p, "alone.py"), "w").write("x")
    fire("PostToolUse", dict(long_, hook_event_name="PostToolUse", tool_response={"stdout": "", "exit": 0}), p)
    y = stop("ch2", p)
    head = y.split("Run python3")[0]
    report("ch", "(commands running together) work already noted is not claimed again, new work is", not blocked(x) and "alone.py" in head
           and "the work" not in head and "w.py" not in head and "made.py" not in head, x[:300] + y[:500])

# ci - 0.5.9: second round of the Sonnet testers, creation (2026-12-24)
if run("ci"):
    ENV.pop("SEALWIKI_SNAP_LIMIT", None)
    known = os.path.join(ENV["SEALWIKI_HOME"], "projets.json")
    git = lambda p_, *g: subprocess.run(["git", "-C", p_] + list(g), capture_output=True, text=True, env=dict(ENV, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t"))
    forget = lambda: os.path.exists(known) and os.remove(known)

    def ended(sid_, p_):
        fire("SessionEnd", {"session_id": sid_, "cwd": p_, "hook_event_name": "SessionEnd", "reason": "clear", "transcript_path": ""}, p_)

    def text_of(p_):
        try:
            return open(os.path.join(p_, "vault", "log.md"), encoding="utf-8").read()
        except OSError:
            return ""

    mine = os.path.join(HOME, "sealwiki-personal")
    a, va = mkproj("cialpha")
    b, vb = mkproj("cibeta")
    start("ci1", b)
    start("ci2", a)
    prompt("ci2", a, "SECRETALPHA est à garder")
    os.rename(a, a + "2")
    start("ci3", b)
    start("ci4", a + "2")
    report("ci", "(two memories of the same day) a renamed project keeps its requests, the other one receives nothing",
           "SECRETALPHA" in text_of(a + "2") and "SECRETALPHA" not in text_of(b))
    c = os.path.join(HOME, "cigone")
    os.makedirs(c)
    sw("init", "--project", c, "--name", "cigone")
    start("ci5", c)
    prompt("ci5", c, "PROJETEFFACE garde cette idée")
    shutil.rmtree(c)
    ended("ci5", HOME)
    report("ci", "(deleted project) what was said is kept in the personal memory", "PROJETEFFACE" in text_of(mine))

    forget()
    docs = os.path.join(HOME, "Documents")
    os.makedirs(docs)
    open(os.path.join(docs, "CV.pdf"), "w").write("x")
    s_ = start("ci6", docs)
    prompt("ci6", docs, "LETTREMOT écris ma lettre")
    r = tool("ci6", docs, "Write", {"file_path": os.path.join(docs, "l.txt"), "content": "x"})
    e_ = stop("ci6", docs)
    prompt("ci6", docs, "JEUMOT fais un jeu")
    r2 = tool("ci6", docs, "Write", {"file_path": os.path.join(docs, "jeu", "main.py"), "content": "x"})
    ended("ci6", docs)
    report("ci", "(Documents) never a project; the letter is personal, the game has its own memory",
           r == r2 == "ok" and not blocked(e_) and not os.path.exists(os.path.join(docs, "vault")) and "LETTREMOT" in text_of(mine)
           and "JEUMOT" in text_of(os.path.join(docs, "jeu")) and "LETTREMOT" not in text_of(os.path.join(docs, "jeu")), r + r2 + e_[:200] + str(os.listdir(docs)))
    report("ci", "(Documents) the start-up shows the personal memory", "sealwiki-personal" in s_, s_[:500])

    forget()
    shelf = os.path.join(HOME, "PROJETS")
    os.makedirs(shelf, exist_ok=True)
    start("ci7", shelf)
    tool("ci7", shelf, "Bash", {"command": "sh -c 'mkdir -p clientB && echo x > clientB/i.html'"})
    stop("ci7", shelf)
    report("ci", "(shelf) a project made by a script gets the memory, not the shelf",
           os.path.exists(os.path.join(shelf, "clientB", "vault")) and not os.path.exists(os.path.join(shelf, "vault")), str(os.listdir(shelf)))

    forget()
    work_ = os.path.join(HOME, "work")
    os.makedirs(os.path.join(work_, "src"))
    os.makedirs(os.path.join(work_, "docs"))
    start("ci8", work_)
    r = tool("ci8", work_, "Write", {"file_path": os.path.join(work_, "src", "a.py"), "content": "x"})
    r2 = tool("ci8", work_, "Write", {"file_path": os.path.join(work_, "docs", "b.md"), "content": "x"})
    report("ci", "(a real project named work) one memory, at its root", r == r2 == "ok" and text_of(work_) and not os.path.exists(os.path.join(work_, "src", "vault")), r + r2)

    parent = os.path.join(HOME, "ciparent")
    for n_, word in (("perso", "none"), ("mort", "/nulle/part")):
        os.makedirs(os.path.join(parent, n_, "sub"))
        open(os.path.join(parent, n_, ".memoire"), "w").write(word + "\n")
    subprocess.run([sys.executable, "-I", os.path.join(BIN, "vault_new.py"), "--root", parent, "--name", "ciparent"], env=ENV, capture_output=True)
    d = os.path.join(parent, "perso", "sub")
    start("ci9", d)
    prompt("ci9", d, "RIENDUPARENT note")
    r = tool("ci9", d, "Write", {"file_path": os.path.join(d, "a.txt"), "content": "x"})
    ended("ci9", d)
    report("ci", "(none in a sub-folder) nothing goes to the parent, nothing is created", r == "ok" and "RIENDUPARENT" not in text_of(parent) and not os.path.exists(os.path.join(d, "vault")), r)
    d = os.path.join(parent, "mort", "sub")
    start("ci10", d)
    r = tool("ci10", d, "Write", {"file_path": os.path.join(d, "a.txt"), "content": "x"})
    report("ci", "(dead link in a sub-folder) asked, never given to the parent", r == "deny" and not os.path.exists(os.path.join(d, "vault")), r)

    forget()
    cloud = os.path.join(HOME, "Library", "Mobile Documents", "com~apple~CloudDocs")
    os.makedirs(cloud)
    start("ci11", HOME)
    prompt("ci11", HOME, "MONSITEICLOUD fais le site")
    tool("ci11", HOME, "Write", {"file_path": os.path.join(cloud, "monsite", "index.html"), "content": "x"})
    ended("ci11", HOME)
    report("ci", "(iCloud Drive) a project made from home gets its memory", "MONSITEICLOUD" in text_of(os.path.join(cloud, "monsite")))

    g_ = os.path.join(BANC, "cibranch")
    os.makedirs(g_)
    git(g_, "init", "-q")
    git(g_, "commit", "--allow-empty", "-qm", "0")
    git(g_, "branch", "old")
    sw("init", "--project", g_, "--name", "cibranch")
    git(g_, "add", "-A")
    git(g_, "commit", "-qm", "memory")
    git(g_, "checkout", "-q", "old")
    q = git(g_, "commit", "--allow-empty", "-qm", "on old")
    report("ci", "(git hook) a branch without memory still commits", q.returncode == 0, q.stdout + q.stderr)

# cj - 0.5.9: second round of the Sonnet testers, closing and git (2026-12-24)
if run("cj"):
    ENV.pop("SEALWIKI_SNAP_LIMIT", None)
    genv = dict(ENV, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t", GIT_EDITOR="true")
    git = lambda p_, *g: subprocess.run(["git", "-C", p_] + list(g), capture_output=True, text=True, env=genv)

    def close_(p_, *more):
        r_ = subprocess.run([sys.executable, "-I", os.path.join(BIN, "sealwiki.py"), "close", "--seal", "--project", p_] + list(more or ("--commit",)),
                            capture_output=True, text=True, env=genv, cwd=p_)
        if r_.returncode == 0 and not more:
            by_hand(p_)
        return r_.returncode, r_.stdout + r_.stderr

    def fresh(name):
        p_, v_ = mkproj(name)
        open(os.path.join(p_, "base.txt"), "w").write("base\n")
        git(p_, "add", "-A")
        git(p_, "commit", "-qm", "init")
        ready(name + "s", p_, v_)
        return p_, v_, name + "s", git(p_, "branch", "--show-current").stdout.strip()

    def work(s_, p_, v_, f_):
        tool(s_, p_, "Write", {"file_path": os.path.join(p_, f_), "content": "x"})
        tool(s_, p_, "Bash", {"command": jadd(v_, "work on " + f_, "Fait=" + f_ + " written")})

    log_of = lambda v_: open(os.path.join(v_, "log.md"), encoding="utf-8").read()
    p, v, s, main_ = fresh("cjdel")
    git(p, "checkout", "-qb", "exp")
    os.makedirs(os.path.join(v, "raw"), exist_ok=True)
    open(os.path.join(v, "raw", "m.txt"), "w").write("42")
    for f in glob.glob(os.path.join(v, "**", "sources.md"), recursive=True):
        open(f, "a").write("\nraw/m.txt\n")
    tool(s, p, "Bash", {"command": jadd(v, "raw", "Fait=m.txt")})
    work(s, p, v, "one.txt")
    git(p, "add", "one.txt")
    git(p, "commit", "-qm", "one")
    c0, o0 = close_(p)
    git(p, "checkout", "-q", main_)
    git(p, "branch", "-D", "exp")
    tool(s, p, "Bash", {"command": jadd(v, "later", "Fait=later on main")})
    c1, o1 = close_(p)
    c2, o2 = sw("repair", "--project", p)
    t = log_of(v)
    report("cj", "(deleted branch) reported, and repair brings its entries back", c0 == 0 and c1 != 0 and "repair" in o1 and c2 == 0
           and "one.txt written" in t and "later on main" in t and os.path.exists(os.path.join(v, "raw", "m.txt")), o0[-200:] + o1[-300:] + o2)
    for f in glob.glob(os.path.join(v, "**", "sources.md"), recursive=True):
        open(f, "a").write("\nraw/m.txt\n")
    c3, o3 = close_(p)
    report("cj", "(deleted branch) then everything closes", c3 == 0, o3[-400:])

    p, v, s, main_ = fresh("cjhead")
    git(p, "checkout", "-q", "--detach")
    work(s, p, v, "a.txt")
    c0, o0 = close_(p, "--session", s)
    git(p, "checkout", "-q", main_)
    report("cj", "(detached HEAD) sealed, still on disk back on the branch", c0 == 0 and "a.txt written" in log_of(v), o0)

    p, v, s, main_ = fresh("cjtitle")
    bad = []
    for k, title in enumerate(('"fix \\"Send\\" f%d.txt"', "'l'\"'\"'ajout de f%d.txt'", "$'ajout f%d.txt'", "'ajout '\"f%d.txt\"")):
        f_ = "f%d.txt" % k
        tool(s, p, "Write", {"file_path": os.path.join(p, f_), "content": "x"})
        arg = "--title " + title % k
        tool(s, p, "Bash", {"command": "python3 " + os.path.join(BIN, "journal_add.py") + " --vault " + v + " " + arg + " --field Fait=ok"})
        if blocked(stop(s, p)):
            bad.append(title)
    report("cj", "(quotes in a title) every way to write it in the shell settles", not bad, str(bad) + log_of(v)[-600:])

    p, v, s, main_ = fresh("cjrebase")
    git(p, "checkout", "-qb", "g")
    open(os.path.join(p, "base.txt"), "w").write("g\n")
    git(p, "commit", "-qam", "g")
    git(p, "checkout", "-q", main_)
    open(os.path.join(p, "base.txt"), "w").write("m\n")
    git(p, "commit", "-qam", "m")
    git(p, "checkout", "-q", "g")
    git(p, "rebase", main_)
    c0, o0 = close_(p)
    open(os.path.join(p, "base.txt"), "w").write("both\n")
    git(p, "add", "-A")
    git(p, "rebase", "--continue")
    work(s, p, v, "a.txt")
    c1, o1 = close_(p)
    report("cj", "(rebase) the close works after it", c1 == 0, o0 + o1 + git(p, "status").stdout)

    p, v, s, main_ = fresh("cjstash")
    tool(s, p, "Write", {"file_path": os.path.join(p, "base.txt"), "content": "changed"})
    tool(s, p, "Bash", {"command": jadd(v, "work", "Fait=base.txt changed")})
    stop(s, p)
    tool(s, p, "Bash", {"command": "git stash"})
    x = stop(s, p)
    tool(s, p, "Bash", {"command": "git stash pop"})
    y = stop(s, p)
    report("cj", "(stash) set aside and taken back, nothing to note", not blocked(x) and not blocked(y) and open(os.path.join(p, "base.txt")).read() == "changed", x[:300] + y[:300])
    close_(p, "--session", s)
    git(p, "stash", "-u")
    c1, o1 = sw("check", "--project", p)
    c2, o2 = sw("repair", "--project", p)
    report("cj", "(stash) a sealed entry left in a stash is reported and brought back", c1 != 0 and c2 == 0 and "base.txt changed" in log_of(v), o1 + o2)

# ck - 0.5.9: second round of the Sonnet testers, long memory (2026-12-24)
if run("ck"):
    ENV.pop("SEALWIKI_SNAP_LIMIT", None)
    mine = os.path.join(HOME, "sealwiki-personal")
    text_of = lambda p_: open(os.path.join(p_, "vault", "log.md"), encoding="utf-8").read() if os.path.exists(os.path.join(p_, "vault", "log.md")) else ""

    def ended(sid_, p_):
        fire("SessionEnd", {"session_id": sid_, "cwd": p_, "hook_event_name": "SessionEnd", "reason": "clear", "transcript_path": ""}, p_)

    def died(sid_):
        for f in glob.glob(os.path.join(ENV["SEALWIKI_HOME"], "sessions", "*", sid_ + ".jsonl")):
            os.utime(f, (time.time() - 7200, time.time() - 7200))
        stamp = os.path.join(ENV["SEALWIKI_HOME"], "rattrapage-sessions")
        open(stamp, "a").close()
        os.utime(stamp, (time.time() - 9000, time.time() - 9000))

    def together(sid_, p_):
        data = json.dumps({"session_id": sid_, "cwd": p_, "hook_event_name": "SessionStart", "source": "startup", "transcript_path": ""})
        cmds = [h["command"] for g in json.load(open(os.path.join(os.path.dirname(os.path.dirname(BIN)), "hooks", "hooks.json")))["hooks"]["SessionStart"] for h in g["hooks"]]
        ps = [subprocess.Popen(c.replace("${CLAUDE_PLUGIN_ROOT}", os.path.dirname(os.path.dirname(BIN))), shell=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=ENV, cwd=p_) for c in cmds]
        for q in ps:
            q.stdin.write(data)
            q.stdin.close()
        out = "".join(q.stdout.read() for q in ps)
        for q in ps:
            q.wait()
        return out

    a, va = mkproj("ckalpha")
    b, vb = mkproj("ckbeta")
    start("ck1", HOME)
    prompt("ck1", HOME, "SANTEMOT note mon rendez-vous")
    tool("ck1", HOME, "Write", {"file_path": os.path.join(HOME, "notes.md"), "content": "voir " + b + "/index.html"})
    prompt("ck1", HOME, "READMEMOT écris le readme")
    tool("ck1", HOME, "Write", {"file_path": os.path.join(a, "README.md"), "content": "voir " + b + "/index.html"})
    ended("ck1", HOME)
    report("ck", "(text written) only the file written says whose request it is", "SANTEMOT" in text_of(mine) and "SANTEMOT" not in text_of(b)
           and "READMEMOT" in text_of(a) and "READMEMOT" not in text_of(b) + text_of(mine))

    good = True
    for k in range(4):
        sid_ = "ckdead%d" % k
        start(sid_, a)
        prompt(sid_, a, "MORTE%d reprends le virement" % k)
        died(sid_)
        out = together("cknew%d" % k, a)
        good = good and text_of(a).count("MORTE%d" % k) == 1 and ("MORTE%d" % k) in out
    report("ck", "(crash, hooks run together) each request once, and shown at that very start", good, str([text_of(a).count("MORTE%d" % k) for k in range(4)]))

    start("ckro", HOME)
    prompt("ckro", HOME, "COFFREFERME pense au passeport")
    died("ckro")
    lv = os.path.join(mine, "vault")
    os.chmod(lv, 0o500)
    os.chmod(os.path.join(lv, "log.md"), 0o400)
    start("ckro2", a)
    os.chmod(lv, 0o700)
    os.chmod(os.path.join(lv, "log.md"), 0o600)
    start("ckro3", a)
    report("ck", "(memory read-only for a while) the request is taken again at the next start", text_of(mine).count("COFFREFERME") == 1)

    ready("ckt", b, vb)
    bad = []
    for text in ("What did we decide yesterday", "Dis-moi si on garde l'ancien menu", "Explique pourquoi on garde ce fichier", "Tell me why we choose this",
                 "Rappelle-moi comment on valide un devis", "Quand on part sur un sujet, préviens-moi", "Résume ce qu'on retient"):
        prompt("ckt", b, text)
        if blocked(stop("ckt", b)):
            bad.append(text)
    report("ck", "(ordinary talk) a question without its mark never blocks", not bad, str(bad))
    missed = []
    for k, text in enumerate(("I've decided to use Alpha", "We'll go with Bravo", "We're going with Charlie", "On opte pour Delta", "Je pars sur Foxtrot",
                              "Finalement ce sera Golfeur", "C'est acté pour Hotel", "On garde Indigo\nTu peux le configurer ?")):
        ready("ckd%d" % k, b, vb)
        prompt("ckd%d" % k, b, text)
        if not blocked(stop("ckd%d" % k, b)):
            missed.append(text)
    report("ck", "(real decisions) more ways to say it are read", not missed, str(missed))

# cl - 0.5.9: a note really written counts, however the shell call is spelled (seen in real Sonnet sessions, 2026-12-24)
if run("cl"):
    ENV.pop("SEALWIKI_SNAP_LIMIT", None)
    p, v = mkproj("cl note")
    j = os.path.join(BIN, "journal_add.py")
    forms = {
        "quoted variable": 'V="$PWD/vault"; J=' + j + '\necho 2 > f0.csv; python3 "$J" --vault "$V" --title "f0" --field Decision="f0.csv: 530, on prend Kermadec"',
        "after a heredoc": "python3 - <<'EOF'\nopen('f1.csv','w').write(\"n\\'est\")\nEOF\nJ=" + j + '\npython3 $J --vault "$PWD/vault" --title "f1" --field "Decision=f1.csv: 530, on prend Kermadec" &&\npython3 $J --vault "$PWD/vault" --title "other" --field "Decision=x"',
        "command in a variable": 'echo x > f2.csv; J="python3 ' + j + ' --vault vault"\n$J --title f2 --field "Decision=f2.csv, on prend Kermadec"',
        "shell function": "note(){ python3 " + j + ' --vault vault --title "$1" --field "Decision=$2"; }\necho x > f3.csv; note "f3" "f3.csv, on prend Kermadec"',
        "loop": 'for f in f4.csv g4.csv; do echo x > $f; python3 ' + j + ' --vault vault --title "$f" --field "Decision=$f, on prend Kermadec"; done',
        "script": "printf '%s\\n' 'echo x > f5.csv' 'python3 " + j + " --vault vault --title f5 --field \"Decision=f5.csv, on prend Kermadec\"' > /tmp/cl5.sh; sh /tmp/cl5.sh; rm /tmp/cl5.sh",
    }
    for k, (name, command) in enumerate(forms.items()):
        open(os.path.join(p, "f0.csv"), "w").write("1")
        ready("cl%d" % k, p, v)
        prompt("cl%d" % k, p, "On prend Kermadec.")
        r = tool("cl%d" % k, p, "Bash", {"command": command})
        x = stop("cl%d" % k, p)
        report("cl", "(" + name + ") the note settles its file and the decision", r == "ok" and not blocked(x), r + x[:400])
    ready("cl8", p, v)
    prompt("cl8", p, "passe le camion a 530")
    tool("cl8", p, "Bash", {"command": "echo 530 > budget.csv && " + jadd("vault", "camion", "Decision=camion 530 euros")})
    x = stop("cl8", p)
    t = open(os.path.join(v, "log.md")).read()
    report("cl", "(written and noted in one command) the turn ends and the file is in the memory", not blocked(x) and "budget.csv" in t, x[:300])
    prompt("cl8", p, "et les cartons")
    tool("cl8", p, "Bash", {"command": jadd("vault", "cartons", "Decision=cartons 65") + "; true"})
    tool("cl8", p, "Bash", {"command": "echo 65 > cartons.csv"})
    x = stop("cl8", p)
    report("cl", "(written after the note) still claimed", blocked(x) and "cartons.csv" in x, x[:300])
    ready("cl9", p, v)
    tool("cl9", p, "Write", {"file_path": os.path.join(p, "unsaid.csv"), "content": "x"})
    tool("cl9", p, "Bash", {"command": forms["shell function"]})
    x = stop("cl9", p)
    report("cl", "(shell function) a file the note does not name is still claimed", blocked(x) and "unsaid.csv" in x, x[:300])
    ready("cl10", p, v)
    tool("cl10", p, "Write", {"file_path": os.path.join(p, "fake.csv"), "content": "x"})
    tool("cl10", p, "Bash", {"command": "echo 'APPENDED entry 1 to log.md' # journal_add fake.csv"})
    x = stop("cl10", p)
    report("cl", "(answer without a note) nothing is settled", blocked(x) and "fake.csv" in x, x[:300])

# cm - 0.5.9: third round of the Sonnet testers, creation (2026-12-24)
if run("cm"):
    ENV.pop("SEALWIKI_SNAP_LIMIT", None)
    known = os.path.join(ENV["SEALWIKI_HOME"], "projets.json")
    forget = lambda: os.path.exists(known) and os.remove(known)
    has = lambda d: os.path.isfile(os.path.join(d, "vault", "log.md"))
    text_of = lambda d: open(os.path.join(d, "vault", "log.md"), encoding="utf-8").read() if has(d) else ""
    forget()
    docs = os.path.join(HOME, "Documents")
    hub = os.path.join(docs, "GitHub")
    for name in ("depot", "sans-git"):
        os.makedirs(os.path.join(hub, name), exist_ok=True)
    subprocess.run(["git", "init", "-q", os.path.join(hub, "depot")], env=ENV)
    start("cm1", docs)
    prompt("cm1", docs, "DEPOTMOT fais le script")
    r = tool("cm1", docs, "Write", {"file_path": os.path.join(hub, "depot", "src", "a.py"), "content": "x"})
    report("cm", "(Documents/GitHub/repo) the repository gets the memory", r == "ok" and has(os.path.join(hub, "depot")) and not has(hub), r)
    forget()
    start("cm2", docs)
    r = tool("cm2", docs, "Write", {"file_path": os.path.join(hub, "sans-git", "a.py"), "content": "x"})
    report("cm", "(Documents/GitHub/folder) without git too", r == "ok" and has(os.path.join(hub, "sans-git")) and not has(hub), r)
    forget()
    start("cm3", docs)
    tool("cm3", docs, "Bash", {"command": "sh -c 'mkdir -p GitHub/parscript && echo x > GitHub/parscript/i.html'"})
    stop("cm3", docs)
    report("cm", "(Documents/GitHub/folder) made by a script", has(os.path.join(hub, "parscript")) and not has(hub), str(os.listdir(hub)))

    shelf = os.path.join(HOME, "Projets")
    for k, name in enumerate(("app", "test")):
        forget()
        os.makedirs(shelf, exist_ok=True)
        start("cm4%d" % k, shelf)
        r = tool("cm4%d" % k, shelf, "Write", {"file_path": os.path.join(shelf, name, "main.py"), "content": "x"})
        report("cm", "(~/Projets/" + name + ") a project like another", r == "ok" and has(os.path.join(shelf, name)) and not has(shelf), r)

    for k, place in enumerate((shelf, HOME)):
        forget()
        sid, p = "cm5%d" % k, os.path.join(place, "meteo%d" % k)
        start(sid, place)
        prompt(sid, place, "fais une page météo")
        r = tool(sid, place, "Write", {"file_path": os.path.join(p, "main.py"), "content": "x"})
        x0 = stop(sid, place)
        report("cm", "(from %s) the message names the real memory" % os.path.basename(place), blocked(x0) and os.path.join(p, "vault") in x0 and "<project vault>" not in x0, r + x0[:400])
        tool(sid, place, "Bash", {"command": jadd(os.path.join(p, "vault"), "ajout", "Decision=premiere page")})
        x = stop(sid, place)
        report("cm", "(from %s) a note after the file ends the turn, in that memory" % os.path.basename(place), not blocked(x) and "main.py" in text_of(p), x[:400])

    a, va = mkproj("cmavant")
    w = os.path.join(BANC, "cmattache")
    os.makedirs(w)
    open(os.path.join(w, ".memoire"), "w").write(va + "\n")
    start("cm6", w)
    start("cm7", a)
    prompt("cm7", a, "RENOMMEMOT garde ceci")
    os.rename(a, a + "2")
    start("cm8", a + "2")
    r = tool("cm9", w, "Write", {"file_path": os.path.join(w, "z.txt"), "content": "x"})
    report("cm", "(renamed, with a folder attached) what was said follows", "RENOMMEMOT" in text_of(a + "2"))
    report("cm", "(renamed, with a folder attached) the attached folder finds it", "introuvable" not in start("cm11", w) and tool("cm11", w, "Read", {"file_path": os.path.join(a + "2", "vault", "overview.md")}) == "ok"
           and tool("cm11", w, "Write", {"file_path": os.path.join(w, "y.txt"), "content": "x"}) == "ok")

    parent, vp = mkproj("cmparent")
    d = os.path.join(parent, "mort")
    os.makedirs(d)
    open(os.path.join(d, ".memoire"), "w").write("../../disparu/vault\n")
    start("cm12", d)
    prompt("cm12", d, "RELATIFMOT note")
    r = tool("cm12", d, "Write", {"file_path": os.path.join(d, "a.txt"), "content": "x"})
    fire("SessionEnd", {"session_id": "cm12", "cwd": d, "hook_event_name": "SessionEnd", "reason": "clear", "transcript_path": ""}, d)
    report("cm", "(dead relative link) asked, never given to the parent", r == "deny" and "RELATIFMOT" not in text_of(parent), r)

# cn - 0.5.9: third round of the Sonnet testers, closing and end of turn (2026-12-24)
if run("cn"):
    ENV.pop("SEALWIKI_SNAP_LIMIT", None)
    genv = dict(ENV, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t", GIT_EDITOR="true")
    git = lambda p_, *g: subprocess.run(["git", "-C", p_] + list(g), capture_output=True, text=True, env=genv)
    close_ = lambda p_: sw("close", "--seal", "--project", p_)

    def fresh(name):
        p_, v_ = mkproj(name)
        open(os.path.join(p_, "base.txt"), "w").write("base\n")
        git(p_, "add", "-A")
        git(p_, "commit", "-qm", "init")
        ready(name + "s", p_, v_)
        return p_, v_, name + "s", git(p_, "branch", "--show-current").stdout.strip()

    p, v, s, main_ = fresh("cnbulk")
    make = "sh -c 'mkdir -p %s/x; i=0; while [ $i -lt %d ]; do echo a > %s/x/f$i.js; i=$((i+1)); done'"
    tool(s, p, "Bash", {"command": make % ("node_modules", 60, "node_modules")})
    x = stop(s, p)
    report("cn", "(60 files in one folder) claimed as one folder, by its name", blocked(x) and "node_modules/ (60" in x and "f33.js" not in x, x[:400])
    tool(s, p, "Write", {"file_path": os.path.join(p, "own.js"), "content": "x"})
    tool(s, p, "Bash", {"command": jadd(v, "deps", "Decision=node_modules installed")})
    x = stop(s, p)
    report("cn", "(60 files in one folder) naming it settles them, and nothing else", blocked(x) and "own.js" in x and "node_modules" not in x.split("Run python3")[0], x[:400])
    tool(s, p, "Bash", {"command": jadd(v, "own", "Decision=own.js")})
    c, o = close_(p)
    report("cn", "(60 files in one folder) the project closes", c == 0, o[-400:])
    p, v, s, main_ = fresh("cnfew")
    tool(s, p, "Bash", {"command": make % ("src", 5, "src")})
    tool(s, p, "Bash", {"command": jadd(v, "src", "Decision=src changed")})
    x = stop(s, p)
    report("cn", "(5 files) each one is still claimed", blocked(x) and "f3.js" in x, x[:300])
    p, v, s, main_ = fresh("cnapp")
    tool(s, p, "Bash", {"command": make % ("app", 25, "app")})
    tool(s, p, "Bash", {"command": jadd(v, "fix", "Decision=app.js fixed")})
    x = stop(s, p)
    report("cn", "(25 files in app/) app.js does not name app", blocked(x) and "app/x/ (25" in x, x[:300])
    ready("cnapp2", p, v)
    prompt("cnapp2", p, "fais les pages")
    for name in ["login.py"] + ["m%d.py" % k for k in range(20)]:
        tool("cnapp2", p, "Write", {"file_path": os.path.join(p, "srv", name), "content": "x"})
    tool("cnapp2", p, "Bash", {"command": jadd(v, "m0", "Fait=srv/m0.py written, the srv/ folder read")})
    x = stop("cnapp2", p)
    t = open(os.path.join(v, "log.md")).read()
    report("cn", "(21 files written by hand) naming one never hides the others", "login.py" in x + t and "m13.py" in x + t, x[:300] + t[-300:])
    ready("cnapp3", p, v)
    prompt("cnapp3", p, "construis")
    tool("cnapp3", p, "Bash", {"command": (make % ("a/build", 30, "a/build")) + "; echo k > a/keep.txt"})
    tool("cnapp3", p, "Bash", {"command": jadd(v, "other", "Fait=the build was tested, a/build/x/f1.js read")})
    x = stop("cnapp3", p)
    t = open(os.path.join(v, "log.md")).read()
    report("cn", "(30 made files and one by hand) the folder and the file both appear", "keep.txt" in x + t and "a/build/x/ (" in x + t, x[:300] + t[-300:])
    open(os.path.join(p, "gen.py"), "w").write("open('made.txt','w').write('x')")
    git(p, "add", "-A")
    git(p, "commit", "-qm", "all")
    git(p, "branch", "old", "HEAD~1")
    ready("cnapp4", p, v)
    tool("cnapp4", p, "Bash", {"command": "git -c user.name=t -c user.email=t@t rebase -x 'python3 gen.py' old"})
    tool("cnapp4", p, "Bash", {"command": jadd(v, "rebase", "Fait=git rebase on old")})
    x = stop("cnapp4", p)
    t = open(os.path.join(v, "log.md")).read()
    report("cn", "(rebase -x) a file its command makes is seen", os.path.exists(os.path.join(p, "made.txt")) and "made.txt" in x + t, x[:300] + t[-300:])

    p, v, s, main_ = fresh("cnstash")
    open(os.path.join(p, "base.txt"), "w").write("2\n")
    tool(s, p, "Bash", {"command": "git -c user.name=t -c user.email=t@t stash 2>/dev/null"})
    x = stop(s, p)
    tool(s, p, "Bash", {"command": "git stash show -p > lost.py"})
    y = stop(s, p)
    report("cn", "(stash) a file written from a stash is claimed, the stash is not", not blocked(x) and blocked(y) and "lost.py" in y, x[:200] + y[:200])

    p, v, s, main_ = fresh("cnraw")
    os.makedirs(os.path.join(v, "raw"), exist_ok=True)
    raw = os.path.join(v, "raw", "m.txt")
    open(raw, "w").write("42")
    for f in glob.glob(os.path.join(v, "**", "sources.md"), recursive=True):
        open(f, "a").write("\nraw/m.txt\n")
    tool(s, p, "Bash", {"command": jadd(v, "raw", "Fait=m.txt")})
    c0, o0 = close_(p)
    git(p, "add", "-A")
    git(p, "commit", "-qm", "memory")
    open(raw, "w").write("43")
    c1, o1 = sw("repair", "--project", p)
    kept = glob.glob(os.path.join(p, ".sealwiki", "raw-*-m.txt"))
    report("cn", "(raw file changed) repair brings the sealed one back and keeps the other", c0 == 0 and c1 == 0 and open(raw).read() == "42"
           and len(kept) == 1 and open(kept[0]).read() == "43", o0[-200:] + o1)
    c2, o2 = close_(p)
    report("cn", "(raw file changed) then the project closes", c2 == 0, o2[-300:])

    p, v, s, main_ = fresh("cnmerge")
    git(p, "checkout", "-qb", "feat")
    open(os.path.join(p, "base.txt"), "w").write("feat\n")
    open(os.path.join(p, "s.py"), "w").write("x")
    git(p, "add", "-A")
    git(p, "commit", "-qm", "feat")
    git(p, "checkout", "-q", main_)
    open(os.path.join(p, "base.txt"), "w").write("main\n")
    git(p, "commit", "-qam", "main")
    tool(s, p, "Bash", {"command": "git merge feat 2>&1 | tail -3"})
    tool(s, p, "Bash", {"command": jadd(v, "git merge feat", "Decision=git merge feat, conflict in base.txt")})
    x = stop(s, p)
    report("cn", "(merge with a conflict) the files it brings are not claimed", os.path.exists(os.path.join(p, "s.py")) and not blocked(x), x[:400])
    tool(s, p, "Bash", {"command": "git merge --abort; python3 -c \"open('gen.py','w').write('x')\""})
    x = stop(s, p)
    report("cn", "(merge) a file made by another command is still claimed", blocked(x) and "gen.py" in x, x[:300])

    p, v, s, main_ = fresh("cntitle")
    git(p, "checkout", "-qb", "side")
    tool(s, p, "Write", {"file_path": os.path.join(p, "b.py"), "content": "x"})
    tool(s, p, "Bash", {"command": jadd(v, "fix", "Fait=b.py")})
    git(p, "add", "-A")
    git(p, "commit", "-qm", "side")
    git(p, "checkout", "-q", main_)
    subprocess.run(jadd(v, "fix login", "Fait=other"), shell=True, cwd=p, env=ENV, capture_output=True)
    x = stop(s, p)
    report("cn", "(other branch) a note is found by its whole title", not blocked(x), x[:300])
    j = "python3 " + os.path.join(BIN, "journal_add.py")
    tool(s, p, "Write", {"file_path": os.path.join(p, "c.py"), "content": "x"})
    tool(s, p, "Bash", {"command": j + " --vault \\\n  " + v + " \\\n  --title \\\n  'c done' \\\n  --field \\\n  'Fait=c.py'"})
    x = stop(s, p)
    report("cn", "(line cut after --title) the note counts", not blocked(x), x[:300])
    tool(s, p, "Write", {"file_path": os.path.join(p, "d.py"), "content": "x"})
    tool(s, p, "Bash", {"command": j + " --vault " + v + " --title \"$(echo d.py)\" --field \"Fait=$(echo d.py done)\""})
    x = stop(s, p)
    report("cn", "(title made by a command) the note counts", not blocked(x), x[:300])

# co - 0.5.9: fourth round of the Sonnet testers, creation (2026-12-24)
if run("co"):
    ENV.pop("SEALWIKI_SNAP_LIMIT", None)
    known = os.path.join(ENV["SEALWIKI_HOME"], "projets.json")
    forget = lambda: os.path.exists(known) and os.remove(known)
    has = lambda d: os.path.isfile(os.path.join(d, "vault", "log.md"))
    text_of = lambda d: open(os.path.join(d, "vault", "log.md"), encoding="utf-8").read() if has(d) else ""
    for k, shelf in enumerate((os.path.join(HOME, "code"), os.path.join(HOME, "Documents", "GitHub"))):
        forget()
        for name in ("app", "blog"):
            os.makedirs(os.path.join(shelf, name))
            subprocess.run(["git", "init", "-q", os.path.join(shelf, name)], env=ENV)
        start("co1%d" % k, shelf)
        r = tool("co1%d" % k, shelf, "Write", {"file_path": os.path.join(shelf, "blog", "p.md"), "content": "x"})
        forget()
        r2 = tool("co1%d" % k, shelf, "Write", {"file_path": os.path.join(shelf, "app", "a.py"), "content": "x"})
        report("co", "(%s holds repositories app and blog) each one has its memory, the shelf none" % os.path.basename(shelf),
               r == r2 == "ok" and has(os.path.join(shelf, "blog")) and has(os.path.join(shelf, "app")) and not has(shelf), r + r2)

    source = os.path.join(BANC, "cosource")
    os.makedirs(source)
    subprocess.run("git init -q; echo a > a; git add a; git -c user.name=t -c user.email=t@t commit -qm a", shell=True, cwd=source, env=ENV)
    projects = os.path.join(HOME, "Projects")
    os.makedirs(projects, exist_ok=True)
    for k, place in enumerate((projects, HOME, os.path.join(HOME, "Documents"))):
        for j, (name, command) in enumerate((("sitem%d", "mkdir %s && echo hi > %s/a.py"), ("sitec%d", "git clone -q " + source + " %s && echo z > %s/z.txt"))):
            name = name % k
            sid, d = "co2%d%d" % (k, j), os.path.join(place, name)
            forget()
            start(sid, place)
            prompt(sid, place, "NOUVEAU%d%d fais le site" % (k, j))
            tool(sid, place, "Bash", {"command": command % (name, name)})
            made = os.path.exists(os.path.join(d, "a.py" if j == 0 else "z.txt"))
            report("co", "(%s, %s) the command works and the memory follows" % (os.path.basename(place), command.split()[0]), made and has(d) and not has(place), str(made) + str(has(d)))
    a, va = mkproj("coalpha")
    b, vb = mkproj("cobeta")
    start("co30", a)
    start("co31", projects)
    base = {"session_id": "co31", "cwd": projects, "transcript_path": "", "tool_name": "Bash", "tool_use_id": "co31a", "tool_input": {"command": "mkdir known && echo hi > known/a.py"}}
    x = fire("PreToolUse", dict(base, hook_event_name="PreToolUse"), projects)
    subprocess.run(base["tool_input"]["command"], shell=True, cwd=projects, env=ENV)
    y = fire("PostToolUse", dict(base, hook_event_name="PostToolUse", tool_response={"stdout": "", "exit": 0}), projects)
    r = tool("co31", projects, "Write", {"file_path": os.path.join(projects, "known", "b.py"), "content": "x"})
    report("co", "(projects already known) the command passes, the memory comes right after, the next write passes",
           '"deny"' not in x and "coalpha" in y and "known" in y and r == "ok" and has(os.path.join(projects, "known")), x[:200] + y[:400] + r)

    ready("co4", a, va)
    prompt("co4", a, "ajoute la page")
    tool("co4", a, "Write", {"file_path": os.path.join(b, "y.py"), "content": "x"})
    x = stop("co4", a)
    report("co", "(file of another project) the message names the memory of that project", blocked(x) and "--vault " + vb in x and "--vault " + va not in x, x[:500])
    tool("co4", a, "Write", {"file_path": os.path.join(a, "own.py"), "content": "x"})
    x = stop("co4", a)
    report("co", "(files of two projects) each one goes to its own memory", blocked(x) and "--vault " + va in x and "y.py belongs to another project: note it with --vault " + vb in x, x[:900])
    tool("co4", a, "Bash", {"command": jadd(vb, "page", "Decision=y.py")})
    tool("co4", a, "Bash", {"command": jadd(va, "own", "Decision=own.py")})
    x = stop("co4", a)
    report("co", "(files of two projects) then the turn ends", not blocked(x), x[:400])

    d = os.path.join(BANC, "conone")
    os.makedirs(d)
    open(os.path.join(d, ".memoire"), "w").write("none\n")
    start("co5", d)
    prompt("co5", d, "We decided to use SQLite.")
    x = stop("co5", d)
    report("co", "(none in .memoire) a decision is not asked for", not blocked(x), x[:300])
    start("co6", HOME)
    prompt("co6", HOME, "On a décidé de prendre SQLite.")
    x = stop("co6", HOME)
    report("co", "(at home) a decision goes to the personal memory", blocked(x) and os.path.join(HOME, "sealwiki-personal", "vault") in x and "<project vault>" not in x, x[:500])
    ready("co7", a, va)
    prompt("co7", a, "Decidimos usar SQLite para el proyecto.")
    x = stop("co7", a)
    report("co", "(Spanish) a decision is heard", blocked(x) and "SQLite" in x, x[:300])

# cp - 0.5.9: fifth round of the Sonnet testers, creation (2026-12-24)
if run("cp"):
    ENV.pop("SEALWIKI_SNAP_LIMIT", None)
    known = os.path.join(ENV["SEALWIKI_HOME"], "projets.json")
    forget = lambda: os.path.exists(known) and os.remove(known)
    has = lambda d: os.path.isfile(os.path.join(d, "vault", "log.md"))
    text_of = lambda d: open(os.path.join(d, "vault", "log.md"), encoding="utf-8").read() if has(d) else ""
    code = os.path.join(HOME, "code")
    os.makedirs(code)
    for name in ("app/main.py", "blog/i.html"):
        forget()
        start("cp1", code)
        tool("cp1", code, "Write", {"file_path": os.path.join(code, name), "content": "x"})
    report("cp", "(empty ~/code, project named app, then blog) one memory each", has(os.path.join(code, "app")) and has(os.path.join(code, "blog")) and not has(code), str(os.listdir(code)))

    a, va = mkproj("cpalpha")
    b, vb = mkproj("cpbeta")
    subprocess.run("git add -A; git -c user.name=t -c user.email=t@t commit -qm init", shell=True, cwd=b, env=ENV)
    for k, command in enumerate(("git -C ../cpbeta -c user.name=t -c user.email=t@t commit --allow-empty -qm 'beta work'", "cd ../cpbeta && git -c user.name=t -c user.email=t@t commit --allow-empty -qm 'beta more'")):
        sid = "cp2%d" % k
        ready(sid, a, va)
        prompt(sid, a, "commite beta")
        tool(sid, a, "Bash", {"command": command})
        x = stop(sid, a)
        tool(sid, a, "Bash", {"command": jadd(vb, "commit", "Decision=git commit " + ("beta work", "beta more")[k])})
        y = stop(sid, a)
        report("cp", "(commit in a neighbour, %s) asked for there, settled there" % command.split()[0], blocked(x) and "--vault " + vb in x and "--vault " + va not in x and not blocked(y), x[:500] + y[:300])
    ready("cp3", a, va)
    tool("cp3", a, "Bash", {"command": "git -c user.name=t -c user.email=t@t commit --allow-empty -qm 'alpha work'"})
    tool("cp3", a, "Bash", {"command": jadd(vb, "commit", "Decision=git commit alpha work")})
    x = stop("cp3", a)
    report("cp", "(own commit noted in a neighbour) still claimed, here", blocked(x) and "--vault " + va in x, x[:300])

    forget()
    projects = os.path.join(HOME, "Projects")
    os.makedirs(projects, exist_ok=True)
    mine = os.path.join(HOME, "sealwiki-personal", "vault")
    start("cp4", HOME)
    prompt("cp4", HOME, "On garde le medecin du lundi.")
    tool("cp4", HOME, "Write", {"file_path": os.path.join(projects, "site", "i.html"), "content": "x"})
    x = stop("cp4", HOME)
    report("cp", "(at home, a personal decision and a project file) each one to its memory", blocked(x) and "--vault " + os.path.join(projects, "site", "vault") in x
           and "goes to the personal memory: note it with --vault " + mine in x, x[:900])
    tool("cp4", HOME, "Bash", {"command": jadd(mine, "medecin", "Decision=medecin du lundi")})
    tool("cp4", HOME, "Bash", {"command": jadd(os.path.join(projects, "site", "vault"), "page", "Decision=i.html")})
    x = stop("cp4", HOME)
    report("cp", "(at home) then the turn ends", not blocked(x), x[:300])

    forget()
    start("cp5", HOME)
    tool("cp5", HOME, "Bash", {"command": "mkdir front back && echo a > front/a.js && echo b > back/b.py"})
    report("cp", "(two folders in one command) two memories", has(os.path.join(HOME, "front")) and has(os.path.join(HOME, "back")))
    forget()
    base = lambda name: {"session_id": "cp6", "cwd": projects, "transcript_path": "", "tool_name": "Bash", "tool_use_id": "cp6" + name, "tool_input": {"command": "mkdir %s && echo a > %s/a.js" % (name, name)}}
    start("cp6", projects)
    for name in ("one", "two"):
        fire("PreToolUse", dict(base(name), hook_event_name="PreToolUse"), projects)
    said = ""
    for name in ("one", "two"):
        subprocess.run(base(name)["tool_input"]["command"], shell=True, cwd=projects, env=ENV)
        said += fire("PostToolUse", dict(base(name), hook_event_name="PostToolUse", tool_response={"stdout": "", "exit": 0}), projects)
    report("cp", "(two sub-agents at once) a memory for the first, the question for the second", has(os.path.join(projects, "one")) and (has(os.path.join(projects, "two")) or "two" in said), said[:500])

    sys.path.insert(0, BIN)
    import r1_rules
    no = ["Todavía no hemos decidido nada.", "No sé cuándo lo decidimos.", "Explícame por qué decidimos usar React.", "Tell me what did we decide.", "Dis-moi si on garde l'ancien menu.",
          "Explain why we decided to use React.", "Attends avant qu'on garde ce menu.", "Tell me when exactly we decided to use React."]
    yes = ["Before lunch we decided to use Redis.", "I did the tests and we decided to use Vite.", "Decidimos usar SQLite.", "Ya hemos decidido usar SQLite.", "Avant midi, on a décidé de prendre Redis.", "Finalement on garde SQLite."]
    bad = [t for t in no if r1_rules.said_decision(t)] + [t for t in yes if not r1_rules.said_decision(t)]
    report("cp", "(decisions) questions and denials are silent, plain decisions are heard", not bad, str(bad))

# cq - 0.5.9: fifth round of the Sonnet testers, closing, two projects in one session (2026-12-24)
if run("cq"):
    ENV.pop("SEALWIKI_SNAP_LIMIT", None)
    genv = dict(ENV, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    git = lambda p_, *g: subprocess.run(["git", "-C", p_] + list(g), capture_output=True, text=True, env=genv)
    log_of = lambda v_: open(os.path.join(v_, "log.md"), encoding="utf-8").read()
    a, va = mkproj("cqalpha")
    b, vb = mkproj("cqbeta")
    for p in (a, b):
        open(os.path.join(p, "gen.sh"), "w").write("echo x > made.txt\n")
        git(p, "add", "-A")
        git(p, "commit", "-qm", "init")
    start("cq0", b)
    files = lambda d: "mkdir -p %s; for i in $(seq 25); do echo x > %s/f$i.js; done; " % (d, d)
    ready("cq1", a, va)
    tool("cq1", a, "Bash", {"command": "sh -c '" + files("web/dist") + files("api/dist") + "'"})
    tool("cq1", a, "Bash", {"command": jadd(va, "web", "Fait=built web/dist/")})
    x = stop("cq1", a)
    report("cq", "(web/dist and api/dist) naming one leaves the other", blocked(x) and "api/dist/ (25" in x and "web/dist" not in x, x[:400])
    tool("cq1", a, "Bash", {"command": jadd(va, "api", "Fait=built api/dist/")})
    x = stop("cq1", a)
    report("cq", "(web/dist and api/dist) naming both ends the turn", not blocked(x), x[:300])

    for k, (command, name) in enumerate((("cd ../cqbeta && sh gen.sh", "made.txt"), ("cd ../cqbeta && for i in 1 2; do echo x > g$i.txt; done", "g2.txt"),
                                         ("python3 -c \"import os; open(os.path.join('..', 'cqbeta', 'calc' + '.txt'), 'w').write('x')\"", "calc.txt"))):
        sid = "cq2%d" % k
        ready(sid, a, va)
        tool(sid, a, "Bash", {"command": command})
        x = stop(sid, a)
        tool(sid, a, "Bash", {"command": jadd(vb, "gen %d" % k, "Fait=made.txt g1.txt g2.txt calc.txt")})
        y = stop(sid, a)
        report("cq", "(script in another project, %d) claimed for that project, settled there" % k, blocked(x) and name in x and "cqbeta/vault" in x and "cqalpha/vault" not in x and not blocked(y), x[:500] + y[:300])
    ready("cq2r", a, va)
    tool("cq2r", a, "Bash", {"command": "cat ../cqbeta/gen.sh"})
    x = stop("cq2r", a)
    report("cq", "(another project only read) nothing is claimed", not blocked(x), x[:300])

    ready("cq3", a, va)
    for p in (a, b):
        tool("cq3", a, "Write", {"file_path": os.path.join(p, "config.json"), "content": "x"})
    tool("cq3", a, "Bash", {"command": jadd(va, "config", "Fait=config.json")})
    x = stop("cq3", a)
    report("cq", "(config.json in two projects) noted in one, still claimed for the other", blocked(x) and "config.json" in x and "cqbeta/vault" in x, x[:400])
    tool("cq3", a, "Bash", {"command": jadd(vb, "config", "Fait=config.json")})
    x = stop("cq3", a)
    report("cq", "(config.json in two projects) noted in both, the turn ends", not blocked(x), x[:300])

    ready("cq4", a, va)
    prompt("cq4", a, "fais les deux")
    tool("cq4", a, "Write", {"file_path": os.path.join(a, "own1.txt"), "content": "x"})
    tool("cq4", a, "Bash", {"command": "echo x > ../cqbeta/beta1.txt"})
    tool("cq4", a, "Bash", {"command": jadd(va, "other", "Fait=something")})
    x = stop("cq4", a)
    report("cq", "(automatic note) one per project, never mixed", not blocked(x) and "own1.txt" in log_of(va) and "beta1.txt" not in log_of(va) and "beta1.txt" in log_of(vb) and "own1.txt" not in log_of(vb),
           x[:300] + log_of(va)[-300:] + log_of(vb)[-300:])

    git(a, "add", "-A")
    git(a, "commit", "-qm", "all")
    main_ = git(a, "branch", "--show-current").stdout.strip()
    git(a, "checkout", "-qb", "side")
    open(os.path.join(a, "side.py"), "w").write("x")
    git(a, "add", "side.py")
    git(a, "commit", "-qm", "side")
    git(a, "checkout", "-q", main_)
    hook_ = os.path.join(a, ".git", "hooks", "post-merge")
    open(hook_, "w").write("#!/bin/sh\necho x > hookfile.txt\n")
    os.chmod(hook_, 0o755)
    ready("cq5", a, va)
    tool("cq5", a, "Bash", {"command": "git -c user.name=t -c user.email=t@t merge --no-ff side -m merged"})
    tool("cq5", a, "Bash", {"command": jadd(va, "merge", "Fait=git merge side, merged")})
    x = stop("cq5", a)
    report("cq", "(merge) the file a hook made is claimed, the merged ones are not", blocked(x) and "hookfile.txt" in x and "side.py" not in x, x[:400])
    tool("cq5", a, "Bash", {"command": jadd(va, "hook", "Fait=hookfile.txt")})

    ready("cq6", a, va)
    tool("cq6", a, "Bash", {"command": jadd(va, "wip", "Fait=start")})
    tool("cq6", a, "Write", {"file_path": os.path.join(a, "late.txt"), "content": "x"})
    tool("cq6", a, "Bash", {"command": jadd(va, "wip", "Fait=late.txt", when="2020-01-01 00:00")})
    x = stop("cq6", a)
    report("cq", "(a note that was refused) settles nothing", blocked(x) and "late.txt" in x, x[:300])

# cr - 0.5.9: sixth round of the Sonnet testers, creation (2026-12-24)
if run("cr"):
    ENV.pop("SEALWIKI_SNAP_LIMIT", None)
    a, va = mkproj("cralpha")
    b, vb = mkproj("crbeta")
    start("cr0", b)
    commit = lambda m: "git -c user.name=t -c user.email=t@t commit --allow-empty -qm " + m
    for k_, said in enumerate(("No, on garde SQLite.", "Quand même, on garde SQLite.", "No, we decided to use SQLite.", "No, decidimos usar SQLite.")):
        ready("cr1%d" % k_, a, va)
        prompt("cr1%d" % k_, a, said)
        x = stop("cr1%d" % k_, a)
        report("cr", "(%s) heard as a decision" % said, blocked(x) and "SQLite" in x, x[:300])
        tool("cr1%d" % k_, a, "Bash", {"command": jadd(va, "sqlite %d" % k_, "Decision=garde use usar SQLite")})
    for k_, said in enumerate(("Si tu veux, on garde SQLite.", "If possible we decided to use SQLite?", "No hemos decidido usar SQLite.")):
        ready("cr2%d" % k_, a, va)
        prompt("cr2%d" % k_, a, said)
        x = stop("cr2%d" % k_, a)
        report("cr", "(%s) not a decision" % said, not blocked(x), x[:300])

    ready("cr3", a, va)
    tool("cr3", a, "Bash", {"command": commit("wip")})
    tool("cr3", a, "Bash", {"command": "cd ../crbeta && " + commit("wip")})
    x = stop("cr3", a)
    report("cr", "(same message in two projects) both memories are named", blocked(x) and "cralpha/vault" in x and "crbeta/vault" in x, x[:900])
    tool("cr3", a, "Bash", {"command": jadd(va, "wip a", "Fait=git commit wip")})
    x = stop("cr3", a)
    report("cr", "(same message in two projects) the note of one leaves the other", blocked(x) and "crbeta/vault" in x and "cralpha/vault" not in x, x[:900])
    tool("cr3", a, "Bash", {"command": jadd(vb, "wip b", "Fait=git commit wip")})
    x = stop("cr3", a)
    report("cr", "(same message in two projects) noted in both, the turn ends", not blocked(x), x[:500])

    ready("cr5", a, va)
    prompt("cr5", a, "commite les deux")
    tool("cr5", a, "Bash", {"command": commit("alpha-login")})
    tool("cr5", a, "Bash", {"command": "cd ../crbeta && " + commit("beta-invoice")})
    tool("cr5", a, "Bash", {"command": jadd(va, "login", "Fait=git commit alpha-login done")})
    x = stop("cr5", a)
    report("cr", "(two commits, one noted) the other is claimed or written in its own memory",
           "beta-invoice" in open(os.path.join(vb, "log.md")).read() or blocked(x) and "crbeta/vault" in x, x[:500])

    ready("cr6", a, va)
    tool("cr6", a, "Bash", {"command": "sh -c 'mkdir -p web/dist api/dist; for i in $(seq 25); do echo x > web/dist/f$i.js; done; for i in 1 2 3; do echo x > api/dist/f$i.js; done'"})
    tool("cr6", a, "Bash", {"command": jadd(va, "api built", "Fait=built api/dist/: api/dist/f1.js api/dist/f2.js api/dist/f3.js")})
    x = stop("cr6", a)
    report("cr", "(a small api/dist noted) the big web/dist is still claimed", blocked(x) and "web/dist" in x, x[:400])
    tool("cr6", a, "Bash", {"command": jadd(va, "web built", "Fait=built web/dist/")})
    x = stop("cr6", a)
    report("cr", "(web/dist noted too) the turn ends", not blocked(x), x[:400])

    dev = os.path.join(HOME, "dev")
    for name in ("un", "deux"):
        os.makedirs(os.path.join(dev, name))
        subprocess.run(["git", "init", "-q", os.path.join(dev, name)], env=ENV)
    open(os.path.join(dev, "README.md"), "w").write("x")
    for name in ("un", "deux"):
        if os.path.exists(os.path.join(ENV["SEALWIKI_HOME"], "projets.json")):
            os.remove(os.path.join(ENV["SEALWIKI_HOME"], "projets.json"))
        start("cr4", dev)
        tool("cr4", dev, "Write", {"file_path": os.path.join(dev, name, "x.py"), "content": "x"})
    report("cr", "(~/dev, a README and two repositories) one memory each", all(os.path.isfile(os.path.join(dev, n, "vault", "log.md")) for n in ("un", "deux"))
           and not os.path.exists(os.path.join(dev, "vault")), str(os.listdir(dev)))

    sys.path.insert(0, BIN)
    import snap_writes
    report("cr", "(a plain word) is not a neighbour project", not snap_writes._path_named("app", "npm run app build") and snap_writes._path_named("app", "sh ../app/x.sh"))

# cs - 0.5.9: what the real sessions and the seventh round showed (2026-12-24)
if run("cs"):
    ENV.pop("SEALWIKI_SNAP_LIMIT", None)
    a, va = mkproj("cs moving house")
    ready("cs1", a, va)
    prompt("cs1", a, "mets le budget a jour")
    tool("cs1", a, "Bash", {"command": "echo camion,530 > budget.csv && " + jadd("'" + va + "'", "mover", "Decision=truck 530 EUR")})
    tool("cs1", a, "Bash", {"command": "perl -pi -e 's/^updated.*/updated: today/' vault/overview.md && cat vault/overview.md"})
    x = stop("cs1", a)
    report("cs", "(overview updated after the note) the file is written in automatically, no block", not blocked(x) and "budget.csv" in open(os.path.join(va, "log.md")).read(), x[:500])
    ready("cs2", a, va)
    tool("cs2", a, "Bash", {"command": "echo x > plan.txt"})
    x = stop("cs2", a)
    report("cs", "(a folder with spaces) the command given can be run as it is", blocked(x) and "moving house/vault' --title" in x, x[:500])
    tool("cs2", a, "Bash", {"command": jadd("'" + va + "'", "plan", "Fait=plan.txt")})

    b, vb = mkproj("csbeta")
    start("cs3", b)
    c, vc = mkproj("csalpha")
    ready("cs3", c, vc)
    tool("cs3", c, "Write", {"file_path": os.path.join(b, "index.html"), "content": "x"})
    tool("cs3", c, "Bash", {"command": jadd(vc, "page", "Fait=index.html written")})
    x = stop("cs3", c)
    report("cs", "(a file of the neighbour noted here) is asked for there", blocked(x) and "csbeta/vault" in x, x[:500])
    tool("cs3", c, "Bash", {"command": jadd(vb, "page", "Fait=index.html written")})
    x = stop("cs3", c)
    report("cs", "(then noted there) the turn ends", not blocked(x), x[:500])

    notes = os.path.join(HOME, "Notes")
    pair = []
    for name in ("Alpha", "Beta"):
        p_, v_ = mkproj("csout" + name)
        os.makedirs(notes, exist_ok=True)
        shutil.move(v_, os.path.join(notes, name))
        open(os.path.join(p_, ".memoire"), "w").write(os.path.join(notes, name) + "\n")
        subprocess.run("git add -A; git -c user.name=t -c user.email=t@t commit -qm init", shell=True, cwd=p_, env=ENV)
        pair.append((p_, os.path.join(notes, name)))
    (p1, v1), (p2, v2) = pair
    start("cs4", p1)
    tool("cs4", p1, "Read", {"file_path": os.path.join(v1, "overview.md")})
    tool("cs4", p1, "Bash", {"command": "git -C " + p2 + " -c user.name=t -c user.email=t@t commit --allow-empty -qm invoice"})
    tool("cs4", p1, "Bash", {"command": jadd(v1, "commit", "Fait=git commit invoice")})
    x = stop("cs4", p1)
    report("cs", "(memories side by side in one notes folder) the neighbour's commit is asked for there", blocked(x) and "Notes/Beta" in x, x[:500])

    for shelf_, inside_, made_ in (("code", ("meteo", "app"), "jeu"), ("Documentos", (), "tienda")):
        if os.path.exists(os.path.join(ENV["SEALWIKI_HOME"], "projets.json")):
            os.remove(os.path.join(ENV["SEALWIKI_HOME"], "projets.json"))
        d_ = os.path.join(HOME, shelf_)
        for n_ in inside_:
            os.makedirs(os.path.join(d_, n_), exist_ok=True)
        os.makedirs(d_, exist_ok=True)
        start("cs5", d_)
        tool("cs5", d_, "Write", {"file_path": os.path.join(d_, made_, "main.py"), "content": "x"})
        report("cs", "(~/%s) the new project has its own memory" % shelf_, os.path.isfile(os.path.join(d_, made_, "vault", "log.md")) and not os.path.exists(os.path.join(d_, "vault")), str(os.listdir(d_)))

    sys.path.insert(0, BIN)
    import r1_rules
    no = ["ajoute un bouton Je valide", "the button says from now on", "Can you check that we go with https everywhere", "Au cas où on garde l'ancien, dis-le.", "Once we decide I'll tell you",
          "Todavía no hemos decidido nada.", "Dis-moi si on garde l'ancien menu.", "Explain why we decided to use React."]
    yes = ["Así que decidimos usar SQLite.", "Je confirme que je valide la maquette.", "Parce que c'est plus simple, on garde SQLite.", "Quand même on garde SQLite.", "No we go with Vercel.",
           "Je préfère finalement SQLite.", "C'est validé pour SQLite.", "Let's keep SQLite.", "We will use SQLite.", "Vamos con SQLite.", "Nos quedamos con SQLite."]
    bad = [t for t in no if r1_rules.said_decision(t)] + [t for t in yes if not r1_rules.said_decision(t)]
    report("cs", "(ordinary sentences) decisions heard, the rest left alone", not bad, str(bad))
    where = [r1_rules.command_repo(t, "/w/a") for t in ("(cd ../p0 && sh gen.sh)", "cd ../mon\\ projet && sh g.sh", "for i in 1; do cd ../p1; sh g.sh; done")]
    report("cs", "(cd in brackets, in a loop, with an escaped space) the folder is read", where == ["/w/p0", "/w/mon projet", "/w/p1"], str(where))

    many = lambda *folders: "sh -c '" + "".join("mkdir -p %s; for i in $(seq 25); do echo x > %s/f$i.js; done; " % (f_, f_) for f_ in folders) + "'"
    ready("cs6", c, vc)
    tool("cs6", c, "Bash", {"command": many("dist", "web/dist")})
    x = stop("cs6", c)
    report("cs", "(dist and web/dist) both are asked for", blocked(x) and "web/dist/ (25" in x and " dist/ (25" in x, x[:500])
    tool("cs6", c, "Bash", {"command": jadd(vc, "web", "Fait=web/dist/")})
    x = stop("cs6", c)
    report("cs", "(dist and web/dist) web/dist/ alone leaves dist", blocked(x) and "web/dist" not in x and " dist/ (25" in x, x[:500])
    tool("cs6", c, "Bash", {"command": jadd(vc, "root", "Fait=dist/")})
    x = stop("cs6", c)
    report("cs", "(dist and web/dist) named as shown, the turn ends", not blocked(x), x[:500])

    ready("cs7", c, vc)
    tool("cs7", c, "Bash", {"command": many("out") + "; cd ../csbeta && " + many("out")})
    x = stop("cs7", c)
    report("cs", "(out/ in two projects) both memories are named", blocked(x) and "csalpha/vault" in x and "csbeta/vault" in x, x[:900])
    tool("cs7", c, "Bash", {"command": jadd(vc, "out a", "Fait=out/")})
    x = stop("cs7", c)
    report("cs", "(out/ in two projects) noted in one, asked for in the other", blocked(x) and "csalpha/vault" not in x and "csbeta/vault" in x, x[:900])
    tool("cs7", c, "Bash", {"command": jadd(vb, "out b", "Fait=out/")})
    x = stop("cs7", c)
    report("cs", "(out/ in two projects) noted in both, the turn ends", not blocked(x), x[:500])

    ready("cs8", c, vc)
    for n_ in ("one.py", "two.py"):
        tool("cs8", c, "Write", {"file_path": os.path.join(c, n_), "content": "x"})
    tool("cs8", c, "Bash", {"command": jadd(vc, "one", "Fait=one.py") + "; " + jadd(vc, "two", "Fait=two.py", when="2001-01-01 00:00")})
    x = stop("cs8", c)
    report("cs", "(two notes in one call, one refused) its file is still claimed", blocked(x) and "two.py" in x, x[:500])

# ct - 0.5.9: eighth round of the Sonnet testers (2026-12-24)
if run("ct"):
    ENV.pop("SEALWIKI_SNAP_LIMIT", None)
    genv = dict(ENV, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    sh = lambda where_, cmd_: subprocess.run(cmd_, shell=True, cwd=where_, env=genv, capture_output=True, text=True)
    a, va = mkproj("ctalpha")
    b, vb = mkproj("ctbeta")
    a, va, b, vb = map(os.path.realpath, (a, va, b, vb))  # one spelling of a path, as in a real folder
    for p_ in (a, b):
        sh(p_, "git add -A; git commit -qm init")
    start("ct0", b)

    ready("ct1", a, va)
    tool("ct1", a, "Write", {"file_path": os.path.join(a, "src", "payment.py"), "content": "x"})
    tool("ct1", a, "Bash", {"command": "sh -c 'for i in $(seq 22); do echo x > src/f$i.py; done; for f in src/*.py; do echo y >> $f; done'"})
    tool("ct1", a, "Bash", {"command": jadd(va, "format", "Fait=formatter on src/")})
    x = stop("ct1", a)
    report("ct", "(a file written by hand, then reformatted) still named itself", blocked(x) and "payment.py" in x, x[:400])
    tool("ct1", a, "Bash", {"command": jadd(va, "pay", "Fait=payment.py")})

    ready("ct2", a, va)
    tool("ct2", a, "Bash", {"command": "cd ../ctbeta && echo x > c.txt && git add c.txt && git -c user.name=t -c user.email=t@t commit -qm invoice"})
    x = subprocess.run([sys.executable, os.path.join(BIN, "sealwiki.py"), "close", "--check", "--project", a, "--session", "ct2"], env=ENV, capture_output=True, text=True)
    report("ct", "(closing) says which memory the work of another project goes to", x.returncode and "ctbeta/vault" in x.stdout, x.stdout[:500])
    tool("ct2", a, "Bash", {"command": "cd ../ctbeta && " + jadd("vault", "invoice", "Fait=c.txt, git commit invoice")})
    x = stop("ct2", a)
    report("ct", "(--vault vault after cd) the note counts", not blocked(x), x[:500])

    os.makedirs(os.path.join(a, "front", "src"), exist_ok=True)
    ready("ct3", os.path.join(a, "front", "src"), va)
    tool("ct3", os.path.join(a, "front", "src"), "Write", {"file_path": os.path.join(a, "front", "src", "x.py"), "content": "x"})
    tool("ct3", os.path.join(a, "front", "src"), "Bash", {"command": "cd .. && cd .. && " + jadd("vault", "x", "Fait=x.py")})
    x = stop("ct3", os.path.join(a, "front", "src"))
    report("ct", "(from a sub-folder, two cd) the note counts", not blocked(x), x[:500])

    ready("ct4", a, va)
    tool("ct4", a, "Bash", {"command": "echo x > word.txt && echo 'handle REFUSED state' && " + jadd(va, "word", "Fait=word.txt") + " > /dev/null"})
    x = stop("ct4", a)
    report("ct", "(the word REFUSED in an answer) is not a refusal", not blocked(x), x[:400])

    for name_, remote_ in (("web", False), ("clone", True)):
        sh(a, "git init -q " + name_ + (" && git -C clone remote add origin https://example.com/x.git" if remote_ else ""))
        ready("ct5" + name_, a, va)
        tool("ct5" + name_, a, "Write", {"file_path": os.path.join(a, name_, "app.js"), "content": "x"})
        x = stop("ct5" + name_, a)
        report("ct", "(git init in a sub-folder, %s) %s" % (name_, "somebody else's: left alone" if remote_ else "a part of the project: claimed"),
               blocked(x) == (not remote_) and os.path.exists(os.path.join(a, name_, ".memoire")) == (not remote_)
               and ".memoire" not in sh(os.path.join(a, name_), "git status --porcelain").stdout, x[:400])
    tool("ct5web", a, "Bash", {"command": jadd(va, "web", "Fait=app.js")})
    x = stop("ct5web", a)
    report("ct", "(git init in a sub-folder) noted in the project, the turn ends", not blocked(x), x[:400])

# cu - 0.5.9: last check, what the corrections of the eighth round broke (2026-12-24)
if run("cu"):
    ENV.pop("SEALWIKI_SNAP_LIMIT", None)
    a, va = map(os.path.realpath, mkproj("cualpha"))
    b, vb = map(os.path.realpath, mkproj("cubeta"))
    start("cu0", b)
    for d_ in ("web", "src"):
        os.makedirs(os.path.join(a, d_))
    for k_, before_ in enumerate(("(cd web && ls) && ", "cd src && ls && cd - && ", 'cd "$(git rev-parse --show-toplevel)" && ', 'cd "$PWD" && ', "cat <<'X' > /dev/null\ncd web\nX\n")):
        sid = "cu1%d" % k_
        ready(sid, a, va)
        tool(sid, a, "Write", {"file_path": os.path.join(a, "x%d.py" % k_), "content": "x"})
        tool(sid, a, "Bash", {"command": before_ + jadd("vault", "x%d" % k_, "Fait=x%d.py" % k_)})
        x = stop(sid, a)
        report("cu", "(--vault vault after %r) the note counts" % before_, not blocked(x), x[:400])

    ready("cu2", a, va)
    for p_, n_ in ((a, "mine.py"), (b, "theirs.py")):
        tool("cu2", a, "Write", {"file_path": os.path.join(p_, n_), "content": "x"})
    x = subprocess.run([sys.executable, os.path.join(BIN, "sealwiki.py"), "close", "--check", "--project", a, "--session", "cu2"], env=ENV, capture_output=True, text=True).stdout
    mine_ = [l for l in x.splitlines() if "mine.py" in l]
    theirs_ = [l for l in x.splitlines() if "theirs.py" in l]
    report("cu", "(closing) one line per memory, with its own files", len(mine_) == len(theirs_) == 1 and mine_ != theirs_ and "--vault" not in mine_[0] and "cubeta/vault" in theirs_[0], x[:500])

    sub_ = os.path.join(a, "sub")
    subprocess.run(["git", "init", "-q", sub_], env=ENV)
    ready("cu3", a, va)
    tool("cu3", a, "Write", {"file_path": os.path.join(sub_, "README.md"), "content": "x"})
    joined_ = os.path.isfile(os.path.join(sub_, ".memoire"))
    x = subprocess.run([sys.executable, os.path.join(BIN, "sealwiki.py"), "init", "--project", sub_, "--name", "sub"], env=ENV, capture_output=True, text=True)
    report("cu", "(a repository joined to its project) init makes it a project of its own", joined_ and x.returncode == 0 and os.path.isfile(os.path.join(sub_, "vault", "log.md")), (x.stdout + x.stderr)[-400:])

# cv - 0.5.9: other projects are known: a new folder gets its own memory without a question, and can
# be attached to one of them later without losing or blocking anything (2026-12-24)
if run("cv"):
    a, va = map(os.path.realpath, mkproj("cvalpha"))
    start("cv0", a)
    log_of = lambda v_: open(os.path.join(v_, "log.md"), encoding="utf-8").read()
    where = lambda p_: subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, %r); import vault_locate; print(vault_locate.resolve(%r)[1])" % (BIN, p_)], capture_output=True, text=True, env=ENV).stdout.strip()
    d = os.path.realpath(BANC) + "/cvsite"
    vd = os.path.join(d, "vault")
    subprocess.run("git init -q %s; cd %s; git config user.name t; git config user.email t@t" % (d, d), shell=True, env=ENV)
    s_ = start("cv1", d)
    report("cv", "(start-up) no question, one line says how to attach", "attach it to" in s_ and "ask no question" in s_ and "- cvalpha : " in s_ and "existing project" not in s_, s_[:600])
    prompt("cv1", d, "SITEMOT fais la page et commite")
    r = tool("cv1", d, "Bash", {"command": "echo x > index.html && git add index.html && git commit -qm page"})
    report("cv", "(first write, by a command) done at once, in its own memory", r == "ok" and os.path.exists(os.path.join(d, "index.html")) and where(d) == vd, r + where(d))
    s_ = stop("cv1", d)
    report("cv", "(end of turn) the entry is asked for in this memory, not in the other one", blocked(s_) and vd in s_ and va not in s_, s_[:400])
    tool("cv1", d, "Bash", {"command": jadd(vd, "page", "Decision=index.html, commit page")})
    s_ = stop("cv1", d)
    report("cv", "(end of turn) once noted, it ends", not blocked(s_), s_[:400])

    prompt("cv1", d, "RATTACHEMOT rattache-le a cvalpha")
    sw_ = "python3 " + os.path.join(BIN, "sealwiki.py") + " attach --project '" + d + "' --to "
    was = log_of(va)
    r = subprocess.run(sw_ + "nowhere", shell=True, env=ENV, capture_output=True, text=True)
    report("cv", "(attach, unknown name) refused, the known projects are listed, nothing changes", r.returncode == 2 and "cvalpha" in r.stdout and where(d) == vd and log_of(va) == was, r.stdout[:300])
    r = tool("cv1", d, "Bash", {"command": sw_ + "CVAlpha"})
    x = log_of(va)
    report("cv", "(attached later, by its name) the chosen memory wins and holds what was noted here", r == "ok" and where(d) == va and "index.html, commit page" in x, r + where(d) + x[-600:])
    x = subprocess.run(["git", "-C", d, "status", "--porcelain"], env=ENV, capture_output=True, text=True).stdout
    report("cv", "(attached later) the link never goes into git, the old memory stays", ".memoire" not in x and os.path.isfile(os.path.join(vd, "log.md")), x)
    s_ = stop("cv1", d)
    report("cv", "(attached later) the turn ends without another note", not blocked(s_), s_[:500])
    x = subprocess.run([sys.executable, os.path.join(BIN, "sealwiki.py"), "check", "--project", a], env=ENV, capture_output=True, text=True)
    report("cv", "(attached later) the chosen journal is still sealed", x.returncode == 0, x.stdout)
    n0 = log_of(va).count("\n## [")
    subprocess.run(sw_ + "cvalpha", shell=True, env=ENV, capture_output=True)
    report("cv", "(attached twice) nothing more is written", log_of(va).count("\n## [") == n0)
    plain = os.path.realpath(BANC) + "/cv sans git"
    os.makedirs(plain)
    start("cv3", plain)
    r = tool("cv3", plain, "Bash", {"command": sw_.replace(d, plain) + "'" + a + "'"})
    report("cv", "(asked first, no git, a path) attached, no second memory made", r == "ok" and where(plain) == va and not os.path.exists(os.path.join(plain, "vault")), r + where(plain))
    fire("SessionEnd", {"session_id": "cv1", "cwd": d, "hook_event_name": "SessionEnd", "reason": "clear", "transcript_path": ""}, d)
    both = log_of(va) + log_of(vd)
    report("cv", "(attached later) every request is kept", "SITEMOT" in both and "RATTACHEMOT" in log_of(va), both[-500:])
    s_ = start("cv2", d)
    report("cv", "(next session) opens with the chosen memory", "cvsite" in s_ and "index.html" in s_ and "ask no question" not in s_, s_[:400])
    tool("cv2", d, "Read", {"file_path": os.path.join(va, "overview.md")})
    r = tool("cv2", d, "Write", {"file_path": os.path.join(d, "b.html"), "content": "x"})
    s_ = stop("cv2", d)
    report("cv", "(next session) work is asked for in the chosen memory", r == "ok" and blocked(s_) and vd not in s_, r + s_[:400])

# cw - 0.5.9: what a fresh independent audit proved (2026-12-24): notes and requests never lost, close never stuck
if run("cw"):
    import shlex
    ENV.pop("SEALWIKI_SNAP_LIMIT", None)
    log_of = lambda v_: open(os.path.join(v_, "log.md"), encoding="utf-8").read()
    genv = dict(ENV, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    sh = lambda p_, c_, **e_: subprocess.run(c_, shell=True, cwd=p_, env=dict(genv, **e_), capture_output=True, text=True)
    sw = lambda *a_: subprocess.run([sys.executable, os.path.join(BIN, "sealwiki.py")] + list(a_), env=genv, capture_output=True, text=True)
    closing = lambda p_: "python3 " + os.path.join(BIN, "sealwiki.py") + " close --seal --project '" + p_ + "' && git -C '" + p_ + "' add vault && git -C '" + p_ + "' commit -qm 'Project memory: session closed' -- vault"

    def gitproj(name):
        p_, v_ = map(os.path.realpath, mkproj(name))
        sh(p_, "git init -q -b main . 2>/dev/null; git config user.name t; git config user.email t@t; echo a > a.py; git add -A; git commit -qm init")
        return p_, v_

    # an unknown commit hash never blocks a close
    p, v = gitproj("cwhash")
    ready("cw1", p, v)
    subprocess.run([sys.executable, os.path.join(BIN, "journal_add.py"), "--vault", v, "--title", "note", "--field", "Decision=git commit a.py `abc1234f`, branche feat"], env=ENV, capture_output=True)
    c = sw("close", "--seal", "--project", p, "--session", "none")
    report("cw", "(unknown commit hash in the journal) the close is not refused for ever", c.returncode == 0, c.stdout[-300:] + c.stderr[-200:])

    # a clock that goes back
    p, v = gitproj("cwclock")
    sh(p, jadd(v, "east", "Decision=ecrite a l'est"), TZ="UTC-9")
    r = sh(p, jadd(v, "west", "Decision=ecrite a l'ouest"), TZ="UTC+5")
    report("cw", "(clock moved back) the note is accepted, the journal stays sealed", r.returncode == 0 and "west" in log_of(v) and sw("check", "--project", p).returncode == 0, r.stdout + r.stderr)
    keep_tz = ENV.get("TZ")
    ENV["TZ"] = "UTC-9"
    ready("cw2", p, v)
    tool("cw2", p, "Write", {"file_path": os.path.join(p, "fly.py"), "content": "x"})
    ENV["TZ"] = "UTC+5"
    tool("cw2", p, "Bash", {"command": jadd(v, "fly", "Decision=fly.py")})
    x = stop("cw2", p)
    report("cw", "(flight west) a note after the flight settles the work before it", not blocked(x), x[:300])
    if keep_tz is None:
        ENV.pop("TZ")
    else:
        ENV["TZ"] = keep_tz

    # notes git throws away
    for k_, order in enumerate(("git reset -q --hard", "git checkout -q -- .", "git restore .", "git add -A && git commit -qm all && git revert --no-edit HEAD", "git stash -q -u && git stash drop -q")):
        p, v = gitproj("cwlose%d" % k_)
        ready("cw3%d" % k_, p, v)
        sh(p, jadd(v, "nom", "Decision=on garde Zanzibar"))
        sh(p, order)
        lost_ = "Zanzibar" not in log_of(v)
        stop("cw3%d" % k_, p)
        t = log_of(v)
        report("cw", "(%s) the note comes back at the end of the turn, once" % order, lost_ and t.count("on garde Zanzibar") == 1 and sw("check", "--project", p).returncode == 0, str(lost_) + t[-300:])
    p, v = gitproj("cwbranch")
    ready("cw4", p, v)
    sh(p, "git checkout -q -b hot")
    sh(p, jadd(v, "hot", "Decision=branche chaude"))
    sh(p, "git add -A; git commit -qm hot; git checkout -q main")
    stop("cw4", p)
    report("cw", "(another branch holds the note) nothing is copied, nothing to commit", "branche chaude" not in log_of(v) and not sh(p, "git status --porcelain vault").stdout, log_of(v)[-200:])
    sh(p, "git merge -q hot")
    report("cw", "(merged) the note is there once", log_of(v).count("branche chaude") == 1)
    sh(p, jadd(v, "avant stash", "Decision=note mise de cote"))
    sh(p, "git stash -q")
    stop("cw4", p)
    x = start("cw4b", p)
    report("cw", "(stash) the next session is told where the note sleeps", "avant stash" in x and "stash pop" in x, x[-300:])
    r = sh(p, "git stash pop")
    report("cw", "(stash then pop) the pop works and the note is there once", r.returncode == 0 and log_of(v).count("note mise de cote") == 1, r.stdout + r.stderr)
    sh(p, "git add -A; git commit -qm x; git checkout -q -b bad main~1")
    sh(p, jadd(v, "bad", "Decision=autre note") + " && git commit -qam bad; git merge -q main")
    before_ = log_of(v)
    stop("cw4", p)
    report("cw", "(merge conflict on the journal) nothing is touched", log_of(v) == before_ and "<<<<<<<" in before_, before_[-300:])

    # what the user answers to a question of the assistant
    p, v = gitproj("cwask")
    ready("cw5", p, v)
    prompt("cw5", p, "Prepare la base")
    q_ = [{"question": "Quelle base ?", "header": "Base", "options": [{"label": "PostgreSQL", "description": "x" * 5000}]}]
    base = {"session_id": "cw5", "cwd": p, "transcript_path": "", "tool_name": "AskUserQuestion", "tool_use_id": "cwq", "tool_input": {"questions": q_}}
    fire("PreToolUse", dict(base, hook_event_name="PreToolUse"), p)
    fire("PostToolUse", dict(base, hook_event_name="PostToolUse", tool_response={"questions": q_, "answers": {"Quelle base ?": "On garde MariaDB, definitivement"}}), p)
    x = stop("cw5", p)
    report("cw", "(answer to a question) a decision answered is asked for like a decision said", blocked(x) and "MariaDB" in x, x[:300])
    fire("SessionEnd", {"session_id": "cw5", "cwd": p, "hook_event_name": "SessionEnd", "reason": "clear", "transcript_path": ""}, p)
    report("cw", "(answer to a question) it is kept, with its question", "MariaDB" in log_of(v) and "Quelle base ?" in log_of(v), log_of(v)[-300:])

    # odd characters
    for k_, text in enumerate(("mail\x00Zanzibar", "Caveat: Zanzibar pays in yen", "Stop hook feedback me gene, Zanzibar", "Zanzibar \ud83d", "mail\r\nZanzibar\rfin", "## [2026-01-01 00:00] Zanzibar\n<!-- chain prev=1 -->")):
        p, v = gitproj("cwchars%d" % k_)
        ready("cw6%d" % k_, p, v)
        prompt("cw6%d" % k_, p, "PREMIERE demande")
        prompt("cw6%d" % k_, p, text)
        fire("SessionEnd", {"session_id": "cw6%d" % k_, "cwd": p, "hook_event_name": "SessionEnd", "reason": "clear", "transcript_path": ""}, p)
        report("cw", "(request %r) kept, with the others" % text, "Zanzibar" in log_of(v) and "PREMIERE" in log_of(v) and sw("check", "--project", p).returncode == 0, log_of(v)[-300:])
    r = subprocess.run([sys.executable, os.path.join(BIN, "journal_add.py"), "--vault", v, "--title", "crlf", "--field", "Decision=un\r\ndeux\rtrois"], env=ENV, capture_output=True, text=True)
    report("cw", "(note with Windows line ends) written, the journal stays sealed", r.returncode == 0 and sw("check", "--project", p).returncode == 0, r.stdout)
    os.makedirs(os.path.join(v, "05-reference"), exist_ok=True)
    open(os.path.join(v, "05-reference", "log.md"), "w").write("mine\n")
    r = sh(p, jadd(v, "deux", "Decision=x"))
    report("cw", "(another log.md in a sub-folder) the note goes to the journal", r.returncode == 0, r.stdout + r.stderr)

    # a crash, then a restart at once; a talk in a new folder
    p, v = gitproj("cwcrash")
    ready("cw7", p, v)
    prompt("cw7", p, "Livrer le 14 mars, budget ZANZ4200")
    x = start("cw8", p)
    report("cw", "(restart right after a crash) what was just said is shown", "ZANZ4200" in x, x[-300:])
    d = os.path.realpath(BANC) + "/cwtalk"
    os.makedirs(d)
    start("cw9", d)
    prompt("cw9", d, "Un site pour la boulangerie KOALA7")
    stop("cw9", d)
    fire("SessionEnd", {"session_id": "cw9", "cwd": d, "hook_event_name": "SessionEnd", "reason": "clear", "transcript_path": ""}, d)
    x = start("cw10", d)
    report("cw", "(talk only, new folder) the next session knows it", "KOALA7" in x, x[-300:])
    report("cw", "(talk only) nothing of it is shown in another folder", "KOALA7" not in start("cw11", p))

    # two windows of one project
    p, v = gitproj("cwwin")
    ready("cwA", p, v); ready("cwB", p, v)
    tool("cwA", p, "Write", {"file_path": os.path.join(p, "one.py"), "content": "x"})
    tool("cwB", p, "Write", {"file_path": os.path.join(p, "two.py"), "content": "x"})
    tool("cwA", p, "Bash", {"command": jadd(v, "one", "Decision=one.py")})
    n0 = log_of(v).count("Manifeste:")
    tool("cwA", p, "Bash", {"command": closing(p)})
    report("cw", "(two windows) one closes while the other works", log_of(v).count("Manifeste:") == n0 + 1, log_of(v)[-300:])
    x = stop("cwB", p)
    c = sw("close", "--check", "--project", p)
    report("cw", "(two windows) what the other owes is still asked for", blocked(x) and "two.py" in x and c.returncode == 1 and "two.py" in c.stdout, x[:200] + c.stdout[-300:])
    tool("cwB", p, "Bash", {"command": closing(p)})
    report("cw", "(two windows) the other cannot close without its own note", log_of(v).count("Manifeste:") == n0 + 1)
    tool("cwB", p, "Bash", {"command": jadd(v, "two", "Decision=two.py")})
    tool("cwB", p, "Write", {"file_path": os.path.join(v, "overview.md"), "content": "# cwwin\none.py, two.py\n"})
    tool("cwB", p, "Bash", {"command": closing(p)})
    report("cw", "(two windows) then it closes", log_of(v).count("Manifeste:") == n0 + 2, log_of(v)[-300:])

    # the state folder cannot be written: the user's work goes on
    p, v = gitproj("cwro")
    ro = os.path.join(BANC, "cwro-home")
    os.makedirs(ro)
    os.chmod(ro, 0o500)
    keep_ = ENV["SEALWIKI_HOME"]
    ENV["SEALWIKI_HOME"] = ro
    start("cw12", p)
    r = tool("cw12", p, "Write", {"file_path": os.path.join(p, "ro.py"), "content": "x"})
    ENV["SEALWIKI_HOME"] = keep_
    os.chmod(ro, 0o700)
    report("cw", "(state folder not writable) the user's file is written all the same", r == "ok", r)

# cx - 0.5.9: what the counter-check of the previous corrections proved (2026-12-24)
if run("cx"):
    log_of = lambda v_: open(os.path.join(v_, "log.md"), encoding="utf-8").read()
    genv = dict(ENV, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    sh = lambda p_, c_, **e_: subprocess.run(c_, shell=True, cwd=p_, env=dict(genv, **e_), capture_output=True, text=True)
    sw = lambda *a_: subprocess.run([sys.executable, os.path.join(BIN, "sealwiki.py")] + list(a_), env=genv, capture_output=True, text=True)
    n_ = lambda v_, w_: log_of(v_).count("] " + w_ + "\n")

    def gitproj(name):
        p_, v_ = map(os.path.realpath, mkproj(name))
        sh(p_, "git init -q -b main . 2>/dev/null; git config user.name t; git config user.email t@t; echo a > a.py; git add -A; git commit -qm init")
        return p_, v_

    sys.path.insert(0, BIN)
    import chain_rules
    p, v = gitproj("cxfuture")
    ready("cx1", p, v)
    sw("close", "--seal", "--project", p)
    t = log_of(v)
    ahead = (datetime.datetime.now() + datetime.timedelta(hours=5)).strftime("%Y-%m-%d %H:%M")
    open(os.path.join(v, "log.md"), "w", encoding="utf-8").write(t + "\n" + chain_rules.render(chain_rules.last_hash(t), ahead, "cl\u00f4ture", [("Manifeste", "x" * 64)]))
    tool("cx1", p, "Write", {"file_path": os.path.join(p, "missed.py"), "content": "x"})
    c = sw("close", "--check", "--project", p)
    report("cx", "(a colleague's seal in the future) a missed gesture is still seen", c.returncode == 1 and "missed.py" in c.stdout, c.stdout)

    p, v = gitproj("cxorigin")
    ready("cx2", p, v)
    sh(p, "git clone -q --bare . ../cxorigin.git; git remote add origin ../cxorigin.git; git fetch -q; git clone -q ../cxorigin.git ../cxcoll")
    sh(p + "/../cxcoll", jadd("vault", "COLL", "Decision=c") + " && git commit -qam c && git push -q")
    sh(p, jadd(v, "MINE", "Decision=m"))
    sw("close", "--seal", "--project", p)
    sh(p, "git fetch -q; git reset -q --hard origin/main")
    stop("cx2", p)
    c = sw("check", "--project", p)
    r = sw("repair", "--project", p)
    report("cx", "(reset on the remote) mine and theirs, once, no false alarm", n_(v, "MINE") == 1 and n_(v, "COLL") == 1 and n_(v, "cl\u00f4ture") <= 1 and c.returncode == 0, c.stdout + r.stdout + log_of(v)[-300:])

    p, v = gitproj("cxstash")
    ready("cx3", p, v)
    sh(p, jadd(v, "NOTEA", "Decision=a"))
    sh(p, "git stash -q")
    stop("cx3", p)
    sh(p, "echo b > a.py; git stash -q")
    stop("cx3", p)
    r1, r2 = sh(p, "git stash pop"), sh(p, "git stash pop")
    report("cx", "(two stashes) both come back, the note once", r1.returncode == 0 and r2.returncode == 0 and n_(v, "NOTEA") == 1, r2.stdout + r2.stderr)

    p, v = gitproj("cxsecret")
    ready("cx4", p, v)
    for w_ in ("BEFORE", "SECRET", "AFTER"):
        sh(p, jadd(v, w_, "Decision=d"))
    t = log_of(v)
    i, j = t.index("## [", t.index("] BEFORE")), t.index("## [", t.index("] SECRET"))
    open(os.path.join(v, "log.md"), "w", encoding="utf-8").write(t[:i] + t[j:])
    r = sw("repair", "--project", p)
    stop("cx4", p)
    report("cx", "(a secret taken out by hand, then repair) it never comes back", n_(v, "SECRET") == 0 and n_(v, "AFTER") == 1 and r.returncode == 0, r.stdout)

    p, v = gitproj("cxdead")
    ready("cx5", p, v)
    sh(p, "git checkout -qb feat")
    sh(p, jadd(v, "portA", "Decision=port 1", "Sujet=port"))
    sh(p, "git commit -qam a; git checkout -q main")
    sh(p, jadd(v, "portB", "Decision=port 2", "Sujet=port"))
    sh(p, "git commit -qam b; git branch -qD feat")
    stop("cx5", p)
    report("cx", "(deleted branch) its old decision does not come back after the new one", n_(v, "portA") == 0 and n_(v, "portB") == 1)
    sh(p, "git checkout -qb feat2")
    sh(p, jadd(v, "TAGGED", "Decision=t"))
    sh(p, "git commit -qam t; git tag keep; git checkout -q main; git branch -qD feat2")
    stop("cx5", p)
    report("cx", "(held by a tag) left where it is", n_(v, "TAGGED") == 0)
    sh(p, jadd(v, "LATE", "Decision=l"))
    os.rename(p, p + "-new")
    p, v = p + "-new", p + "-new/vault"
    sh(p, "git reset -q --hard")
    start("cx5b", p)
    stop("cx5b", p)
    report("cx", "(renamed project, then reset) the note comes back", n_(v, "LATE") == 1)

    twins = []
    for k_ in ("cxtwin1", "cxtwin2"):  # two memories of the same day, made before 0.5.9: same identity
        p, v = gitproj(k_)
        open(os.path.join(v, "log.md"), "w", encoding="utf-8").write("# Log\n\n" + chain_rules.render("0" * 64, "2026-12-01 00:00", "setup", [("Decision", "vault created by vault_new.py")]))
        sh(p, "git add -A; git commit -qm old")
        twins.append((p, v))
    sh(twins[0][0], jadd(twins[0][1], "OTHERS", "Decision=private"))
    shutil.rmtree(twins[0][0])
    ready("cx5c", *twins[1])
    stop("cx5c", twins[1][0])
    r = sh(twins[1][0], jadd(twins[1][1], "OWN", "Decision=o"))
    report("cx", "(two old memories of the same day, one deleted) nothing goes from one to the other", n_(twins[1][1], "OTHERS") == 0 and n_(twins[1][1], "OWN") == 1, r.stdout + log_of(twins[1][1]))

    # attach
    at = lambda p_, to_: sw("attach", "--project", p_, "--to", to_)
    (a_, va), (b_, vb), (c_, vc) = gitproj("cxaaa"), gitproj("cxbbb"), gitproj("cxccc")
    for k_, (p, v) in enumerate(((a_, va), (b_, vb), (c_, vc))):
        ready("cx6%d" % k_, p, v)
        sh(p, jadd(v, "note-" + os.path.basename(p), "Decision=d"))
    open(os.path.join(vc, "todo.md"), "a").write("- [ ] OPENTASK\n")
    os.makedirs(os.path.join(vc, "raw"), exist_ok=True)
    open(os.path.join(vc, "raw", "r.txt"), "w").write("raw")
    open(os.path.join(vc, "sources.md"), "a").write("\n- raw/r.txt : source\n")
    sh(c_, jadd(vc, "pages", "Decision=raw/r.txt, sources.md, todo.md"))
    sealed_ = sw("close", "--seal", "--project", c_)
    r = at(c_, va)
    report("cx", "(attach) the open tasks come along", r.returncode == 0 and "OPENTASK" in open(os.path.join(va, "todo.md")).read(), r.stdout + r.stderr)
    r = at(a_, os.path.join(c_, "vault"))
    report("cx", "(attach, crossed) no loop: the project stays its own", not os.path.isfile(os.path.join(a_, ".memoire")) or open(os.path.join(a_, ".memoire")).read().strip() in ("vault", va), r.stdout)
    r = at(a_, vb)
    report("cx", "(attach, chain) what was attached before follows", open(os.path.join(c_, ".memoire")).read().strip() == vb and "note-cxccc" in log_of(vb), r.stdout)
    c = sw("close", "--check", "--project", c_)
    report("cx", "(attach after a seal with raw files) no false alarm", sealed_.returncode == 0 and "raw" not in c.stdout.lower(), sealed_.stdout + c.stdout)
    m, _v = gitproj("cxmono")
    sub_ = os.path.join(m, "pkg")
    os.makedirs(sub_)
    subprocess.run([sys.executable, os.path.join(BIN, "vault_new.py"), "--root", sub_, "--name", "pkg"], env=ENV, capture_output=True)
    sh(m, "git add -A; git commit -qm x")
    at(sub_, vb)
    report("cx", "(attach a sub-folder of a repository) git sees nothing to commit", not sh(m, "git status --porcelain").stdout, sh(m, "git status --porcelain").stdout)
    p, v = gitproj("cxlong")
    t = log_of(v)
    prev, more = chain_rules.last_hash(t), []
    for k_ in range(900):
        e = chain_rules.render(prev, "2026-12-24 00:00", "old%d" % k_, [("Decision", "z" * 150)])
        prev = chain_rules.entries(e)[0]["hash"]
        more.append("\n" + e)
    open(os.path.join(v, "log.md"), "w", encoding="utf-8").write(t + "".join(more))
    r = at(p, vb)
    report("cx", "(attach a long past) what is not copied is said", "ATTENTION" in r.stdout and "cxlong" in r.stdout and "old899" in log_of(vb), r.stdout[:300])
    report("cx", "(attach a long past) the project's own notes are still shown at the start", "note-cxbbb" in start("cx7", b_))

    # answers and characters
    p, v = gitproj("cxask")
    ready("cx8", p, v)
    prompt("cx8", p, "<command-message>plan</command-message>")
    base = {"session_id": "cx8", "cwd": p, "transcript_path": "", "tool_name": "AskUserQuestion", "tool_use_id": "q", "tool_input": {"questions": []}}
    fire("PreToolUse", dict(base, hook_event_name="PreToolUse"), p)
    fire("PostToolUse", dict(base, hook_event_name="PostToolUse", tool_response={"answers": {"Q ?": "ANSWER1"}, "annotations": {"Q ?": {"notes": "NOTE1"}}}), p)
    fam = "\U0001f468\u200d\U0001f469\u200d\U0001f467 \u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645"
    prompt("cx8", p, "voici " + fam)
    fire("SessionEnd", {"session_id": "cx8", "cwd": p, "hook_event_name": "SessionEnd", "reason": "clear", "transcript_path": ""}, p)
    report("cx", "(answer with a comment, after a slash command only) both kept", "ANSWER1" in log_of(v) and "NOTE1" in log_of(v), log_of(v)[-300:])
    report("cx", "(joined emoji, Persian) kept as typed", fam in log_of(v), log_of(v)[-200:])

    # an interrupted call that says "close" is not a window that closes
    p, v = gitproj("cxterm")
    ready("cx9", p, v); ready("cx10", p, v)
    tool("cx9", p, "Write", {"file_path": os.path.join(p, "missed.py"), "content": "x"})
    fire("PreToolUse", {"session_id": "cx10", "cwd": p, "transcript_path": "", "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_use_id": "z", "tool_input": {"command": "grep close x"}}, p)
    c = sw("close", "--seal", "--project", p)
    report("cx", "(closed from the terminal) an interrupted call does not hide a missed gesture", c.returncode != 0 and "missed.py" in c.stdout, c.stdout)

# cy - 0.5.9: third independent check (2026-12-25): copies, clones, folders made again, time zones, inner repositories
if run("cy"):
    log_of = lambda v_: open(os.path.join(v_, "log.md"), encoding="utf-8").read()
    genv = dict(ENV, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    sh = lambda p_, c_, **e_: subprocess.run(c_, shell=True, cwd=p_, env=dict(genv, **e_), capture_output=True, text=True)
    sw = lambda *a_: subprocess.run([sys.executable, os.path.join(BIN, "sealwiki.py")] + list(a_), env=genv, capture_output=True, text=True)
    n_ = lambda v_, w_: log_of(v_).count("] " + w_ + "\n")

    def gitproj(name):
        p_, v_ = map(os.path.realpath, mkproj(name))
        sh(p_, "git init -q -b main . 2>/dev/null; git config user.name t; git config user.email t@t; echo a > a.py; git add -A; git commit -qm init")
        return p_, v_

    p, v = gitproj("cysite")
    ready("cy1", p, v)
    sh(p, jadd(v, "FIRST", "Decision=f"))
    sh(p, "git add -A; git commit -qm f; git clone -q --bare . ../cysite.git; git remote add origin ../cysite.git; git fetch -q; git branch -q -u origin/main; cp -R . ../cytrial; git clone -q ../cysite.git ../cyclone")
    base_ = os.path.dirname(p)
    for k_, w_ in (("cytrial", "TRIAL"), ("cyclone", "CLONE")):
        q = os.path.join(base_, k_)
        ready("cy1" + k_, q, os.path.join(q, "vault"))
        sh(q, jadd(os.path.join(q, "vault"), w_, "Decision=x"))
        stop("cy1" + k_, q)
        if k_ == "cyclone":
            sh(q, "git commit -qam c; git push -q")
        shutil.rmtree(q)
    stop("cy1", p)
    r = sh(p, "git pull -q")
    report("cy", "(copy thrown away) its notes do not pour into the original", n_(v, "TRIAL") == 0, log_of(v)[-300:])
    report("cy", "(clone pushed, then deleted) the pull works, the note is there once", r.returncode == 0 and n_(v, "CLONE") == 1, r.stderr)

    p, v = gitproj("cysecret")
    ready("cy2", p, v)
    t = log_of(v)
    sh(p, jadd(v, "SECRET", "Decision=d"))
    open(os.path.join(v, "log.md"), "w", encoding="utf-8").write(t)
    r = sw("repair", "--project", p)
    r2 = sw("repair", "--forget", "--project", p)
    stop("cy2", p)
    report("cy", "(last note taken out) repair says how to forget it for good, and it never comes back", n_(v, "SECRET") == 0 and "SECRET" in r.stdout and "--forget" in r.stdout, r.stdout + r2.stdout)
    sh(p, "git add -A; git commit -qm s")
    sh(p, jadd(v, "THROWN", "Decision=d"))
    sh(p, "git reset -q --hard")
    sw("repair", "--project", p)
    stop("cy2", p)
    report("cy", "(git reset, then repair in the same turn) the note still comes back", n_(v, "THROWN") == 1, log_of(v)[-300:])
    sh(p, "git add -A; git commit -qm s2")
    sh(p, jadd(v, "ASLEEP", "Decision=d"))
    sh(p, "git stash -q")
    r = sw("repair", "--forget", "--project", p)
    sh(p, "git stash drop -q")
    stop("cy2", p)
    report("cy", "(held by a stash) never forgotten, it comes back when the stash is dropped", n_(v, "ASLEEP") == 1, r.stdout)
    sh(p, "git add -A; git commit -qm s3")
    sh(p, jadd(v, "SECRET2", "Decision=d"))
    sh(p, jadd(v, "AFTER", "Decision=d"))
    fire("SessionEnd", {"session_id": "cy2", "cwd": p, "hook_event_name": "SessionEnd", "reason": "clear", "transcript_path": ""}, p)
    os.rename(p, p + "-new")
    p, v = p + "-new", p + "-new/vault"
    start("cy3", p)
    t = log_of(v)
    i, j = t.index("## [", t.index("] setup")), t.index("## [", t.index("] SECRET2"))
    open(os.path.join(v, "log.md"), "w", encoding="utf-8").write(t[:i] + t[j:])
    sw("repair", "--project", p)
    stop("cy3", p)
    report("cy", "(renamed project, secret taken out, repair) it never comes back", n_(v, "SECRET2") == 0 and n_(v, "AFTER") == 1, log_of(v)[-300:])

    p, v = gitproj("cybranch")
    ready("cy4", p, v)
    sh(p, jadd(v, "RENAMED", "Decision=d"))
    sh(p, "git branch -m main master; git reset -q --hard")
    stop("cy4", p)
    report("cy", "(branch renamed, then reset) the note comes back", n_(v, "RENAMED") == 1)
    sh(p, "git add -A; git commit -qm r; git branch -M trunk; git reset -q --hard HEAD~1")
    stop("cy4", p)
    report("cy", "(committed, branch renamed, commit undone) the note comes back", n_(v, "RENAMED") == 1)
    sh(p, "git branch -M master; git add -A; git commit -qm r; git checkout -qb feat")
    sh(p, jadd(v, "CARRIED", "Decision=d"))
    sh(p, "git checkout -q master; git branch -q -d feat; git reset -q --hard")
    stop("cy4", p)
    report("cy", "(written on a branch deserted before any commit) the note comes back", n_(v, "CARRIED") == 1)

    def talk(name, sess, said):
        d_ = os.path.join(os.path.realpath(BANC), name)
        os.makedirs(d_)
        start(sess, d_)
        prompt(sess, d_, said)
        tool(sess, d_, "Write", {"file_path": os.path.join(d_, "x.py"), "content": "x"})
        fire("SessionEnd", {"session_id": sess, "cwd": d_, "hook_event_name": "SessionEnd", "reason": "clear", "transcript_path": ""}, d_)
        return d_
    d = talk("cyagain", "cy5", "OLDKOALA fais le site")
    shutil.rmtree(d)
    os.makedirs(d)
    x = start("cy6", d)
    prompt("cy6", d, "NEWKOALA autre chose")
    tool("cy6", d, "Write", {"file_path": os.path.join(d, "y.py"), "content": "x"})
    fire("SessionEnd", {"session_id": "cy6", "cwd": d, "hook_event_name": "SessionEnd", "reason": "clear", "transcript_path": ""}, d)
    x2 = start("cy7", d)
    t = log_of(os.path.join(d, "vault"))
    report("cy", "(folder deleted, then another project of the same name) nothing of the old one is shown nor written",
           "OLDKOALA" not in x + x2 + t and "NEWKOALA" in t, x[-200:] + t[-300:])

    p, v = gitproj("cytokyo")
    keep_tz = ENV.get("TZ")
    ENV["TZ"] = "UTC+8"
    ready("cy8", p, v)
    tool("cy8", p, "Write", {"file_path": os.path.join(p, "fly.py"), "content": "x"})
    tool("cy8", p, "Bash", {"command": jadd(v, "fly", "Decision=fly.py")})
    ENV["TZ"] = "UTC-9"
    x = stop("cy8", p)
    if keep_tz is None:
        ENV.pop("TZ")
    else:
        ENV["TZ"] = keep_tz
    report("cy", "(flight east) a gesture already noted is not asked for again", not blocked(x), x[:300])

    (a_, va), (b_, vb) = gitproj("cyaaa"), gitproj("cybbb")
    ready("cy9", b_, vb)
    os.makedirs(os.path.join(b_, "web"))
    sh(os.path.join(b_, "web"), "git init -q")
    tool("cy9", b_, "Write", {"file_path": os.path.join(b_, "web", "i.py"), "content": "x"})
    where_ = lambda d_: subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import vault_locate, os; print(os.path.realpath(vault_locate.resolve(sys.argv[2])[1]))", BIN, d_], capture_output=True, text=True, env=ENV).stdout.strip()
    before_ = where_(os.path.join(b_, "web"))
    sw("attach", "--project", b_, "--to", va)
    report("cy", "(attach) a repository inside the project follows it", before_ == vb and where_(os.path.join(b_, "web")) == va, before_ + where_(os.path.join(b_, "web")))
    sw("attach", "--project", b_, "--to", vb)
    report("cy", "(attach) the way back works", where_(b_) == vb, where_(b_))

# cz - 0.6.0: the memory of a project is personal, it never reaches GitHub (the user's rule, 2026-12-25)
if run("cz"):
    ENV.pop("SEALWIKI_SNAP_LIMIT", None)
    genv = dict(ENV, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    sh = lambda d_, c_: subprocess.run(c_, shell=True, capture_output=True, text=True, env=genv, cwd=d_)
    log_of = lambda v_: open(os.path.join(v_, "log.md"), encoding="utf-8").read() if os.path.exists(os.path.join(v_, "log.md")) else ""
    hub = os.path.join(os.path.realpath(BANC), "hub.git")
    sh(BANC, "git init -q --bare hub.git")

    def online(name, old=False):
        """A project whose origin is a GitHub address, which git turns into a local folder: a push really leaves."""
        p_, v_ = map(os.path.realpath, mkproj(name))
        if old:
            in_git(p_)
        sh(p_, "git config user.name t; git config user.email t@t; git remote add origin https://github.com/x/" + name
           + ".git; git config url." + hub + ".insteadOf https://github.com/x/" + name + ".git; echo a > a.py; git add -A; git commit -qm init")
        return p_, v_

    sent = lambda b_: sh(hub, "git log --name-only --format= " + b_).stdout

    p, v = online("czsite")
    ready("cz1", p, v)
    report("cz", "(git add -A) the memory is not taken", "vault" not in sh(p, "git ls-files").stdout and "a.py" in sh(p, "git ls-files").stdout)
    tool("cz1", p, "Write", {"file_path": os.path.join(p, "b.py"), "content": "x"})
    tool("cz1", p, "Bash", {"command": jadd(v, "KIWI", "Decision=b.py")})
    c, o = sw("close", "--seal", "--project", p, "--session", "cz1")
    report("cz", "(close) sealed, git sees nothing of it", c == 0 and "vault" not in sh(p, "git status --porcelain -uall").stdout and "vault" not in sh(p, "git ls-files").stdout, o)
    x = tool("cz1", p, "Bash", {"command": "git add -A && git commit -qm b && git push -q origin HEAD:refs/heads/czsite"})
    report("cz", "(push) the project goes, its memory does not", x != "deny" and "b.py" in sent("czsite") and "vault" not in sent("czsite"), str(x) + sent("czsite"))
    x = tool("cz1", p, "Bash", {"command": "git add -f vault/log.md && git commit -qm m && git push -q origin HEAD:refs/heads/czsite"})
    report("cz", "(forced in, one command) nothing left", "vault" not in sent("czsite") and "vault" in sh(p, "git ls-files").stdout, str(x))
    for k, c_ in enumerate(("git push origin HEAD:refs/heads/czsite", "cd / && git -C '" + p + "' push", "git push --all origin", "gh repo create x --source=. --push")):
        if c_.startswith("gh"):  # gh makes the repository, then runs git push
            c_ = "git push origin HEAD"
        tool("cz1", p, "Bash", {"command": c_})
        report("cz", "(memory in a commit) does not leave: " + c_.replace(p, "P"), "vault" not in sent("--all"))
    sh(p, "git rm -q --cached vault/log.md; git commit -qm out; git branch clean HEAD~2")
    tool("cz1", p, "Bash", {"command": "git push origin HEAD:refs/heads/czsite"})
    report("cz", "(taken out, but an unsent commit still holds it) does not leave", "vault" not in sent("--all"))
    tool("cz1", p, "Bash", {"command": "git push -q origin clean"})
    report("cz", "(another branch, clean) goes", "a.py" in sent("clean"))
    sh(p, "git remote add disk " + hub)
    tool("cz1", p, "Bash", {"command": "git push -q disk HEAD:refs/heads/ondisk"})
    report("cz", "(another disk of the user) allowed", "vault" in sent("ondisk"))
    sh(p, "git push -q disk :refs/heads/ondisk")

    # wiped by git: back from the copy, and another project made in the same place never gets it
    p, v = online("czwiped")
    ready("cz2", p, v)
    sh(p, jadd(v, "MANGO", "Decision=m"))
    open(os.path.join(v, "overview.md"), "a").write("PAGEMANGO\n")
    sw("close", "--seal", "--project", p, "--session", "none")
    sh(p, jadd(v, "PAPAYA", "Decision=after the close"))
    sh(p, "git clean -fdxq")
    gone = not os.path.exists(v)
    start("cz3", p)
    stop("cz3", p)
    t = log_of(v)
    report("cz", "(git clean -x) the memory comes back, pages and notes", gone and "MANGO" in t and t.count("PAPAYA") == 1
           and "PAGEMANGO" in open(os.path.join(v, "overview.md")).read(), t[-400:])
    c, o = sw("check", "--project", p)
    report("cz", "(git clean -x) its chain is intact", c == 0, o)
    shutil.rmtree(p)
    os.makedirs(p)
    sh(p, "git init -q; echo z > z.py; git add -A; git commit -qm other")
    start("cz4", p)
    report("cz", "(another repository in the same place) never gets it", "MANGO" not in log_of(v))

    # a project whose memory an older sealwiki put in git
    p, v = online("czold", old=True)
    ready("cz5", p, v)
    sh(p, jadd(v, "LYCHEE", "Decision=l"))
    open(os.path.join(p, "mine.txt"), "w").write("staged")
    sh(p, "git add mine.txt")
    tool("cz5", p, "Bash", {"command": "git push origin HEAD:refs/heads/czold"})
    report("cz", "(memory in git) the push is refused", "a.py" not in sent("czold"))
    c, o = sw("close", "--seal", "--project", p, "--session", "none")
    report("cz", "(memory in git) the close says it and gives the command", c == 0 and "keep-local" in o, o)
    c, o = sw("keep-local", "--project", p)
    report("cz", "(keep-local) out of git, whole on the disk, the user's staged file left alone",
           c == 0 and "vault" not in sh(p, "git ls-files").stdout and "LYCHEE" in log_of(v) and "mine.txt" in sh(p, "git diff --cached --name-only").stdout
           and "vault" not in sh(p, "git status --porcelain -uall").stdout, o)
    report("cz", "(keep-local) says that unsent commits still hold it", "TELL THE USER" in o, o)
    back = sh(p, "git commit -qm mine; git rev-parse --abbrev-ref HEAD").stdout.strip()
    sh(p, "git checkout -q HEAD~2; git checkout -q " + back)
    start("cz6", p)
    stop("cz6", p)
    report("cz", "(keep-local, then to an old commit and back) nothing is lost", "LYCHEE" in log_of(v) and sw("check", "--project", p)[0] == 0, log_of(v)[-300:])
    sh(BANC, "git init -q --bare disk.git")
    sh(p, "git remote add disk " + os.path.join(os.path.realpath(BANC), "disk.git") + "; git push -q disk HEAD:refs/heads/all; git fetch -q disk")
    tool("cz6", p, "Bash", {"command": "git push origin HEAD:refs/heads/czold"})
    report("cz", "(its old commits already on another disk) the push to GitHub is still refused", "a.py" not in sent("czold"))
    sh(BANC, "git init -q --bare public.git")
    pub = os.path.join(os.path.realpath(BANC), "public.git")
    sh(p, "git push -q --no-verify origin HEAD:refs/heads/private; git fetch -q origin; git remote add pub https://github.com/x/public.git; git config url." + pub + ".insteadOf https://github.com/x/public.git; echo n > new.py; git add new.py; git commit -qm new")
    for c_ in ("git push pub HEAD", "git push https://github.com/x/public.git HEAD", "git push --repo=https://github.com/x/public.git", "git remote set-url origin https://github.com/x/public.git && git push origin HEAD"):
        tool("cz6", p, "Bash", {"command": c_})
        report("cz", "(already in a private repository) never to a new one: " + c_, not sh(pub, "git for-each-ref").stdout)
    sh(p, "git remote set-url origin https://github.com/x/czold.git")
    tool("cz6", p, "Bash", {"command": "git push origin HEAD:refs/heads/private 2>&1 | tail -3"})
    report("cz", "(already in a private repository) the work goes there", "new.py" in sent("private"))
    sh(p, "git reset -q --hard HEAD~1")
    open(os.path.join(v, "overview.md"), "a").write("PAGELYCHEE\n")
    sw("close", "--seal", "--project", p, "--session", "none")
    sh(p, "git checkout -q HEAD~2")
    start("cz8", p)
    sh(p, jadd(v, "GUAVA", "Decision=on the old commit"))
    sw("repair", "--project", p)
    sw("close", "--seal", "--project", p, "--session", "none")
    sh(p, "git checkout -qf " + back)
    start("cz9", p)
    stop("cz9", p)
    t = log_of(v)
    report("cz", "(closed on an old commit, then back) pages and notes are all there", "LYCHEE" in t and "GUAVA" in t
           and "PAGELYCHEE" in open(os.path.join(v, "overview.md")).read() and sw("check", "--project", p)[0] == 0, t[-500:])
    q = os.path.join(os.path.dirname(p), "czclone")
    p2, v2 = online("czorig")
    sh(p2, "git clone -q . " + q)
    start("cz10", q)
    x = tool("cz10", q, "Write", {"file_path": os.path.join(q, "n.py"), "content": "x"})
    report("cz", "(clone) gets a memory of its own, without a question", x != "deny" and os.path.exists(os.path.join(q, "vault", "log.md")), str(x))
    sh(p, "git worktree add -q ../czwt -b hot")
    wt = os.path.join(os.path.dirname(p), "czwt")
    start("cz7", wt)
    x = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import vault_locate, os; print(os.path.realpath(vault_locate.resolve(sys.argv[2])[1]))", BIN, wt], capture_output=True, text=True, env=ENV).stdout.strip()
    report("cz", "(worktree) shares the memory of its project", x == v, x)

# da - 0.6.0: git itself refuses the push, and a fresh copy of the memory survives git (a fresh reviewer, 2026-12-26)
if run("da"):
    ENV.pop("SEALWIKI_SNAP_LIMIT", None)
    genv = dict(ENV, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    sh = lambda d_, c_: subprocess.run(["bash", "-c", c_], capture_output=True, text=True, env=genv, cwd=d_)
    page = lambda v_, n_: open(os.path.join(v_, n_), encoding="utf-8").read() if os.path.exists(os.path.join(v_, n_)) else ""
    top_ = os.path.realpath(BANC)

    def online(name, old=False):
        p_, v_ = map(os.path.realpath, mkproj(name))
        if old:
            in_git(p_)
        sh(BANC, "git init -q --bare da-" + name + ".git")
        sh(p_, "git config user.name t; git config user.email t@t; git remote add origin https://github.com/x/" + name + ".git; git config url."
           + top_ + "/da-" + name + ".git.insteadOf https://github.com/x/" + name + ".git; git checkout -q -b main; echo a > a.py; git add -A; git commit -qm init")
        return p_, v_

    left = lambda name: "log.md" in sh(os.path.join(top_, "da-" + name + ".git"), "git log --all --name-only --format=").stdout
    refs_ = lambda name: sh(os.path.join(top_, "da-" + name + ".git"), "git for-each-ref --format='%(refname:short)'").stdout.split()

    p, v = online("dapush")
    ready("da1", p, v)
    sh(p, "git push -q origin main; git checkout -q -b old; git add -f vault; git commit -qm old; git tag held; git checkout -qf main")
    for c_ in ("git push origin old", "git push --tags", "git push --all origin", "git push origin 'refs/heads/*:refs/heads/*'", "git merge -q old -m m && git push origin main",
               "git push", "if git push origin main; then echo; fi", "bash -c 'git push origin main'", "eval 'git push origin main'", "P='" + p + "'; cd /; cd \"$P\" && git push origin main",
               "cd / && git --git-dir='" + p + "/.git' --work-tree='" + p + "' push origin main", "git -c alias.x=push x origin main", "git \\\n push origin main",
               "git push --mirror origin", "git subtree push --prefix=vault origin mem"):
        tool("da1", p, "Bash", {"command": c_})
        report("da", "(push) the memory stays: " + c_.replace(p, "P").replace("\n", " "), not left("dapush"), str(refs_("dapush")))
    report("da", "(push) going around the hook is refused", tool("da1", p, "Bash", {"command": "git push --no-verify origin main"}) == "deny" and tool("da1", p, "Bash", {"command": "git -c core.hooksPath=/x push origin main"}) == "deny")
    report("da", "(gist) a page of the memory is refused", tool("da1", p, "Bash", {"command": "gh gist create vault/log.md"}) == "deny")
    sh(p, "git push origin old")
    report("da", "(push typed by the user) refused too", not left("dapush"))
    sh(p, "git reset -q --hard origin/main")
    for c_ in ("mkdir -p dist; echo 1 > dist/a.js; echo dist > .gitignore; git add -f dist/a.js && git commit -qm d && git push origin main 2>&1 | tail -3", "git push origin --delete nothing; git commit -q --allow-empty -m 'git push later' && git push -o x origin main; git push origin main"):
        tool("da1", p, "Bash", {"command": c_})
        report("da", "(ordinary work) goes: " + c_[-40:], sh(p, "git rev-parse main").stdout == sh(os.path.join(top_, "da-dapush.git"), "git rev-parse main").stdout)

    # the hooks of the project go on
    p, v = online("dahook")
    os.makedirs(os.path.join(p, "myhooks"))
    for n_ in ("pre-push", "pre-commit"):
        open(os.path.join(p, "myhooks", n_), "w").write("#!/bin/sh\ncat >> $HOME/ran-" + n_ + " </dev/stdin\necho ran >> $HOME/ran-" + n_ + "\n")
        os.chmod(os.path.join(p, "myhooks", n_), 0o755)
    for k, where in enumerate(("git config core.hooksPath myhooks", "git config --unset core.hooksPath; cp myhooks/pre-* .git/hooks/")):
        sh(p, where)
        start("da2", p)
        start("da3", p)
        for n_ in ("pre-push", "pre-commit"):
            if os.path.exists(os.path.join(ENV["HOME"], "ran-" + n_)):
                os.remove(os.path.join(ENV["HOME"], "ran-" + n_))
        sh(p, "echo " + str(k) + " > c.py; git add c.py; git commit -qm c </dev/null; git push -q origin main")
        t_ = [page(ENV["HOME"], "ran-" + n_) for n_ in ("pre-push", "pre-commit")]
        report("da", "(his own hooks, " + where[:34] + ") still run once, with what git gives them", all(x_.count("ran") == 1 for x_ in t_) and "refs/heads/main" in t_[0], str(t_))
        sh(p, "git add -f vault; git commit -qm bad </dev/null; git push -q origin main")
        report("da", "(his own hooks, " + where[:34] + ") the memory stays", not left("dahook"))
        sh(p, "git reset -q --soft HEAD~1; git rm -rq --cached vault")

    p, v = online("daoldhook")  # made by 0.5.9: hooks in .sealwiki/hooks, those of the project chained there
    os.makedirs(os.path.join(p, ".husky"))
    os.makedirs(os.path.join(p, ".sealwiki", "hooks"), exist_ok=True)
    open(os.path.join(p, ".husky", "pre-commit"), "w").write("#!/bin/sh\necho ran >> $HOME/ran-husky\n")
    open(os.path.join(p, ".sealwiki", "hooks", "pre-commit"), "w").write("#!/bin/sh\nif [ -f /gone ]; then exit 1; fi\nexec " + p + '/.husky/pre-commit "$@"\n')
    for f_ in (".husky/pre-commit", ".sealwiki/hooks/pre-commit"):
        os.chmod(os.path.join(p, f_), 0o755)
    sh(p, "git config core.hooksPath .sealwiki/hooks")
    start("dah", p)
    sh(p, "rm -rf .sealwiki/hooks; echo 1 > h.py; git add h.py; git commit -qm h; git add -f vault; git commit -qm bad; git push -q origin main")
    report("da", "(hooks set by an older sealwiki) those of the project run, the memory stays", page(ENV["HOME"], "ran-husky").count("ran") == 2 and not left("daoldhook"), page(ENV["HOME"], "ran-husky") + sh(p, "git config core.hooksPath").stdout)

    # what git takes comes back
    def wiped(label, name, before, after, cmds, words, old=False, closed=True):
        """before: prepares the repository. Then a note, pages, maybe a close; then git."""
        p_, v_ = online(name, old)
        ready("dw" + name, p_, v_)
        sh(p_, before)
        if old:
            sw("keep-local", "--project", p_)
        sh(p_, jadd(v_, "MANGO", "Decision=m"))
        if closed:
            sw("close", "--seal", "--project", p_, "--session", "none")
        sh(p_, jadd(v_, "PAPAYA", "Decision=p"))
        open(os.path.join(v_, "overview.md"), "a").write("PAGEONE\n")
        open(os.path.join(v_, "02-decisions", "blue.md"), "w").write("PAGETWO\n")
        stop("dw" + name, p_)
        for c_ in cmds:
            tool("dw" + name, p_, "Bash", {"command": c_})
        q_ = after(p_) if after else p_
        w_ = os.path.join(q_, "vault")
        start("dx" + name, q_)
        t_ = page(w_, "log.md") + page(w_, "overview.md") + page(w_, "02-decisions/blue.md")
        report("da", "(" + label + ") nothing is lost", all(t_.count(x_) >= 1 for x_ in ("MANGO", "PAPAYA", "PAGEONE", "PAGETWO") + words) and sw("check", "--project", q_)[0] == 0, t_[-600:])
        return p_, v_

    wiped("never closed, git clean -x", "dw1", "true", None, ["git clean -fdxq"], (), closed=False)
    wiped("history rewritten, git clean -x", "dw2", "true", None, ["git commit -q --amend -m other; git clean -fdxq"], ())

    def moved(p_):
        os.rename(p_, p_ + "new")
        start("dm", p_ + "new")
        sh(p_ + "new", "git clean -fdxq")
        return p_ + "new"
    wiped("project renamed, then git clean -x", "dw3", "true", moved, [], ())
    wiped("to a branch that holds an old memory and back, one command", "dw4", "git branch feat", None, ["git checkout -q feat && git checkout -q main"], (), old=True)
    wiped("the same in two commands", "dw5", "git branch feat", None, ["git checkout -q feat", "git checkout -q main"], (), old=True)
    wiped("merge of a branch that changed the memory", "dw6", "git checkout -q -b feat; echo OLDPAGE >> vault/overview.md; git commit -qam page; git checkout -q main", None,
          ["git merge feat -m m", "git rm -rq --cached vault; git commit -qm merged"], (), old=True)

    # an upgraded project, its memory still in git, and a branch older than the memory
    p, v = online("dalegacy")
    ready("de1", p, v)
    sh(p, "git branch legacy; rm vault/.gitignore; git add -f vault; git commit -qm memory; rm -rf .git/sealwiki")
    start("de1", p)
    stop("de1", p)
    tool("de1", p, "Bash", {"command": "git checkout -q legacy"})
    stop("de1", p)
    for n_, w_ in (("todo.md", "TODOLEGACY"), ("overview.md", "PAGELEGACY")):
        open(os.path.join(v, n_), "a").write(w_ + "\n")
    sh(p, jadd(v, "NOTELEGACY", "Decision=x"))
    stop("de1", p)
    tool("de1", p, "Bash", {"command": "git checkout -q main"})
    stop("de1", p)
    t = page(v, "todo.md") + page(v, "overview.md") + page(v, "log.md")
    report("da", "(memory in git, pages changed on a branch without it) they are there on the way back", all(w_ in t for w_ in ("TODOLEGACY", "PAGELEGACY", "NOTELEGACY")) and sw("check", "--project", p)[0] == 0, t[-500:])

    # a bare repository and its worktrees
    r_ = os.path.join(HOME, "Projects", "dabare")
    os.makedirs(r_)
    sh(r_, "git init -q --bare .bare; echo 'gitdir: ./.bare' > .git; T=$(git mktree </dev/null); C=$(git commit-tree $T -m init); git update-ref refs/heads/main $C; git worktree add -q main main; git worktree add -q feat -b feat; git worktree add -q fix -b fix")
    feat, fix = os.path.join(r_, "feat"), os.path.join(r_, "fix")
    start("de2", feat)
    tool("de2", feat, "Write", {"file_path": os.path.join(feat, "b.py"), "content": "x"})
    sh(feat, jadd(os.path.join(feat, "vault"), "BAREMANGO", "Decision=b.py"))
    stop("de2", feat)
    start("de3", fix)
    sh(fix, "git -C ../feat add -A; git -C ../feat commit -qm b; git worktree remove --force ../feat")
    start("de4", fix)
    x = tool("de4", fix, "Write", {"file_path": os.path.join(fix, "q.py"), "content": "x"})
    report("da", "(the worktree that held the memory is removed) another one takes it", not os.path.exists(feat) and x != "deny" and "BAREMANGO" in page(os.path.join(fix, "vault"), "log.md"), str(x) + str(os.listdir(r_)))

    # other tools that write hooks
    p, v = online("datools")
    H_ = os.path.join(p, ".git", "hooks", "pre-push")
    open(H_, "w").write("#!/bin/sh\necho ran >> $HOME/ran-first\n")
    os.chmod(H_, 0o755)
    start("de5", p)
    os.rename(H_, H_ + ".legacy")  # what `pre-commit install -t pre-push` does
    open(H_, "w").write("#!/bin/sh\nD=$(git rev-parse --git-common-dir)/hooks; [ -n \"$LOOP\" ] && exit 1; export LOOP=1\nin=$(cat); printf '%s\\n' \"$in\" | $D/pre-push.legacy \"$@\" || exit 1\necho ran >> $HOME/ran-tool\n")
    os.chmod(H_, 0o755)
    start("de6", p)
    x = sh(p, "git push -q origin main; echo rc $?").stdout
    report("da", "(pre-commit installed after sealwiki) the push goes, both hooks run", "rc 0" in x and page(ENV["HOME"], "ran-first").count("ran") == 1 and page(ENV["HOME"], "ran-tool").count("ran") == 1, x)
    sh(p, "git add -f vault; git commit -qm bad; git push -q origin main")
    report("da", "(pre-commit installed after sealwiki) the memory stays", not left("datools"))
    for forced in ("lfs", "lfs2"):
        os.path.exists(H_ + ".legacy") and os.remove(H_ + ".legacy")
        open(H_, "w").write("#!/bin/sh\n# " + forced + "\n")
        start("de7", p)
    report("da", "(a tool takes our place) the first hook of the user is never lost", "ran-first" in sh(p, "cat .git/hooks/*").stdout)
    sh(p, "git push -q origin main")
    report("da", "(a tool takes our place) the memory stays", not left("datools"))

    p, v = online("dahusky")
    open(os.path.join(p, "prepare.sh"), "w").write("mkdir -p .husky/_; printf '#!/bin/sh\\necho ran >> $HOME/ran-h\\n' > .husky/_/pre-push; printf '#!/bin/sh\\nexit 1\\n' > .husky/_/commit-msg; chmod +x .husky/_/*; git config core.hooksPath .husky/_\n")
    open(os.path.join(p, "package.json"), "w").write('{"scripts": {"prepare": "husky"}}')
    ready("de8", p, v)
    sh(p, "git add -f vault; git commit -qm bad")
    tool("de8", p, "Bash", {"command": "sh prepare.sh && git push -q origin main"})
    sh(p, "sh prepare.sh; git push -q origin main")
    report("da", "(Husky installed, then a push in the same command, then one typed by the user) the memory stays", not left("dahusky"))
    c = sh(p, "echo 1 > k.py; git add k.py; git commit -qm k")
    report("da", "(a Husky hook added meanwhile) runs at once", c.returncode != 0)
    sh(p, "git reset -q --soft HEAD~1; git rm -rqf --cached vault; git push -q origin HEAD:refs/heads/ok")
    report("da", "(Husky) its pre-push still runs", page(ENV["HOME"], "ran-h").count("ran") == 1, page(ENV["HOME"], "ran-h"))

    # what is removed on purpose stays removed
    p, v = online("dagone")
    ready("de9", p, v)
    sh(p, jadd(v, "SECRETPW", "Decision=hunter2"))
    stop("de9", p)
    sw("close", "--seal", "--project", p, "--session", "none")
    sh(p, jadd(v, "SECRETPX", "Decision=hunter3"))
    stop("de9", p)
    t = page(v, "log.md")
    i_ = [k_ for k_ in range(len(t)) if t.startswith("## [", k_) and "] SECRETPX" in t[k_:k_ + 40]][0]
    open(os.path.join(v, "log.md"), "w").write(t[:i_].rstrip("\n") + "\n")
    c, o = sw("repair", "--forget", "--project", p)
    sh(p, "git commit -q --allow-empty -m user")
    stop("de9", p)
    start("dea", p)
    report("da", "(repair --forget) what was taken out never comes back", "hunter3" not in page(v, "log.md") and "hunter2" in page(v, "log.md")
           and "hunter3" not in sh(p, "cat .git/sealwiki/memory/vault/vault/log.md").stdout, o)
    ask = lambda s_, d_: subprocess.run([sys.executable, "-I", os.path.join(BIN, "hook.py"), "session_log"], input=json.dumps({"session_id": s_, "cwd": d_, "hook_event_name": "UserPromptSubmit", "prompt": "hello"}), capture_output=True, text=True, env=ENV).stdout
    shutil.rmtree(v, ignore_errors=True)
    x = ask("dea", p)
    report("da", "(memory gone, nobody knows why) it is put back, and it is said", "hunter2" in page(v, "log.md") and "put back" in x, x[:400])
    shutil.rmtree(v, ignore_errors=True)
    x = ask("dea", p)
    kept_ = x.split("kept here: ")[1].split(" ;")[0].split("; tell")[0] if "kept here: " in x else ""
    report("da", "(memory removed on purpose) it is not put back, and the user is told where its copy is", not os.path.exists(v) and "hunter2" in page(kept_, "log.md"), x[:400])

    p, v = online("dakeep", old=True)
    open(os.path.join(v, "02-decisions", "old.md"), "w").write("V1\n")
    sh(p, "git add -A; git commit -qm v1")
    open(os.path.join(v, "02-decisions", "old.md"), "w").write("V2\n")
    sh(p, "git add -A; git commit -qm v2")
    ready("deb", p, v)
    sw("keep-local", "--project", p)
    stop("deb", p)
    tool("deb", p, "Bash", {"command": "echo V1 > vault/02-decisions/old.md; git commit -q --allow-empty -m x; git commit -q --allow-empty -m y"})
    stop("deb", p)
    a_ = page(v, "02-decisions/old.md")
    tool("deb", p, "Bash", {"command": "rm vault/02-decisions/old.md; git commit -q --allow-empty -m x"})
    stop("deb", p)
    report("da", "(old project) an older version put back, a page removed: never undone", a_ == "V1\n" and not os.path.exists(os.path.join(v, "02-decisions", "old.md")), a_)
    sh(p, "git reset -q --soft $(git rev-list --max-parents=0 HEAD); git commit -qm one; git branch -f held HEAD@{3}")
    for c_ in ("bash -c 'git push --no-verify origin held'", "timeout 60 git push --no-verify origin held", "if git push --no-verify origin held; then echo; fi"):
        report("da", "(going around, inside another command) refused: " + c_[:24], tool("deb", p, "Bash", {"command": c_}) == "deny")
    sh(p, "git checkout -q --orphan first; git add -f vault; git commit -qm rootcommit; git config log.showRoot false; git push -q origin first")
    report("da", "(memory in the very first commit, log.showRoot off) it stays", not left("dakeep"))

    # git changed the memory and left no trace of it
    for k_, c_ in enumerate(("git merge feat -m m || git merge --abort", "git cherry-pick feat || git cherry-pick --abort", "git merge --no-commit feat; git merge --abort", "git checkout feat -- . && git reset -q --hard")):
        n_ = "daabort%d" % k_
        p, v = online(n_, old=True)
        ready("dec", p, v)
        sh(p, "git checkout -qb feat; echo OLD >> vault/overview.md; echo OLD >> vault/todo.md; git commit -qam feat; git checkout -q main")
        sw("keep-local", "--project", p)
        for w_ in ("overview.md", "todo.md"):
            open(os.path.join(v, w_), "a").write("MINE\n")
        stop("dec", p)
        tool("dec", p, "Bash", {"command": c_})
        stop("dec", p)
        report("da", "(old project) pages intact after: " + c_, page(v, "overview.md").count("MINE") == 1 and page(v, "todo.md").count("MINE") == 1, page(v, "todo.md")[-200:])

    tool("dec", p, "Bash", {"command": c_})
    stop("dec", p)
    ask("dec", p)
    p, v = map(os.path.realpath, (os.path.join(os.path.dirname(p), "daabort0"), os.path.join(os.path.dirname(p), "daabort0", "vault")))
    for turn_ in (2, 3):
        tool("dec", p, "Bash", {"command": "git merge feat -m m || git merge --abort"})
        stop("dec", p)
    report("da", "(old project) the same merge given up three times in an hour: pages intact", page(v, "overview.md").count("MINE") == 1 and page(v, "todo.md").count("MINE") == 1)

    # an older copy of the memory is not the memory
    p, v = online("danested", old=True)
    sh(p, "mkdir -p .claude/worktrees; echo .claude/ >> .git/info/exclude; git worktree add -q .claude/worktrees/hot -b hotin; mkdir docs; cp -R vault docs/bak; rm -f docs/bak/.gitignore; git add docs; git commit -qm bak")
    ready("del", p, v)
    sw("keep-local", "--project", p)
    sh(p, jadd(v, "AFTERNEST", "Decision=x"))
    stop("del", p)
    tool("del", p, "Bash", {"command": "git clean -fdxq"})
    ask("del", p)
    report("da", "(an older copy in a nested worktree and in a backup, then git clean) the memory is back", "AFTERNEST" in page(v, "log.md"), sh(p, "ls .git/sealwiki/removed").stdout)

    # hooks set by a file git includes, or for one worktree only
    for n_, c_ in (("dainc", "printf '[core]\\nhooksPath = ~/teamhooks\\n' > ~/work.cfg; git config --global include.path '~/work.cfg'"), ("dawtc", "git config --global --unset include.path; git config extensions.worktreeConfig true; git config --worktree core.hooksPath ~/teamhooks")):
        p, v = online(n_)
        sh(p, "mkdir -p ~/teamhooks; printf '#!/bin/sh\\necho ran >> $HOME/ran-team\\n' > ~/teamhooks/pre-push; chmod +x ~/teamhooks/pre-push; " + c_)
        ready("ded", p, v)
        sh(p, "echo 1 > ok.py; git add ok.py; git commit -qm ok; git push -q origin main")
        report("da", "(" + n_ + ") the hook of the team still runs", page(ENV["HOME"], "ran-team").count("ran") == 1, page(ENV["HOME"], "ran-team"))
        sh(p, "rm ~/ran-team; git add -f vault; git commit -qm bad; git push -q origin main")
        report("da", "(" + n_ + ") the memory stays", not left(n_))
    sh(p, "git config --global --unset include.path; true")

    # a clean from a sub-folder, or crossed by another session
    p, v = online("damono")
    a_ = os.path.join(p, "apps", "a")
    os.makedirs(a_)
    sh(p, "echo 1 > apps/a/x; git add -A; git commit -qm a")
    sw("init", "--project", a_, "--name", "a")
    v = os.path.join(a_, "vault")
    sh(a_, jadd(v, "MONOMANGO", "Decision=x"))
    for turn_ in (1, 2):
        stop("dee", a_)
        sh(a_, "git clean -fdxq")
        x = ask("dee", a_)
        report("da", "(git clean from a sub-folder, %d) the memory is back" % turn_, "MONOMANGO" in page(v, "log.md"), x[:300])
    sh(p, "mv apps/a apps/web")
    ask("dee", os.path.join(p, "apps", "web"))
    report("da", "(folder of the memory renamed) no ghost of the old one", not os.path.exists(a_) and "MONOMANGO" in page(os.path.join(p, "apps", "web", "vault"), "log.md"))
    p, v = online("darace")
    ready("def", p, v)
    open(os.path.join(v, "02-decisions", "blue.md"), "w").write("RACEPAGE\n")
    stop("def", p)
    shutil.rmtree(os.path.join(p, ".sealwiki"))
    os.remove(os.path.join(v, "02-decisions", "blue.md"))
    stop("def", p)
    shutil.rmtree(v, ignore_errors=True)
    ask("def", p)
    report("da", "(a turn ends in the middle of a git clean) all is back", "RACEPAGE" in page(v, "02-decisions/blue.md") and page(v, "log.md") != "", str(os.path.exists(v)))

    # git does not see the memory, a search does (ripgrep and the grep of Claude Code obey "*" in a .gitignore)
    p, v = online("dagrep")
    ready("dem", p, v)
    sh(p, jadd(v, "GREPMANGO", "Decision=x"))
    lines_ = page(v, ".gitignore").splitlines()
    report("da", "(search) git sees nothing of the memory, and nothing hides it from a search", "vault" not in sh(p, "git status --porcelain -uall").stdout and "*" not in lines_ and "!*" in page(v, ".ignore")
           and (not shutil.which("rg") or "GREPMANGO" in sh(p, "rg GREPMANGO .").stdout), str(lines_))
    open(os.path.join(v, ".gitignore"), "w").write("# the memory of this project stays on this computer: never in git\n*\n")
    os.remove(os.path.join(v, ".ignore"))
    sh(p, "rm -rf .git/sealwiki .git/hooks/pre-push")
    start("den", p)
    report("da", "(search) a memory hidden the old way is searchable again", "*" not in page(v, ".gitignore").splitlines() and "!*" in page(v, ".ignore") and "vault" not in sh(p, "git status --porcelain -uall").stdout, page(v, ".gitignore"))

    # the place decides (0.6.2): what is said in a project stays there whole, even personal, even noted elsewhere too
    mine_ = os.path.join(ENV["HOME"], "sealwiki-personal", "vault")
    talk = lambda s_, d_, t_: subprocess.run([sys.executable, "-I", os.path.join(BIN, "hook.py"), "session_log"], input=json.dumps({"session_id": s_, "cwd": d_, "hook_event_name": "UserPromptSubmit", "prompt": t_}), capture_output=True, text=True, env=ENV)
    for k_, (t_, n_, words_) in enumerate((
            ("The client prefers blue buttons on the checkout. Also my dentist is on Thursday, remember it", "dentist on Thursday", ("blue buttons", "my dentist is on Thursday")),
            ("Personal: my doctor is Dr VAUQUELINZ", "Dr VAUQUELINZ", ("Personal: my doctor is Dr VAUQUELINZ",)),
            ("Perso : dentiste jeudi\nPasse le panier en Postgres", "", ("dentiste jeudi", "en Postgres")))):
        p, v = online("dahalf%d" % k_)
        s_ = "dehalf%d" % k_
        ready(s_, p, v)
        talk(s_, p, t_)
        if n_:
            tool(s_, p, "Bash", {"command": jadd(mine_, "Note", "Decision=" + n_)})
        x = blocked(stop(s_, p))
        sw("close", "--seal", "--project", p, "--session", s_)
        t = page(v, "log.md")
        report("da", "(said in a project, %d) kept whole there, never copied to the personal memory by itself" % k_, not x and all(w in t for w in words_) and "Demandes-de: " + s_ not in page(mine_, "log.md") and (not n_ or n_ in page(mine_, "log.md")), str(x) + t[-500:])
    p, v = online("dahalfdec")
    ready("dehalfdec", p, v)
    talk("dehalfdec", p, "We decide to ship the release on Friday. Also remember my dentist on Friday")
    tool("dehalfdec", p, "Bash", {"command": jadd(mine_, "Note", "Decision=dentist on Friday")})
    x = blocked(stop("dehalfdec", p))
    tool("dehalfdec", p, "Bash", {"command": jadd(v, "Said", "Decision=ship the release on Friday")})
    report("da", "(decision said in a project) a personal note does not settle it, a project note does", x and not blocked(stop("dehalfdec", p)), str(x))

    p, v = online("daclone")
    ready("declone", p, v)
    q = os.path.join(p, "lib")
    sh(p, "git init -q lib && git -C lib remote add origin https://example.invalid/x")
    talk("declone", q, "CLONEFIG the port is now 9000")
    subprocess.run([sys.executable, "-I", os.path.join(BIN, "requests_record.py"), "--hook"], input=json.dumps({"session_id": "declone", "cwd": q}), capture_output=True, text=True, env=ENV)
    report("da", "(said in a clone inside the project) kept in the project", "CLONEFIG" in page(v, "log.md") and "CLONEFIG" not in page(mine_, "log.md"), page(v, "log.md")[-300:])

    talk("declone2", p, "hello")
    talk("declone2", q, "we go with SQLite for the base")
    x = str(stop("declone2", q))
    report("da", "(decided in a clone inside the project) asked for in the project", os.path.join("daclone", "vault") in x and "sealwiki-personal" not in x, x[:500])
    n_ = os.path.join(p, "private")
    os.makedirs(n_)
    open(os.path.join(n_, ".memoire"), "w").write("none\n")
    talk("declone3", p, "hello")
    talk("declone3", n_, "NONEFIG a word")
    hook_ = lambda s_, d_: subprocess.run([sys.executable, "-I", os.path.join(BIN, "requests_record.py"), "--hook"], input=json.dumps({"session_id": s_, "cwd": d_}), capture_output=True, text=True, env=ENV)
    hook_("declone3", n_)
    report("da", "(said in a folder marked none) not in the project", "NONEFIG" not in page(v, "log.md"))

    # a folder of projects opened by itself
    shelf_ = os.path.join(ENV["HOME"], "dev")
    for name_ in ("alpha", "beta"):
        os.makedirs(os.path.join(shelf_, name_))
        sh(os.path.join(shelf_, name_), "git init -q")
        sw("init", "--project", os.path.join(shelf_, name_), "--name", name_)
    a_ = os.path.join(shelf_, "alpha")
    time.sleep(1.1)
    talk("deshelf", shelf_, "SHELFKIWI add a page to alpha")
    tool("deshelf", shelf_, "Bash", {"command": "echo x > alpha/page.py"})
    tool("deshelf", shelf_, "Bash", {"command": jadd(os.path.join(a_, "vault"), "page.py", "Decision=page.py")})
    x = str(stop("deshelf", shelf_))
    hook_("deshelf", shelf_)
    report("da", "(folder of projects) no memory of its own, the request goes to the project", not os.path.exists(os.path.join(shelf_, "vault")) and "SHELFKIWI" in page(os.path.join(a_, "vault"), "log.md"), x[:400] + str(os.listdir(shelf_)))
    for k_, c_ in enumerate(("cd dev/alpha && ls", "cat dev/alpha/page.py")):
        talk("derel%d" % k_, ENV["HOME"], "RELKIWI%d question" % k_)
        tool("derel%d" % k_, ENV["HOME"], "Bash", {"command": c_})
        hook_("derel%d" % k_, ENV["HOME"])
        report("da", "(at home) a project reached by a relative path: " + c_, "RELKIWI%d" % k_ in page(os.path.join(a_, "vault"), "log.md") and "RELKIWI%d" % k_ not in page(mine_, "log.md"))

    # files a program leaves by running
    p, v = online("damade")
    open(os.path.join(p, "main.py"), "w").write("import os\nos.makedirs('__pycache__', exist_ok=True)\nopen('__pycache__/util.cpython-399.pyc', 'w').write('x')\nopen('.DS_Store', 'w').write('x')\n")
    sh(p, "git add -A; git commit -qm py")
    ready("demade", p, v)
    tool("demade", p, "Bash", {"command": "python3 main.py"})
    x = stop("demade", p)
    report("da", "(running a program) the files it leaves ask for no note", not blocked(x), str(x)[:400])

    # a memory busy for long: never written without its turn (0.6.2)
    p, v = online("dabusy")
    ready("debusy", p, v)
    talk("debusy", p, "BUSYPAPAYA please")
    code_ = """import os, sys
sys.path.insert(0, sys.argv[1])
import requests_record as r
v = os.path.realpath(sys.argv[2])
n = lambda: open(os.path.join(v, "log.md")).read().count("BUSYPAPAYA")
with r._Lock(v):
    r.record(os.path.dirname(v), ["debusy"], v, wait=0.3)
    held = (n(), sorted(r.FAILED))
r.FAILED.clear()
r.record(os.path.dirname(v), ["debusy"], v)
r.record(os.path.dirname(v), ["debusy"], v)
print(held, n(), sorted(r.FAILED))"""
    x = subprocess.run([sys.executable, "-c", code_, BIN, v], capture_output=True, text=True, env=ENV)
    report("da", "(memory busy) nothing written without its turn, it is said, then written once", x.stdout.strip() == "(0, ['debusy']) 1 []", x.stdout + x.stderr[-600:])

    talk("debusytwo", p, "TMPKIWI please")
    end_ = json.dumps({"session_id": "debusytwo", "cwd": p, "hook_event_name": "SessionEnd"})
    both_ = [subprocess.Popen([sys.executable, "-I", os.path.join(BIN, "requests_record.py"), "--hook"], stdin=subprocess.PIPE, env=dict(ENV, TMPDIR=tempfile.mkdtemp(dir=BANC)), text=True) for _ in range(4)]
    for one_ in both_:
        one_.stdin.write(end_)
        one_.stdin.close()
    for one_ in both_:
        one_.wait()
    report("da", "(windows with different TMPDIR) written once", page(v, "log.md").count("TMPKIWI") == 1, str(page(v, "log.md").count("TMPKIWI")))
    code_ = """import os, sys, time
sys.path.insert(0, sys.argv[1])
import requests_record as r
v = os.path.realpath(sys.argv[2])
import fcntl
h = open(r._Lock(v).path, "a")
fcntl.flock(h, fcntl.LOCK_EX)
t = time.time()
for s in "abcd":
    r.record(os.path.dirname(v), [s], v, wait=1)
print(time.time() - t < 2.5, len(r.FAILED))"""
    x = subprocess.run([sys.executable, "-c", code_, BIN, v], capture_output=True, text=True, env=ENV)
    report("da", "(memory busy) waited for once, not once per session", x.stdout.strip() == "True 4", x.stdout + x.stderr[-600:])

    # one old page brought back does not switch the copy off
    for k_, c_ in enumerate(("git checkout feat -- vault/overview.md", "git add -f vault/overview.md", "git checkout feat -- vault/overview.md && git commit -qm page")):
        p, v = map(os.path.realpath, (os.path.join(os.path.dirname(p), "daabort%d" % k_), os.path.join(os.path.dirname(p), "daabort%d" % k_, "vault")))
        if not os.path.isdir(v):
            break
        sw("keep-local", "--project", p)
        ready("deback%d" % k_, p, v)
        tool("deback%d" % k_, p, "Bash", {"command": c_})
        note_ = "BACKPAPAYA%d" % k_
        tool("deback%d" % k_, p, "Bash", {"command": jadd(v, note_, "Decision=x")})
        tool("deback%d" % k_, p, "Bash", {"command": "git clean -fdxq"})
        stop("deback%d" % k_, p)
        report("da", "(old page brought back, %d) the memory still comes back after a clean" % k_, note_ in page(v, "log.md"), str(sorted(os.listdir(v))) + sh(p, "git log --oneline -3; git branch").stdout)

    # a branch made before keep-local: git lets one leave it, and nothing is lost
    p, v = map(os.path.realpath, (os.path.join(os.path.dirname(p), "daabort1"), os.path.join(os.path.dirname(p), "daabort1", "vault")))
    sh(p, "git reset -q")
    main_ = sh(p, "git branch --show-current").stdout.strip()
    ready("deleave", p, v)
    tool("deleave", p, "Bash", {"command": jadd(v, "LEAVEKIWI", "Decision=x")})
    stop("deleave", p)
    tool("deleave", p, "Bash", {"command": "git checkout -q feat"})
    talk("deleave", p, "What does this branch do?")
    stop("deleave", p)
    start("deleave2", p)
    stop("deleave2", p)
    dirty_ = sh(p, "git status --porcelain -- vault").stdout
    tool("deleave2", p, "Bash", {"command": "git checkout -q " + main_})
    stop("deleave2", p)
    report("da", "(branch made before keep-local) git lets one leave it, the notes are back", sh(p, "git branch --show-current").stdout.strip() == main_ and "LEAVEKIWI" in page(v, "log.md"), main_ + "|" + dirty_ + "|" + sh(p, "git branch").stdout)

    ready("deleave3", p, v)
    tool("deleave3", p, "Bash", {"command": "git checkout -q feat"})
    ready("deleave3", p, v)
    x = tool("deleave3", p, "Bash", {"command": jadd(v, "OLDMANGO", "Decision=noted on the old branch")})
    y = "OLDMANGO" in page(v, "log.md")
    stop("deleave3", p)
    tool("deleave3", p, "Bash", {"command": "git checkout -q " + main_})
    stop("deleave3", p)
    t = page(v, "log.md")
    report("da", "(note taken on a branch made before keep-local) git lets one leave it, the note follows", y and sh(p, "git branch --show-current").stdout.strip() == main_ and "OLDMANGO" in t and "LEAVEKIWI" in t, str((x, y)) + sh(p, "git status --short; git branch").stdout)

    # git does not leave the old branch: the note stays in the log, the end of turn and the check are quiet
    ready("destay", p, v)
    tool("destay", p, "Bash", {"command": "git checkout -q feat"})
    ready("destay", p, v)
    for k_, c_ in enumerate(("git checkout -q -b stay1", "git checkout nosuch", "git checkout -q stay1", "git checkout HEAD README.md")):
        note_ = "STAYLEMON%d" % k_
        tool("destay", p, "Bash", {"command": jadd(v, note_, "Decision=x")})
        tool("destay", p, "Bash", {"command": c_})
        x = stop("destay", p)
        report("da", "(%s on an old branch) the note is still in the log, the turn ends" % c_, note_ in page(v, "log.md") and "block" not in str(x), str(x)[-300:])
    with open(os.path.join(v, "log.md"), "a") as handle:  # in an editor
        handle.write("\nHANDFIG\n")
    tool("destay", p, "Bash", {"command": "git checkout -q " + main_})
    report("da", "(a line written by hand in the log of an old branch) it is never erased", "HANDFIG" in page(v, "log.md"), sh(p, "git branch").stdout)
    sh(p, "git checkout -q -- vault/log.md")
    tool("destay", p, "Bash", {"command": "git checkout -q " + main_})
    stop("destay", p)
    t = page(v, "log.md")
    report("da", "(back from there) every note is in the log", all("STAYLEMON%d" % k_ in t for k_ in range(4)), sh(p, "git branch; git status --short").stdout)

    # a merge under way takes the log off the disk: no second memory is made
    tool("demerge", p, "Bash", {"command": "git checkout -q -b tosend feat"})
    with open(os.path.join(v, "overview.md"), "a") as handle:
        handle.write("changed elsewhere\n")
    sh(p, "git add -f vault/overview.md; git commit -qm elsewhere")
    tool("demerge", p, "Bash", {"command": "git merge --squash " + main_})
    gone_ = not os.path.exists(os.path.join(v, "log.md"))
    stop("demerge", p)
    x = os.path.exists(os.path.join(p, "project-memory")) or os.path.exists(os.path.join(p, ".memoire"))
    tool("demerge", p, "Bash", {"command": "git rm -rq --cached --ignore-unmatch vault; git commit -qm work"})
    stop("demerge", p)
    report("da", "(merge under way, the log is off the disk) no second memory, the first one is back", gone_ and not x and "STAYLEMON0" in page(v, "log.md"), str((gone_, x)) + sh(p, "git status --short; git branch; ls -a").stdout)
    tool("deadd", p, "Bash", {"command": "git checkout -q feat"})
    ready("deadd", p, v)
    tool("deadd", p, "Bash", {"command": jadd(v, "ADDPLUM", "Decision=x")})
    tool("deadd", p, "Bash", {"command": "echo z > zz.py; git checkout -q -b codeonly && git add zz.py && git commit -qm z"})
    stop("deadd", p)
    report("da", "(new branch and commit on an old one) the note is still in the log", "ADDPLUM" in page(v, "log.md"), sh(p, "git log --oneline -3").stdout)
    tool("deadd", p, "Bash", {"command": "echo z >> zz.py; git add zz.py && git commit -qm z2 && git checkout -q " + main_})
    stop("deadd", p)
    report("da", "(commit the code then leave, in one command) it goes through and the note follows", sh(p, "git branch --show-current").stdout.strip() == main_ and "ADDPLUM" in page(v, "log.md"), sh(p, "git status --short; git log --oneline -3").stdout)

    # a page brought back on purpose
    p, v = map(os.path.realpath, (os.path.join(os.path.dirname(p), "daabort0"), os.path.join(os.path.dirname(p), "daabort0", "vault")))
    tool("dec", p, "Bash", {"command": "git restore --source=feat vault/overview.md"})
    stop("dec", p)
    report("da", "(old project) a page restored by name stays as asked", "MINE" not in page(v, "overview.md") and "OLD" in page(v, "overview.md"), page(v, "overview.md")[-200:])

    # a worktree made while the memory was in git, then the memory leaves git
    p, v = online("daoldwt", old=True)
    sh(p, "git worktree add -q ../daoldwttree -b hotwt")
    wt = os.path.join(os.path.dirname(p), "daoldwttree")
    ready("dei", p, v)
    start("dej", wt)
    stop("dej", wt)
    sw("keep-local", "--project", p)
    sh(p, jadd(v, "AFTERKEEP", "Decision=x"))
    tool("dej", wt, "Bash", {"command": "git merge -q main"})
    start("dek", wt)
    x = tool("dek", wt, "Write", {"file_path": os.path.join(wt, "n.py"), "content": "x"})
    report("da", "(worktree older than keep-local, main merged in) it shares the memory of the project", x != "deny" and not os.path.exists(os.path.join(wt, "vault")) and "AFTERKEEP" in page(v, "log.md"), str(x) + str(os.listdir(wt)))

    # a newer version of a page on the way back
    p, v = online("danewer")
    ready("deg", p, v)
    sh(p, "git branch legacy; rm vault/.gitignore; git add -f vault; git commit -qm memory; rm -rf .git/sealwiki; git checkout -qb feat; echo FEATTODO >> vault/todo.md; git commit -qam ft; git checkout -q main")
    stop("deg", p)
    tool("deg", p, "Bash", {"command": "git checkout -q legacy"})
    stop("deg", p)
    open(os.path.join(v, "todo.md"), "a").write("LEGACYEDIT\n")
    stop("deg", p)
    tool("deg", p, "Bash", {"command": "git checkout -q feat"})
    x = ask("deg", p)
    report("da", "(page changed on two branches) the version of this branch stays, the other is kept and said", "FEATTODO" in page(v, "todo.md") and "LEGACYEDIT" not in page(v, "todo.md") and "LEGACYEDIT" in sh(p, "cat .git/sealwiki/memory/vault/before/todo.md").stdout and "todo.md" in x, x[:300])

    p, v = online("dapull", old=True)
    sh(p, "git push -q --no-verify origin main")
    q = os.path.join(os.path.dirname(p), "dapulltwo")
    sh(p, "git clone -q " + top_ + "/da-dapull.git " + q)
    ready("da5", q, os.path.join(q, "vault"))
    open(os.path.join(q, "vault", "todo.md"), "a").write("NOTPUSHED\n")
    sh(q, "git update-index --assume-unchanged vault/todo.md; git update-index --no-assume-unchanged vault/todo.md; git stash -q; git stash apply -q")
    sw("keep-local", "--project", p)
    sh(p, "git push -q origin main")
    sh(q, "git stash -q")
    tool("da5", q, "Bash", {"command": "git pull -q"})
    start("da6", q)
    report("da", "(pull of a commit that took the memory out of git) the memory of the other clone stays", "KIWI" in page(os.path.join(q, "vault"), "log.md") or page(os.path.join(q, "vault"), "log.md") == page(v, "log.md"), page(os.path.join(q, "vault"), "log.md")[-300:])

    # two copies of one folder, each with its own memory
    p, v = online("datwin")
    ready("da7", p, v)
    q = p + "copy"
    subprocess.run(["cp", "-R", p, q])
    for d_, w_ in ((p, "ONLYFIRST"), (q, "ONLYSECOND")):
        sh(d_, jadd(os.path.join(d_, "vault"), w_, "Decision=x"))
        sw("close", "--seal", "--project", d_, "--session", "none")
    sh(p, "git clean -fdxq")
    start("da8", p)
    t = page(v, "log.md")
    report("da", "(folder copied) each finds its own memory", "ONLYFIRST" in t and "ONLYSECOND" not in t, t[-300:])

    p, v = online("dawt")
    ready("da9", p, v)
    sh(p, "git worktree add -q ../dawttree -b hot")
    wt = os.path.join(os.path.dirname(p), "dawttree")
    start("daa", wt)
    sh(p, "git clean -fdxq")
    x = tool("daa", wt, "Bash", {"command": "echo x > q.py"})
    report("da", "(main checkout wiped) its worktree finds the memory", x != "deny" and os.path.exists(os.path.join(v, "log.md")), str(x))
    os.remove(os.path.join(v, "01-context", ".keep"))
    open(os.path.join(v, "02-decisions", "secret.md"), "w").write("SECRET\n")
    sh(p, jadd(v, "note", "Decision=x"))
    os.remove(os.path.join(v, "02-decisions", "secret.md"))
    sh(p, jadd(v, "note2", "Decision=x"))
    start("dab", p)
    report("da", "(page removed on purpose) it stays removed, also from the copy", "SECRET" not in sh(p, "cat vault/02-decisions/* .git/sealwiki/memory/vault/vault/02-decisions/*").stdout)

# db — the bridge (0.7.0): one notepad shared by every project
if run("db"):
    NOTES = os.path.join(HOME, "sealwiki-bridge", "notes.md")
    BRIDGE = "python3 " + os.path.join(BIN, "bridge.py")
    reads = lambda: open(NOTES, encoding="utf-8").read() if os.path.exists(NOTES) else ""
    page = lambda v_, n_: open(os.path.join(v_, n_), encoding="utf-8").read()
    a_, va = mkproj("dino")
    b_, vb = mkproj("shop")
    ready("db1", a_, va)
    report("db", "(nothing noted) the start says how to use it and creates nothing", "bridge.py" in start("db0", a_) and not os.path.exists(NOTES))
    before = page(va, "log.md")
    x = tool("db1", a_, "Bash", {"command": BRIDGE + ' "shop: the L\'été price is 12 €, `kept` as is"'.replace("`", "\\`")})
    report("db", "a note is written with its project, word for word", x != "deny" and "dino] shop: the L'été price is 12 €, `kept` as is" in reads(), reads())
    s = stop("db1", a_)
    report("db", "a note asks for no other note", not blocked(s) and page(va, "log.md") == before, s[:400])
    s = start("db2", b_)
    report("db", "the other project sees it at its start", "the L'été price is 12" in s and s.count("the L'été price") == 1, s[-600:])
    s = start("db3", HOME)
    report("db", "seen outside any project too", "the L'été price is 12" in s, s[-600:])
    ready("db2", b_, vb)
    x = tool("db2", b_, "Write", {"file_path": NOTES, "content": reads() + "- by hand"})
    s = stop("db2", b_)
    report("db", "edited like any file: allowed, no note asked, no memory made of it", x != "deny" and not blocked(s)
           and not os.path.exists(os.path.join(HOME, "sealwiki-bridge", "vault")), str(x) + s[:400])
    x = tool("db3", HOME, "Bash", {"command": BRIDGE + ' "from home"'})
    y = tool("db3", HOME, "Write", {"file_path": NOTES, "content": reads() + "- again\n"})
    s = stop("db3", HOME)
    report("db", "(from the home folder) same thing, on its own line", "deny" not in (x, y) and not blocked(s) and "- by hand\n- [" in reads()
           and not os.path.exists(os.path.join(HOME, "sealwiki-bridge", "vault")), str((x, y)) + s[:400] + reads())
    bare = os.path.join(BANC, "bare")
    os.makedirs(bare)
    start("db4", bare)
    x = tool("db4", bare, "Bash", {"command": BRIDGE + ' "from a new folder"'})
    report("db", "(folder without a memory) the note is written", x != "deny" and "from a new folder" in reads(), str(x))
    tool("db1", a_, "Bash", {"command": BRIDGE + ' "one" && echo x > ' + os.path.join(a_, "real.py")})
    s = stop("db1", a_)
    report("db", "a file written beside a note is still asked for", blocked(s) and "real.py" in s, s[:400])
    many = [subprocess.Popen(BRIDGE + ' "together %d."' % i, shell=True, cwd=a_, env=ENV, stdout=subprocess.DEVNULL) for i in range(20)]
    [m.wait() for m in many]
    report("db", "twenty windows at once: twenty notes", all("together %d.\n" % i in reads() for i in range(20)), reads()[-900:])
    empty = subprocess.run(BRIDGE + ' "  "', shell=True, cwd=a_, env=ENV, capture_output=True, text=True)
    report("db", "an empty note is refused", empty.returncode == 2, empty.stderr)
    open(NOTES, "a").write("".join("- line %d %s\n" % (i, "é" * 90) for i in range(300)))
    one = subprocess.run([sys.executable, "-I", os.path.join(BIN, "bridge.py"), "--hook"], input="{}", capture_output=True, text=True, env=ENV)
    told = json.loads(one.stdout)["hookSpecificOutput"]["additionalContext"]
    report("db", "a long notepad: the newest notes, under what Claude Code cuts, and it says so", len(told) < 10000 and "line 299" in told and "line 1 " not in told and "Too long" in told, len(told))
    os.chmod(NOTES, 0)
    out = start("db5", a_)
    os.chmod(NOTES, 0o644)
    report("db", "notes that cannot be read are not called empty", os.geteuid() == 0 or "cannot be read" in out and "It is empty" not in out, out[-500:])
    here = "python3 " + os.path.join(BIN, "bridge.py") + " <<'END'\nit's $50, `date` and \"x\"; git commit -m no > %s\nsecond line\nEND" % os.path.join(b_, "z.py")
    stop("db2", b_)
    x = tool("db2", b_, "Bash", {"command": here})
    s = stop("db2", b_)
    report("db", "a note given as the start shows it is kept word for word, and is no gesture", x != "deny" and "it's $50, `date` and \"x\"; git commit -m no" in reads() and "\n  second line\n" in reads() and not blocked(s), reads()[-400:] + s[:300])
    tool("db2", b_, "Bash", {"command": here + "\necho x > beside.py"})
    s = stop("db2", b_)
    report("db", "a file written after such a note is still asked for", blocked(s) and "beside.py" in s, s[:300])
    for k, cmd in enumerate((BRIDGE + ' "MYNOTE the file ' + b_ + '/index.html is late"', BRIDGE + " <<'END'\nMYNOTE " + b_ + "/index.html is late\nEND",
                             'echo "see ' + b_ + '/z.txt" | ' + BRIDGE, "sed -i.bak 's#" + b_ + "/index.html#x#' ~/sealwiki-bridge/notes.md")):
        ses = "db6%d" % k
        start(ses, HOME)
        prompt(ses, HOME, "MYDOCTOR%d said to rest, note in the bridge that the site is late" % k)
        tool(ses, HOME, "Bash", {"command": cmd})
        stop(ses, HOME)
        fire("SessionEnd", {"session_id": ses, "cwd": HOME, "hook_event_name": "SessionEnd", "reason": "exit", "transcript_path": ""}, HOME)
        mine = page(os.path.join(HOME, "sealwiki-personal", "vault"), "log.md")
        report("db", "the project a note talks about does not get the request (%d)" % k, "MYDOCTOR%d" % k in mine and "MYDOCTOR%d" % k not in page(vb, "log.md"), mine[-300:])
    ses = "db7"
    start(ses, HOME)
    prompt(ses, HOME, "WORKED there and noted")
    tool(ses, HOME, "Bash", {"command": BRIDGE + ' "x" && ' + jadd(vb, "beside a note", "Decision=done")})
    stop(ses, HOME)
    fire("SessionEnd", {"session_id": ses, "cwd": HOME, "hook_event_name": "SessionEnd", "reason": "exit", "transcript_path": ""}, HOME)
    report("db", "the work beside a note still says which project", "WORKED there" in page(vb, "log.md"), page(vb, "log.md")[-300:])
    gone = os.path.join(BANC, "gone")
    os.makedirs(gone)
    subprocess.run("rmdir " + gone + "; " + BRIDGE + " '--- 👍'", shell=True, cwd=gone, env=ENV)
    report("db", "a note is kept from an erased folder, whatever its text", "] --- 👍" in reads(), reads()[-200:])
    ENV["SEALWIKI_BRIDGE"] = os.path.join(a_, "notepad")
    ready("db9", a_, va)
    tool("db9", a_, "Bash", {"command": BRIDGE + ' "inside a project"'})
    s = stop("db9", a_)
    del ENV["SEALWIKI_BRIDGE"]
    report("db", "(notepad placed in a project) a note asks for nothing", not blocked(s) and "inside a project" in open(os.path.join(a_, "notepad", "notes.md")).read(), s[:300])
    os.remove(os.path.join(HOME, "sealwiki-bridge", ".gitignore"))
    open(os.path.join(HOME, "sealwiki-bridge", "mine.md"), "w").write("x")
    subprocess.run(["git", "init", "-q", HOME], env=ENV)
    start("db8", a_)
    seen_ = subprocess.run(["git", "-C", HOME, "status", "--short", "-uall"], env=ENV, capture_output=True, text=True).stdout
    report("db", "git never sees the notes nor the session journals, and still sees the user's files", "notes.md" not in seen_ and ".sealwiki/" not in seen_ and "mine.md" in seen_, seen_[:600])

shutil.rmtree(BANC, ignore_errors=True)
print("ALL PASS (%d)" % len(results) if all(results) else "FAIL (%d/%d)" % (sum(results), len(results)))
sys.exit(0 if all(results) else 1)
