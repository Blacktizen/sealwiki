#!/usr/bin/env python3
"""Lifts every command substitution out of a shell command so each is judged on its own."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import quote_mask


def extract_subshells(text):
    """Extract all command substitutions from a shell command string.

    Returns a tuple (outer, inners) where outer is the command text with each
    substitution replaced by __SUB__, and inners is a list of the extracted
    commands in order of appearance.

    Raises:
        ValueError: if any substitution is not properly closed.
    """
    if not isinstance(text, str):
        return ("", [])

    out = []
    inners = []
    i = 0
    n = len(text)
    state = "out"

    while i < n:
        # 1. Inside single quotes: consume literally until the closing quote.
        if state == "single":
            out.append(text[i])
            if text[i] == "'":
                state = "out"
            i += 1
            continue

        # 2. Backslash escape (outside single quotes).
        if text[i] == "\\" and i + 1 < n:
            out.append(text[i:i + 2])
            i += 2
            continue

        # 3. Command / arithmetic / process substitution: $( ), $(( ), <( ), >( ).
        two = text[i:i + 2]
        if two == "$(" or (state == "out" and (two == "<(" or two == ">(")):
            e = quote_mask.region_end(text, i + 2, "paren")
            if e == -1:
                raise ValueError("unbalanced subshell")
            inners.append(text[i + 2:e - 1].strip())
            out.append("__SUB__")
            i = e
            continue

        # 4. Backtick substitution.
        if text[i] == "`":
            e = quote_mask.region_end(text, i + 1, "tick")
            if e == -1:
                raise ValueError("unbalanced subshell")
            inners.append(text[i + 1:e - 1].strip())
            out.append("__SUB__")
            i = e
            continue

        # 5. Opening single quote.
        if state == "out" and text[i] == "'":
            out.append(text[i])
            state = "single"
            i += 1
            continue

        # 6. Opening double quote.
        if state == "out" and text[i] == '"':
            out.append(text[i])
            state = "double"
            i += 1
            continue

        # 7. Closing double quote.
        if state == "double" and text[i] == '"':
            out.append(text[i])
            state = "out"
            i += 1
            continue

        # 8. Default: consume one character.
        out.append(text[i])
        i += 1

    return ("".join(out), inners)
