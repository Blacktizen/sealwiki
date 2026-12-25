#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""page_rules.py - finds a vault's required-reading pages by name anywhere in the vault, and extracts their bearing lines and fingerprint."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

TAG = "REQUIRED-READING"
DEFAULT_PAGES = ["overview.md", "todo.md"]


def schema_pages(schema_text):
    """Extract required-page names from a schema text block."""
    if not isinstance(schema_text, str):
        return None
    lines = schema_text.split("\n")
    collected = []
    in_block = False
    for line in lines:
        if not in_block:
            if TAG in line:
                in_block = True
        else:
            if "-->" in line:
                break
            stripped = line.strip()
            if stripped:
                collected.append(stripped)
    if in_block and collected:
        return collected
    return None


def is_raw(path):
    """Return True when the first path segment, lowercased, is 'raw'."""
    return path.split("/", 1)[0].lower() == "raw"


def resolve(name, files):
    """Resolve a page name to a unique vault-relative path, never under raw/."""
    n = name.strip()
    if not n:
        return (None, "missing page: " + name)
    if "/" in n:
        if n in files and not is_raw(n):
            return (n, "")
        return (None, "missing page: " + n)
    target = n if n.endswith(".md") else n + ".md"
    matches = sorted(f for f in files if f.split("/")[-1] == target and not is_raw(f))
    if len(matches) == 0:
        return (None, "missing page: " + n)
    if target == "log.md" and target in matches:  # the journal is the one at the top, whatever a sub-folder holds (2026-12-24)
        return (target, "")
    if len(matches) == 1:
        return (matches[0], "")
    return (None, "ambiguous page: " + n + " matches " + ", ".join(matches))


def required_pages(schema_text, files):
    """Resolve all required pages; returns (paths, errors)."""
    names = schema_pages(schema_text)
    if names is None:
        names = DEFAULT_PAGES
    paths = []
    errors = []
    for name in names:
        path, err = resolve(name, files)
        if path is not None:
            paths.append(path)
        else:
            errors.append(err)
    return (paths, errors)
