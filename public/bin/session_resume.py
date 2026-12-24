#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""session_resume.py - SessionStart hook: inject the project resume into the session."""

import sys
import os
import shlex
import json
import tempfile
import shutil
import subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import resume_cmd

NOTICE = (
    "NAME      session_resume.py - SessionStart hook: when the folder has a vault, injects the resume (journal entries by title, open todos, pages to reread) into additionalContext.\n"
    "READS     stdin hook JSON (cwd); cwd/vault through resume_cmd._build_resume_lines (overview.md, todo.md, log.md, SCHEMA.md). Never the vault of the last mounted project.\n"
    "WRITES    nothing: one JSON object on stdout (hookSpecificOutput.additionalContext) holding one PART of the resume. The resume is cut into at most 3 parts of 9500 characters (Claude Code caps each additionalContext at 10000); --part N prints part N (N = 1, 2 or 3; default 1), nothing when part N does not exist; when there is more than one part, each part starts with the line '[reprise <N>/<total>]'. Past RESUME_LIMIT (3 x 9500), pointers to the vault files replace the text; the fallback shrinks until the resume fits in 3 parts, so no tail is lost. Nothing when cwd has no vault. Exit 0 in every case; an exception prints one line on stderr and injects nothing.\n"
    "EXAMPLE   echo '{\"cwd\": \"~/projects/demo\"}' | python3 session_resume.py --part 2\n"
    "PITFALLS  2026-11-14 the resume was a manual command only, so a new session started from memory of the last one; the hook injects it at startup.\n"
    "          2026-12-03 Claude Code caps each additionalContext at 10000 characters: one hook could only carry 5000 and dropped journal entries. hooks.json now runs this script three times, --part 1, --part 2, --part 3, so the resume reaches 3 x 9500 characters.\n"
    "          2026-11-14 resume_cmd falls back to the vault recorded by the last mount; this hook never does: it reads only cwd/vault, so a folder without a vault gets no resume.\n"
    "          When the log chain is broken, part 1 carries only the two REPRISE BLOQUÉE lines; parts 2 and 3 print nothing.\n"
)

PART_LIMIT = 9500
PARTS = 3
RESUME_LIMIT = PART_LIMIT * PARTS
# Room kept inside RESUME_LIMIT for the pointer block written at the end.
POINTER_RESERVE = 200
FULL_HANDOFF_LINE = "run python3 " + os.path.join(os.path.dirname(os.path.abspath(__file__)), "resume_cmd.py") + " for the full handoff"
CHAIN_BROKEN_TEXT = (
    "REPRISE BLOQUÉE : la chaîne du journal est cassée, la reprise normale n'est pas injectée.\n"
    "Pour corriger sans perdre une seule entrée : python3 " + shlex.quote(os.path.join(os.path.dirname(os.path.abspath(__file__)), "sealwiki.py")) + " repair, dans le dossier du projet."
)


def parts(text):
    """Split the resume text into chunks of at most PART_LIMIT characters,
    cutting only between two lines. A line longer than PART_LIMIT is cut at
    PART_LIMIT. Returns a list of chunks."""
    chunks = []
    current = []
    current_len = 0  # len("\n".join(current))

    def flush():
        nonlocal current, current_len
        if current:
            chunks.append("\n".join(current))
            current = []
            current_len = 0

    for line in text.split("\n"):
        while len(line) > PART_LIMIT:
            flush()
            chunks.append(line[:PART_LIMIT])
            line = line[PART_LIMIT:]
        extra = len(line) if not current else 1 + len(line)
        if current and current_len + extra > PART_LIMIT:
            flush()
            current.append(line)
            current_len = len(line)
        else:
            current.append(line)
            current_len += extra
    flush()
    return chunks


def _split_resume_sections(lines):
    """Split resume lines into (head, sections): head holds the lines before
    the first '## ' section; sections is a list of [header, body_lines]."""
    head = []
    sections = []
    current = None
    for line in lines:
        if line.startswith("## "):
            current = [line, []]
            sections.append(current)
        elif current is None:
            head.append(line)
        else:
            current[1].append(line)
    return head, sections


