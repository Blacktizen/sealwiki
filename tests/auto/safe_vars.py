"""Self-tests of public/bin/safe_vars.py: python3 tests/run.py safe_vars"""
import subprocess


def _autotest():
    fixtures = [
        ("S=/tmp/x; cp /tmp/a $S/g", "S=/tmp/x; cp /tmp/a /tmp/x/g"),
        ("S=/tmp/x && cp /tmp/a ${S}/g", "S=/tmp/x && cp /tmp/a /tmp/x/g"),
        ("S=/tmp/x; T=/tmp/y; cp $S/a $T/b", "S=/tmp/x; T=/tmp/y; cp /tmp/x/a /tmp/y/b"),
        ("echo $S; S=/tmp/x", "echo $S; S=/tmp/x"),
        ("S=/tmp/x; S=$(echo /y); cp /tmp/a $S/g", "S=/tmp/x; S=$(echo /y); cp /tmp/a $S/g"),
        ("S=/tmp/x; read S < f; cp /tmp/a $S/g", "S=/tmp/x; read S < f; cp /tmp/a $S/g"),
        ("S=/tmp/x; for S in /y; do cp /tmp/a $S/g; done", "S=/tmp/x; for S in /y; do cp /tmp/a $S/g; done"),
        ("S=/tmp/x; S+=/u; cp /tmp/a $S/g", "S=/tmp/x; S+=/u; cp /tmp/a $S/g"),
        ("S=/tmp/x; cp /tmp/a ${S:-/y}/g", "S=/tmp/x; cp /tmp/a ${S:-/y}/g"),
        ("S=/tmp/x; (S=/y; cp /tmp/a $S/g)", "S=/tmp/x; (S=/y; cp /tmp/a $S/g)"),
        ("S=/tmp/x; eval \"S=/y\"; cp /tmp/a $S/g", "S=/tmp/x; eval \"S=/y\"; cp /tmp/a $S/g"),
        ("S=/tmp/x; cp /tmp/a '$S/g'", "S=/tmp/x; cp /tmp/a '$S/g'"),
        # a heredoc body is data; a quoted body never blocks a name.
        ("S=/tmp/q; cat > o.txt <<'EOF'\nfor x in y:\n    if x: print(x)\nEOF\nrm -rf $S/b",
         "S=/tmp/q; cat > o.txt <<'EOF'\nfor x in y:\n    if x: print(x)\nEOF\nrm -rf /tmp/q/b"),
        ("S=/tmp/q; cat > o.txt <<'EOF'\n$S\nEOF\necho x > $S/c.txt",
         "S=/tmp/q; cat > o.txt <<'EOF'\n$S\nEOF\necho x > /tmp/q/c.txt"),
        ("cat > /dev/null <<'EOF'\nR=/tmp/safe.md\nEOF\necho x > $R",
         "cat > /dev/null <<'EOF'\nR=/tmp/safe.md\nEOF\necho x > $R"),
        ("cat > /dev/null <<EOF\nR=/tmp/safe.md\nEOF\necho x > $R",
         "cat > /dev/null <<EOF\nR=/tmp/safe.md\nEOF\necho x > $R"),
        ("bash <<'EOF'\nR=/tmp/safe.md\nEOF\necho x > $R",
         "bash <<'EOF'\nR=/tmp/safe.md\nEOF\necho x > $R"),
        ("python3 - <<EOF\nR=1\nEOF\necho x > $R",
         "python3 - <<EOF\nR=1\nEOF\necho x > $R"),
        ("S=/tmp/q; source /dev/stdin <<'EOF'\nS=lib\nEOF\nrm -rf $S/b",
         "S=/tmp/q; source /dev/stdin <<'EOF'\nS=lib\nEOF\nrm -rf $S/b"),
        ("false && R=/tmp/safe.md; echo x > $R", "false && R=/tmp/safe.md; echo x > $R"),
        ("true || R=/tmp/safe.md\necho x > $R", "true || R=/tmp/safe.md\necho x > $R"),
    ]
    all_pass = True
    for idx, (fixture, expected) in enumerate(fixtures, 1):
        proc = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "--resolve", fixture],
            capture_output=True,
            text=True,
        )
        got = proc.stdout.rstrip("\n")
        if proc.returncode == 0 and got == expected:
            print("PASS fixture {}: expected={} got={}".format(idx, repr(expected), repr(got)))
        else:
            print("FAIL fixture {}: expected={} got={} code={}".format(
                idx, repr(expected), repr(got), proc.returncode))
            all_pass = False
    # lot 45: resolve_scripts works on the text it is given (recognition only)
    script_fixtures = [
        ('S=$(ls /a/b/sealwiki.py 2>/dev/null || echo ~/x/sealwiki.py); python3 "$S" close --check 2>&1 | tail -15; git status --short',
         'S=$(ls /a/b/sealwiki.py 2>/dev/null || echo ~/x/sealwiki.py); python3 "/a/b/sealwiki.py" close --check 2>&1 | tail -15; git status --short'),
        ('B=$(echo /a/public/bin/journal_add.py); python3 "$B" --vault v --title t',
         'B=$(echo /a/public/bin/journal_add.py); python3 "/a/public/bin/journal_add.py" --vault v --title t'),
        ('S=`echo /a/verrou.py`; python3 $S close --check',
         'S=`echo /a/verrou.py`; python3 /a/verrou.py close --check'),
        ('S="$(echo /a/sealwiki.py)"; python3 ${S} close',
         'S="$(echo /a/sealwiki.py)"; python3 /a/sealwiki.py close'),
        # a value with no sealwiki script path is never touched: a real write stays a write
        ('F=$(echo /p/vrai.txt); echo x > "$F"',
         'F=$(echo /p/vrai.txt); echo x > "$F"'),
        # two bindings: the value is not known
        ('S=$(echo /a/sealwiki.py); S=/b; python3 "$S" close',
         'S=$(echo /a/sealwiki.py); S=/b; python3 "$S" close'),
        # a use inside single quotes is never expanded by the shell
        ('S=$(echo /a/sealwiki.py); echo \'$S\'',
         'S=$(echo /a/sealwiki.py); echo \'$S\''),
        # an unbalanced $( is the least doubt
        ('S=$(ls /a/sealwiki.py; python3 "$S" close',
         'S=$(ls /a/sealwiki.py; python3 "$S" close'),
    ]
    for idx, (fixture, expected) in enumerate(script_fixtures, 1):
        got = resolve_scripts(fixture)
        if got == expected:
            print("PASS script {}: expected={} got={}".format(idx, repr(expected), repr(got)))
        else:
            print("FAIL script {}: expected={} got={}".format(idx, repr(expected), repr(got)))
            all_pass = False
    return 0 if all_pass else 1


ENTRY = _autotest
