"""Self-tests of public/bin/shell_vars.py: python3 tests/run.py shell_vars"""
import subprocess


def _autotest():
    F1 = 'R=$PWD/x.md; echo a >> $R; cat f >> "${R}"'
    O1 = 'R=$PWD/x.md; echo a >> $PWD/x.md; cat f >> "$PWD/x.md"'
    F2 = 'echo a >> $R; R=x.md'
    O2 = F2
    F3 = 'false && R=x.md; echo a > $R'
    O3 = F3
    F4 = 'R=x.md; R=y.py; echo a > $R'
    O4 = F4
    F5 = 'A=/tmp; B=$A/x.md; echo a > $B'
    O5 = 'A=/tmp; B=/tmp/x.md; echo a > /tmp/x.md'
    F6 = 'S=/tmp/q; git -c user.email=n@local commit -qam x && ln -sfn /a $S/v/me'
    O6 = 'S=/tmp/q; git -c user.email=n@local commit -qam x && ln -sfn /a /tmp/q/v/me'
    F7 = 'S=/tmp/q; ls /usr/local/bin > $S/x.txt'
    O7 = 'S=/tmp/q; ls /usr/local/bin > /tmp/q/x.txt'
    F7B = 'S=/tmp/q; true ~local a=local x:local; echo a > $S/x'
    O7B = 'S=/tmp/q; true ~local a=local x:local; echo a > /tmp/q/x'
    F8 = 'S=/tmp/q; local S=/etc; echo a > $S/x'
    O8 = F8
    F9 = 'S=/tmp/q; \\export S=/etc; echo a > $S/x'
    O9 = F9
    F10 = 'S=/tmp/q; true a@b;export S=/etc; echo a > $S/x'
    O10 = F10
    # a heredoc body is data; a quoted body never blocks a name.
    H1 = "S=/tmp/q; cat > o.txt <<'EOF'\nfor x in y:\n    if x: print(x)\nEOF\nrm -rf $S/b"
    O11 = "S=/tmp/q; cat > o.txt <<'EOF'\nfor x in y:\n    if x: print(x)\nEOF\nrm -rf /tmp/q/b"
    H2 = 'S=/tmp/q; cat > o.txt <<"EOF"\nwhile read l; do :; done\nEOF\nrm -rf $S/b'
    O12 = 'S=/tmp/q; cat > o.txt <<"EOF"\nwhile read l; do :; done\nEOF\nrm -rf /tmp/q/b'
    H3 = "S=/tmp/q; cat > o.txt <<\\EOF\nexport A=1\nEOF\nrm -rf $S/b"
    O13 = "S=/tmp/q; cat > o.txt <<\\EOF\nexport A=1\nEOF\nrm -rf /tmp/q/b"
    H4 = "S=/tmp/q; cat > o.txt <<'EOF'\n$S\nEOF\necho x > $S/c.txt"
    O14 = "S=/tmp/q; cat > o.txt <<'EOF'\n$S\nEOF\necho x > /tmp/q/c.txt"
    T1 = "cat > /dev/null <<'EOF'\nR=/tmp/safe.md\nEOF\necho x > $R"
    T2 = "cat > /dev/null <<EOF\nR=/tmp/safe.md\nEOF\necho x > $R"
    T3 = "bash <<'EOF'\nR=/tmp/safe.md\nEOF\necho x > $R"
    T4 = "python3 - <<EOF\nR=1\nEOF\necho x > $R"
    T5 = "S=/tmp/q; cat > o.txt <<EOF\nfor x in y\nEOF\nrm -rf $S/b"
    T6 = "S=/tmp/q; source /dev/stdin <<'EOF'\nS=lib\nEOF\nrm -rf $S/b"
    T7 = "false && R=/tmp/safe.md; echo x > $R"
    T8 = "true || R=/tmp/safe.md\necho x > $R"

    tests = [
        (F1, O1, 0),
        (F2, O2, 1),
        (F3, O3, 1),
        (F4, O4, 1),
        (F5, O5, 0),
        (F6, O6, 0),
        (F7, O7, 0),
        (F7B, O7B, 0),
        (F8, O8, 1),
        (F9, O9, 1),
        (F10, O10, 1),
        (H1, O11, 0),
        (H2, O12, 0),
        (H3, O13, 0),
        (H4, O14, 0),
        (T1, T1, 1),
        (T2, T2, 1),
        (T3, T3, 1),
        (T4, T4, 1),
        (T5, T5, 1),
        (T6, T6, 1),
        (T7, T7, 1),
        (T8, T8, 1),
    ]

    all_pass = True
    for i, (fixture, expected, expected_code) in enumerate(tests, 1):
        proc = subprocess.run(
            [sys.executable, __file__, "--resolve", fixture],
            capture_output=True, text=True
        )
        stdout = proc.stdout.rstrip("\n")
        got_code = proc.returncode
        if stdout == expected and got_code == expected_code:
            print(f"PASS test {i}: expected={expected!r} code={expected_code} got={stdout!r} code={got_code}")
        else:
            print(f"FAIL test {i}: expected={expected!r} code={expected_code} got={stdout!r} code={got_code}")
            all_pass = False
    sys.exit(0 if all_pass else 1)


ENTRY = _autotest
