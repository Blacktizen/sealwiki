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


def _autotest():
    checks = []

    def chk(name, good, detail=""):
        checks.append(("PASS" if good else "FAIL", name, detail))

    R = "refus d'origine"
    ENTIERE = "la commande enti\u00e8re"
    SANS_REFUSEE = "Relance-la sans la partie refus\u00e9e"

    # 1 - non-Bash: reason unchanged
    out = explain(R, "Write", {"file_path": "/x/y"}, lambda p: True)
    chk("non-Bash: reason unchanged", out == R, repr(out[:80]))

    # 2 - a single-part command: reason unchanged
    out = explain(R, "Bash", {"command": "python3 journal_add.py --vault /v"}, lambda p: True)
    chk("single part: reason unchanged", out == R, repr(out[:80]))

    # 3 - the culprit part is named, the other part is listed for re-running
    cmd = "echo a > /tmp/notes.txt; python3 journal_add.py --vault /v --title t"
    out = explain(R, "Bash", {"command": cmd}, lambda p: "journal_add.py" in p)
    idx = out.find("RIEN de cette commande")
    chk("culprit named, echo listed",
        idx >= 0 and "2 parties" in out and "journal_add.py" in out[idx:] and "echo a" in out[idx:],
        repr(out[-160:]))

    # 4 - no part faulty alone: the whole command is refused
    out = explain(R, "Bash", {"command": "ls; pwd"}, lambda p: False)
    chk("no culprit: whole command",
        "RIEN de cette commande" in out and ENTIERE in out, repr(out[-120:]))

    # 5 - a heredoc: relance without the refused part (heredocs do not survive a split)
    cmd = "cat << EOF\nx\nEOF\npython3 journal_add.py --vault /v"
    out = explain(R, "Bash", {"command": cmd}, lambda p: "journal_add" in p)
    chk("heredoc: relance without the refused part",
        SANS_REFUSEE in out and "Relance les autres parties" not in out, repr(out[-120:]))

    # 6 - is_culprit that raises: counts as False, explain never raises
    def boom(part):
        raise ValueError("boom")
    out = explain(R, "Bash", {"command": "ls; pwd"}, boom)
    chk("is_culprit raises: whole command, no exception", ENTIERE in out, repr(out[-120:]))

    # 7 - a culprit part longer than 200 chars is cut with ...
    out = explain(R, "Bash", {"command": "echo " + "z" * 300 + " > /tmp/f; ls"},
                  lambda p: "echo" in p)
    chk("culprit cut at 200 chars", "..." in out and "z" * 201 not in out, repr(out[-80:]))

    bad = sum(1 for st, _n, _d in checks if st == "FAIL")
    for st, name, detail in checks:
        print(st + " refus_chaine - " + name + ("" if st == "PASS" else " :: " + detail))
    print("ALL PASS (%d)" % len(checks) if bad == 0 else "FAIL (%d/%d)" % (len(checks) - bad, len(checks)))
    return 1 if bad else 0


if __name__ == "__main__":
    if "--autotest" in sys.argv:
        sys.exit(_autotest())
    print("usage: refus_chaine.explain(reason, tool_name, tool_input, is_culprit) | --autotest")
    sys.exit(0)
