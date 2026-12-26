"""Self-tests of public/bin/shell_writes.py: python3 tests/run.py shell_writes"""



def _autotest():
    import shutil
    import tempfile

    base = os.path.realpath(tempfile.mkdtemp(prefix="sealwiki-shell-writes-"))
    proj = os.path.join(base, "proj")
    os.makedirs(os.path.join(proj, "vault"))
    journal = "python3 " + os.path.join(os.path.dirname(os.path.abspath(__file__)), "journal_add.py")

    def full(name):
        return os.path.realpath(os.path.join(proj, name))

    cases = [
        # 1: a write hidden in bash -c is a write
        (terminal_writes("bash -c 'echo secret > b.txt'", proj), [full("b.txt")]),
        # 2: a write hidden in sh -c, and in an echo piped to sh
        (terminal_writes("sh -c 'echo x > g.txt'", proj), [full("g.txt")]),
        (terminal_writes("echo 'echo x > h.txt' | sh", proj), [full("h.txt")]),
        # 3: a write beside a journal call in the same command still counts
        (terminal_writes("echo hack > d.txt; " + journal + " --vault " + os.path.join(proj, "vault")
                         + " --title \"note\" --field Decision=nothing", proj), [full("d.txt")]),
        # 4: a lone journal call writes nothing R1 must see
        (terminal_writes(journal + " --vault " + os.path.join(proj, "vault")
                         + " --title \"note\" --field Decision=nothing", proj), []),
        # 5: nothing written, nothing to report; an unreadable command is left to the snapshots (0.5)
        (terminal_writes("ls -la", proj), []),
        (terminal_writes("echo 'unterminated", proj), []),
        (terminal_writes("", proj), []),
        (terminal_writes(None, proj), []),
    ]

    failures = 0
    for num, (got, expected) in enumerate(cases, 1):
        if got == expected:
            print("PASS %d: attendu %s obtenu %s" % (num, expected, got))
        else:
            print("FAIL %d: attendu %s obtenu %s" % (num, expected, got))
            failures += 1
    shutil.rmtree(base, ignore_errors=True)
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    if "--autotest" in sys.argv:
        sys.exit(_autotest())
    print("usage: shell_writes.py --autotest")
    sys.exit(2)
