#!/usr/bin/env python3
"""exit_log.py - runs a tool's main() and keeps every refusal: $SEALWIKI_HOME/blocks/<tool>.jsonl, one JSON line with
the arguments given and the end of what the tool printed. Append only; a trouble with this log never changes the exit."""
import datetime
import hashlib
import inspect
import json
import os
import sys

KEPT = 2000  # characters of the output kept with a refusal


class Tee:
    """Writes to the real stream and keeps a copy."""

    def __init__(self, stream, parts):
        self.stream, self.parts = stream, parts

    def write(self, text):
        self.parts.append(text)
        return self.stream.write(text)

    def __getattr__(self, name):
        return getattr(self.stream, name)


def _record(tool, text, argv, number):
    try:
        folder = os.path.join(os.environ.get("SEALWIKI_HOME") or os.path.join(os.path.expanduser("~"), ".sealwiki"), "blocks")
        os.makedirs(folder, exist_ok=True)
        now = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        given = {"argv": list(argv), "cwd": os.getcwd()}
        line = {"kind": "block", "id": hashlib.sha256((now + tool + json.dumps(given)).encode("utf-8")).hexdigest()[:16],
                "time": now, "tool": tool, "rule": "exit_" + str(number), "input": given, "reason": text[-KEPT:]}
        with open(os.path.join(folder, tool + ".jsonl"), "a", encoding="utf-8", errors="replace") as handle:
            handle.write(json.dumps(line, ensure_ascii=False) + "\n")
    except Exception as error:
        sys.stderr.write("BLOCK LOG FAILED: " + str(error) + "\n")


def run(main, tool, argv):
    """Run main() and leave with its code; a refusal, a failure or a crash is logged first."""
    parts, real = [], (sys.stdout, sys.stderr)
    sys.stdout, sys.stderr = Tee(real[0], parts), Tee(real[1], parts)
    asks = any(p.default is p.empty and p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD) for p in inspect.signature(main).parameters.values())
    try:
        code = main(list(argv)) if asks else main()
        if isinstance(code, int) and not isinstance(code, bool) and code != 0:
            raise SystemExit(code)
    except SystemExit as stop:
        if stop.code not in (0, None):
            number = stop.code if isinstance(stop.code, int) else 1
            _record(tool, "".join(parts) + ("" if isinstance(stop.code, int) else str(stop.code)), argv, number)
        raise
    except Exception as error:
        _record(tool, "".join(parts) + "\n" + type(error).__name__ + ": " + str(error), argv, 1)
        raise
    finally:
        sys.stdout, sys.stderr = real
