"""Self-tests of public/bin/shell_quotes.py: python3 tests/run.py shell_quotes"""


H1 = "python3 - <<'EOF'\nprint('<path>')\nEOF\nls"


H2 = "cat <<-END > out.py\n\tx = 1\n\tEND\necho done"


H3 = "cat <<A <<B\na1\nA\nb1\nb2\nB"


H4 = 'grep x <<< "a" ; echo "<<EOF"'


H5 = "cat <<EOF\nno end"


M1 = "echo 'a\nb' <<EOF\nbody\nEOF"


M2 = "cat <<EOF\ndon't\nEOF\necho 'x'"


P1 = 'python3 -c "\n# not a comment\n" # real'


def run_autotest():
    all_pass = True
    lines = []

    # Test 1
    try:
        obtained1 = (
            mask_quotes('echo "a;b" \'c|d\' e'),
            mask_quotes('say "x\\"y" z'),
            mask_quotes("a 'b\nc' d"),
            mask_quotes(5),
        )
        expected1 = (
            'echo "   " \'   \' e',
            'say "    " z',
            "a '   ' d",
            ""
        )
        ok = obtained1 == expected1
        if not ok: all_pass = False
        lines.append(f"{'PASS' if ok else 'FAIL'} 1 - expected: {expected1!r}, got: {obtained1!r}")
    except Exception as e:
        all_pass = False
        lines.append(f"FAIL 1 - exception: {e!r}")

    # Test 2
    try:
        obtained2 = (
            strip_comments("tee /tmp/x.py # delegate-tool.py"),
            strip_comments("echo '#not' x"),
            strip_comments("find . -name a#b"),
            strip_comments("# whole line"),
            strip_comments("ls;# c"),
            strip_comments("echo ${#arr}"),
            strip_comments(P1),
            strip_comments("a # x\nb # y"),
            strip_comments(None)
        )
        expected2 = (
            "tee /tmp/x.py",
            "echo '#not' x",
            "find . -name a#b",
            "",
            "ls;",
            "echo ${#arr}",
            'python3 -c "\n# not a comment\n"',
            "a\nb",
            ""
        )
        ok = obtained2 == expected2
        if not ok: all_pass = False
        lines.append(f"{'PASS' if ok else 'FAIL'} 2 - expected: {expected2!r}, got: {obtained2!r}")
    except Exception as e:
        all_pass = False
        lines.append(f"FAIL 2 - exception: {e!r}")

    # Test 3
    try:
        obtained3 = (
            extract_heredocs(H1),
            extract_heredocs(H2)
        )
        expected3 = (
            ("python3 - <<'EOF'\nls", [{"delimiter": "EOF", "body": "print('<path>')", "line": "python3 - <<'EOF'"}]),
            ("cat <<-END > out.py\necho done", [{"delimiter": "END", "body": "x = 1", "line": "cat <<-END > out.py"}])
        )
        ok = obtained3 == expected3
        if not ok: all_pass = False
        lines.append(f"{'PASS' if ok else 'FAIL'} 3 - expected: {expected3!r}, got: {obtained3!r}")
    except Exception as e:
        all_pass = False
        lines.append(f"FAIL 3 - exception: {e!r}")

    # Test 4
    try:
        obtained4 = (
            extract_heredocs(H3),
            extract_heredocs(H4),
            extract_heredocs(H5),
            extract_heredocs(None),
            extract_heredocs(M1),
            extract_heredocs(M2)
        )
        expected4 = (
            ("cat <<A <<B", [{"delimiter": "A", "body": "a1", "line": "cat <<A <<B"}, {"delimiter": "B", "body": "b1\nb2", "line": "cat <<A <<B"}]),
            (H4, []),
            ("cat <<EOF", [{"delimiter": "EOF", "body": "no end", "line": "cat <<EOF"}]),
            ("", []),
            ("echo 'a\nb' <<EOF", [{"delimiter": "EOF", "body": "body", "line": "b' <<EOF"}]),
            ("cat <<EOF\necho 'x'", [{"delimiter": "EOF", "body": "don't", "line": "cat <<EOF"}])
        )
        ok = obtained4 == expected4
        if not ok: all_pass = False
        lines.append(f"{'PASS' if ok else 'FAIL'} 4 - expected: {expected4!r}, got: {obtained4!r}")
    except Exception as e:
        all_pass = False
        lines.append(f"FAIL 4 - exception: {e!r}")

    for line in lines:
        print(line)
    return all_pass


ENTRY = run_autotest