def _journal_entry_blocks(body):
    """Group entry lines into blocks; each block starts with its '### ' title."""
    blocks = []
    current = None
    for line in body:
        if line.startswith("### "):
            current = [line]
            blocks.append(current)
        elif current is not None:
            current.append(line)
    return blocks


def _fallback_resume(lines, budget=None):
    """Build the capped resume, in this order: the carrier lines (the session
    rules, the Log line), then the journal entries: the convention entries
    (titles holding "convention") first, then the other entries newest first.
    The last entry is never truncated; the convention entries are truncated
    last; the other entries are dropped first. Then open todos, then where we
    stand, then pointers to what did not fit. An entry is added whole or not
    at all, never cut mid-line."""
    if budget is None:
        budget = RESUME_LIMIT - POINTER_RESERVE
    head, sections = _split_resume_sections(lines)
    rules = recent = todos = stand = None
    for header, body in sections:
        if header.startswith("## Rules for this session"):
            rules = body
        elif header.startswith("## Recent decisions"):
            recent = body
        elif header.startswith("## Open todos"):
            todos = body
        elif header.startswith("## Where we stand"):
            stand = body

    out = []

    def add(line):
        if len("\n".join(out + [line])) <= budget:
            out.append(line)
            return True
        return False

    # 1. Carrier lines: the resume title, the Log line, the session rules.
    if head:
        add(head[0])
    for line in head:
        if line.startswith("Log:") or line.startswith("LOG CHAIN BROKEN"):
            add(line)
            break
    if rules is not None:
        add("## Rules for this session")
        for line in rules:
            add(line)

    # 2. Journal entries: conventions first, then the rest newest first.
    # The last entry is kept whatever the budget; a convention entry is kept
    # whole if it still fits once the last entry is reserved; the other
    # entries are dropped first, whole or not at all.
    blocks = _journal_entry_blocks(recent or [])
    said = [b for b in blocks if not b[0].endswith("Demandes de la session")]
    last_block = (said or blocks or [None])[-1]  # the last decision, not the last requests (0.5.9)
    conv_blocks = [b for b in blocks if "convention" in b[0][4:].lower()]
    conv_ids = set(id(b) for b in conv_blocks)
    other_blocks = [b for b in blocks
                    if b is not last_block and id(b) not in conv_ids]

    kept_conv = []
    kept_recent = []
    if last_block is not None and id(last_block) not in conv_ids:
        kept_recent.append(last_block)

    def fits(block):
        flat = out + [line for b in kept_conv + kept_recent for line in b] + block
        return len("\n".join(flat)) <= budget

    for block in conv_blocks:
        if block is last_block or fits(block):
            kept_conv.append(block)
    for block in reversed(other_blocks):
        if fits(block):
            kept_recent.append(block)
        else:
            break

    for block in kept_conv:
        out.extend(block)
    for block in kept_recent:
        out.extend(block)
    omitted_entries = len(blocks) - len(kept_conv) - len(kept_recent)
    # 2026-12-24 (0.5.9): the titles and the pages to read were lost here, while the rules say "look in the titles"
    shown = set(id(b) for b in kept_conv + kept_recent)
    dropped = ["- " + b[0][4:] for b in reversed(blocks) if id(b) not in shown]
    for header, body in sections:
        if header.startswith(("## All decisions", "## Read first")):
            if header.startswith("## All") and dropped:  # an entry too long to be shown still has its title
                body = dropped + [l for l in body if l != "NOTHING FOUND"]
            if add(header):
                for line in body:
                    if not add(line):
                        break

    # 3. Open todos, then where we stand: whole if they fit, else line by line.
    def add_section(header, body):
        if not body or body == ["NOTHING FOUND"]:
            return False
        if len("\n".join(out + [header] + body)) <= budget:
            out.append(header)
            out.extend(body)
            return False
        omitted = False
        if add(header):
            for line in body:
                if not add(line):
                    omitted = True
                    break
        else:
            omitted = True
        return omitted

    todos_omitted = add_section("## Open todos", todos or [])
    stand_omitted = add_section("## Where we stand", stand or [])

    # 4. Pointers to what did not fit.
    pointers = ["Pointers:"]
    if omitted_entries > 0:
        pointers.append("vault/log.md (%d entries omitted)" % omitted_entries)
    if todos_omitted:
        pointers.append("vault/todo.md")
    if stand_omitted:
        pointers.append("vault/overview.md")
    pointers.append("vault/SCHEMA.md")
    pointers.append(FULL_HANDOFF_LINE)
    out.extend(pointers)
    return "\n".join(out)


