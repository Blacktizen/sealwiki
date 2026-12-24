#!/usr/bin/env python3
"""Pure module: seals and verifies an append-only vault log chain."""

import hashlib
import os
import re
import subprocess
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


def _autotest():
    """Run the seven proofs; print one PASS/FAIL line per proof; return True if all pass."""
    PRE = "---\ntitle: Log\n---\n# Log\n\n"
    E1 = render(GENESIS, "2026-09-26 10:00", "setup", [("Decision", "vault created")])
    E2 = render(entry_hash(GENESIS, E1.split("<!--")[0]), "2026-09-26 11:00", "second", [("Decision", "b")])
    LOG = PRE + E1 + "\n" + E2
    H2 = entries(LOG)[1]["hash"] if len(entries(LOG)) == 2 else ""
    E3 = render(H2, "2026-09-26 12:00", "third", [("Why", "c")])

    all_pass = True

    # Proof 1
    r1 = (
        E1.startswith("## [2026-09-26 10:00] setup\nDecision: vault created\n<!-- chain prev=" + GENESIS + " hash=")
        and E1.endswith(" -->\n")
        and verify(LOG) == (True, 2, None, "")
        and verify(PRE) == (True, 0, None, "")
        and last_hash(PRE) == GENESIS
    )
    a1 = (
        E1.startswith("## [2026-09-26 10:00] setup\nDecision: vault created\n<!-- chain prev=" + GENESIS + " hash="),
        E1.endswith(" -->\n"),
        verify(LOG),
        verify(PRE),
        last_hash(PRE),
    )
    if r1:
        print("PASS 1 expected=True actual=True")
    else:
        all_pass = False
        print("FAIL 1 expected=True actual=" + repr(a1))

    # Proof 2
    r2 = (
        verify(LOG + "\n" + E3) == (True, 3, None, "")
        and last_hash(LOG + "\n" + E3) == entries(LOG + "\n" + E3)[2]["hash"]
    )
    a2 = (verify(LOG + "\n" + E3), last_hash(LOG + "\n" + E3), entries(LOG + "\n" + E3)[2]["hash"])
    if r2:
        print("PASS 2 expected=True actual=True")
    else:
        all_pass = False
        print("FAIL 2 expected=True actual=" + repr(a2))

    # Proof 3
    r3 = (
        verify(LOG.replace("Decision: b", "Decision: B")) == (False, 2, 1, "entry 1 was rewritten")
        and verify(PRE + E2) == (False, 1, 0, "entry 0 does not follow the previous one")
    )
    a3 = (verify(LOG.replace("Decision: b", "Decision: B")), verify(PRE + E2))
    if r3:
        print("PASS 3 expected=True actual=True")
    else:
        all_pass = False
        print("FAIL 3 expected=True actual=" + repr(a3))

    # Proof 4
    r4 = (
        verify(LOG + "\n## [2026-09-26 13:00] unsealed\nDecision: x\n") == (False, 3, 2, "entry 2 has no seal")
        and last_hash(LOG + "\n## [2026-09-26 13:00] unsealed\n") is None
        and verify(PRE + E1 + "\n" + E3) == (False, 2, 1, "entry 1 does not follow the previous one")
    )
    a4 = (
        verify(LOG + "\n## [2026-09-26 13:00] unsealed\nDecision: x\n"),
        last_hash(LOG + "\n## [2026-09-26 13:00] unsealed\n"),
        verify(PRE + E1 + "\n" + E3),
    )
    if r4:
        print("PASS 4 expected=True actual=True")
    else:
        all_pass = False
        print("FAIL 4 expected=True actual=" + repr(a4))

    # Proof 5
    proc = subprocess.run(
        [sys.executable, os.path.abspath(__file__), "--notice"],
        capture_output=True,
        text=True,
    )
    proc2 = subprocess.run(
        [sys.executable, os.path.abspath(__file__)],
        capture_output=True,
        text=True,
    )
    r5 = (
        proc.returncode == 0
        and proc.stdout.startswith("NAME      chain_rules.py")
        and proc2.returncode == 2
        and proc2.stdout == USAGE
    )
    a5 = (proc.returncode, proc.stdout[:40], proc2.returncode, proc2.stdout)
    if r5:
        print("PASS 5 expected=True actual=True")
    else:
        all_pass = False
        print("FAIL 5 expected=True actual=" + repr(a5))

    # Proof 6
    OLDH = "# Log\n\n## [2025-01-01 10:00] ancien\nDecision: a\n"
    sfx, serr = history_seal.seal_text(OLDH)
    t = OLDH + sfx
    lh = last_hash(t)
    t2 = t + render(lh, "2026-12-03 10:00", "suite", [("Decision", "b")])
    r6 = verify(t2)[0] is True and lh != GENESIS
    a6 = (verify(t2)[0], lh != GENESIS)
    if r6:
        print("PASS 6 expected=True actual=True")
    else:
        all_pass = False
        print("FAIL 6 expected=True actual=" + repr(a6))

    # Proof 7
    t3 = t2.replace("Decision: a", "Decision: X")
    r7 = verify(t3)[0] is False
    a7 = (verify(t3)[0],)
    if r7:
        print("PASS 7 expected=True actual=True")
    else:
        all_pass = False
        print("FAIL 7 expected=True actual=" + repr(a7))

    return all_pass


def main():
    if len(sys.argv) == 2 and sys.argv[1] == "--notice":
        sys.stdout.write(NOTICE)
        sys.exit(0)
    elif len(sys.argv) == 2 and sys.argv[1] == "--autotest":
        sys.exit(0 if _autotest() else 1)
    else:
        sys.stdout.write(USAGE)
        sys.exit(2)


if __name__ == "__main__":
    import exit_log
    exit_log.run(main, "chain_rules", sys.argv[1:])
