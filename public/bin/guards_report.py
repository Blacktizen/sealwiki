"""
NAME
    guards_report — bilan des 6 garde-fous du plugin sealwiki

READS
    (rien : le dict hooks est passé en argument)

WRITES
    (rien)

PITFALLS
    2026-12-03 le bilan ne disait rien de write_guard, de PostToolUseFailure ni des verrous :
    un garde-fou débranché restait invisible
"""

from __future__ import annotations

from typing import Any

_GUARDS: list[tuple[str, str, str, str]] = [
    ("write_guard", "PreToolUse", "write_guard.py", "protège réglages, journaux et code du plugin"),
    ("verrou pre", "PreToolUse", 'verrou.py" pre', "relecture de l'overview et manques ouverts"),
    ("journal des appels", "PostToolUse", "session_log.py", "trace chaque appel terminé"),
    ("PostToolUseFailure", "PostToolUseFailure", "session_log.py", "trace les appels en échec"),
    ("r1_guard", "Stop", "r1_guard.py", "bloque la fin du tour sans entrée de journal"),
    ("verrou stop", "Stop", 'verrou.py" stop', "rattrapage non soldé"),
]


def _commands_for_event(hooks: dict[str, Any], event: str) -> list[str]:
    """Extrait toutes les commandes 'command' pour un événement donné."""
    try:
        event_blocks = hooks.get("hooks", {}).get(event, [])
        if not isinstance(event_blocks, list):
            return []
        commands: list[str] = []
        for block in event_blocks:
            if not isinstance(block, dict):
                continue
            for hook in block.get("hooks", []):
                if isinstance(hook, dict) and hook.get("type") == "command":
                    cmd = hook.get("command")
                    if isinstance(cmd, str):
                        commands.append(cmd)
        return commands
    except Exception:
        return []


def _is_hooked(hooks: dict[str, Any], event: str, fragment: str) -> bool:
    """Vérifie si au moins une commande de l'événement contient le fragment."""
    for cmd in _commands_for_event(hooks, event):
        if fragment in cmd:
            return True
    return False


def guard_states(hooks: Any) -> list[tuple[str, str, str, str]]:
    """
    Retourne l'état des 6 garde-fous dans l'ordre.
    Chaque entrée : (couleur, libellé, rôle, message_si_rouge)
    """
    states: list[tuple[str, str, str, str]] = []

    if not isinstance(hooks, dict):
        for label, event, fragment, role in _GUARDS:
            states.append((
                "ROUGE",
                label,
                f"{role} : NON branché sur {event}",
                f"rebrancher {fragment} sur {event} dans hooks/hooks.json",
            ))
        return states

    for label, event, fragment, role in _GUARDS:
        if _is_hooked(hooks, event, fragment):
            states.append(("VERT", label, role, ""))
        else:
            states.append((
                "ROUGE",
                label,
                f"{role} : NON branché sur {event}",
                f"rebrancher {fragment} sur {event} dans hooks/hooks.json",
            ))
    return states


def startup_line(states: list[tuple[str, str, str, str]]) -> str:
    """Ligne de démarrage pour le hook UserPromptSubmit."""
    total = len(states)
    verts = [label for color, label, _, _ in states if color == "VERT"]
    n = len(verts)

    if n == total:
        return f"sealwiki branché : garde-fous {n}/{total} actifs ({', '.join(verts)})."
    else:
        rouges = [label for color, label, _, _ in states if color == "ROUGE"]
        return f"sealwiki : garde-fous {n}/{total} actifs — DÉBRANCHÉ : {', '.join(rouges)}."


def summary(states: list[tuple[str, str, str, str]]) -> tuple[str, str, str, str]:
    """Bilan pour la commande doctor : (couleur, composant, détail, fix_premier_rouge)."""
    total = len(states)
    verts = [label for color, label, _, _ in states if color == "VERT"]
    n = len(verts)

    if n == total:
        return ("VERT", "garde-fous", f"{n}/{total} branchés", "")
    else:
        rouges = [label for color, label, _, _ in states if color == "ROUGE"]
        premier_fix = ""
        for color, label, _, fix in states:
            if color == "ROUGE":
                premier_fix = fix
                break
        return (
            "ROUGE",
            "garde-fous",
            f"{n}/{total} branchés, débranchés : {', '.join(rouges)}",
            premier_fix,
        )
