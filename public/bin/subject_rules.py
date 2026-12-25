#!/usr/bin/env python3
"""Pure module: reads subjects out of a sealed journal log and checks that each subject has one active entry."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chain_rules


def _title_of(body):
    """Return the title of an entry body whose first line is '## [YYYY-MM-DD HH:MM] title'."""
    first = body.split("\n", 1)[0]
    rest = first[len("## ["):]
    return rest.split("] ", 1)[1] if "] " in rest else rest


def titles(texte):
    """Return the list of entry titles, in order."""
    return [_title_of(e["body"]) for e in chain_rules.entries(texte)]


def fields(body):
    """Return the dict of 'Key: value' fields of an entry body, after its title line."""
    out = {}
    for line in body.split("\n")[1:]:
        if ": " in line:
            key, value = line.split(": ", 1)
            out[key] = value
    return out


def active_by_subject(texte):
    """Return dict sujet -> list of active titles; an entry is active if it has a Sujet field and no later entry Remplaces its title."""
    result = {}
    ents = chain_rules.entries(texte)
    for i, e in enumerate(ents):
        sujet = fields(e["body"]).get("Sujet")
        if sujet is None:
            continue
        title = _title_of(e["body"])
        replaced = any(fields(later["body"]).get("Remplace") == title for later in ents[i + 1:])
        if not replaced:
            result.setdefault(sujet, []).append(title)
    return result


def duplicates(texte):
    """Return the sorted list of (sujet, count) for subjects with more than one active entry."""
    return sorted((sujet, len(titles_)) for sujet, titles_ in active_by_subject(texte).items() if len(titles_) > 1)
