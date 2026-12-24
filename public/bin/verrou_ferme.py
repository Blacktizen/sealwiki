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


def _autotest() -> int:
    """Epreuves du verrou ferme: un manque ouvert + une ligne non-objet refusent l'ecriture;
    une exception sur la lecture des manques refuse aussi (jamais un trou ouvert)."""
    import tempfile
    import subprocess

    tmp = tempfile.mkdtemp()
    env = dict(os.environ)
    for k in list(env):
        if k.startswith("GIT_"):
            del env[k]
    env["SEALWIKI_SESSIONS"] = os.path.join(tmp, "sessions")
    env["SEALWIKI_HOME"] = os.path.join(tmp, "home")
    env["PYTHONPYCACHEPREFIX"] = os.path.join(tmp, "pycache")

    import vault_new
    proj = os.path.join(tmp, "proj")
    os.makedirs(proj)
    vault_new.create(proj, "demo", "2026-12-08")
    vault = os.path.join(proj, "vault")
    manque_dir = os.path.join(proj, ".sealwiki")
    os.makedirs(manque_dir, exist_ok=True)
    manque_path = os.path.join(manque_dir, "manques.jsonl")
    journal = os.path.join(os.path.dirname(os.path.abspath(__file__)), "journal_add.py")
    now = datetime.now().replace(microsecond=0).isoformat()
    write_input = {"file_path": os.path.join(proj, "app.py")}
    results = []

    # Epreuve 1: un manque ouvert + une ligne JSON qui n'est pas un objet -> deny
    with open(manque_path, "w", encoding="utf-8") as f:
        f.write(json.dumps({"ts": now, "session": "s0", "geste": "git push"}) + "\n[]\n")
    out1 = open_gap_refusal(proj, vault, "Write", write_input)
    ok1 = '"deny"' in out1 and "git push" in out1
    results.append("PASS 1: manque ouvert + ligne non-objet -> deny" if ok1
                   else "FAIL 1: attendu deny obtenu " + repr(out1[:200]))

    # Epreuve 2: la lecture des manques leve -> deny (le verrou ne tombe pas ouvert)
    out2 = open_gap_refusal(proj, None, "Write", write_input)
    ok2 = '"deny"' in out2 and "unreadable" in out2
    results.append("PASS 2: exception sur les manques -> deny (verrou ferme)" if ok2
                   else "FAIL 2: attendu deny + unreadable obtenu " + repr(out2[:200]))

    # Epreuve 3: aucun manque -> aucune ecriture refusee
    os.remove(manque_path)
    out3 = open_gap_refusal(proj, vault, "Write", write_input)
    ok3 = out3 == ""
    results.append("PASS 3: pas de manque -> ecriture libre" if ok3
                   else "FAIL 3: attendu vide obtenu " + repr(out3[:200]))

    # Epreuve 4: l'entree qui nomme le geste solde le manque -> ecriture libre
    with open(manque_path, "w", encoding="utf-8") as f:
        f.write(json.dumps({"ts": now, "session": "s0", "geste": "git push"}) + "\n")
    subprocess.run([sys.executable, "-I", journal, "--vault", vault,
                    "--title", "pushed to origin", "--field", "Decision=git push done"],
                   capture_output=True, text=True, env=env)
    out4 = open_gap_refusal(proj, vault, "Write", write_input)
    ok4 = out4 == ""
    results.append("PASS 4: manque solde -> ecriture libre" if ok4
                   else "FAIL 4: attendu vide obtenu " + repr(out4[:200]))

    for r in results:
        print(r)
    return 0 if all(r.startswith("PASS") for r in results) else 1


_USAGE = "usage: verrou_ferme.py --autotest"

if __name__ == "__main__":
    if "--autotest" in sys.argv:
        sys.exit(_autotest())
    print(_USAGE, file=sys.stderr)
    sys.exit(2)
