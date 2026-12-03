#!/usr/bin/env python3
"""
PreToolUse hook for sealwiki write protection.
Reads JSON from stdin, denies tool calls that touch protected paths.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from journal_guard import protected_paths, touched, check_segment_cap, TooManySegments
from session_log import sessions_root, anchors_root


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "--notice":
        print("NAME")
        print("    write_guard - PreToolUse hook that protects sealwiki files from modification")
        print()
        print("READS")
        print("    stdin: JSON object with tool_name, tool_input, cwd, and other fields")
        print("    environment: SEALWIKI_HOME (optional, defaults to ~/.sealwiki)")
        print()
        print("WRITES")
        print("    stdout: JSON denial response if protected paths are touched, otherwise nothing")
        print()
        print("EXAMPLE")
        print("    echo '{\"tool_name\":\"Write\",\"tool_input\":{\"file_path\":\"/home/user/.sealwiki/journal/2024-01-15.md\"},\"cwd\":\"/home/user\"}' | python write_guard.py")
        print()
        print("PITFALLS")
        print("    2026-12-03 journal_guard.py n'était appelé par aucun crochet : dans le plugin l'assistant pouvait couper R1 via preferences.json ou réécrire un journal de session")
        return 0

    try:
        raw = sys.stdin.read()
        if not raw.strip():
            return 0
        payload = json.loads(raw)
    except Exception as e:
        deny(f"sealwiki: write guard error: {e}")
        return 0

    if not isinstance(payload, dict):
        deny("sealwiki: write guard error: payload is not an object")
        return 0

    tool_name = payload.get("tool_name")
    if tool_name not in ("Bash", "Write", "Edit", "MultiEdit", "NotebookEdit"):
        return 0

    tool_input = payload.get("tool_input", {})
    cwd = payload.get("cwd", os.getcwd())

    home_env = os.environ.get("SEALWIKI_HOME", "").strip()
    home = home_env if home_env else os.path.expanduser("~/.sealwiki")

    try:
        protected = protected_paths(home, {})
    except Exception as e:
        deny(f"sealwiki: write guard error: {e}")
        return 0

    try:
        sessions = os.path.abspath(sessions_root())
        anchors = os.path.abspath(anchors_root())
    except Exception as e:
        deny(f"sealwiki: write guard error: {e}")
        return 0

    for p in (sessions, anchors):
        if p not in protected:
            protected.append(p)

    try:
        command = tool_input.get("command") if tool_name == "Bash" else None
        check_segment_cap(command)
    except TooManySegments as e:
        deny(f"sealwiki: refused: {e}")
        return 0
    except Exception as e:
        deny(f"sealwiki: write guard error: {e}")
        return 0

    try:
        hits = touched(tool_name, tool_input, protected, cwd)
    except Exception as e:
        deny(f"sealwiki: write guard error: {e}")
        return 0

    if hits:
        cited = hits[:3]
        reason = "sealwiki: refused " + ", ".join(cited)
        if len(hits) > 3:
            reason += f" (+{len(hits) - 3} more)"
        deny(reason)
        return 0

    return 0


def deny(reason: str) -> None:
    response = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason
        }
    }
    print(json.dumps(response), flush=True)


if __name__ == "__main__":
    sys.exit(main())
