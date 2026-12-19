#!/usr/bin/env python3
"""p0_scan.py — no personal data in the repository (2026-12-19).

Scans every tracked file (or the staged diff with --staged) for personal paths, e-mail addresses
and private network addresses. Optional private words (names...) come from a file OUTSIDE the
repository: $SEALWIKI_P0_WORDS or ~/.sealwiki/p0_words.txt, one word per line, never committed.
Exit 1 and one line per hit when something is found; exit 0 otherwise.
    python3 tools/p0_scan.py            # all tracked files (CI)
    python3 tools/p0_scan.py --staged   # what the next commit adds (before commit / push)
    python3 tools/p0_scan.py --autotest
"""
import os
import re
import subprocess
import sys

GENERIC = {"user", "someone", "someo", "runner", "example", "me", "you", "alice", "bob", "name", "x", "foo",
           "shared", "linuxbrew"}
PATH = re.compile(r"/(?:Users|home)/([A-Za-z][\w.-]*)")
MAIL = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
MAIL_OK = re.compile(r"(?:^|\.)(?:example\.(?:com|org|invalid)|invalid|noreply\.github\.com|users\.noreply\.invalid|anthropic\.com|t|localhost)$|^\d+(?:\.\d+){3}$")
TAILNET = re.compile(r"\b100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}\b")


def private_words():
    p = os.environ.get("SEALWIKI_P0_WORDS") or os.path.expanduser("~/.sealwiki/p0_words.txt")
    try:
        with open(p, encoding="utf-8") as f:
            return [w.strip().lower() for w in f if w.strip() and not w.startswith("#")]
    except OSError:
        return []


def hits_in(text, words):
    out = []
    for m in PATH.finditer(text):
        if m.group(1).lower() not in GENERIC:
            out.append("personal path " + m.group(0))
    for m in MAIL.finditer(text):
        if not MAIL_OK.search(m.group(1).lower()):
            out.append("e-mail " + m.group(0))
    for m in TAILNET.finditer(text):
        out.append("private network address " + m.group(0))
    low = text.lower()
    for w in words:
        if re.search(r"\b" + re.escape(w) + r"\b", low):
            out.append("private word #" + str(words.index(w) + 1))  # never print the word itself
    return out


def scan(staged=False, words=None):
    words = private_words() if words is None else words
    found = []
    if staged:
        diff = subprocess.run(["git", "diff", "--cached", "-U0", "--no-color"], capture_output=True, text=True).stdout
        name = "?"
        for line in diff.splitlines():
            if line.startswith("+++ "):
                name = line[6:] if line.startswith("+++ b/") else line[4:]
            elif line.startswith("+"):
                found += [name + ": " + h for h in hits_in(line, words)]
        for f in subprocess.run(["git", "diff", "--cached", "--name-only"], capture_output=True, text=True).stdout.split():
            found += [f + ": file name, " + h for h in hits_in("/" + f, words)]
            if os.path.basename(f) == ".memoire":
                found.append(f + ": a .memoire file names a local vault, it never goes in a repository")
        return found
    files = subprocess.run(["git", "ls-files", "-z"], capture_output=True, text=True).stdout.split("\0")
    for f in filter(None, files):
        if os.path.basename(f) == ".memoire":
            found.append(f + ": a .memoire file names a local vault, it never goes in a repository")
        try:
            with open(f, encoding="utf-8") as fh:
                for n, line in enumerate(fh, 1):
                    found += [f + ":" + str(n) + ": " + h for h in hits_in(line, words)]
        except (UnicodeDecodeError, OSError):
            continue
    return found


def autotest():
    ok = True
    j = "jd" + "oe"  # built in pieces so that this file passes its own scan
    cases = [("/Us" + "ers/" + j + "/x", 1), ("/home/user/x", 0), ("a@b.example.com", 0), (j + "@" + "mail.test", 1),
             ("ci@example.invalid", 0), ("100." + "100.1.2", 1), ("100.20.1.2", 0), ("hello Zorglub", 1), ("zorglubs", 0)]
    for text, want in cases:
        got = len(hits_in(text, ["zorglub"]))
        good = got == want
        ok &= good
        print(("PASS " if good else "FAIL ") + repr(text) + " -> " + str(got))
    print("VERT" if ok else "ROUGE")
    return 0 if ok else 1


if __name__ == "__main__":
    if "--autotest" in sys.argv:
        sys.exit(autotest())
    found = scan("--staged" in sys.argv)
    for h in found:
        print("P0 " + h)
    print("P0: " + (str(len(found)) + " personal item(s) found" if found else "nothing personal found"))
    sys.exit(1 if found else 0)
