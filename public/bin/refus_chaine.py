#!/usr/bin/env python3
"""refus_chaine.py - when a guard refuses one part of a chained Bash command, Claude Code
runs NONE of the parts. The refusal text must say so, name the refused part, and list the
others so they get re-run in a separate call. Only the text changes: a guard never refuses
more (or less) than before. Accents are written with \\u escapes: no accented bytes in code.

usage: refus_chaine.explain(reason, tool_name, tool_input, is_culprit) | --autotest"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import shell_split

_LIMIT = 200
_OPEN = "\u00ab"   # \u00ab
_CLOSE = "\u00bb"  # \u00bb


def _cut(text):
    text = text.strip()
    if len(text) > _LIMIT:
        return text[:_LIMIT] + "..."
    return text


def explain(reason, tool_name, tool_input, is_culprit):
    """Append to a guard's refusal what refusing a chained Bash command really means:
    nothing of it ran. Non-Bash, a single-part command, or any error: reason unchanged.
    is_culprit(part) -> True when that part alone would be refused; an is_culprit that
    raises counts as False. explain never raises."""
    try:
        if tool_name != "Bash" or not isinstance(tool_input, dict):
            return reason
        command = tool_input.get("command")
        if not isinstance(command, str):
            return reason
        parts = shell_split.split_segments(command)
        if len(parts) < 2:
            return reason
        culprit = None
        for part in parts:
            try:
                if is_culprit(part):
                    culprit = part
                    break
            except Exception:
                continue  # an is_culprit that raises counts as False (lot 55, 11/12)
        out = reason + (" RIEN de cette commande n'a \u00e9t\u00e9 ex\u00e9cut\u00e9 : "
                        "elle a %d parties cha\u00een\u00e9es. " % len(parts))
        if culprit is not None:
            out += "Partie refus\u00e9e : " + _OPEN + " " + _cut(culprit) + " " + _CLOSE + "."
        else:
            out += "Partie refus\u00e9e : la commande enti\u00e8re."
        if "<<" in command:
            out += " Relance-la sans la partie refus\u00e9e."
        else:
            others = [p for p in parts if p != culprit]
            out += (" Relance les autres parties seules, dans un appel s\u00e9par\u00e9 : "
                    + " ; ".join(_OPEN + " " + _cut(p) + " " + _CLOSE for p in others) + ".")
        return out
    except Exception:
        return reason


if __name__ == "__main__":
    print("usage: refus_chaine.explain(reason, tool_name, tool_input, is_culprit) | --autotest")
    sys.exit(0)
