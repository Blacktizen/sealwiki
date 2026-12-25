#!/usr/bin/env python3
import json
import os
import re
import sys
import subprocess
import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import block_rules

USAGE = "usage: block_log.py add --tool T --json FILE | replay --tool T --tool-version V [--timeout S] | report --tool T | --notice | --autotest"

NOTICE = (
    "NAME      block_log.py - one block log per refusing tool: appends the refused input, then the dated result of each replay; never erases.\n"
    "READS     SEALWIKI_HOME/blocks/<tool>.jsonl, else ~/.sealwiki/blocks/<tool>.jsonl; the JSON list given to add.\n"
    "WRITES    appended lines only, to that same file. Exits 0 on success, 2 on a bad argument or an unreadable input file.\n"
    "EXAMPLE   python3 block_log.py replay --tool guard --tool-version 1a2b3c4\n"
    "PITFALLS  2026-09-26 a refusal seen weeks ago may come from an older version of the tool: replay it today and write what happened next to it, never in its place."
)


def home_dir():
    return os.environ.get("SEALWIKI_HOME") or os.path.expanduser("~/.sealwiki")


def log_path(home, tool):
    if not re.fullmatch(r"[a-z0-9_-]+", tool):
        raise ValueError("invalid tool name: " + tool)
    return os.path.join(home, "blocks", tool + ".jsonl")


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def read_log(home, tool):
    p = log_path(home, tool)
    if not os.path.isfile(p):
        return [], 0
    with open(p, "r", encoding="utf-8") as f:
        content = f.read()
    return block_rules.parse_lines(content)


def append(home, tool, records):
    p = log_path(home, tool)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def record_block(tool, rule, tool_input, reason, version, replay, source="live", home=None, when=None):
    if home is None:
        home = home_dir()
    if when is None:
        when = now()
    b = block_rules.make_block(tool, rule, tool_input, reason, when, version, replay, source)
    log_path(home, tool)
    append(home, tool, [b])
    return b


def add_blocks(home, tool, blocks):
    records, _ = read_log(home, tool)
    added = []
    duplicates = 0
    rejected = 0
    for b in blocks:
        if not isinstance(b, dict):
            rejected += 1
            continue
        if b.get("kind") != "block":
            rejected += 1
            continue
        if b.get("tool") != tool:
            rejected += 1
            continue
        if b.get("id") != block_rules.block_id(tool, b.get("input")):
            rejected += 1
            continue
        if b.get("replay") is not None and block_rules.check_replay(b["replay"]) != "":
            rejected += 1
            continue
        if block_rules.is_duplicate(records + added, b):
            duplicates += 1
            continue
        added.append(b)
    if added:
        append(home, tool, added)
    return (len(added), duplicates, rejected)


def run_replay(spec, timeout):
    env = dict(os.environ)
    env.update(spec.get("env") or {})
    try:
        result = subprocess.run(
            spec["argv"],
            input=spec.get("stdin"),
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
        return (True, result.returncode, result.stdout)
    except (FileNotFoundError, PermissionError, OSError, subprocess.TimeoutExpired):
        return (False, None, "")


def replay_tool(home, tool, version, timeout):
    records, _ = read_log(home, tool)
    latest = block_rules.latest(records)
    replays = []
    counters = {"reproduced": 0, "no_longer_reproduced": 0, "not_replayable": 0}
    for bid, state in latest.items():
        spec = state["block"]["replay"]
        if spec is None:
            outcome = "not_replayable"
            rc = None
            detail = "no replay command kept"
        else:
            ran, rc, out = run_replay(spec, timeout)
            outcome = block_rules.judge(spec, ran, rc, out)
            detail = out.strip() if ran else "could not run within the time limit or not found"
        replay_line = block_rules.make_replay(bid, now(), version, outcome, rc, detail)
        replays.append(replay_line)
        counters[outcome] = counters.get(outcome, 0) + 1
    if replays:
        append(home, tool, replays)
    return (len(replays), counters)


def report_lines(home, tool):
    records, bad = read_log(home, tool)
    st = block_rules.latest(records)
    s = block_rules.summary(records)
    nb = sum(1 for r in records if r.get("kind") == "block")
    return [
        f"tool {tool}: {nb} blocks, {len(st)} distinct, {bad} unreadable lines",
        f"reproduced: {s['reproduced']}",
        f"no_longer_reproduced: {s['no_longer_reproduced']}",
        f"not_replayable: {s['not_replayable']}",
        f"never_replayed: {s['never_replayed']}",
    ]


def _cli_add(rest):
    tool = None
    json_file = None
    i = 0
    while i < len(rest):
        if rest[i] == "--tool" and i + 1 < len(rest):
            tool = rest[i + 1]
            i += 2
        elif rest[i] == "--json" and i + 1 < len(rest):
            json_file = rest[i + 1]
            i += 2
        else:
            print(USAGE)
            sys.exit(2)
    if tool is None or json_file is None:
        print(USAGE)
        sys.exit(2)
    try:
        log_path(home_dir(), tool)
    except ValueError:
        print(USAGE)
        sys.exit(2)
    try:
        with open(json_file, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        print(f"cannot read {json_file}")
        sys.exit(2)
    if not isinstance(data, list):
        print(f"cannot read {json_file}")
        sys.exit(2)
    a, d, r = add_blocks(home_dir(), tool, data)
    print(f"added {a}, duplicates {d}, rejected {r}")
    sys.exit(0)


def _cli_replay(rest):
    tool = None
    tool_version = None
    timeout = 20.0
    i = 0
    while i < len(rest):
        if rest[i] == "--tool" and i + 1 < len(rest):
            tool = rest[i + 1]
            i += 2
        elif rest[i] == "--tool-version" and i + 1 < len(rest):
            tool_version = rest[i + 1]
            i += 2
        elif rest[i] == "--timeout" and i + 1 < len(rest):
            timeout = float(rest[i + 1])
            i += 2
        else:
            print(USAGE)
            sys.exit(2)
    if tool is None or tool_version is None:
        print(USAGE)
        sys.exit(2)
    try:
        log_path(home_dir(), tool)
    except ValueError:
        print(USAGE)
        sys.exit(2)
    n, c = replay_tool(home_dir(), tool, tool_version, timeout)
    print(f"replayed {n}: reproduced {c['reproduced']}, no_longer_reproduced {c['no_longer_reproduced']}, not_replayable {c['not_replayable']}")
    sys.exit(0)


def _cli_report(rest):
    tool = None
    i = 0
    while i < len(rest):
        if rest[i] == "--tool" and i + 1 < len(rest):
            tool = rest[i + 1]
            i += 2
        else:
            print(USAGE)
            sys.exit(2)
    if tool is None:
        print(USAGE)
        sys.exit(2)
    try:
        log_path(home_dir(), tool)
    except ValueError:
        print(USAGE)
        sys.exit(2)
    for line in report_lines(home_dir(), tool):
        print(line)
    sys.exit(0)


def main():
    args = sys.argv[1:]
    if not args:
        print(USAGE)
        sys.exit(2)
    cmd = args[0]
    if cmd == "--notice":
        print(NOTICE)
        sys.exit(0)
    elif cmd == "add":
        _cli_add(args[1:])
    elif cmd == "replay":
        _cli_replay(args[1:])
    elif cmd == "report":
        _cli_report(args[1:])
    else:
        print(USAGE)
        sys.exit(2)


if __name__ == "__main__":
    main()
