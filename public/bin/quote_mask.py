#!/usr/bin/env python3
"""Masks the quoted text of a shell command the way the shell reads it."""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)(\w+)\1")


def region_end(text, i, kind, level=0):
    """Return the index just after the character that closes the region.

    Returns -1 if the region is not closed before the end of text,
    or if the nesting level exceeds 50.
    """
    if level > 50:
        return -1
    n = len(text)
    k = i
    depth = 1
    while k < n:
        if kind == "tick":
            if text[k] == "\\" and k + 1 < n:
                k += 2
            elif text[k] == "`":
                return k + 1
            else:
                k += 1
        elif kind == "dquote":
            if text[k] == "\\" and k + 1 < n:
                k += 2
            elif text[k] == '"':
                return k + 1
            elif text[k:k + 2] == "$(":
                e = region_end(text, k + 2, "paren", level + 1)
                if e == -1:
                    return -1
                k = e
            elif text[k:k + 2] == "${":
                e = region_end(text, k + 2, "brace", level + 1)
                if e == -1:
                    return -1
                k = e
            elif text[k] == "`":
                e = region_end(text, k + 1, "tick", level + 1)
                if e == -1:
                    return -1
                k = e
            else:
                k += 1
        elif kind in ("paren", "brace"):
            if text[k] == "\\" and k + 1 < n:
                k += 2
            elif text[k] == "'":
                j = text.find("'", k + 1)
                if j == -1:
                    return -1
                k = j + 1
            elif text[k] == '"':
                e = region_end(text, k + 1, "dquote", level + 1)
                if e == -1:
                    return -1
                k = e
            elif text[k] == "`":
                e = region_end(text, k + 1, "tick", level + 1)
                if e == -1:
                    return -1
                k = e
            elif text[k:k + 2] == "$(":
                e = region_end(text, k + 2, "paren", level + 1)
                if e == -1:
                    return -1
                k = e
            elif text[k:k + 2] == "${":
                e = region_end(text, k + 2, "brace", level + 1)
                if e == -1:
                    return -1
                k = e
            elif kind == "paren" and HEREDOC.match(text, k) and text[k - 1] != "<":
                # 2026-12-16 (lot 58): in "$(cat <<'E' ... E)" the body is data, an apostrophe
                # or a ) inside it closes nothing
                m = HEREDOC.match(text, k)
                last = re.compile(r"\n\t*" + re.escape(m.group(2)) + r"(?=\n|$)").search(text, m.end())
                k = last.end() if last else m.end()
            elif kind == "paren" and text[k] == "#" and (
                k == i or text[k - 1] in " \t\n;|&("
            ):
                j = text.find("\n", k)
                if j == -1:
                    return -1
                k = j
            elif kind == "paren" and text[k] == "(":
                depth += 1
                k += 1
            elif kind == "paren" and text[k] == ")":
                depth -= 1
                if depth == 0:
                    return k + 1
                k += 1
            elif kind == "brace" and text[k] == "}":
                return k + 1
            else:
                k += 1
    return -1


def scan(text):
    """Return (mask, closed) where mask is the same length as text.

    Each character in mask is either the original character (when it is
    outside quoted regions) or a space (when it is inside a quoted region).
    closed is True only if all quotes are properly terminated.
    """
    if not isinstance(text, str):
        return ("", False)
    n = len(text)
    i = 0
    state = "out"
    mask = []
    while i < n:
        if state == "out":
            if text[i] == "'":
                mask.append(text[i])
                state = "single"
                i += 1
            elif text[i] == '"':
                mask.append(text[i])
                state = "double"
                i += 1
            elif text[i] == "\\" and i + 1 < n:
                mask.append(text[i])
                mask.append(text[i + 1])
                i += 2
            else:
                mask.append(text[i])
                i += 1
        elif state == "single":
            if text[i] == "'":
                mask.append(text[i])
                state = "out"
            else:
                mask.append(" ")
            i += 1
        elif state == "double":
            if text[i] == "\\" and i + 1 < n:
                mask.append(" ")
                mask.append(" ")
                i += 2
            elif text[i] == '"':
                mask.append(text[i])
                state = "out"
                i += 1
            elif text[i:i + 2] == "$(":
                e = region_end(text, i + 2, "paren")
                if e == -1:
                    mask.append(" " * (n - i))
                    return ("".join(mask), False)
                mask.append(" " * (e - i))
                i = e
            elif text[i:i + 2] == "${":
                e = region_end(text, i + 2, "brace")
                if e == -1:
                    mask.append(" " * (n - i))
                    return ("".join(mask), False)
                mask.append(" " * (e - i))
                i = e
            elif text[i] == "`":
                e = region_end(text, i + 1, "tick")
                if e == -1:
                    mask.append(" " * (n - i))
                    return ("".join(mask), False)
                mask.append(" " * (e - i))
                i = e
            else:
                mask.append(" ")
                i += 1
    closed = state == "out"
    return ("".join(mask), closed)
