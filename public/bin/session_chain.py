#!/usr/bin/env python3
import json
import hashlib
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

GENESIS = "0" * 64


def canonical(record):
    """Return the canonical JSON serialization of a record."""
    return json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def seal(last, entry):
    """Seal a new entry that follows the last sealed line.

    Returns the new line dict including seq, prev, and hash keys.
    """
    line = dict(entry)
    line["seq"] = 0 if last is None else last["seq"] + 1
    line["prev"] = GENESIS if last is None else last["hash"]
    line["hash"] = hashlib.sha256((line["prev"] + canonical(line)).encode("utf-8")).hexdigest()
    return line


def verify(lines):
    """Verify the hash chain of log lines.

    Returns a 4-tuple (ok, n, bad, reason).
    """
    filtered = [entry for entry in lines if entry.strip()]
    n = len(filtered)
    expected = GENESIS
    for idx, raw in enumerate(filtered):
        try:
            record = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            return (False, n, idx, "line " + str(idx) + " is not a JSON object")
        if not isinstance(record, dict):
            return (False, n, idx, "line " + str(idx) + " is not a JSON object")
        if record.get("seq") != idx:
            return (False, n, idx, "line " + str(idx) + " has seq " + str(record.get("seq")))
        if record.get("prev") != expected:
            return (False, n, idx, "line " + str(idx) + " does not follow the previous one")
        body = dict(record)
        body.pop("hash", None)
        computed = hashlib.sha256((record["prev"] + canonical(body)).encode("utf-8")).hexdigest()
        if computed != record.get("hash"):
            return (False, n, idx, "line " + str(idx) + " was rewritten")
        expected = record["hash"]
    return (True, n, None, "")


def anchor_verdict(anchor, lines):
    """Compare the log to its anchor and return a one-word verdict."""
    records = []
    for entry in lines:
        if entry.strip():
            try:
                records.append(json.loads(entry))
            except (json.JSONDecodeError, ValueError):
                return "REWRITTEN"
    if anchor is None:
        return "NEW"
    if len(records) <= anchor["seq"]:
        return "TRUNCATED"
    if records[anchor["seq"]].get("hash") != anchor["hash"]:
        return "REWRITTEN"
    body = dict(records[anchor["seq"]])
    body.pop("hash", None)
    computed = hashlib.sha256((records[anchor["seq"]]["prev"] + canonical(body)).encode("utf-8")).hexdigest()
    if computed != records[anchor["seq"]].get("hash"):
        return "REWRITTEN"
    if len(records) == anchor["seq"] + 1:
        return "INTACT"
    return "AHEAD"


NOTICE_TEXT = (
    "NAME      session_chain.py - seals each line of a session log with the sha256 of the previous one, verifies the chain, and compares the log to its anchor.\n"
    "READS     nothing: pure module; the caller passes the log lines and the anchor.\n"
    "WRITES    nothing: seal() returns the line to append; verify() returns (ok, lines, first bad index, reason); anchor_verdict() one word.\n"
    "EXAMPLE   python3 session_chain.py --notice\n"
    "PITFALLS  2026-09-19 a chain cannot see a truncation: the last lines removed leave a valid chain.\n"
    "          The anchor, kept outside the log, is what sees it: TRUNCATED."
)


def main():
    if len(sys.argv) == 2 and sys.argv[1] == "--notice":
        print(NOTICE_TEXT)
        sys.exit(0)
    print("usage: session_chain.py --notice | --autotest")
    sys.exit(2)


if __name__ == "__main__":
    import exit_log
    exit_log.run(main, "session_chain", sys.argv[1:])
