"""Self-tests of public/bin/refus_chaine.py: python3 tests/run.py refus_chaine"""



def _autotest():
    checks = []

    def chk(name, good, detail=""):
        checks.append(("PASS" if good else "FAIL", name, detail))

    R = "refus d'origine"
    ENTIERE = "la commande enti\u00e8re"
    SANS_REFUSEE = "Relance-la sans la partie refus\u00e9e"

    # 1 - non-Bash: reason unchanged
    out = explain(R, "Write", {"file_path": "/x/y"}, lambda p: True)
    chk("non-Bash: reason unchanged", out == R, repr(out[:80]))

    # 2 - a single-part command: reason unchanged
    out = explain(R, "Bash", {"command": "python3 journal_add.py --vault /v"}, lambda p: True)
    chk("single part: reason unchanged", out == R, repr(out[:80]))

    # 3 - the culprit part is named, the other part is listed for re-running
    cmd = "echo a > /tmp/notes.txt; python3 journal_add.py --vault /v --title t"
    out = explain(R, "Bash", {"command": cmd}, lambda p: "journal_add.py" in p)
    idx = out.find("RIEN de cette commande")
    chk("culprit named, echo listed",
        idx >= 0 and "2 parties" in out and "journal_add.py" in out[idx:] and "echo a" in out[idx:],
        repr(out[-160:]))

    # 4 - no part faulty alone: the whole command is refused
    out = explain(R, "Bash", {"command": "ls; pwd"}, lambda p: False)
    chk("no culprit: whole command",
        "RIEN de cette commande" in out and ENTIERE in out, repr(out[-120:]))

    # 5 - a heredoc: relance without the refused part (heredocs do not survive a split)
    cmd = "cat << EOF\nx\nEOF\npython3 journal_add.py --vault /v"
    out = explain(R, "Bash", {"command": cmd}, lambda p: "journal_add" in p)
    chk("heredoc: relance without the refused part",
        SANS_REFUSEE in out and "Relance les autres parties" not in out, repr(out[-120:]))

    # 6 - is_culprit that raises: counts as False, explain never raises
    def boom(part):
        raise ValueError("boom")
    out = explain(R, "Bash", {"command": "ls; pwd"}, boom)
    chk("is_culprit raises: whole command, no exception", ENTIERE in out, repr(out[-120:]))

    # 7 - a culprit part longer than 200 chars is cut with ...
    out = explain(R, "Bash", {"command": "echo " + "z" * 300 + " > /tmp/f; ls"},
                  lambda p: "echo" in p)
    chk("culprit cut at 200 chars", "..." in out and "z" * 201 not in out, repr(out[-80:]))

    bad = sum(1 for st, _n, _d in checks if st == "FAIL")
    for st, name, detail in checks:
        print(st + " refus_chaine - " + name + ("" if st == "PASS" else " :: " + detail))
    print("ALL PASS (%d)" % len(checks) if bad == 0 else "FAIL (%d/%d)" % (len(checks) - bad, len(checks)))
    return 1 if bad else 0


if __name__ == "__main__":
    if "--autotest" in sys.argv:
        sys.exit(_autotest())
    print("usage: refus_chaine.explain(reason, tool_name, tool_input, is_culprit) | --autotest")
    sys.exit(0)
