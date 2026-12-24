#!/usr/bin/env python3
"""mcp_server.py - a stdio MCP server (JSON-RPC 2.0, one JSON message per line) exposing journal_add, check, doctor and close_check as tools."""

import os
import sys
import json
import tempfile
import shutil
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


def _run_server(lines):
    """Feed lines to the server in a subprocess; return (process, list of parsed answers)."""
    proc = subprocess.run([sys.executable, os.path.abspath(__file__)],
                          input="\n".join(lines) + "\n", capture_output=True, text=True)
    answers = [json.loads(l) for l in proc.stdout.splitlines() if l.strip()]
    return proc, answers


def _autotest():
    """Run the 5 proofs against the server as a subprocess. Print PASS/FAIL per proof. Return 0 or 1."""
    import tempfile as _temp
    os.environ.setdefault("SEALWIKI_HOME", os.path.join(_temp.mkdtemp(), "home"))  # never the real one
    tmp = tempfile.mkdtemp()
    results = []
    try:
        proc, answers = _run_server(FIXTURE)
        by_id = {a.get("id"): a for a in answers}

        # --- Proof 1: the fixture gives exactly 3 answers, ids 1, 2, 4 ---
        exp1 = proc.returncode == 0 and len(answers) == 3 and [a.get("id") for a in answers] == [1, 2, 4]
        results.append((1, exp1, (proc.returncode, [a.get("id") for a in answers])))

        # --- Proof 2: id 1 carries serverInfo.name sealwiki ---
        info = (by_id.get(1, {}).get("result") or {}).get("serverInfo") or {}
        exp2 = info.get("name") == "sealwiki"
        results.append((2, exp2, info))

        # --- Proof 3: id 2 lists the 4 tools, each inputSchema of type object ---
        tools = (by_id.get(2, {}).get("result") or {}).get("tools") or []
        names = [t.get("name") for t in tools]
        schemas_ok = all(t.get("inputSchema", {}).get("type") == "object" for t in tools) and len(tools) == 4
        exp3 = names == ["journal_add", "check", "doctor", "close_check"] and schemas_ok
        results.append((3, exp3, (names, schemas_ok)))

        # --- Proof 4: id 4 carries error.code -32601 ---
        err = by_id.get(4, {}).get("error") or {}
        exp4 = err.get("code") == -32601
        results.append((4, exp4, err))

        # --- Proof 5: tools/call journal_add on a vault_new vault: isError false, title in log.md ---
        root = os.path.join(tmp, "proj")
        os.makedirs(root)
        p_new = subprocess.run([sys.executable, os.path.join(BIN, "vault_new.py"), "--root", root, "--name", "demo"],
                               capture_output=True, text=True)
        vault = os.path.join(root, "vault")
        call = json.dumps({"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {
            "name": "journal_add",
            "arguments": {"vault": vault, "title": "entree mcp", "fields": {"Decision": "via mcp"}}}})
        _, answers5 = _run_server(FIXTURE + [call])
        res5 = next((a.get("result") for a in answers5 if a.get("id") == 5), None) or {}
        text = "".join(c.get("text", "") for c in res5.get("content", []))
        log_text = ""
        log_path = os.path.join(vault, "log.md")
        if os.path.isfile(log_path):
            with open(log_path, "r", encoding="utf-8") as f:
                log_text = f.read()
        exp5 = (p_new.returncode == 0 and res5.get("isError") is False
                and "entree mcp" in log_text and "via mcp" in log_text)
        results.append((5, exp5, (p_new.returncode, res5.get("isError"), text.strip(), "entree mcp" in log_text)))
    finally:
        shutil.rmtree(tmp)

    all_pass = True
    for num, passed, got in results:
        if passed:
            print("PASS {} got={}".format(num, got))
        else:
            print("FAIL {} expected=fixture answers 1,2,4 with sealwiki info, 4 object tools, -32601, journal_add appended got={}".format(num, got))
            all_pass = False
    return 0 if all_pass else 1


def main():
    args = sys.argv[1:]
    if args == ["--notice"]:
        print(NOTICE)
        sys.exit(0)
    if args == ["--autotest"]:
        sys.exit(_autotest())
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
