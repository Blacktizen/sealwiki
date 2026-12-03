import sys
import os
import re
import hashlib
import subprocess
import tempfile

GENESIS = "0" * 64
MARKER = re.compile(r"^<!-- chain history sha256=([0-9a-f]{64}) -->$")
SEAL = re.compile(r"^<!-- chain prev=([0-9a-f]{64}) hash=([0-9a-f]{64}) -->$")


def has_seal(text):
    for line in text.split("\n"):
        if SEAL.fullmatch(line) or MARKER.fullmatch(line):
            return True
    return False


def split(text):
    lines = text.split("\n")
    for i, line in enumerate(lines):
        m = MARKER.fullmatch(line)
        if m:
            head = "\n".join(lines[:i]) + ("\n" if i > 0 else "")
            h = hashlib.sha256(head.encode("utf-8")).hexdigest()
            for hl in head.split("\n"):
                if SEAL.fullmatch(hl):
                    return ("", None, "history block holds seals")
            if h != m.group(1):
                return ("", None, "history block was rewritten")
            tail = "\n".join(lines[i + 1:]) if i + 1 < len(lines) else ""
            for tl in tail.split("\n"):
                if MARKER.fullmatch(tl):
                    return ("", None, "second history marker")
            return (tail, h, None)
    return (text, GENESIS, None)


def seal_text(text):
    if has_seal(text):
        return (None, "already sealed: nothing written")
    if not text or text.endswith("\n"):
        suffix = ""
    else:
        suffix = "\n"
    head = text + suffix
    h = hashlib.sha256(head.encode("utf-8")).hexdigest()
    suffix += "<!-- chain history sha256=" + h + " -->\n"
    return (suffix, None)


def seal_file(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
    except Exception:
        return (2, "cannot read " + path)
    suffix, err = seal_text(text)
    if err is not None:
        return (3, "REFUSED " + err)
    idx = suffix.find("sha256=")
    h = suffix[idx + 7:idx + 7 + 64]
    with open(path, "a", encoding="utf-8") as f:
        f.write(suffix)
    return (0, "SEALED " + path + " sha256=" + h)


def autotest():
    tmp = tempfile.mkdtemp()
    counter = [0]

    def run_seal(path):
        counter[0] += 1
        cache_dir = os.path.join(tmp, "pycache_" + str(counter[0]))
        os.makedirs(cache_dir, exist_ok=True)
        env = os.environ.copy()
        env["PYTHONPYCACHEPREFIX"] = cache_dir
        r = subprocess.run(
            [sys.executable, "-I", os.path.abspath(__file__), "seal", path],
            capture_output=True, text=True, env=env
        )
        return r.returncode, r.stdout, r.stderr

    OLD = ("# Log\n\n## [2025-01-01 10:00] ancien\n"
           "Decision: a\n\n## [2025-01-02 11:00] encore\nDecision: b")
    SEALED = ("# Log\n\n## [2026-09-26 10:00] setup\nDecision: x\n"
              "<!-- chain prev=" + "0" * 64 + " hash=" + "a" * 64 + " -->\n")

    results = []

    # --- Test 1 ---
    log1 = os.path.join(tmp, "log.md")
    with open(log1, "w", encoding="utf-8") as f:
        f.write(OLD)
    code, out, err = run_seal(log1)
    with open(log1, "r", encoding="utf-8") as f:
        content1 = f.read()
    t1_pass = (
        code == 0
        and len(content1) > 0
        and content1.startswith(OLD)
        and content1.endswith(" -->\n")
    )
    results.append((t1_pass, "code 0, starts with OLD, ends ' -->\\n'",
                    # no backslash inside an f-string expression: Python 3.10 refuses it (CI, 2026-12-03)
                    "code " + str(code) + ", starts=" + str(content1.startswith(OLD) if content1 else False)
                    + ", ends=" + str(content1.endswith(" -->\n") if content1 else False)))

    # --- Test 2 ---
    tail2, genesis2, err2 = split(content1)
    expected_genesis2 = hashlib.sha256((OLD + "\n").encode("utf-8")).hexdigest()
    t2_pass = (
        len(content1) > 0
        and err2 is None
        and tail2 == ""
        and genesis2 == expected_genesis2
    )
    results.append((t2_pass, "err None, tail '', genesis sha256(OLD+'\\n')",
                    f"err {err2}, tail {tail2!r}, genesis {genesis2!r}"))

    # --- Test 3 ---
    content3 = content1.replace("Decision: a", "Decision: X")
    _tail3, _g3, err3 = split(content3)
    t3_pass = (
        len(content3) > 0
        and err3 == "history block was rewritten"
    )
    results.append((t3_pass, "err 'history block was rewritten'",
                    f"err {err3!r}"))

    # --- Test 4 ---
    t4_checks = []
    marker_line = None
    for line in content1.split("\n"):
        if MARKER.fullmatch(line):
            marker_line = line + "\n"
            break

    with open(log1, "a", encoding="utf-8") as f:
        f.write(marker_line)
    with open(log1, "r", encoding="utf-8") as f:
        content4a = f.read()
    _t4a, _g4a, err4a = split(content4a)
    t4_checks.append(
        len(content4a) > 0
        and err4a == "second history marker"
    )

    text4b = SEALED + "<!-- chain history sha256=" + hashlib.sha256(SEALED.encode("utf-8")).hexdigest() + " -->\n"
    _t4b, _g4b, err4b = split(text4b)
    t4_checks.append(
        err4b == "history block holds seals"
    )

    with open(log1, "w", encoding="utf-8") as f:
        f.write(content1)
    with open(log1, "r", encoding="utf-8") as f:
        content1_restored = f.read()
    t4_checks.append(content1_restored == content1)

    code4, out4, err4 = run_seal(log1)
    with open(log1, "r", encoding="utf-8") as f:
        content4d = f.read()
    t4_checks.append(
        code4 == 3
        and content4d == content1
        and len(content4d) > 0
    )

    t4_pass = all(t4_checks)
    results.append((t4_pass, "second marker, holds seals, restore, code 3, identical",
                    f"{'all ok' if t4_pass else 'fail on: ' + str(t4_checks)}"))

    # --- Test 5 ---
    log5 = os.path.join(tmp, "log5.md")
    with open(log5, "w", encoding="utf-8") as f:
        f.write(SEALED)
    code5a, out5a, err5a = run_seal(log5)
    with open(log5, "r", encoding="utf-8") as f:
        content5a = f.read()
    code5b, out5b, err5b = run_seal(os.path.join(tmp, "nonexistent.md"))
    t5_pass = (
        code5a == 3
        and len(content5a) > 0
        and content5a == SEALED
        and code5b == 2
    )
    results.append((t5_pass, "code 3 SEALED, file identical, code 2 missing",
                    f"code5a={code5a}, identical={content5a == SEALED}, code5b={code5b}"))

    # --- Output ---
    all_pass = True
    for idx, (passed, expected, got) in enumerate(results, 1):
        status = "PASS" if passed else "FAIL"
        if not passed:
            all_pass = False
        print(f"{status} test{idx}: expected={expected} | got={got}")

    return 0 if all_pass else 1


def main():
    if len(sys.argv) >= 2 and sys.argv[1] == "--autotest":
        sys.exit(autotest())
    elif len(sys.argv) >= 3 and sys.argv[1] == "seal":
        path = sys.argv[2]
        code, msg = seal_file(path)
        if code == 0:
            print(msg)
        else:
            print(msg, file=sys.stderr)
        sys.exit(code)
    else:
        print("usage: history_seal.py seal <log.md> | --autotest", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