def _without_shown_overview(lines, vault):
    """2026-12-17: an overview of 3000 characters or less is shown in full by verrou.py start;
    the resume says so instead of sending the same lines a second time."""
    try:
        with open(os.path.join(vault, "overview.md"), "r", encoding="utf-8") as handle:
            if len(handle.read()) > 3000:
                return lines
    except OSError:
        return lines
    if "## Where we stand" not in lines:
        return lines
    start = lines.index("## Where we stand")
    end = start + 1
    while end < len(lines) and not lines[end].startswith("## "):
        end += 1
    return lines[:start + 1] + ["(overview.md, shown in full above)", ""] + lines[end:]


def build_context(cwd):
    """Return the resume text for cwd, or None when cwd has no vault.
    Past RESUME_LIMIT the text falls back progressively, never all or nothing.
    When the log chain is broken, the text is the two REPRISE BLOQUÉE lines."""
    import vault_locate
    import accueil_guard
    accueil_guard.at_start(cwd)  # a worktree of a known project opens with that project's memory
    vault = vault_locate.resolve(cwd)[1]
    if not vault:
        return None
    lines, chain_ok = resume_cmd._build_resume_lines(vault, 5)
    if chain_ok is False:
        return CHAIN_BROKEN_TEXT
    lines = _without_shown_overview(lines, vault)
    text = "\n".join(lines)
    if len(text) <= RESUME_LIMIT and len(parts(text)) <= PARTS:
        return text
    # The resume must fit in PARTS parts: shrink the fallback budget until
    # the line-by-line cut yields at most PARTS chunks, so no tail is lost.
    budget = RESUME_LIMIT - POINTER_RESERVE
    while True:
        text = _fallback_resume(lines, budget)
        if len(parts(text)) <= PARTS or budget <= PART_LIMIT:
            return text
        budget -= PART_LIMIT // 10


def run_hook(part):
    """Read the SessionStart payload on stdin, print the hook JSON on stdout
    with part N of the resume; print nothing when part N does not exist."""
    try:
        raw = sys.stdin.read()
        data = json.loads(raw)
        if not isinstance(data, dict):
            return 0
        cwd = data.get("cwd")
        if not isinstance(cwd, str) or cwd == "":
            return 0
        if not os.path.isdir(cwd):
            return 0
        try:  # what dead sessions asked is recorded BEFORE the resume is built (the hooks run together)
            import requests_record
            requests_record.catch_up(cwd, data.get("session_id") or "")
        except Exception:
            pass
        context = build_context(cwd)
        try:
            recent = requests_record.not_yet_saved(cwd, data.get("session_id") or "")
        except Exception:
            recent = ""
        if recent:
            head, mark, rest = (context or "").partition("## Where we stand")
            context = (head + recent + "\n\n" + mark + rest).strip("\n") + "\n"
        if context is None:
            return 0
        chunks = parts(context)
        total = len(chunks)
        if part < 1 or part > total:
            return 0
        text = chunks[part - 1]
        if total > 1:
            text = "[reprise %d/%d]\n" % (part, total) + text
        output_obj = {
            "hookSpecificOutput": {
                "hookEventName": "SessionStart",
                "additionalContext": text,
            },
        }
        sys.stdout.write(json.dumps(output_obj))
        return 0
    except Exception as exc:
        sys.stderr.write("session_resume: " + str(exc) + "\n")
        return 0


