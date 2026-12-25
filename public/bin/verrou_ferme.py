"""
NAME
    verrou_ferme - Sealwiki closed-lock enforcement for PreToolUse / Stop hooks.

READS
    - <vault>/log.md (via close_check.last_entry_time)
    - <root>/.sealwiki/manques.jsonl (via close_check.open_gaps)
    - stdin (hook payload, handled by caller)

WRITES
    (nothing)

PITFALLS
    2026-12-03 verrou.py sortait en 0 sur erreur (tombait ouvert) et un manque
    laissé au second Stop n'empêchait aucune écriture.
    2026-12-08 lot 5 open_gap_refusal rendait "" quand la lecture des manques levait :
    un manques.jsonl cassé laissait donc passer toutes les écritures. Elle rend un deny.
    Autotest : python3 verrou_ferme.py --autotest.
"""

import json
import os
import sys
from datetime import datetime
from typing import Any, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import r1_rules
import close_check
import errno

WRITE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")


def deny_pre(reason: str) -> str:
    payload = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }
    return json.dumps(payload, ensure_ascii=False)


def block_stop(reason: str) -> str:
    payload = {"decision": "block", "reason": reason}
    return json.dumps(payload, ensure_ascii=False)


def _cannot_write(exc: BaseException) -> bool:
    """sealwiki cannot write its own state (the banner says so): never a reason to stop the user's work (2026-12-24)."""
    return isinstance(exc, OSError) and exc.errno in (errno.EACCES, errno.EPERM, errno.EROFS, errno.ENOSPC, errno.EDQUOT)


def pre_error(raw_tool_name: Optional[str], exc: BaseException) -> str:
    if raw_tool_name in ("Read", "Glob", "Grep", "LS"):
        return ""
    if _cannot_write(exc):
        return ""
    msg = f"sealwiki: verrou en erreur, appel refusé ({type(exc).__name__}: {str(exc)[:200]})"
    return deny_pre(msg)


def stop_error(exc: BaseException, stop_hook_active: bool) -> str:
    if stop_hook_active or _cannot_write(exc):
        return ""
    msg = f"sealwiki: verrou en erreur à la fin du tour ({type(exc).__name__}: {str(exc)[:200]})"
    return block_stop(msg)


def open_gap_refusal(
    root: str, vault: str, tool_name: str, tool_input: dict[str, Any]
) -> str:
    try:
        log_path = os.path.join(vault, "log.md")
        since = close_check.last_entry_time(log_path)
        gaps = close_check.open_gaps(root, since, log_path=log_path)

        if not gaps:
            return ""

        is_write_tool = tool_name in WRITE_TOOLS
        is_bash_gesture = False
        if tool_name == "Bash":
            cmd = tool_input.get("command")
            if isinstance(cmd, str):
                gesture = r1_rules.gesture_in(cmd)
                if gesture and not r1_rules.is_log_call(cmd):
                    is_bash_gesture = True

        if not (is_write_tool or is_bash_gesture):
            return ""

        gestures_preview = ", ".join(g.get("geste", "?") for g in gaps[:3])
        reason = (
            f"sealwiki: {len(gaps)} geste(s) sans entrée de journal depuis la session "
            f"précédente ({gestures_preview}). Écris d'abord leur entrée avec journal_add.py."
        )
        return deny_pre(reason)

    except Exception as exc:
        # 2026-12-08 lot 5: the lock fails CLOSED. A crash while reading the gaps file
        # used to return "" here, which let every write through.
        return deny_pre(
            "sealwiki: gaps file unreadable (" + type(exc).__name__ + "): "
            "fix .sealwiki/manques.jsonl, then retry."
        )


_USAGE = "usage: verrou_ferme.py --autotest"

if __name__ == "__main__":
    print(_USAGE, file=sys.stderr)
    sys.exit(2)
