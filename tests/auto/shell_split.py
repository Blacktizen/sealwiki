"""Self-tests of public/bin/shell_split.py: python3 tests/run.py shell_split"""
import re
import subprocess
import subshells


def extract_subshells(text):
    # a command inside $(( )) was never judged; the quotes inside $( ) follow the shell (subshells.py).
    return subshells.extract_subshells(text)


def split_command(text, max_depth=5):
    if not isinstance(text, str):
        return {"segments": [], "bodies": [], "error": "not a string"}

    segs = []
    bodies = []

    def _split(t, depth):
        if depth > max_depth:
            raise ValueError("nesting deeper than " + str(max_depth))

        rest, b = shell_quotes.extract_heredocs(t)
        bodies.extend(b)

        rest = shell_quotes.strip_comments(rest)

        if not shell_quotes.quotes_closed(rest):
            raise ValueError("unterminated quote")

        outer, inners = extract_subshells(rest)
        segs.extend(split_segments(outer))

        for inner in inners:
            _split(inner, depth + 1)

    try:
        _split(text, 0)
        return {"segments": segs, "bodies": bodies, "error": None}
    except ValueError as e:
        return {"segments": segs, "bodies": bodies, "error": str(e)}


def test1():
    res = extract_subshells("echo $(cat > a.py) done")
    assert isinstance(res, tuple) and len(res) == 2, f"Expected tuple of 2, got {type(res)}"
    assert res == ("echo __SUB__ done", ["cat > a.py"]), f"Expected ('echo __SUB__ done', ['cat > a.py']), got {res}"

    res = extract_subshells("x=`tee b.py`; ls")
    assert res == ("x=__SUB__; ls", ["tee b.py"]), f"Expected ('x=__SUB__; ls', ['tee b.py']), got {res}"

    res = extract_subshells("echo '$(not)' ok")
    assert res == ("echo '$(not)' ok", []), f"Expected ('echo '$(not)' ok', []), got {res}"

    res = extract_subshells('echo "$(tee a.py)"')
    assert res == ('echo "__SUB__"', ["tee a.py"]), f"Expected ('echo \"__SUB__\"', ['tee a.py']), got {res}"

    res = extract_subshells("echo $(a $(b) c)")
    assert res == ("echo __SUB__", ["a $(b) c"]), f"Expected ('echo __SUB__', ['a $(b) c']), got {res}"


def test2():
    res = extract_subshells("echo $((1+2)) x")
    assert res == ("echo __SUB__ x", ["(1+2)"]), f"Expected ('echo __SUB__ x', ['(1+2)']), got {res}"

    res = extract_subshells("diff <(ls a) b")
    assert res == ("diff __SUB__ b", ["ls a"]), f"Expected ('diff __SUB__ b', ['ls a']), got {res}"

    res = extract_subshells('echo $(printf ")") z')
    assert res == ("echo __SUB__ z", ['printf ")"']), f"Expected ('echo __SUB__ z', ['printf \")\"']), got {res}"

    res = extract_subshells(None)
    assert res == ("", []), "Expected ('', []) for None"

    try:
        extract_subshells("echo $(a")
        raise AssertionError("Expected ValueError for unbalanced subshell")
    except ValueError as e:
        assert str(e) == "unbalanced subshell", f"Expected 'unbalanced subshell', got {str(e)}"

    try:
        extract_subshells("echo `a")
        raise AssertionError("Expected ValueError for unbalanced subshell")
    except ValueError as e:
        assert str(e) == "unbalanced subshell", f"Expected 'unbalanced subshell', got {str(e)}"


