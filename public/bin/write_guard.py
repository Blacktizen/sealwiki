#!/usr/bin/env python3
"""write_guard.py - PreToolUse hook: refuses what writes, deletes, moves or disarms sealwiki's own state (its settings,
the session journals, its code). Reads the hook payload on stdin, prints a refusal or nothing; an error is a refusal.
A command made only of git and cd is never judged (2026-12-03: git was refused in the source repository), except a
push that would send a project's memory to a server (0.6.0)."""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import journal_guard
import session_log

JUDGED = {"Bash", "Write", "Edit", "MultiEdit", "NotebookEdit"}


def is_git_only(command):
    """Only git and moves between folders, and no redirection."""
    if not command or not isinstance(command, str) or ">" in command or "<" in command:
        return False
    return all(re.match(r"(git|cd|pushd|popd)\s|git$|$", part.strip()) for part in re.split(r"[;&|\n]", command))


def refusal(payload):
    """Why this call is refused, or ""."""
    if not isinstance(payload, dict):
        raise ValueError("payload is not an object")
    name, given, cwd = payload.get("tool_name"), payload.get("tool_input", {}), payload.get("cwd", os.getcwd())
    if name == "Bash" and isinstance(given, dict):
        import local_only
        sent = local_only.refusal(given.get("command"), cwd)
        if sent:
            import i18n
            return i18n.tr(sent)
    if name not in JUDGED or (name == "Bash" and isinstance(given, dict) and is_git_only(given.get("command"))):
        return ""
    home = os.environ.get("SEALWIKI_HOME", "").strip() or os.path.join(os.path.expanduser("~"), ".sealwiki")
    protected = journal_guard.protected_paths(home, {})
    protected += [r for r in map(os.path.abspath, (session_log.sessions_root(), session_log.anchors_root())) if r not in protected]
    hits = journal_guard.touched(name, given, protected, cwd)
    if not hits:
        return ""
    import refus_chaine  # a refused chained command says nothing of it ran (lot 55, 11/12)
    return refus_chaine.explain(
        "sealwiki: refused: protected paths touched: " + ", ".join(hits[:3]) + (" (+%d more)" % (len(hits) - 3) if len(hits) > 3 else ""),
        name, given, lambda part: bool(journal_guard.touched("Bash", {"command": part}, protected, cwd)))


def main():
    try:
        raw = sys.stdin.read()
        reason = refusal(json.loads(raw)) if raw.strip() else ""
    except Exception as error:
        reason = "sealwiki: write guard error: " + str(error)
    if reason:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                 "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    import i18n
    i18n.install()  # English unless the user or the system is French (0.3.0)
    sys.exit(main())
