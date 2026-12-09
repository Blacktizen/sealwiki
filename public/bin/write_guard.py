#!/usr/bin/env python3
"""
write_guard.py — PreToolUse hook for Claude Code (sealwiki).

Refuses tool calls that write, delete, move, or disarm protected sealwiki files.
"""

import json
import os
import sys
from pathlib import Path

# Ensure local modules are importable
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import journal_guard
import session_log


def is_git_only(command: str) -> bool:
    """
    Return True if the command consists ONLY of git (and cd/pushd/popd) operations.
    Splits on &&, ||, ;, |, and newlines. Each non-empty segment must start with
    "git " or be exactly "git", or start with "cd ", "pushd ", or "popd ".
    Any redirection character (>, <) anywhere in the command makes it NOT git-only.
    """
    if not command or not isinstance(command, str):
        return False

    # Any redirection disqualifies
    if '>' in command or '<' in command:
        return False

    # Split on shell separators and newlines
    import re
    segments = re.split(r'[;&|]|\n', command)

    for seg in segments:
        seg = seg.strip()
        if not seg:
            continue
        # Allow git, git ..., cd ..., pushd ..., popd ...
        if seg == 'git' or seg.startswith('git '):
            continue
        if seg.startswith('cd ') or seg.startswith('pushd ') or seg.startswith('popd '):
            continue
        return False
    return True


def main() -> int:
    # --notice mode
    if len(sys.argv) > 1 and sys.argv[1] == '--notice':
        print("NAME")
        print("    write_guard — PreToolUse hook protecting sealwiki files")
        print()
        print("READS")
        print("    stdin: JSON {tool_name, tool_input, cwd, ...}")
        print("    env: SEALWIKI_HOME (optional)")
        print("    modules: journal_guard, session_log (same directory)")
        print()
        print("WRITES")
        print("    stdout: JSON refusal on violation or error; nothing otherwise")
        print()
        print("EXAMPLE")
        print("    echo '{\"tool_name\":\"Write\",\"tool_input\":{\"file_path\":\"/home/user/.sealwiki/journal/2026-01-01.md\"},\"cwd\":\"/home/user\"}' | python write_guard.py")
        print()
        print("PITFALLS")
        print("    2026-12-03 journal_guard.py n'était appelé par aucun crochet : dans le plugin l'assistant pouvait couper R1 via preferences.json ou réécrire un journal de session")
        print("    2026-12-03 git -C, cd puis git, ou git lancé depuis public/bin était refusé dans le dépôt source : une commande faite uniquement de git (et de cd) passe")
        return 0

    # Read JSON from stdin
    try:
        raw = sys.stdin.read()
        if not raw.strip():
            # Empty input — not a tool call we care about
            return 0
        payload = json.loads(raw)
    except Exception as e:
        # Fall-closed: any JSON/parsing error -> refusal
        reason = f"sealwiki: write guard error: {e}"
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason
            }
        }))
        return 0

    # Payload must be an object
    if not isinstance(payload, dict):
        reason = "sealwiki: write guard error: payload is not an object"
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason
            }
        }))
        return 0

    tool_name = payload.get("tool_name")
    tool_input = payload.get("tool_input", {})
    cwd = payload.get("cwd", os.getcwd())

    # Only intercept relevant tools
    relevant_tools = {"Bash", "Write", "Edit", "MultiEdit", "NotebookEdit"}
    if tool_name not in relevant_tools:
        return 0

    # Determine SEALWIKI_HOME
    home_env = os.environ.get("SEALWIKI_HOME", "").strip()
    if home_env:
        home = home_env
    else:
        home = os.path.join(os.path.expanduser("~"), ".sealwiki")

    # Build protected paths list
    try:
        protected = journal_guard.protected_paths(home, {})
    except Exception as e:
        reason = f"sealwiki: write guard error: {e}"
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason
            }
        }))
        return 0

    # Add session log roots if not already present
    try:
        sessions_root = os.path.abspath(session_log.sessions_root())
        anchors_root = os.path.abspath(session_log.anchors_root())
    except Exception as e:
        reason = f"sealwiki: write guard error: {e}"
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason
            }
        }))
        return 0

    for p in (sessions_root, anchors_root):
        if p not in protected:
            protected.append(p)

    # For Bash, check segment cap first
    command = None
    if tool_name == "Bash":
        command = tool_input.get("command") if isinstance(tool_input, dict) else None
        try:
            journal_guard.check_segment_cap(command)
        except journal_guard.TooManySegments as e:
            reason = f"sealwiki: refused: {e}"
            print(json.dumps({
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": reason
                }
            }))
            return 0
        except Exception as e:
            reason = f"sealwiki: write guard error: {e}"
            print(json.dumps({
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": reason
                }
            }))
            return 0

        # P5: git-only commands are never blocked
        if command and is_git_only(command):
            return 0

    # Check for protected path hits
    try:
        hits = journal_guard.touched(tool_name, tool_input, protected, cwd)
    except Exception as e:
        reason = f"sealwiki: write guard error: {e}"
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason
            }
        }))
        return 0

    if hits:
        # Cite at most 3 paths
        cited = hits[:3]
        paths_str = ", ".join(cited)
        if len(hits) > 3:
            paths_str += f" (+{len(hits) - 3} more)"
        reason = f"sealwiki: refused: protected paths touched: {paths_str}"
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason
            }
        }))
        return 0

    # No violation — allow
    return 0


if __name__ == "__main__":
    if "--autotest" not in sys.argv:
        import i18n
        i18n.install()  # English unless the user or the system is French (0.3.0)
    sys.exit(main())
