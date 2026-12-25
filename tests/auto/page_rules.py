"""Self-tests of public/bin/page_rules.py: python3 tests/run.py page_rules"""
import re
import hashlib
import subprocess


def _strip_comments(line, in_html, in_percent):
    """Remove HTML and %% comments from one line, tracking cross-line state."""
    out = []
    i = 0
    n = len(line)
    while i < n:
        if in_html:
            j = line.find("-->", i)
            if j == -1:
                break
            i = j + 3
            in_html = False
        elif in_percent:
            j = line.find("%%", i)
            if j == -1:
                break
            i = j + 2
            in_percent = False
        else:
            h = line.find("<!--", i)
            o = line.find("%%", i)
            starts = [p for p in (h, o) if p != -1]
            if not starts:
                out.append(line[i:])
                i = n
                break
            pos = min(starts)
            out.append(line[i:pos])
            if pos == h:
                in_html = True
                i = pos + 4
            else:
                in_percent = True
                i = pos + 2
    return ("".join(out), in_html, in_percent)


def visible_text(text):
    """Return text with YAML front matter, code fences and comments blanked, keeping the same number of lines."""
    lines = text.split("\n")
    out = []
    in_yaml = lines[0] == "---"
    in_code = False
    fence_char = ""
    fence_count = 0
    in_html = False
    in_percent = False

    for i, line in enumerate(lines):
        if in_yaml:
            out.append("")
            if i > 0 and line in ("---", "..."):
                in_yaml = False
            continue

        stripped = line.lstrip()
        if in_code:
            out.append("")
            if fence_char and stripped.startswith(fence_char * fence_count):
                in_code = False
            continue

        visible, in_html, in_percent = _strip_comments(line, in_html, in_percent)
        vstripped = visible.lstrip()
        if vstripped.startswith("```") or vstripped.startswith("~~~"):
            fence_char = vstripped[0]
            fence_count = 1
            while fence_count < len(vstripped) and vstripped[fence_count] == fence_char:
                fence_count += 1
            in_code = True
            out.append("")
            continue

        out.append(visible)

    return "\n".join(out)


def bearing_lines(text):
    """Return normalized lines that carry at least one marker."""
    result = []
    for line in visible_text(text).split("\n"):
        if any(m in line for m in MARKERS):
            normalized = re.sub(r"[ \t]+", " ", line.strip())
            result.append(normalized)
    return result


def fingerprint(pages):
    """Compute a SHA-256 fingerprint from base names and bearing lines."""
    segments = []
    for path, text in pages:
        base = path.split("/")[-1]
        segment = "\x00".join([base] + bearing_lines(text))
        segments.append(segment)
    return hashlib.sha256("\x00".join(segments).encode("utf-8")).hexdigest()


def _autotest():
    results = []

    # Test 1: schema_pages
    r1 = (
        schema_pages(SCHEMA) == ["overview.md", "todo", "bible.md"]
        and schema_pages(SCHEMA_EMPTY) is None
        and schema_pages("no block") is None
        and schema_pages(None) is None
    )
    results.append(("schema_pages", "all four sub-assertions", r1))

    # Test 2: resolve
    r2 = (
        resolve("bible.md", FILES) == ("02-models/bible.md", "")
        and resolve("todo", FILES) == ("todo.md", "")
        and resolve("02-models/bible.md", FILES) == ("02-models/bible.md", "")
        and resolve("gone.md", FILES) == (None, "missing page: gone.md")
        and resolve("bible.md", FILES_DUP) == (None, "ambiguous page: bible.md matches 02-models/bible.md, bible.md")
    )
    results.append(("resolve", "five sub-assertions", r2))

    # Test 3: required_pages
    r3 = (
        required_pages(SCHEMA, FILES) == (["overview.md", "todo.md", "02-models/bible.md"], [])
        and required_pages(None, FILES) == (["overview.md", "todo.md"], [])
        and required_pages(SCHEMA, ["overview.md"]) == (["overview.md"], ["missing page: todo", "missing page: bible.md"])
    )
    results.append(("required_pages", "three sub-assertions", r3))

    # Test 4: bearing_lines
    r4 = (
        bearing_lines(PAGE) == ["⛔⛔ never this", "⭐⭐ keep this", "⛔ and ⭐⭐ both"]
        and bearing_lines("") == []
    )
    results.append(("bearing_lines", "two sub-assertions", r4))

    # Test 5: fingerprint + subprocess
    fp1 = fingerprint([("overview.md", PAGE)])
    fp2 = fingerprint([("01-context/overview.md", PAGE)])
    fp3 = fingerprint([("overview.md", PAGE + "⛔ new\n")])
    fp_empty = fingerprint([])
    r5_sub = (fp1 == fp2) and (fp1 != fp3) and (len(fp_empty) == 64)

    script = os.path.abspath(__file__)
    proc_notice = subprocess.run(
        [sys.executable, script, "--notice"],
        capture_output=True, text=True
    )
    r5_notice = (
        proc_notice.returncode == 0
        and proc_notice.stdout.startswith("NAME      page_rules.py")
    )

    proc_usage = subprocess.run(
        [sys.executable, script],
        capture_output=True, text=True
    )
    r5_usage = (
        proc_usage.returncode == 2
        and proc_usage.stdout == "usage: page_rules.py --notice | --autotest\n"
    )

    r5 = r5_sub and r5_notice and r5_usage
    results.append(("fingerprint+subprocess", "fingerprint invariants and CLI codes", r5))

    # Test 6: is_raw, raw pages are skipped, and hidden lines carry no markers
    RAW_TEXT = (
        "---\n"
        "title: ⛔⛔ hidden in YAML\n"
        "---\n"
        "```\n"
        "⛔ hidden in code\n"
        "```\n"
        "start <!-- ⭐⭐ hidden\n"
        "still hidden\n"
        "end --> visible\n"
        "%% ⛔ hidden %%\n"
    )
    r6 = (
        is_raw("raw/a.md")
        and is_raw("Raw/a.md")
        and is_raw("raw/web/a.md")
        and not is_raw("notes/raw/a.md")
        and not is_raw("rawdata/a.md")
        and resolve("todo.md", ["raw/todo.md"]) == (None, "missing page: todo.md")
        and resolve("raw/todo.md", ["raw/todo.md"]) == (None, "missing page: raw/todo.md")
        and bearing_lines(RAW_TEXT) == []
    )
    results.append(("is_raw+visible_text", "raw path cases and hidden markers", r6))

    all_pass = True
    for i, (name, desc, passed) in enumerate(results, 1):
        if passed:
            print("PASS test{} {} expected=True obtained=True".format(i, name))
        else:
            print("FAIL test{} {} expected=True obtained=False".format(i, name))
            all_pass = False
    return 0 if all_pass else 1


ENTRY = _autotest
