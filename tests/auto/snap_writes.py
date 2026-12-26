"""Self-tests of public/bin/snap_writes.py: python3 tests/run.py snap_writes"""



def finish_framed(cwd, call_id):
    """PostToolUse of the same call: (paths written, framed). See finish_full."""
    paths, framed, _gestures = finish_full(cwd, call_id)
    return (paths, framed)


def finish(cwd, call_id):
    """PostToolUse of the same call: the new snapshot, the difference, and the snapshot file erased."""
    return finish_framed(cwd, call_id)[0]


def _autotest():
    import shutil
    import tempfile

    base = os.path.realpath(tempfile.mkdtemp(prefix="sealwiki-snap-"))
    results = []

    def git(cwd, *args):
        env = dict(os.environ, GIT_OPTIONAL_LOCKS="0", LC_ALL="C",
                   GIT_AUTHOR_NAME="snap", GIT_AUTHOR_EMAIL="snap@example.com",
                   GIT_COMMITTER_NAME="snap", GIT_COMMITTER_EMAIL="snap@example.com")
        return subprocess.run(["git", "-C", cwd] + list(args), capture_output=True, text=True, env=env)

    def write(rel, text, folder):
        path = os.path.join(folder, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def check(name, good, detail=""):
        results.append(("PASS " if good else "FAIL ") + name + ("" if good else ": " + str(detail)))

    # a project git with a vault
    proj = os.path.join(base, "proj")
    os.makedirs(proj)
    write("vault/log.md", "# log\n", proj)
    write(".memoire", "vault\n", proj)
    git(proj, "init", "-q")
    vault = os.path.join(proj, "vault")

    # 1: a file written between two snapshots is a write
    s1 = snapshot(proj)
    write("x.txt", "hello\n", proj)
    s2 = snapshot(proj)
    got = diff(s1, s2, proj, vault)
    check("1 a file written between two snapshots is a write",
          got == [os.path.join(proj, "x.txt")], got)

    # 2: a file modified then committed between two snapshots is not a write (content unchanged)
    write("util.py", "one\n", proj)
    git(proj, "add", "util.py")
    git(proj, "commit", "-qm", "util added")
    write("util.py", "two\n", proj)
    s3 = snapshot(proj)
    git(proj, "add", "-A")
    git(proj, "commit", "-qm", "util committed during the call")
    s4 = snapshot(proj)
    got = diff(s3, s4, proj, vault)
    check("2 a file committed during the call is not a write", got == [], got)

    # 3: a tracked file whose content really changed between two snapshots is a write
    write("util.py", "three\n", proj)
    s5 = snapshot(proj)
    got = diff(s4, s5, proj, vault)
    check("3 a file whose content changed is a write",
          got == [os.path.join(proj, "util.py")], got)

    # 4: a tracked file deleted from the disk between two snapshots is a write
    s6 = snapshot(proj)
    git(proj, "add", "-A")
    git(proj, "commit", "-qm", "util three")
    s7 = snapshot(proj)
    os.remove(os.path.join(proj, "util.py"))
    s8 = snapshot(proj)
    got = diff(s7, s8, proj, vault)
    check("4 a file deleted from the disk is a write",
          got == [os.path.join(proj, "util.py")], got)

    # 5: .sealwiki/, .git/ and the vault folder are never writes
    s9 = snapshot(proj)
    write(".sealwiki/instantanes/stale.json", "{}\n", proj)
    write("vault/note.md", "note\n", proj)
    s10 = snapshot(proj)
    got = diff(s9, s10, proj, vault)
    check("5 .sealwiki/, .git/ and the vault folder are never writes", got == [], got)

    # 6: take then finish names what the call wrote, and erases the snapshot file
    snap_file = take(proj, "call-6")
    wrote = snap_file is not None and os.path.isfile(snap_file) and os.path.basename(snap_file) == "call-6.json"
    wrote = wrote and os.path.dirname(snap_file) == os.path.join(proj, SNAP_DIR)
    write("y.txt", "written by the call\n", proj)
    got = finish(proj, "call-6")
    check("6 take then finish names the file the call wrote",
          wrote and got == [os.path.join(proj, "y.txt")] and not os.path.isfile(snap_file),
          (snap_file, got))

    # 7: a call with no snapshot before (denied at PreToolUse) reports nothing
    check("7 a call with no snapshot before reports nothing", finish(proj, "never-taken") == [],
          finish(proj, "never-taken"))

    # 8: outside a git project, or without a vault, nothing changes
    plain = os.path.join(base, "plain")
    os.makedirs(plain)
    write("a.txt", "a\n", plain)
    git(plain, "init", "-q")
    check("8a a git project without a vault takes no snapshot",
          take(plain, "c8") is None and finish(plain, "c8") == [], None)
    novault = os.path.join(base, "novault")
    os.makedirs(novault)
    write("vault/log.md", "# log\n", novault)
    write(".memoire", "vault\n", novault)
    framed = take(novault, "c9") is not None
    write("made.txt", "x", novault)
    got = finish(novault, "c9")
    check("8b a project without git is read by its files (0.5.9)",
          framed and got == [os.path.realpath(os.path.join(novault, "made.txt"))], got)

    # 9: finish_framed says whether the two snapshots framed the call (2026-12-08, 0.4.2 lot 4):
    # a framed call that changed nothing is framed with no write; a call never framed is not
    snap_file9 = take(proj, "call-9")
    paths9, framed9 = finish_framed(proj, "call-9")
    check("9 a framed call that changed nothing is framed, with no write",
          snap_file9 is not None and paths9 == [] and framed9 is True, (snap_file9, paths9, framed9))
    paths9b, framed9b = finish_framed(proj, "never-framed")
    check("9b a call with no snapshot before is not framed",
          paths9b == [] and framed9b is False, (paths9b, framed9b))

    # 10 (lot 36, 09/12): HEAD moving to a commit a ref already held (git checkout main,
    # git switch) is a branch change, not a commit: no gesture
    before10 = {"HEAD": "E" * 40, "refs/heads/main": "A" * 40, "refs/heads/essai": "E" * 40}
    after10 = {"HEAD": "A" * 40, "refs/heads/main": "A" * 40, "refs/heads/essai": "E" * 40}
    got10 = ref_gestures(before10, after10, "/tmp")
    check("10 HEAD moving to a commit a ref already held is not a gesture", got10 == [], got10)

    # 11 (lot 36): HEAD moving to a NEW commit (commit on detached HEAD) stays a gesture
    before11 = {"HEAD": "A" * 40, "refs/heads/main": "A" * 40}
    after11 = {"HEAD": "B" * 40, "refs/heads/main": "A" * 40}
    got11 = ref_gestures(before11, after11, "/tmp")
    check("11 HEAD moving to a new commit is a gesture",
          len(got11) == 1 and got11[0].startswith("git commit " + "B" * 12), got11)

    # 12 (lot 36): a branch that moved stays a gesture even toward a commit a ref already
    # held (reset, fast-forward)
    before12 = {"HEAD": "E" * 40, "refs/heads/main": "A" * 40, "refs/heads/essai": "E" * 40}
    after12 = {"HEAD": "E" * 40, "refs/heads/main": "E" * 40, "refs/heads/essai": "E" * 40}
    got12 = ref_gestures(before12, after12, "/tmp")
    check("12 a branch moving toward a known commit is a gesture",
          len(got12) == 1 and got12[0].startswith("git commit " + "E" * 12), got12)

    shutil.rmtree(base, ignore_errors=True)
    for line in results:
        print(line)
    return 0 if all(line.startswith("PASS") for line in results) else 1


if __name__ == "__main__":
    if "--autotest" in sys.argv:
        sys.exit(_autotest())
    print("usage: snap_writes.py --autotest")
    sys.exit(2)
