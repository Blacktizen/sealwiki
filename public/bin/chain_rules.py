#!/usr/bin/env python3
"""Pure module: seals and verifies an append-only vault log chain."""

import hashlib
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import history_seal

GENESIS = "0" * 64
SEAL = re.compile(r"^<!-- chain prev=([0-9a-f]{64}) hash=([0-9a-f]{64}) -->$")
# 2026-12-08: a line that starts like a seal but is not one (a field value holding
# "<!-- chain seq=7 prev=x hash=y -->") must break the chain, not pass as body.
FAKE = re.compile(r"^<!-- chain ")


def entry_hash(prev, body):
    """Return the sha256 hex digest of prev + newline + body."""
    return hashlib.sha256((prev + "\n" + body).encode("utf-8")).hexdigest()


def render(prev, when, title, fields):
    """Build a sealed markdown entry and return it as a string."""
    body = "## [" + when + "] " + title + "\n"
    for key, value in fields:
        body += key + ": " + value + "\n"
    return body + "<!-- chain prev=" + prev + " hash=" + entry_hash(prev, body) + " -->\n"


def entries(text):
    """Parse sealed entries from a journal text; return a list of dicts."""
    lines = text.split("\n")
    result = []
    current_lines = None

    for line in lines:
        if line.startswith("## ["):
            if current_lines is not None:
                body = "".join(l + "\n" for l in current_lines)
                result.append({"body": body, "prev": None, "hash": None})
            current_lines = [line]
        elif current_lines is not None:
            m = SEAL.fullmatch(line)
            if m:
                body = "".join(l + "\n" for l in current_lines)
                result.append({"body": body, "prev": m.group(1), "hash": m.group(2)})
                current_lines = None
            else:
                current_lines.append(line)

    if current_lines is not None:
        body = "".join(l + "\n" for l in current_lines)
        result.append({"body": body, "prev": None, "hash": None})

    return result


def verify(text):
    """Verify the seal chain; return (ok, n, bad, reason)."""
    tail, genesis, err = history_seal.split(text)
    if err is not None:
        return (False, 0, 0, err)
    ents = entries(tail)
    n = len(ents)
    # a line imitating a seal breaks the log even when every hash still matches
    k = -1
    for line in tail.split("\n"):
        if line.startswith("## ["):
            k += 1
        elif FAKE.match(line) and not SEAL.fullmatch(line):
            if k >= 0:
                return (False, n, k, "entry " + str(k) + " holds a fake seal line")
            return (False, n, 0, "the log holds a fake seal line")
    expected = genesis
    for i, e in enumerate(ents):
        if e["hash"] is None:
            return (False, n, i, "entry " + str(i) + " has no seal")
        if e["prev"] != expected:
            return (False, n, i, "entry " + str(i) + " does not follow the previous one")
        if e["hash"] != entry_hash(e["prev"], e["body"]):
            return (False, n, i, "entry " + str(i) + " was rewritten")
        expected = e["hash"]
    return (True, n, None, "")


def plain(body):
    """An entry without its date: a note put back later is the same note."""
    return body[20:]


def without(text, other):
    """The entries of text that other does not hold already."""
    held = {plain(e["body"]) for e in entries(other)}
    out, block = [], []
    for line in text.split("\n"):
        block.append(line)
        if SEAL.fullmatch(line):
            found = entries("\n".join(block) + "\n")
            if not found or plain(found[0]["body"]) not in held:
                out += block
            block = []
    return "\n".join(out + block)


def rechain(text):
    """Chain every entry of a broken log again, losing none (2026-12-24, 0.5.9). Return (new text, entries, titles
    of the entries whose text no longer matches their seal, torn last entry), or (None, 0, [], reason)."""
    _tail, genesis, err = history_seal.split(text)
    if err is not None:
        return (None, 0, [], err)
    lines = text.split("\n")
    start = next((i + 1 for i, l in enumerate(lines) if history_seal.MARKER.fullmatch(l)), 0)
    merged = any(l.startswith("<<<<<<< ") for l in lines[start:])
    out, prev, seen, changed, count = lines[:start], genesis, set(), [], 0
    entry = None

    def close(seal):
        nonlocal prev, count
        while entry and not entry[-1].strip():
            entry.pop()
        body = "".join(l + "\n" for l in entry)
        intact = bool(seal) and seal.group(2) == entry_hash(seal.group(1), body)
        key = (body, seal.group(1) if intact else None)
        if key in seen:
            return  # the two sides of a merge both hold it
        seen.add(key)
        if not intact:
            changed.append(entry[0][3:])
        digest = entry_hash(prev, body)
        out.extend(entry + ["<!-- chain prev=" + prev + " hash=" + digest + " -->"])
        prev = digest
        count += 1

    for line in lines[start:]:
        if merged and re.match(r"^(?:<{7} .*|\|{7}.*|={7}|>{7} .*)$", line):
            continue
        seal = SEAL.fullmatch(line)
        if line.startswith("## ["):
            if entry is not None:
                close(None)
            entry = [line]
        elif seal:
            if entry is not None:
                close(seal)
                entry = None
        elif entry is not None:
            entry.append(" " + line if FAKE.match(line) else line)
        elif not FAKE.match(line):
            out.append(line)
    torn = "\n".join(entry) if entry is not None else ""
    if torn:
        while out and not out[-1].strip():
            out.pop()
        out.append("")
    new = "\n".join(out)
    if not verify(new)[0]:
        return (None, 0, [], "the log cannot be chained again")
    return (new, count, changed, torn)


def last_hash(text):
    """Return the hash of the last entry, GENESIS if none, None if unsealed."""
    tail, genesis, err = history_seal.split(text)
    if err is not None:
        return None
    ents = entries(tail)
    if not ents:
        return genesis
    return ents[-1]["hash"]


NOTICE = (
    "NAME      chain_rules.py - seals each entry of a vault's append-only log with the sha256 of the previous one, and verifies the chain.\n"
    "READS     nothing: pure module; the caller passes the log text.\n"
    "WRITES    nothing: render() returns the sealed entry to append; verify() returns (ok, entries, first bad index, reason).\n"
    "EXAMPLE   python3 chain_rules.py --notice\n"
    "PITFALLS  2026-09-06 a log that nothing checked was rewritten in bulk at the end of a session.\n"
    "          A rewritten, removed or inserted entry now breaks the chain, and the closing check says which one.\n"
)

USAGE = "usage: chain_rules.py --notice | --autotest\n"


def main():
    if len(sys.argv) == 2 and sys.argv[1] == "--notice":
        sys.stdout.write(NOTICE)
        sys.exit(0)
    else:
        sys.stdout.write(USAGE)
        sys.exit(2)


if __name__ == "__main__":
    import exit_log
    exit_log.run(main, "chain_rules", sys.argv[1:])
