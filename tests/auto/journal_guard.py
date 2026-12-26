"""Self-tests of public/bin/journal_guard.py: python3 tests/run.py journal_guard"""



def run_autotest():
    import tempfile
    d = os.path.realpath(tempfile.mkdtemp())
    v = os.path.join(d, "vault")
    os.makedirs(v)
    for n in ("log.md", "overview.md"):
        open(os.path.join(v, n), "w").close()
    prot = protected_paths(os.path.join(d, "home"), {})
    B = lambda c: touched("Bash", {"command": c}, prot, d)
    W = lambda c: write_targets("Bash", {"command": c}, d)
    F = lambda *names: [os.path.join(d, n) for n in names]
    cases = [
        ("echo x >> vault/log.md refused", B("echo x >> vault/log.md") == [os.path.join(v, "log.md")]),
        ("cd vault && rm log.md refused", B("cd vault && rm log.md") == [os.path.join(v, "log.md")]),
        ("Edit on log.md refused", touched("Edit", {"file_path": "vault/log.md"}, prot, d) != []),
        ("Edit on overview.md free", touched("Edit", {"file_path": "vault/overview.md"}, prot, d) == []),
        ("gh pr create with 113/113 free", B('gh pr create --body "banc 113/113, voir vault/log.md"') == []),
        ("grep in log.md free", B("grep -n x vault/log.md | head") == []),
        ("sed -i on a file is a write", W("sed -i '' s/a/b/ f.txt") == [os.path.join(d, "f.txt")]),
        ("sed -i -e names index.html only", W("sed -i '' -e 's/background: #f5f1e8;/background: #000;/' -e 's/color: #222;/color: #fff;/' index.html") == [os.path.join(d, "index.html")]),
        ("sed -i.bak names f.txt only", W("sed -i.bak 's/x/y/' f.txt") == [os.path.join(d, "f.txt")]),
        ("sed -i -e names a.txt and b.txt", W("sed -i -e 's/x/y/' a.txt b.txt") == [os.path.join(d, "a.txt"), os.path.join(d, "b.txt")]),
        ("sed -i -f names c.txt only", W("sed -i -f regles.sed c.txt") == [os.path.join(d, "c.txt")]),
        ("sed -n with a script writes nothing", W("sed -n 's/x/y/p' f.txt") == []),
        ("cp a b writes b only", W("cp a b") == [os.path.join(d, "b")]),
        ("2>/dev/null is no write", W("ls 2>/dev/null") == []),
        ("cd to a variable names the target", W("S=/tmp/x; cd $S/y; echo z > f") == [os.path.realpath("/tmp") + "/x/y/f"]),
        ("cd to an unknown variable leaves it unknown", W("cd $NOPE; echo z > f; echo z > /tmp/g") == ["<unknown>", os.path.realpath("/tmp") + "/g"]),
        ("a variable target is unknown", W('echo x > "$OUT"') == ["<unknown>"]),
        ("S=/tmp/x names the scratch target", W("S=/tmp/x; printf 'y' > $S/f")
         == [os.path.join(os.path.realpath("/tmp/x"), "f")]),
        ("unreadable quote writes nothing", W("echo 'oops") == []),
        ("tee -a under sessions refused", B("echo x | tee -a " + os.path.join(d, "home", "sessions", "a.jsonl")) != []),
        ('grep ">" a.txt writes nothing', W('grep ">" a.txt') == []),
        ("chmod +x run.sh names run.sh", W("chmod +x run.sh") == [os.path.join(d, "run.sh")]),
        ("a heredoc body is data", W("python3 - <<'E'\nf = (a) => {b}; w > innerWidth; don't\nE\nls") == []),
        ("cat > f <<'E' names f alone", W("cat > f.js <<'E'\nconst a = (x) => {y}\nE\necho z > g") == F("f.js", "g")),
        ("cat <<E > f names f alone", W("cat <<E > f.js\na > b\nE") == F("f.js")),
        ("a heredoc run by bash is shell", W("bash -s <<'E'\nrm x\necho 'a > b' > y\nE") == F("x", "y")),
        ("a heredoc piped to sh is shell", W("cat <<'E' | sh\nrm x\nE") == F("x")),
        ("a quote inside a word holds", W('tool --code="a => b > c"') == []),
        ("an escaped quote holds", W('node -e "f(\\"a\\") > b; (x) => {y}"') == []),
        ("a heredoc given to a script is data", W("bash run.sh; cat <<'E' | wc -l\na > b\nE") == []),
        ("a message by $(cat <<E) hides nothing after it",
         W("git commit -m \"$(cat <<'E'\ndon't (a > b\nE\n)\" && echo x > f") == F("f")),
        ("a comment is no command", W("ls # l'essai > b\necho x > f") == F("f")),
        ("[[ a > b ]] and $((a > b)) compare", W("[[ $a > $b ]] && echo $((a > b)) > f") == F("f")),
        ("rm f 2>/dev/null names f alone", W("rm f 2>/dev/null") == F("f")),
        ("2>&1, &> and >| ", W("a 2>&1; b &> f; c >| g; d >> h 2>&1") == F("f", "g", "h")),
        ("a write inside $( ) is seen", W("x=$(cp a b)") == F("b")),
        ("sed -n is a reader", strict_reader("sed", ["-n", "1p", "f"])),
        ("sed -i is not", not strict_reader("sed", ["-i", "s/a/b/", "f"])),
        ("git status is a reader", strict_reader("git", ["status"])),
        ("gh pr checks is a reader", strict_reader("gh", ["pr", "checks", "7"])),
        ("gh pr merge and gh api are not", not strict_reader("gh", ["pr", "merge", "7"]) and not strict_reader("gh", ["api", "x"])),
        ("python is not a reader", not strict_reader("python3", ["x.py"])),
    ]
    bad = [n for n, ok in cases if not ok]
    for n, ok in cases:
        print(("PASS " if ok else "FAIL ") + n)
    print("ALL PASS (%d)" % len(cases) if not bad else "FAILED %d" % len(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    if "--autotest" in sys.argv:
        sys.exit(run_autotest())
    print(__doc__)