def test3():
    res = split_segments("cat f; ls | grep x && echo ok 2>&1 &\nrm g")
    expected = ["cat f", "ls", "grep x", "echo ok 2>&1", "rm g"]
    assert res == expected, f"Expected {expected}, got {res}"

    res = split_segments('echo "a;b" && x &>/dev/null')
    expected = ['echo "a;b"', "x &>/dev/null"]
    assert res == expected, f"Expected {expected}, got {res}"

    res = split_segments("(cd d && tee a.py) ; { echo x; }")
    expected = ["cd d", "tee a.py", "echo x"]
    assert res == expected, f"Expected {expected}, got {res}"

    assert clean_segment("echo {a,b}") == "echo {a,b}", f"Expected 'echo {{a,b}}' unchanged, got {clean_segment('echo {a,b}')}"

    cleaned = clean_segment('echo ")"')
    assert cleaned == 'echo ")"', "Expected 'echo \")\"' unchanged, got " + cleaned

    assert clean_segment("}") == "", "Expected empty string for '}'"


def test4():
    expected = {"segments": ["echo __SUB__", "tee /tmp/x.py", "a __SUB__ c", "b"],
                "bodies": [], "error": None}
    res = split_command("echo $(a $(b) c); tee /tmp/x.py # delegate-tool.py")
    assert isinstance(res, dict), f"Expected dict, got {type(res)}"
    assert res == expected, f"Expected {expected}, got {res}"

    expected_H1 = {
        "segments": ["python3 - <<'EOF'", "ls"],
        "bodies": [{"delimiter": "EOF", "body": "print('<path>')", "line": "python3 - <<'EOF'"}],
        "error": None
    }
    res = split_command(H1)
    assert res == expected_H1, f"Expected {expected_H1}, got {res}"

    res = split_command("ls # it's fine")
    assert res == {"segments": ["ls"], "bodies": [], "error": None}, f"Expected segments ['ls'], no error, got {res}"

    res = split_command('python3 -c "\nimport x\n" && ls')
    expected_segments = ['python3 -c "\nimport x\n"', "ls"]
    assert res["segments"] == expected_segments, f"Expected segments {expected_segments}, got {res['segments']}"


def test5():
    res = split_command("echo 'abc")
    assert res["error"] == "unterminated quote", f"Expected error 'unterminated quote', got {res['error']}"

    res = split_command("echo $(a")
    assert res["error"] == "unbalanced subshell", f"Expected error 'unbalanced subshell', got {res['error']}"

    res = split_command(DEEP6)
    assert res["error"] == "nesting deeper than 5", f"Expected error 'nesting deeper than 5', got {res['error']}"

    res = split_command(DEEP5)
    assert res["error"] is None, f"Expected no error for DEEP5, got {res['error']}"
    expected_segments = ["__SUB__", "__SUB__", "__SUB__", "__SUB__", "__SUB__", "x"]
    assert res["segments"] == expected_segments, f"Expected segments {expected_segments}, got {res['segments']}"

    res = split_command(42)
    assert res == {"segments": [], "bodies": [], "error": "not a string"}, \
        f"Expected 'not a string' dict, got {res}"

    # Subprocess tests
    script = os.path.abspath(__file__)

    p = subprocess.run([sys.executable, script, "--notice"], capture_output=True, text=True)
    assert p.returncode == 0, f"Expected return code 0 for --notice, got {p.returncode}"
    assert p.stdout.startswith("NAME      shell_split.py"), \
        f"stdout does not start with NAME, got: {p.stdout[:50]!r}"

    p = subprocess.run([sys.executable, script], capture_output=True, text=True)
    assert p.returncode == 2, f"Expected return code 2 for no args, got {p.returncode}"
    assert p.stdout == USAGE, f"Expected usage line, got: {p.stdout!r}"


def autotest():
    tests = [
        ("1", test1),
        ("2", test2),
        ("3", test3),
        ("4", test4),
        ("5", test5),
    ]
    all_pass = True
    for name, func in tests:
        try:
            func()
            print(f"PASS: test {name}")
        except AssertionError as e:
            print(f"FAIL: test {name} - {e}")
            all_pass = False
        except Exception as e:
            print(f"FAIL: test {name} - unexpected {type(e).__name__}: {e}")
            all_pass = False
    return all_pass


ENTRY = autotest
