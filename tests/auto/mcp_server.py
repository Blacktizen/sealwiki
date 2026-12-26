"""Self-tests of public/bin/mcp_server.py: python3 tests/run.py mcp_server"""
import tempfile
import shutil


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


ENTRY = _autotest
