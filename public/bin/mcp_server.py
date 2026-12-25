#!/usr/bin/env python3
"""mcp_server.py - a stdio MCP server (JSON-RPC 2.0, one JSON message per line) exposing journal_add, check, doctor and close_check as tools."""

import os
import sys
import json
import subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

USAGE = "usage: mcp_server.py | --notice | --autotest"

NOTICE = (
    "NAME      mcp_server.py - a Model Context Protocol server on stdio: one JSON-RPC 2.0 message per line on stdin, one JSON answer per line on stdout (flushed), exposing journal_add, check, doctor and close_check.\n"
    "READS     stdin: initialize, notifications (no id, no answer), tools/list, tools/call; unknown methods answer error -32601, unreadable lines error -32700 with id null.\n"
    "WRITES    nothing itself; tools/call runs the repo tool in a subprocess (sys.executable, no shell) and returns its stdout then stderr as text, isError when the exit code is not 0. Exit 0 clean stdin close, 2 usage.\n"
    "EXAMPLE   python3 mcp_server.py < fixture.jsonl\n"
    "PITFALLS  2026-12-03 a notification answered with a reply desynchronizes the client: a message without id gets NO answer, ever.\n"
    "          Tools are launched as subprocesses, never imported, so a refusal keeps its own exit code."
)

BIN = os.path.dirname(os.path.abspath(__file__))

TOOLS = [
    {
        "name": "journal_add",
        "description": "Append one sealed entry to a vault's append-only log.md.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "vault": {"type": "string", "description": "vault directory"},
                "title": {"type": "string", "description": "entry title"},
                "fields": {"type": "object", "additionalProperties": {"type": "string"}, "description": "field name to value pairs"},
                "geste": {"type": "string", "description": "gesture id (optional)"},
                "sujet": {"type": "string", "description": "subject (optional)"},
                "remplace": {"type": "string", "description": "title of the entry replaced (optional)"},
            },
            "required": ["vault", "title", "fields"],
        },
    },
    {
        "name": "check",
        "description": "Run the vault chain and page checks for a project.",
        "inputSchema": {
            "type": "object",
            "properties": {"project": {"type": "string", "description": "project directory"}},
            "required": ["project"],
        },
    },
    {
        "name": "doctor",
        "description": "Diagnose a project's sealwiki wiring.",
        "inputSchema": {
            "type": "object",
            "properties": {"project": {"type": "string", "description": "project directory"}},
            "required": ["project"],
        },
    },
    {
        "name": "close_check",
        "description": "Run the end-of-turn closing check for a project.",
        "inputSchema": {
            "type": "object",
            "properties": {"project": {"type": "string", "description": "project directory"}},
            "required": ["project"],
        },
    },
]

REQUIRED = {t["name"]: t["inputSchema"]["required"] for t in TOOLS}


def _tool_command(name, args):
    """Build the argv for a tool call, or return (None, reason) when arguments are unusable."""
    if name == "journal_add":
        fields = args["fields"]
        if not isinstance(fields, dict) or any(not isinstance(v, str) for v in fields.values()):
            return (None, "fields must be an object of strings")
        cmd = [sys.executable, os.path.join(BIN, "journal_add.py"),
               "--vault", args["vault"], "--title", args["title"]]
        for key, value in fields.items():
            cmd += ["--field", key + "=" + value]
        for opt in ("geste", "sujet", "remplace"):
            if args.get(opt) is not None:
                cmd += ["--" + opt, args[opt]]
        return (cmd, None)
    if name == "check":
        return ([sys.executable, os.path.join(BIN, "sealwiki.py"), "check", "--project", args["project"]], None)
    if name == "doctor":
        return ([sys.executable, os.path.join(BIN, "sealwiki.py"), "doctor", "--project", args["project"]], None)
    if name == "close_check":
        return ([sys.executable, os.path.join(BIN, "sealwiki.py"), "close", "--check", "--project", args["project"]], None)
    return (None, "unknown tool: " + str(name))


def _call_tool(name, args):
    """Run a tools/call and return the result object."""
    if not isinstance(args, dict):
        args = {}
    if name not in REQUIRED:
        return {"content": [{"type": "text", "text": "unknown tool: " + str(name)}], "isError": True}
    missing = [k for k in REQUIRED[name] if args.get(k) is None]
    if missing:
        return {"content": [{"type": "text", "text": "missing required argument(s): " + ", ".join(missing)}], "isError": True}
    cmd, reason = _tool_command(name, args)
    if cmd is None:
        return {"content": [{"type": "text", "text": reason}], "isError": True}
    proc = subprocess.run(cmd, capture_output=True, text=True)
    return {"content": [{"type": "text", "text": proc.stdout + proc.stderr}], "isError": proc.returncode != 0}


def handle_message(msg):
    """Return the answer dict for one parsed message, or None when no answer is due."""
    method = msg.get("method")
    msgid = msg.get("id")
    if msgid is None:
        return None  # a notification gets no answer
    if method == "initialize":
        params = msg.get("params") or {}
        version = params.get("protocolVersion") or "2025-06-18"
        return {"jsonrpc": "2.0", "id": msgid, "result": {
            "protocolVersion": version,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "sealwiki", "version": "0.5.9"},
        }}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msgid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = msg.get("params") or {}
        return {"jsonrpc": "2.0", "id": msgid, "result": _call_tool(params.get("name"), params.get("arguments"))}
    return {"jsonrpc": "2.0", "id": msgid, "error": {"code": -32601, "message": "Method not found"}}


FIXTURE = [
    '{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}}',
    '{"jsonrpc": "2.0", "method": "notifications/initialized"}',
    '{"jsonrpc": "2.0", "id": 2, "method": "tools/list"}',
    '{"jsonrpc": "2.0", "id": 4, "method": "nimporte"}',
]


def main():
    args = sys.argv[1:]
    if args == ["--notice"]:
        print(NOTICE)
        sys.exit(0)
    if args:
        print(USAGE)
        sys.exit(2)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            answer = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        else:
            if not isinstance(msg, dict):
                answer = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
            else:
                answer = handle_message(msg)
        if answer is not None:
            sys.stdout.write(json.dumps(answer) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    import exit_log
    exit_log.run(main, "mcp_server", sys.argv[1:])