def run_autotest():
    bin_dir = os.path.dirname(os.path.abspath(__file__))
    script = os.path.abspath(__file__)
    base = tempfile.mkdtemp()
    results = []
    try:
        env = dict(os.environ)
        for key in list(env):
            if key.startswith("SEALWIKI_") or key.startswith("GIT_") or key == "CLAUDECODE":
                del env[key]
        env["HOME"] = os.path.join(base, "home")
        env["SEALWIKI_HOME"] = os.path.join(env["HOME"], ".sealwiki")
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        os.makedirs(env["HOME"], exist_ok=True)

        proj = os.path.join(base, "proj")
        vault = os.path.join(proj, "vault")
        subprocess.run(
            [sys.executable, os.path.join(bin_dir, "vault_new.py"),
             "--root", proj, "--name", "demo", "--today", "2026-11-14"],
            check=True, capture_output=True, env=env, timeout=30)
        subprocess.run(
            [sys.executable, os.path.join(bin_dir, "journal_add.py"),
             "--vault", vault, "--title", "Picked sqlite",
             "--field", "Decision=Picked sqlite",
             "--field", "Why=one file, no server"],
            check=True, capture_output=True, env=env, timeout=30)
        sansvault = os.path.join(base, "sansvault")
        os.makedirs(sansvault, exist_ok=True)

        def hook_run(payload_text, cwd, part=None):
            args = [sys.executable, script]
            if part is not None:
                args += ["--part", str(part)]
            return subprocess.run(
                args, input=payload_text, cwd=cwd, env=env,
                capture_output=True, text=True, timeout=30)

        def context_of(r):
            try:
                obj = json.loads(r.stdout)
                specific = obj.get("hookSpecificOutput")
                if not isinstance(specific, dict):
                    return None
                return specific.get("additionalContext")
            except ValueError:
                return None

        def parts_concat(payload_text, cwd):
            """Run --part 1..3, return (all rc 0, concatenated contexts)."""
            concat = ""
            ok = True
            for p in range(1, PARTS + 1):
                r = hook_run(payload_text, cwd, p)
                if r.returncode != 0:
                    ok = False
                c = context_of(r)
                if c:
                    concat += c
            return ok, concat

        # Test 1: vault folder -> hook JSON with the sealed title in additionalContext.
        r1 = hook_run(json.dumps({"hook_event_name": "SessionStart", "cwd": proj}), proj)
        ok1 = r1.returncode == 0
        context1 = ""
        if ok1:
            try:
                obj = json.loads(r1.stdout)
                specific = obj.get("hookSpecificOutput")
                ok1 = (isinstance(specific, dict)
                       and specific.get("hookEventName") == "SessionStart")
                context1 = specific.get("additionalContext", "") if isinstance(specific, dict) else ""
                ok1 = ok1 and "Picked sqlite" in context1 and "# Resume:" in context1
            except ValueError:
                ok1 = False
        results.append(("1 vault folder: resume injected with the sealed title", ok1,
                        "rc=%d len=%d" % (r1.returncode, len(context1))))

        # Test 2: no vault, broken JSON, missing cwd -> exit 0, empty stdout.
        r2a = hook_run(json.dumps({"hook_event_name": "SessionStart", "cwd": sansvault}), sansvault)
        r2b = hook_run("{not json", proj)
        r2c = hook_run(json.dumps({"hook_event_name": "SessionStart"}), proj)
        ok2 = (r2a.returncode == 0 and r2a.stdout == ""
               and r2b.returncode == 0 and r2b.stdout == ""
               and r2c.returncode == 0 and r2c.stdout == "")
        results.append(("2 no vault, broken JSON, missing cwd: exit 0, empty stdout", ok2,
                        "rc=%d/%d/%d out=%r/%r/%r" % (
                            r2a.returncode, r2b.returncode, r2c.returncode,
                            r2a.stdout[:40], r2b.stdout[:40], r2c.stdout[:40])))

        # Test 3: a resume past the cap -> carrier lines and the last entry
        # kept, the tail of the overview omitted, pointers, cap respected
        # across the three parts.
        long_line = "OVERVIEWLONGMARK " + ("filler word " * 230)
        with open(os.path.join(vault, "overview.md"), "w", encoding="utf-8") as fh:
            fh.write("# demo - long overview\n")
            for i in range(20):
                fh.write("overview line %d %s\n" % (i, long_line))
        ok3, context3 = parts_concat(
            json.dumps({"hook_event_name": "SessionStart", "cwd": proj}), proj)
        ok3 = (ok3
               and FULL_HANDOFF_LINE in context3
               and "vault/overview.md" in context3
               and "Never edit an old log entry" in context3
               and "Picked sqlite" in context3
               and "overview line 19" not in context3
               and len(context3) < RESUME_LIMIT + PARTS * 20)
        results.append(("3 past the cap: carrier lines and last entry kept, "
                        "overview tail omitted, pointers, under %d across the parts"
                        % (RESUME_LIMIT + PARTS * 20), ok3,
                        "len=%d" % len(context3)))

        # Test 4: --notice exits 0 with the notice.
        r4 = subprocess.run([sys.executable, script, "--notice"],
                            capture_output=True, text=True, env=env, timeout=30)
        ok4 = r4.returncode == 0 and r4.stdout.startswith("NAME      session_resume.py")
        results.append(("4 --notice exits 0 with the notice", ok4,
                        "rc=%d" % r4.returncode))

        # Test 5: a big resume (long journal entries) -> the carrier lines,
        # the last entry and the convention entry are present, the omitted
        # entries get a log pointer.
        subprocess.run(
            [sys.executable, os.path.join(bin_dir, "journal_add.py"),
             "--vault", vault, "--title", "Conventions demo",
             "--field", "Decision=annotations and 'Kata: <slug>' docstrings",
             "--field", "Why=durable project conventions, kept in every resume"],
            check=True, capture_output=True, env=env, timeout=30)
        for n in range(6):
            subprocess.run(
                [sys.executable, os.path.join(bin_dir, "journal_add.py"),
                 "--vault", vault, "--title", "long decision %d" % n,
                 "--field", "Decision=long decision %d sealed" % n,
                 "--field", "Why=" + ("filler text " * 630)],
                check=True, capture_output=True, env=env, timeout=30)
        subprocess.run(
            [sys.executable, os.path.join(bin_dir, "journal_add.py"),
             "--vault", vault, "--title", "LastDecision",
             "--field", "Decision=last decision sealed",
             "--field", "Why=kept in the capped resume"],
            check=True, capture_output=True, env=env, timeout=30)
        ok5, context5 = parts_concat(
            json.dumps({"hook_event_name": "SessionStart", "cwd": proj}), proj)
        ok5 = (ok5
               and "Never edit an old log entry" in context5
               and "LastDecision" in context5
               and "Conventions demo" in context5
               and "vault/log.md" in context5
               and FULL_HANDOFF_LINE in context5
               and len(context5) < RESUME_LIMIT + PARTS * 20)
        results.append(("5 big resume: carrier lines, last entry and convention "
                        "entry present, log pointer for omitted entries, "
                        "under %d across the parts" % (RESUME_LIMIT + PARTS * 20), ok5,
                        "len=%d" % len(context5)))

        # Test 6: big vault fixture -> parts 1 and 2 non empty, each under
        # 10000 characters, the five witnesses present in the concatenation.
        proj2 = os.path.join(base, "proj2")
        vault2 = os.path.join(proj2, "vault")
        subprocess.run(
            [sys.executable, os.path.join(bin_dir, "vault_new.py"),
             "--root", proj2, "--name", "gros", "--today", "2026-12-03"],
            check=True, capture_output=True, env=env, timeout=30)
        for i in range(1, 6):
            subprocess.run(
                [sys.executable, os.path.join(bin_dir, "journal_add.py"),
                 "--vault", vault2, "--title", "e%d" % i,
                 "--field", "Décision=temoin%d " % i + ("mot%d " % i) * 600],
                check=True, capture_output=True, env=env, timeout=30)
        payload2 = json.dumps({"hook_event_name": "SessionStart", "cwd": proj2})
        r6a = hook_run(payload2, proj2, 1)
        r6b = hook_run(payload2, proj2, 2)
        c6a = context_of(r6a) or ""
        c6b = context_of(r6b) or ""
        ok6 = (r6a.returncode == 0 and r6b.returncode == 0
               and c6a != "" and c6b != ""
               and len(c6a) <= 10000 and len(c6b) <= 10000
               and all("temoin%d" % i in c6a + c6b for i in range(1, 6)))
        results.append(("6 big vault: parts 1 and 2 non empty, each under 10000, "
                        "the 5 witnesses in the concatenation", ok6,
                        "rc=%d/%d len=%d/%d" % (
                            r6a.returncode, r6b.returncode, len(c6a), len(c6b))))

        # Test 7: a brand new vault -> part 2 prints nothing.
        proj3 = os.path.join(base, "proj3")
        vault3 = os.path.join(proj3, "vault")
        subprocess.run(
            [sys.executable, os.path.join(bin_dir, "vault_new.py"),
             "--root", proj3, "--name", "neuf", "--today", "2026-12-03"],
            check=True, capture_output=True, env=env, timeout=30)
        payload3 = json.dumps({"hook_event_name": "SessionStart", "cwd": proj3})
        r7 = hook_run(payload3, proj3, 2)
        ok7 = r7.returncode == 0 and r7.stdout == ""
        results.append(("7 new vault: part 2 prints nothing", ok7,
                        "rc=%d out=%r" % (r7.returncode, r7.stdout[:40])))

        # Test 8: broken chain -> part 1 carries REPRISE BLOQUÉE, part 2 nothing.
        log_path = os.path.join(vault3, "log.md")
        with open(log_path, "r", encoding="utf-8") as fh:
            log_text = fh.read()
        with open(log_path, "w", encoding="utf-8") as fh:
            fh.write(log_text.replace("vault created by vault_new.py",
                                      "vault created by hand"))
        r8a = hook_run(payload3, proj3, 1)
        r8b = hook_run(payload3, proj3, 2)
        c8 = context_of(r8a) or ""
        ok8 = (r8a.returncode == 0 and "REPRISE BLOQUÉE" in c8
               and r8b.returncode == 0 and r8b.stdout == "")
        results.append(("8 broken chain: part 1 carries REPRISE BLOQUÉE, "
                        "part 2 prints nothing", ok8,
                        "rc=%d/%d out=%r" % (
                            r8a.returncode, r8b.returncode, r8b.stdout[:40])))

        # Test 9: no --part prints the same output as --part 1.
        payload1 = json.dumps({"hook_event_name": "SessionStart", "cwd": proj})
        r9a = hook_run(payload1, proj)
        r9b = hook_run(payload1, proj, 1)
        ok9 = (r9a.returncode == 0 and r9b.returncode == 0
               and r9a.stdout != "" and r9a.stdout == r9b.stdout)
        results.append(("9 without --part: output equal to --part 1", ok9,
                        "rc=%d/%d equal=%s len=%d" % (
                            r9a.returncode, r9b.returncode,
                            r9a.stdout == r9b.stdout, len(r9a.stdout))))

        # Test 10: parts() on a 25000-character text made of 100-character
        # lines -> 3 chunks, none above PART_LIMIT.
        code = ("import sys, json; sys.path.insert(0, %r); import session_resume; "
                "text = ('x' * 99 + '\\n') * 250; "
                "print(json.dumps([len(c) for c in session_resume.parts(text)]))"
                % bin_dir)
        r10 = subprocess.run([sys.executable, "-I", "-c", code],
                             capture_output=True, text=True, env=env, timeout=30)
        lengths = []
        try:
            lengths = json.loads(r10.stdout)
        except ValueError:
            pass
        ok10 = (r10.returncode == 0 and len(lengths) == 3
                and all(n <= PART_LIMIT for n in lengths))
        results.append(("10 parts() on 25000 chars in 100-char lines: 3 chunks, "
                        "none above %d" % PART_LIMIT, ok10,
                        "rc=%d lengths=%r" % (r10.returncode, lengths)))
    finally:
        shutil.rmtree(base, ignore_errors=True)

    all_pass = True
    for desc, passed, detail in results:
        if passed:
            print("PASS " + desc)
        else:
            print("FAIL " + desc + " | " + detail)
            all_pass = False
    print("AUTOTEST %d/10" % (10 if all_pass else sum(1 for _d, p, _x in results if p)))
    return 0 if all_pass else 1


def main(argv):
    if argv == ["--notice"]:
        sys.stdout.write(NOTICE)
        return 0
    if argv == ["--autotest"]:
        return run_autotest()
    # Hook mode: --part N picks the part; any other argument set still runs
    # the hook as part 1, which exits 0.
    part = 1
    if len(argv) == 2 and argv[0] == "--part":
        try:
            part = int(argv[1])
        except ValueError:
            return 0
    return run_hook(part)


if __name__ == "__main__":
    if "--autotest" not in sys.argv:
        import i18n
        i18n.install()  # English unless the user or the system is French (0.3.0)
    sys.exit(main(sys.argv[1:]))
