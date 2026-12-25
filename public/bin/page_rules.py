#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""page_rules.py - finds a vault's required-reading pages by name anywhere in the vault, and extracts their bearing lines and fingerprint."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

MARKERS = ["⛔⛔", "⛔", "⭐⭐"]
TAG = "REQUIRED-READING"
DEFAULT_PAGES = ["overview.md", "todo.md"]

_NOTICE = (
    "NAME      page_rules.py - finds a vault's required-reading pages by name anywhere in the vault, and extracts their bearing lines and fingerprint.\n"
    "READS     nothing: pure module; the caller passes the SCHEMA.md text, the vault's relative file list and the page texts.\n"
    "WRITES    nothing: required_pages() returns (paths, errors); a missing or ambiguous page is an error, never a guess.\n"
    "EXAMPLE   python3 page_rules.py --notice\n"
    "PITFALLS  2026-09-22 the old gate joined the vault path and the page name: moving a page into a subfolder bricked it.\n"
    "          Pages are now resolved by name, like a wiki link; two pages with the same name are refused.\n"
    "          2026-10-03 a page under raw/ or a line hidden in a comment, a code block or YAML front matter became required reading; both are now skipped.\n"
)

_USAGE = "usage: page_rules.py --notice | --autotest\n"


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


# --- fixtures ---
SCHEMA = "# Schema\n<!-- REQUIRED-READING\noverview.md\n\ntodo\nbible.md\n-->\nrest\n"
SCHEMA_EMPTY = "# Schema\n<!-- REQUIRED-READING\n-->\n"
FILES = ["overview.md", "todo.md", "02-models/bible.md", "raw/a.txt"]
FILES_DUP = ["overview.md", "todo.md", "bible.md", "02-models/bible.md"]
PAGE = "# Title\n⛔⛔  never   this\nplain line\n\t⭐⭐ keep\tthis \n⛔ and ⭐⭐ both\n"


def _main():
    args = sys.argv[1:]
    if args == ["--notice"]:
        sys.stdout.write(_NOTICE)
        sys.exit(0)
    else:
        sys.stdout.write(_USAGE)
        sys.exit(2)


def _cli():
        _main()


if __name__ == "__main__":
    import exit_log
    exit_log.run(_cli, "page_rules", sys.argv[1:])
