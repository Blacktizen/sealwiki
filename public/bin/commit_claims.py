#!/usr/bin/env python3
"""commit_claims.py - lists the hex hashes a markdown text presents as commits."""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

QUALIFIERS = ["gist", "sha256", "sha-256", "fingerprint", "empreinte", "checksum", "digest", "hash"]
WINDOW = 60


def strip_code_blocks(text):
    """Remove lines between pairs of triple-backtick delimiters, inclusive."""
    lines = text.split("\n")
    result = []
    in_block = False
    for line in lines:
        if line.lstrip().startswith("```"):
            in_block = not in_block
            continue
        if not in_block:
            result.append(line)
    return "\n".join(result)


def is_candidate(token):
    """True if token is a 7-40 char lowercase hex string with at least one digit and one letter."""
    if not (7 <= len(token) <= 40):
        return False
    if not re.fullmatch(r"[0-9a-f]+", token):
        return False
    return any(c.isdigit() for c in token) and any(c.isalpha() for c in token)


def claims(text, qualifiers=None, declared=()):
    """Return {'commits': [...], 'excluded': [(token, motive), ...]} from a markdown text."""
    if qualifiers is None:
        qualifiers = QUALIFIERS
    if not isinstance(text, str):
        return {"commits": [], "excluded": []}

    cleaned = strip_code_blocks(text)
    declared_lower = {d.lower() for d in declared}
    commits_set = set()
    excluded_set = set()

    for line in cleaned.split("\n"):
        for m in re.finditer(r"`([^`\n]+)`", line):
            token = m.group(1).strip()
            if not is_candidate(token):
                continue
            if token.lower() in declared_lower:
                excluded_set.add((token, "declared"))
            else:
                before = line[max(0, m.start() - WINDOW):m.start()].lower()
                q = None
                for qual in qualifiers:
                    if re.search(r"(?<![a-z0-9_])" + re.escape(qual) + r"(?![a-z0-9_])", before):
                        q = qual
                        break
                if q is not None and "commit" not in before:
                    excluded_set.add((token, "qualifier " + q))
                else:
                    commits_set.add(token)

    return {"commits": sorted(commits_set), "excluded": sorted(excluded_set)}
