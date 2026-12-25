"""Self-tests of public/bin/r1_rules.py: python3 tests/run.py r1_rules"""



APPENDED = re.compile(r"APPENDED entry \d+ to ([^\s\\\"]+)")


def gesture_text(command):
    """The text a pending gesture is named by: the command STARTING AT the gesture itself,
    not at the head of the command (2026-12-08, lot 8). A commit that comes after a long
    preparation was named by that preparation ("echo step00..."), so no entry naming the
    commit could ever settle it. When the gesture was found in a wrapped payload
    (sh -c, bash -c, eval), the text starts in that payload. Spaces reduced, 120 characters
    at most. With no gesture found, the old text: the head of the command."""
    return gesture_full(command)[:120]


def landed_in(response):
    """Return the filename from an APPENDED response, or empty string if not found."""
    match = APPENDED.search(response)
    if match:
        return match.group(1)
    return ""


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
    expected2 = [True, True, False, False, ["/a/vault", "/b/vault"], [], ["/a/b/vault"], ["/a b/vault"], ["/a b/vault"], ["/a b/vault"], ["/a b/c/vault"]]
    got2 = [
        is_log_call(LOG),
        is_log_call("cd /p && python3 journal_add.py --vault v"),
        is_log_call("grep -n vault public/bin/journal_add.py"),
        is_log_call('python3 -c "import journal_add.py"'),
        log_vaults('python3 journal_add.py --vault "/a/vault" --title t ; python3 journal_add.py --vault /b/vault --title u'),
        log_vaults("sed -n 1p journal_add.py --vault /a/vault"),
        log_vaults("python3 journal_add.py --vault $PWD/vault", "/a/b"),
        log_vaults("python3 journal_add.py --vault '/a b/vault' --title t"),
        log_vaults('P="/a b"; V="$P/vault"; python3 journal_add.py --vault "$V" --title t'),
        log_vaults("python3 journal_add.py --vault /a\\ b/vault --title t"),
        log_vaults('python3 journal_add.py --vault "$PWD/vault"', "/a b/c"),
    ]
    if got2 == expected2:
        print("PASS 2 is_log_call/log_vaults: expected " + repr(expected2) + " got " + repr(got2))
    else:
        print("FAIL 2 is_log_call/log_vaults: expected " + repr(expected2) + " got " + repr(got2))
        failures += 1

    # Test 2b (2026-12-09, 0.4.8 lot 32): env assignments before python3 and options after it
    expected2b = [True, True, True, True, False]
    got2b = [
        is_log_call("PYTHONPYCACHEPREFIX=$(mktemp -d) python3 a/journal_add.py --vault v --title t"),
        is_log_call("X=1 python3 a/journal_add.py --vault v --title t"),
        is_log_call("cd p && X=1 python3 journal_add.py --vault v --title t"),
        is_log_call("python3 -I a/journal_add.py --vault v --title t"),
        is_log_call("echo X=1 python3 journal_add.py --vault v --title t"),
    ]
    if got2b == expected2b:
        print("PASS 2b is_log_call env prefix and options: expected " + repr(expected2b) + " got " + repr(got2b))
    else:
        print("FAIL 2b is_log_call env prefix and options: expected " + repr(expected2b) + " got " + repr(got2b))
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

    # Test 9: a gesture hidden in a wrapper is seen (2026-12-08)
    expected9 = ["git commit", "git tag", "git commit", "", "", "git push"]
    got9 = [
        gesture_in("sh -c 'git commit -m x'"),
        gesture_in("eval 'git tag v9'"),
        gesture_in("echo 'git commit' | sh"),
        gesture_in("echo 'git commit is fine'"),
        gesture_in("bash -c 'ls'"),
        gesture_in('sh -c \'bash -c "git push origin main"\''),
    ]
    if got9 == expected9:
        print("PASS 9 gesture_in wrappers: expected " + repr(expected9) + " got " + repr(got9))
    else:
        print("FAIL 9 gesture_in wrappers: expected " + repr(expected9) + " got " + repr(got9))
        failures += 1

    # Test 9b: wrapped_payloads reads the wrapped text, and never raises on an unreadable command
    expected9b = [["git commit -m x"], ["git commit"], [], ["echo secret > b.txt"], []]
    got9b = [
        wrapped_payloads("sh -c 'git commit -m x'"),
        wrapped_payloads("echo 'git commit' | sh"),
        wrapped_payloads("echo 'unterminated"),
        wrapped_payloads("bash -c 'echo secret > b.txt'"),
        wrapped_payloads(None),
    ]
    if got9b == expected9b:
        print("PASS 9b wrapped_payloads: expected " + repr(expected9b) + " got " + repr(got9b))
    else:
        print("FAIL 9b wrapped_payloads: expected " + repr(expected9b) + " got " + repr(got9b))
        failures += 1

    # Test 10: entry_text is what the entry itself says: title and field values
    expected10 = ["commit fix Decision=d", "t", "", "a b Decision=x=y"]
    got10 = [
        entry_text('python3 journal_add.py --vault /w/vault --title "commit fix" --field Decision=d'),
        entry_text("python3 journal_add.py --title t"),
        entry_text("ls -la"),
        entry_text("python3 journal_add.py --title 'a b' --field 'Decision=x=y'"),
    ]
    if got10 == expected10:
        print("PASS 10 entry_text: expected " + repr(expected10) + " got " + repr(got10))
    else:
        print("FAIL 10 entry_text: expected " + repr(expected10) + " got " + repr(got10))
        failures += 1

    # Test 11: a finished MCP call that writes is a gesture; a read tool or a sealwiki tool is not
    def mcp_before(ident, tool, args):
        return {"ts": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                "event": "tool_before", "tool": tool, "id": ident, "input": json.dumps(args)}

    def mcp_after(ident):
        return {"event": "tool_after", "tool": "mcp__filesystem__write_file", "id": ident}

    WRITE_MCP = [mcp_before("m1", "mcp__filesystem__write_file", {"path": "/w/c.txt", "content": "c"}), mcp_after("m1")]
    READ_MCP = [mcp_before("m2", "mcp__filesystem__read_file", {"path": "/w/c.txt"}), mcp_after("m2")]
    SEALWIKI_MCP = [mcp_before("m3", "mcp__sealwiki__journal_add", {"vault": "/w/vault", "title": "t"}), mcp_after("m3")]
    expected11 = [["filesystem write_file"], [], []]
    got11 = [missing_log(WRITE_MCP), missing_log(READ_MCP), missing_log(SEALWIKI_MCP)]
    if got11 == expected11:
        print("PASS 11 missing_log MCP write tool: expected " + repr(expected11) + " got " + repr(got11))
    else:
        print("FAIL 11 missing_log MCP write tool: expected " + repr(expected11) + " got " + repr(got11))
        failures += 1

    # an entry naming the server settles the MCP gesture it names
    LOG_MCP = 'python3 public/bin/journal_add.py --vault /w/vault --title "filesystem write settled" --field Decision=d'
    MCP_THEN_LOG = WRITE_MCP + [before("m4", LOG_MCP), after("m4", LOG_SUCCESS)]
    expected11b = []
    got11b = missing_log(MCP_THEN_LOG, landed=landed_true)
    if got11b == expected11b:
        print("PASS 11b missing_log MCP settled: expected " + repr(expected11b) + " got " + repr(got11b))
    else:
        print("FAIL 11b missing_log MCP settled: expected " + repr(expected11b) + " got " + repr(got11b))
        failures += 1

    # Test 12: a journal call inside a longer command settles only what its entry names (2026-12-08)
    MIXED_UNNAMED = 'git commit -m a; python3 public/bin/journal_add.py --vault /w/vault --title "note" --field Decision=nothing'
    MIXED_NAMED = 'git commit -m a; python3 public/bin/journal_add.py --vault /w/vault --title "commit a" --field Decision=d'
    expected12 = [["git commit -m a"], []]
    got12 = [
        missing_log([before("n1", MIXED_UNNAMED), after("n1", LOG_SUCCESS)], landed=landed_true),
        missing_log([before("n2", MIXED_NAMED), after("n2", LOG_SUCCESS)], landed=landed_true),
    ]
    if got12 == expected12:
        print("PASS 12 missing_log journal call inside a command: expected " + repr(expected12) + " got " + repr(got12))
    else:
        print("FAIL 12 missing_log journal call inside a command: expected " + repr(expected12) + " got " + repr(got12))
        failures += 1

    # Test 13: the app's own MCP servers (ccd_*, Claude_*) are never write gestures (2026-12-08)
    expected13 = ["", "", "filesystem write_file"]
    got13 = [
        mcp_gesture("mcp__ccd_turn__update_plan"),
        mcp_gesture("mcp__Claude_Browser__update_page"),
        mcp_gesture("mcp__filesystem__write_file"),
    ]
    if got13 == expected13:
        print("PASS 13 mcp_gesture app tools: expected " + repr(expected13) + " got " + repr(got13))
    else:
        print("FAIL 13 mcp_gesture app tools: expected " + repr(expected13) + " got " + repr(got13))
        failures += 1

    # Test 14: said_decision reads a decision said in the conversation (2026-12-08)
    long_text = "voila un tres long preambule qui depasse largement la taille attendue " \
                "et l on decide de garder SQLite pour toute la suite du projet"
    expected14 = [True, "", True, "", "", True, True, True, True]
    got14 = [
        said_decision("OK, we decided: we go with SQLite") != "",
        said_decision("Can you show me app.py?"),
        said_decision("je valide ce changement") != "",
        said_decision("NATURE: retouche\nje valide"),
        said_decision("> on garde SQLite"),
        said_decision("j'ai d" + chr(233) + "cid" + chr(233) + " de garder SQLite") != "",  # accents via chr(): the source stays ASCII
        said_decision("c'est decide : on part sur SQLite") != "",
        said_decision("desormais on ne touche plus au schema") != "",
        0 < len(said_decision(long_text)) <= 60,
    ]
    if got14 == expected14:
        print("PASS 14 said_decision: expected " + repr(expected14) + " got " + repr(got14))
    else:
        print("FAIL 14 said_decision: expected " + repr(expected14) + " got " + repr(got14))
        failures += 1

    # Test 15: a decision said in a prompt is a pending gesture, settled by the first accepted
    # entry after it that names it (2026-12-08, lot 2: the entry must say what it settles)
    now = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    PROMPT_SAID = [{"ts": now, "event": "prompt", "text": "on garde SQLite"}]
    LOG_SAID = 'python3 public/bin/journal_add.py --vault /w/vault --title "storage" --field Decision=SQLite kept'
    SAID_THEN_LOG = PROMPT_SAID + [before("s1", LOG_SAID), after("s1", LOG_SUCCESS)]
    got15a = missing_log(PROMPT_SAID)
    got15b = missing_log(SAID_THEN_LOG, landed=landed_true)
    if (len(got15a) == 1 and got15a[0].startswith("decision said: ") and "on garde SQLite" in got15a[0]
            and got15b == []):
        print("PASS 15 missing_log decision said: expected 1 said gesture then [] got " + repr(got15a) + " / " + repr(got15b))
    else:
        print("FAIL 15 missing_log decision said: expected ['decision said: ...'] then [] got " + repr(got15a) + " / " + repr(got15b))
        failures += 1

    # Test 16: "garde-fou" is not a decision said in the conversation (2026-12-08, lot 7):
    # the marker "on garde" sits inside "son garde-fou" but is neither a whole word nor followed by a space
    got16 = said_decision("dans son garde-fou de fin de tour")
    if got16 == "":
        print("PASS 16 said_decision garde-fou: expected '' got " + repr(got16))
    else:
        print("FAIL 16 said_decision garde-fou: expected '' got " + repr(got16))
        failures += 1

    # Test 17: gesture_text names a gesture by its verb, not by the head of the command (2026-12-08, lot 8)
    LONG_PREP = "echo a > /dev/null; " * 8 + "git commit -qm x"
    expected17 = [True, True, "git commit -qm feat-long", "ls -la", 120, "git commit -m x"]
    got17 = [
        gesture_text(LONG_PREP).startswith("git commit"),
        gesture_text("sh -c 'git push origin main'").startswith("git push"),
        gesture_text("git add a.txt && git commit -qm feat-long"),
        gesture_text("ls -la"),  # no gesture: the old text, the head of the command
        len(gesture_text("git commit -m " + "z" * 200)),  # 120 characters at most
        gesture_text("git   commit\n -m x"),  # spaces reduced
    ]
    if got17 == expected17:
        print("PASS 17 gesture_text: expected " + repr(expected17) + " got " + repr(got17))
    else:
        print("FAIL 17 gesture_text: expected " + repr(expected17) + " got " + repr(got17))
        failures += 1

    # Test 18: missing_log reports the long command by its commit, and an entry naming it settles it
    LONG_THEN_LOG = [before("q1", LONG_PREP), after("q1"), before("q2", LOG), after("q2", LOG_SUCCESS)]
    expected18 = [["git commit -qm x"], []]
    got18 = [missing_log([before("q0", LONG_PREP), after("q0")]),
             missing_log(LONG_THEN_LOG, landed=landed_true)]
    if got18 == expected18:
        print("PASS 18 missing_log long command named by its gesture: expected " + repr(expected18) + " got " + repr(got18))
    else:
        print("FAIL 18 missing_log long command named by its gesture: expected " + repr(expected18) + " got " + repr(got18))
        failures += 1

    # Test 19: two MCP write calls are two gestures, each named by its target (2026-12-08, lot 1):
    # an entry naming one.txt settles one.txt only, never two.txt
    MCP_ONE = mcp_before("t1", "mcp__filesystem__write_file", {"path": "/w/one.txt", "content": "1"})
    MCP_TWO = mcp_before("t2", "mcp__filesystem__write_file", {"path": "/w/two.txt", "content": "2"})
    TWO_WRITES = [MCP_ONE, mcp_after("t1"), MCP_TWO, mcp_after("t2")]
    LOG_ONE = 'python3 public/bin/journal_add.py --vault /w/vault --title "filesystem write_file one.txt" --field Files=one.txt'
    expected19 = [
        "filesystem write_file two.txt",
        ["filesystem write_file one.txt", "filesystem write_file two.txt"],
        ["filesystem write_file two.txt"],
    ]
    got19 = [
        mcp_gesture("mcp__filesystem__write_file", MCP_TWO),
        missing_log(TWO_WRITES),
        missing_log(TWO_WRITES + [before("t3", LOG_ONE), after("t3", LOG_SUCCESS)], landed=landed_true),
    ]
    if got19 == expected19:
        print("PASS 19 mcp_gesture target: expected " + repr(expected19) + " got " + repr(got19))
    else:
        print("FAIL 19 mcp_gesture target: expected " + repr(expected19) + " got " + repr(got19))
        failures += 1

    # Test 20: a conditional is not a decision said in the conversation (2026-12-08, lot 2);
    # accents built with chr(): the source stays ASCII
    got20 = said_decision("Si quelqu'un demande si on garde l'ancien format, r" + chr(233) + "ponds non.")
    if got20 == "":
        print("PASS 20 said_decision conditional: expected '' got " + repr(got20))
    else:
        print("FAIL 20 said_decision conditional: expected '' got " + repr(got20))
        failures += 1

    # Test 21: "je choisis" is a decision marker and the excerpt keeps the whole sentence,
    # no letter lost (2026-12-08, lot 2)
    got21 = said_decision("Je choisis PostgreSQL pour ce projet.")
    if "PostgreSQL pour ce projet." in got21:
        print("PASS 21 said_decision je choisis: expected a sentence holding 'PostgreSQL pour ce projet.' got " + repr(got21))
    else:
        print("FAIL 21 said_decision je choisis: expected a sentence holding 'PostgreSQL pour ce projet.' got " + repr(got21))
        failures += 1

    # Test 22: a marker cited between angle quotes is not a decision said (2026-12-08, lot 2)
    got22 = said_decision("Le rapport cite " + chr(171) + " je valide " + chr(187) + " comme exemple.")
    if got22 == "":
        print("PASS 22 said_decision quoted marker: expected '' got " + repr(got22))
    else:
        print("FAIL 22 said_decision quoted marker: expected '' got " + repr(got22))
        failures += 1

    # Test 23: a said decision is settled only by an entry naming one of its distinctive words
    # (2026-12-08, lot 2): an unrelated entry leaves it pending, an entry about SQLite settles it
    UNRELATED = 'python3 public/bin/journal_add.py --vault /w/vault --title "README typo" --field Decision=spelling fixed'
    ABOUT = 'python3 public/bin/journal_add.py --vault /w/vault --title "storage" --field Decision=SQLite instead of JSON'
    PROMPT_Q = [{"ts": now, "event": "prompt", "text": "OK, we decided: we go with SQLite, not JSON."}]
    expected23 = [["decision said: OK, we decided: we go with SQLite, not JSON."], []]
    got23 = [
        missing_log(PROMPT_Q + [before("v1", UNRELATED), after("v1", LOG_SUCCESS)], landed=landed_true),
        missing_log(PROMPT_Q + [before("v1", UNRELATED), after("v1", LOG_SUCCESS),
                                before("v2", ABOUT), after("v2", LOG_SUCCESS)], landed=landed_true),
    ]
    if got23 == expected23:
        print("PASS 23 missing_log decision settled by its words: expected " + repr(expected23) + " got " + repr(got23))
    else:
        print("FAIL 23 missing_log decision settled by its words: expected " + repr(expected23) + " got " + repr(got23))
        failures += 1

    # Test 24: an MCP action that acts under another verb is a gesture (execute_sql,
    # send_message); an action that only reads is not, even when a write word sits inside it
    # (get_settings, list_runs) (2026-12-08, 0.4.2 lot 4)
    expected24 = ["postgres execute_sql", "chat send_message", "", ""]
    got24 = [
        mcp_gesture("mcp__postgres__execute_sql"),
        mcp_gesture("mcp__chat__send_message"),
        mcp_gesture("mcp__x__get_settings"),
        mcp_gesture("mcp__x__list_runs"),
    ]
    if got24 == expected24:
        print("PASS 24 mcp_gesture mutating verbs and read actions: expected " + repr(expected24) + " got " + repr(got24))
    else:
        print("FAIL 24 mcp_gesture mutating verbs and read actions: expected " + repr(expected24) + " got " + repr(got24))
        failures += 1

    # Test 25: a Bash call whose target is unknown is not a write when its two snapshots ran
    # and saw no change (snap_writes [] on the tool_after line); without a snapshot it stays
    # a write (2026-12-08, 0.4.2 lot 4)
    import shutil
    import tempfile
    base25 = os.path.realpath(tempfile.mkdtemp(prefix="sealwiki-r1-unknown-"))
    proj25 = os.path.join(base25, "proj")
    os.makedirs(os.path.join(proj25, "vault"))
    UNKNOWN_CMD = 'echo x > "$OUT"'  # a target the rule cannot name (0.5)

    def before_unknown(ident):
        return dict(before(ident, UNKNOWN_CMD), cwd=proj25)

    def after_framed(ident):
        return dict(after(ident), cwd=proj25, snap_writes=[])

    got25 = [
        missing_log([before_unknown("u1"), after_framed("u1")]),
        missing_log([before_unknown("u2"), after("u2")]),
    ]
    ok25 = got25[0] == [] and len(got25[1]) == 1 and got25[1][0].startswith("write: <cible inconnue>")
    if ok25:
        print("PASS 25 unknown target framed by unchanged snapshots: expected [] then a write line got " + repr(got25))
    else:
        print("FAIL 25 unknown target framed by unchanged snapshots: expected [] then a write line got " + repr(got25))
        failures += 1
    shutil.rmtree(base25, ignore_errors=True)

    # Test 26: a closing command with an env-var assignment in front of python3 or with a python3
    # option (-I) is still the closing, never a gesture (2026-12-09, 0.4.8 lot 34); the same text
    # carried as the argument of another command (echo ...) stays a gesture
    expected26 = [True, True, True, False]
    got26 = [
        is_close_command("python3 -I /a/public/bin/sealwiki.py close --check --project /p"),
        is_close_command("PYTHONPYCACHEPREFIX=/tmp/x python3 /a/public/bin/sealwiki.py close --seal --project /p"),
        is_close_command("X=1 python3 -I /a/public/bin/verrou.py close --project /p"),
        is_close_command("echo python3 -I sealwiki.py close --check"),
    ]
    if got26 == expected26:
        print("PASS 26 is_close_command env prefix and python3 option: expected " + repr(expected26) + " got " + repr(got26))
    else:
        print("FAIL 26 is_close_command env prefix and python3 option: expected " + repr(expected26) + " got " + repr(got26))
        failures += 1

    # Test 27: a field written --field Cle="value with spaces" is read whole, quotes dropped
    # (2026-12-09, 0.4.8 lot 35): the shell passes Decision=write a.txt, b.json, c.txt as ONE
    # argument; today's forms --field 'Cle=valeur' and --field "Cle=valeur" read as before
    expected27 = [
        'create files Decision=write a.txt, b.json, c.txt Why=x y',
        't Decision=a b Why=c d',
    ]
    got27 = [
        entry_text('python3 j/journal_add.py --vault v --title "create files" --field Decision="write a.txt, b.json, c.txt" --field Why="x y"'),
        entry_text("python3 j/journal_add.py --vault v --title t --field 'Decision=a b' --field \"Why=c d\""),
    ]
    if got27 == expected27:
        print("PASS 27 entry_text quoted field value with spaces: expected " + repr(expected27) + " got " + repr(got27))
    else:
        print("FAIL 27 entry_text quoted field value with spaces: expected " + repr(expected27) + " got " + repr(got27))
        failures += 1

    # Test 28: a finished Bash call that shows everything it runs is not opaque (2026-12-10, lot 41):
    # inline code carrying no gesture, and a write whose target the command resolves outside the
    # project (a scratchpad under a temp folder), are not gestures; a script run by its name stays
    # opaque, and so does a gesture carried by inline code.
    base28 = os.path.realpath(tempfile.mkdtemp(prefix="sealwiki-r1-transparent-"))
    proj28 = os.path.join(base28, "proj")
    os.makedirs(os.path.join(proj28, "vault"))
    os.makedirs(os.path.join(proj28, ".git"))
    scratch28 = os.path.join(base28, "scratch")

    def unframed28(ident):
        return dict(after(ident), cwd=proj28, snap_tried=True)  # no snap_writes: never framed

    got28 = [
        opaque_call(unframed28("r1"),
                    'cd %s && python3 -c "import json;print(len(json.load(open(%r))))"' % (proj28, "f.json"), {}),
        opaque_call(unframed28("r2"),
                    "cd %s && S=%s; mkdir -p $S; printf 'x' > $S/rouge.md" % (proj28, scratch28), {}),
        opaque_call(unframed28("r3"), "bash gen.sh", {}),
        opaque_call(unframed28("r4"), "python3 -c \"import os;os.system('git commit -m x')\"", {}),
    ]
    expected28 = [False, False, True, True]
    if got28 == expected28:
        print("PASS 28 transparent read and scratchpad write are not opaque: expected " + repr(expected28) + " got " + repr(got28))
    else:
        print("FAIL 28 transparent read and scratchpad write are not opaque: expected " + repr(expected28) + " got " + repr(got28))
        failures += 1
    shutil.rmtree(base28, ignore_errors=True)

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
