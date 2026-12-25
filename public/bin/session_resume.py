#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""session_resume.py - SessionStart hook: inject the project resume into the session."""

import sys
import os
import shlex
import json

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


def _fallback_resume(lines, budget=RESUME_LIMIT - POINTER_RESERVE):
    """The resume cut to the budget, never in the middle of a line: the rules, the entries (the last one first, each
    one whole), the titles of all the others, then the todos and where we stand; what is cut is pointed to."""
    head, sections, current = [], {}, None
    for line in lines:
        if line.startswith("## "):
            current = sections.setdefault(next((k for k in ("Rules", "Recent", "All", "Read", "Open", "Where")
                                                if line.startswith("## " + k)), line), [line])
        else:
            (head if current is None else current).append(line)
    out = head[:1] + [l for l in head if l.startswith(("Log:", "LOG CHAIN BROKEN"))][:1] + sections.get("Rules", [])
    blocks = []
    for line in sections.get("Recent", [])[1:]:
        if line.startswith("### "):
            blocks.append([])
        if blocks:
            blocks[-1].append(line)
    size = lambda: len("\n".join(out))
    said = [b for b in blocks if not b[0].endswith("Demandes de la session")] or blocks  # a decision before the requests
    titles = []
    # the last entry, then the conventions of the project, then the newest first
    for block in said[-1:] + sorted((b for b in reversed(blocks) if b is not said[-1]), key=lambda b: "convention" not in b[0].lower()):
        if block is said[-1] or size() + len("\n".join(block)) < budget:
            out += block
        else:
            titles.append("- " + block[0][4:])  # too long to be shown: its title stays
    pointers = ["Pointers:"] + (["vault/log.md (%d entries omitted)" % len(titles)] if titles else [])
    if "All" in sections:
        sections["All"][1:1] = titles
    for key, page in (("All", "vault/log.md"), ("Read", ""), ("Open", "vault/todo.md"), ("Where", "vault/overview.md")):
        for line in sections.get(key, []):
            if size() + 1 + len(line) > budget:
                pointers += [page] if page and not (page == "vault/log.md" and titles) else []
                break
            out.append(line)
    return "\n".join(out + pointers + ["vault/SCHEMA.md", FULL_HANDOFF_LINE])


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


def main(argv):
    if argv == ["--notice"]:
        sys.stdout.write(NOTICE)
        return 0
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
    import i18n
    i18n.install()  # English unless the user or the system is French (0.3.0)
    sys.exit(main(sys.argv[1:]))
