#!/usr/bin/env python3
"""verify_log.py - checks a sealwiki journal (vault/log.md) WITHOUT sealwiki: about 50 lines, standard library only.
Read it, then run it: python3 verify_log.py path/to/vault/log.md   (exit 0 = chain intact, 1 = broken).
The format is described in docs/FORMAT.md."""
import hashlib, re, sys

GENESIS = "0" * 64
SEAL = re.compile(r"^<!-- chain prev=([0-9a-f]{64}) hash=([0-9a-f]{64}) -->$")
HISTORY = re.compile(r"^<!-- chain history sha256=([0-9a-f]{64}) -->$")


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def verify(text):
    lines = text.split("\n")
    expected = GENESIS
    for i, line in enumerate(lines):  # optional sealed history: everything above the marker, hashed as one block
        m = HISTORY.fullmatch(line)
        if m:
            head = "\n".join(lines[:i]) + ("\n" if i > 0 else "")
            if sha(head) != m.group(1):
                return False, "the history block above line %d was rewritten" % (i + 1)
            expected, lines = m.group(1), lines[i + 1:]
            break
    body, count = None, 0
    for number, line in enumerate(lines, 1):
        if line.startswith("## ["):
            if body is not None:
                return False, "entry %d has no seal" % (count + 1)
            body = line + "\n"
        elif body is not None:
            m = SEAL.fullmatch(line)
            if not m:
                body += line + "\n"
                continue
            count += 1
            if m.group(1) != expected:
                return False, "entry %d does not follow the previous one" % count
            if m.group(2) != sha(m.group(1) + "\n" + body):
                return False, "entry %d was rewritten (%s)" % (count, body.split("\n", 1)[0])
            expected, body = m.group(2), None
    if body is not None:
        return False, "the last entry has no seal"
    return True, "%d entries, chain intact, last hash %s" % (count, expected)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python3 verify_log.py vault/log.md")
    ok, message = verify(open(sys.argv[1], encoding="utf-8").read())
    print(("OK   " if ok else "BROKEN ") + message)
    sys.exit(0 if ok else 1)
