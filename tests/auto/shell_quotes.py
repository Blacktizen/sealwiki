"""Self-tests of public/bin/shell_quotes.py: python3 tests/run.py shell_quotes"""
import subprocess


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
            quotes_closed("echo 'abc"),
            quotes_closed('echo "a" \'b\''),
            quotes_closed("it\\'s"),
            quotes_closed(None)
        )
        expected1 = (
            'echo "   " \'   \' e',
            'say "    " z',
            "a '   ' d",
            "",
            False,
            True,
            True,
            False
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

    # Test 5
    try:
        script = os.path.abspath(__file__)
        # --notice
        proc_notice = subprocess.run([sys.executable, script, "--notice"], capture_output=True, text=True)
        # without argument
        proc_noarg = subprocess.run([sys.executable, script], capture_output=True, text=True)
        ok_notice = (proc_notice.returncode == 0) and proc_notice.stdout.startswith("NAME      shell_quotes.py")
        ok_noarg = (proc_noarg.returncode == 2) and (proc_noarg.stdout == usage_str + "\n")
        ok = ok_notice and ok_noarg
        if not ok: all_pass = False
        obtained5 = (proc_notice.returncode, proc_notice.stdout[:50], proc_noarg.returncode, proc_noarg.stdout)
        expected5 = (0, "NAME      shell_quotes.py", 2, usage_str + "\n")
        lines.append(f"{'PASS' if ok else 'FAIL'} 5 - expected: {expected5!r}, got: {obtained5!r}")
    except Exception as e:
        all_pass = False
        lines.append(f"FAIL 5 - exception: {e!r}")

    for line in lines:
        print(line)
    return all_pass


ENTRY = run_autotest
