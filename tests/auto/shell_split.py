"""Self-tests of public/bin/shell_split.py: python3 tests/run.py shell_split"""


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


def _autotest():
    test3()
    print("PASS split_segments, clean_segment")
    return 0


ENTRY = _autotest
