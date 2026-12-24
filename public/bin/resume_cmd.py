import sys
import os
import shlex
import datetime
import subprocess
import tempfile
import shutil
import json

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chain_rules

NOTICE = (
    "NAME      resume_cmd.py - prints a text to paste into a new session: "
    "where the project stands, open todos, recent decisions, pages to reread.\n"
    "READS     the vault folder: overview.md, todo.md, log.md and the "
    "REQUIRED-READING block of SCHEMA.md; --vault DIR, else ./vault, else the "
    "vault of the last mounted project.\n"
    "WRITES    nothing: the text goes to the standard output. Exit 0 printed, "
    "2 usage, 3 no vault, 4 sealed log broken (text still printed).\n"
    "EXAMPLE   python3 resume_cmd.py --vault ~/projects/demo/vault --entries 5\n"
    "PITFALLS  2026-10-25 a new session started from memory of the last one "
    "and repeated a settled decision; the text is built from the sealed log, "
    "never from recall.\n"
    "          2026-11-14 the conventions settled in the first journal entry "
    "were lost at the next session; the resume carries whole every entry "
    "whose title holds 'convention', before the recent ones.\n"
    "          2026-11-14 the README quickstart runs resume right after "
    "new-project without a cd: when ./vault is absent, resume falls back to "
    "the vault recorded by the last mount "
    "(SEALWIKI_HOME/current_project.json)."
)

USAGE_MSG = (
    "usage: resume_cmd.py [--vault DIR] [--entries N] | --notice | --autotest"
)


def _read_file(file_path):
    if not os.path.isfile(file_path):
        return None
    with open(file_path, "r", encoding="utf-8") as f:
        return f.read()


def _get_project_name(overview_text, vault_dir):
    if overview_text is not None and overview_text.strip():
        lines = overview_text.splitlines()
        if lines:
            first_line = lines[0]
            if first_line.startswith("# "):
                name = first_line[2:]
                idx = name.find(" - ")
                if idx != -1:
                    name = name[:idx]
                return name
    abs_vault = os.path.abspath(vault_dir)
    parent = os.path.dirname(abs_vault)
    return os.path.basename(parent)


def _said_at(entry):
    """When the requests of an entry were said (its date when an older sealwiki wrote it)."""
    for line in entry["body"].splitlines():
        if line.startswith("Dites-le: 2"):
            return line[10:26]
    return entry["body"][4:20]


def _entry_title(entry):
    """Title of a journal entry: the text after '] ' on its '## [when] title' line."""
    body_lines = entry["body"].splitlines()
    first = body_lines[0] if body_lines else ""
    if first.startswith("## "):
        first = first[3:]
    pos = first.find("] ")
    return first[pos + 2:] if pos != -1 else first


def _extract_required_reading(text):
    result = []
    in_block = False
    for line in text.splitlines():
        if not in_block:
            if line.startswith("<!-- REQUIRED-READING"):
                in_block = True
            continue
        if line.strip() == "-->":
            break
        if line.strip():
            result.append(line)
    return result


def _build_resume_lines(vault_dir, entries_count):
    overview_text = _read_file(os.path.join(vault_dir, "overview.md"))
    todo_text = _read_file(os.path.join(vault_dir, "todo.md"))
    log_text = _read_file(os.path.join(vault_dir, "log.md"))
    schema_text = _read_file(os.path.join(vault_dir, "SCHEMA.md"))

    lines = []

    project_name = _get_project_name(overview_text, vault_dir)
    lines.append("# Resume: " + project_name)

    today = datetime.date.today().isoformat()
    lines.append(
        "Built on " + today
        + " from the vault files. Every line below comes from the files;"
        " a part with nothing says NOTHING FOUND."
    )

    chain_ok = None
    if log_text is None:
        lines.append("Log: NOTHING FOUND")
    else:
        ok, n, bad, reason = chain_rules.verify(log_text)
        if ok:
            lines.append("Log: sealed, " + str(n) + " entries, chain OK")
            # 2026-12-09 (0.4.8 lot 29): the end of the log gone since the last seal is seen at
            # start-up, before the session works on a truncated memory. Import inside the
            # function: seal_cmd imports modules that import resume_cmd's folder lazily.
            try:
                import seal_cmd
                project = os.path.dirname(os.path.abspath(vault_dir))
                man_code, _man_lines = seal_cmd.verify_manifest(project)
                if man_code == 9:
                    sealed = None
                    try:
                        with open(seal_cmd._manifest_path(project), "r", encoding="utf-8") as handle:
                            sealed = json.load(handle).get("entries")
                    except (OSError, ValueError):
                        pass
                    lines.append("LOG CUT: the end of the log is gone since the last seal ("
                                 + str(sealed) + " entries sealed, " + str(n) + " now)"
                                 " - restore it from git or a backup before working")
            except Exception:
                pass
        else:
            lines.append(
                "LOG CHAIN BROKEN (entry " + str(bad) + ": " + reason
                + "): do not trust the entries below"
            )
        chain_ok = ok

    lines.append("")
    lines.append("## Where we stand")
    if overview_text is not None:
        ov_lines = overview_text.splitlines()
        content_lines = []
        for j, line in enumerate(ov_lines):
            if j == 0:
                continue
            if line.strip() == "":
                continue
            if line.startswith("updated:"):
                continue
            content_lines.append(line)
            if len(content_lines) >= 20:
                break
        if content_lines:
            lines.extend(content_lines)
        else:
            lines.append("NOTHING FOUND")
    else:
        lines.append("NOTHING FOUND")

    lines.append("")
    lines.append("## Open todos")
    if todo_text is not None:
        todo_lines = []
        for line in todo_text.splitlines():
            if line.startswith("- [ ]"):
                todo_lines.append(line.rstrip())
        if todo_lines:
            lines.extend(todo_lines)
        else:
            lines.append("NOTHING FOUND")
    else:
        lines.append("NOTHING FOUND")

    lines.append("")
    lines.append("## Recent decisions")
    if log_text is not None:
        every = chain_rules.entries(log_text)
        # 2026-12-24 (0.5.9): requests and closings no longer push the decisions out of the recent window; the last
        # requests stay, shortened, for a session that ended without a word.
        housekeeping = ("setup", "cl\u00f4ture", "cl\u00f4ture scell\u00e9e", "Demandes de la session", "Gestes du tour (auto)")
        all_entries = [e for e in every if _entry_title(e) not in housekeeping]
        asked = [e for e in every if _entry_title(e) == "Demandes de la session"]
        asked = sorted(asked, key=_said_at)[-1:]  # the last ones said, not the last ones written
        replaced = {}  # entry -> title of the later entry that replaces it (an entry never marks itself or a later one)
        by_title = {}
        for e in all_entries:
            for bline in e["body"].splitlines()[1:]:
                if bline.startswith("Remplace: "):
                    for old in by_title.pop(bline[10:].strip(), []):
                        replaced[id(old)] = _entry_title(e)
            by_title.setdefault(_entry_title(e), []).append(e)
        if entries_count < len(all_entries):
            recent = all_entries[-entries_count:]
        else:
            recent = all_entries
        # Conventions settled in an early entry are durable decisions: every
        # entry whose title holds "convention" is carried whole, before the
        # recent ones, even when it falls outside the recent window.
        recent_ids = set(id(e) for e in recent)
        conventions = [e for e in all_entries
                       if id(e) not in recent_ids
                       and "convention" in _entry_title(e).lower()]
        selected = conventions + recent + asked
        if selected:
            for entry in selected:
                body = entry["body"]
                body_lines = body.splitlines()
                if body_lines:
                    first_line = body_lines[0]
                    if first_line.startswith("## "):
                        first_line = first_line[3:]
                    by = replaced.get(id(entry))
                    lines.append("### " + first_line + (" (replaced by: " + by + ")" if by else ""))
                    rest = body_lines[1:]
                    if entry in asked and len("\n".join(rest)) > 1500:
                        whole = "\n".join(rest)
                        rest = (whole[:300] + "\n[... whole text in log.md ...]\n" + whole[-1200:]).splitlines()
                    elif len("\n".join(rest)) > 6000:  # a whole past joined by attach must not hide the rest (0.5.9)
                        whole = "\n".join(rest)
                        rest = (whole[:2000] + "\n[... whole text in log.md ...]\n" + whole[-3000:]).splitlines()
                    for bline in rest:
                        stripped = bline.rstrip()
                        if stripped:
                            lines.append(stripped)
        else:
            lines.append("NOTHING FOUND")
    else:
        lines.append("NOTHING FOUND")

    lines.append("")
    lines.append("## All decisions (titles)")
    if log_text is not None:
        # 2026-12-10 (0.4.9 lot 38): the recent window alone hides a decision made in an
        # early entry (measured at the comparative bench compare/v2: sealwiki 0/5, a plain
        # CLAUDE.md 5/5). Every entry's title is listed, newest first, so the agent finds
        # the decision there or greps the log. Housekeeping entries are not decisions.
        shown_ids = set(id(e) for e in selected)
        heads = []
        for entry in reversed(all_entries):
            if _entry_title(entry) in housekeeping or id(entry) in shown_ids:
                continue
            body_lines = entry["body"].splitlines()
            first = body_lines[0] if body_lines else ""
            if first.startswith("## "):
                first = first[3:]
            by = replaced.get(id(entry))
            heads.append("- " + first + (" (replaced by: " + by + ")" if by else ""))
        if heads:
            lines.extend(heads[:40])
            if len(heads) > 40:
                lines.append("- ... " + str(len(heads) - 40) + " older entries in "
                             + os.path.abspath(vault_dir) + "/log.md")
        else:
            lines.append("NOTHING FOUND")
    else:
        lines.append("NOTHING FOUND")

    lines.append("")
    lines.append("## Read first")
    if schema_text is not None:
        reading_lines = _extract_required_reading(schema_text)
        if reading_lines:
            for rl in reading_lines:
                lines.append("- " + rl)
        else:
            lines.append("NOTHING FOUND")
    else:
        lines.append("NOTHING FOUND")

    lines.append("")
    lines.append("## Rules for this session")
    lines.append(
        "- After each gesture that changes a state, write a log entry:"
        " python3 " + os.path.join(os.path.dirname(os.path.abspath(__file__)), "journal_add.py") + " --vault <absolute vault> --title <title>"
        " --field Decision=<what> --field Why=<why>. When it replaces an earlier decision, add --remplace <exact title of that entry>"
    )
    lines.append(
        "- Never edit an old log entry: the log is sealed and append-only."
    )
    lines.append(
        "- Read the Read first pages before writing to the vault; no need to quote them to the user."
    )
    # 2026-12-10 (0.4.9 lot 38): the titles above are an index, not the whole memory:
    # the agent must search the log before claiming it does not know.
    lines.append(
        "Before answering a question about the project's past, look in the titles above,"
        " then search the log: grep -n -i <word> "
        + shlex.quote(os.path.abspath(vault_dir) + "/log.md") + ". Say you do not know only after that."
    )

    return lines, chain_ok


def _last_mounted_vault():
    """Vault recorded by the last mount (new-project or init --here) in
    SEALWIKI_HOME/current_project.json; None when there is none."""
    home = os.environ.get("SEALWIKI_HOME") or os.path.expanduser("~/.sealwiki")
    path = os.path.join(home, "current_project.json")
    try:
        with open(path, "r", encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict):
        return None
    vault = doc.get("vault")
    if isinstance(vault, str) and vault:
        return vault
    return None


def main(argv):
    vault_dir = None
    entries_count = 5
    notice_flag = False
    autotest_flag = False

    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--vault":
            i += 1
            if i >= len(argv):
                print(USAGE_MSG)
                return 2
            vault_dir = argv[i]
        elif arg == "--entries":
            i += 1
            if i >= len(argv):
                print(USAGE_MSG)
                return 2
            try:
                entries_count = int(argv[i])
            except ValueError:
                print(USAGE_MSG)
                return 2
            if entries_count < 1:
                print(USAGE_MSG)
                return 2
        elif arg == "--notice":
            notice_flag = True
        elif arg == "--autotest":
            autotest_flag = True
        else:
            print(USAGE_MSG)
            return 2
        i += 1

    if notice_flag:
        print(NOTICE)
        return 0

    if autotest_flag:
        return _run_autotest()

    if vault_dir is None:
        vault_dir = os.path.join(os.getcwd(), "vault")
        if not os.path.isdir(vault_dir):
            recorded = _last_mounted_vault()
            if recorded is not None and os.path.isdir(recorded):
                print("VAULT (last mounted project): " + recorded)
                vault_dir = recorded

    if not os.path.isdir(vault_dir):
        print("NO VAULT: " + vault_dir)
        return 3

    lines, chain_ok = _build_resume_lines(vault_dir, entries_count)
    for line in lines:
        print(line)

    if chain_ok is False:
        return 4
    return 0


def _run_autotest():
    import tempfile as _temp
    os.environ.setdefault("SEALWIKI_HOME", os.path.join(_temp.mkdtemp(), "home"))  # never the real one
    bin_dir = os.path.dirname(os.path.abspath(__file__))
    tmp_dir = tempfile.mkdtemp()
    try:
        proj_dir = os.path.join(tmp_dir, "PROJ")
        vault_dir = os.path.join(proj_dir, "vault")
        script_path = os.path.abspath(__file__)

        subprocess.run(
            [sys.executable, os.path.join(bin_dir, "vault_new.py"),
             "--root", proj_dir, "--name", "demo", "--today", "2026-01-05"],
            check=True, capture_output=True)
        subprocess.run(
            [sys.executable, os.path.join(bin_dir, "journal_add.py"),
             "--vault", vault_dir, "--title", "Picked sqlite",
             "--field", "Decision=Picked sqlite",
             "--field", "Why=one file, no server"],
            check=True, capture_output=True)
        subprocess.run(
            [sys.executable, os.path.join(bin_dir, "journal_add.py"),
             "--vault", vault_dir, "--title", "Dropped the cache",
             "--field", "Decision=Dropped the cache",
             "--field", "Why=stale reads seen twice"],
            check=True, capture_output=True)

        with open(os.path.join(vault_dir, "todo.md"), "a", encoding="utf-8") as f:
            f.write("- [ ] (me) Write the parser tests\n")
            f.write("- [x] (me) Pick a license\n")

        all_pass = True

        # Test 1
        res = subprocess.run(
            [sys.executable, script_path, "--vault", vault_dir],
            capture_output=True, text=True)
        out1 = res.stdout
        code1 = res.returncode
        t1_ok = (
            out1 != ""
            and code1 == 0
            and "Write the parser tests" in out1
            and "Picked sqlite" in out1
            and "Dropped the cache" in out1
            and "stale reads seen twice" in out1
            and "sealed, 3 entries" in out1
            and "# Resume: demo" in out1
            and "- overview.md" in out1
            and "Pick a license" not in out1
        )
        if not t1_ok:
            all_pass = False
        print(
            ("PASS" if t1_ok else "FAIL")
            + " 1: expected code 0, all markers present, 'Pick a license' absent;"
            " got code " + str(code1)
            + (", EMPTY OUTPUT" if out1 == "" else "")
        )

        # Test 2
        res = subprocess.run(
            [sys.executable, script_path, "--vault", vault_dir,
             "--entries", "1"],
            capture_output=True, text=True)
        out2 = res.stdout
        code2 = res.returncode
        # 2026-12-10 (lot 38): the resume now lists every entry's title; the window
        # assertion below concerns Recent decisions only -- check the text before
        # the titles section.
        before_titles2 = out2.split("## All decisions")[0]
        t2_ok = (
            out2 != ""
            and code2 == 0
            and "Dropped the cache" in out2
            and "Picked sqlite" not in before_titles2
        )
        if not t2_ok:
            all_pass = False
        print(
            ("PASS" if t2_ok else "FAIL")
            + " 2: expected 'Dropped the cache' present, 'Picked sqlite' absent from Recent decisions;"
            " got code " + str(code2)
            + (", EMPTY OUTPUT" if out2 == "" else "")
        )

        # Test 3
        log_path = os.path.join(vault_dir, "log.md")
        with open(log_path, "r", encoding="utf-8") as f:
            log_content = f.read()
        modified = log_content.replace("Picked sqlite", "Picked postgres", 1)
        with open(log_path, "w", encoding="utf-8") as f:
            f.write(modified)
        res = subprocess.run(
            [sys.executable, script_path, "--vault", vault_dir],
            capture_output=True, text=True)
        out3 = res.stdout
        code3 = res.returncode
        t3_ok = (
            out3 != ""
            and code3 == 4
            and "LOG CHAIN BROKEN" in out3
        )
        if not t3_ok:
            all_pass = False
        print(
            ("PASS" if t3_ok else "FAIL")
            + " 3: expected code 4 and 'LOG CHAIN BROKEN';"
            " got code " + str(code3)
            + (", EMPTY OUTPUT" if out3 == "" else "")
        )

        # Test 4
        bad_vault = os.path.join(tmp_dir, "DOES_NOT_EXIST")
        res = subprocess.run(
            [sys.executable, script_path, "--vault", bad_vault],
            capture_output=True, text=True)
        t4a_ok = res.returncode == 3 and "NO VAULT" in res.stdout

        res = subprocess.run(
            [sys.executable, script_path, "--bogus"],
            capture_output=True, text=True)
        t4b_ok = res.returncode == 2

        res = subprocess.run(
            [sys.executable, script_path, "--entries", "0"],
            capture_output=True, text=True)
        t4c_ok = res.returncode == 2

        t4_ok = t4a_ok and t4b_ok and t4c_ok
        if not t4_ok:
            all_pass = False
        print(
            ("PASS" if t4_ok else "FAIL")
            + " 4: expected codes 3, 2, 2;"
            + " got " + str(t4a_ok) + ", " + str(t4b_ok)
            + ", " + str(t4c_ok)
        )

        # Test 5: an entry whose title holds "convention" is carried whole,
        # before the recent ones, even with --entries 1. The log is restored
        # first: test 3 broke its chain on purpose.
        with open(log_path, "w", encoding="utf-8") as f:
            f.write(log_content)
        subprocess.run(
            [sys.executable, os.path.join(bin_dir, "journal_add.py"),
             "--vault", vault_dir, "--title", "Conventions session 2",
             "--field", "Decision=annotations and 'Kata: <slug>' docstrings",
             "--field", "Why=durable project conventions, kept in every resume"],
            check=True, capture_output=True)
        subprocess.run(
            [sys.executable, os.path.join(bin_dir, "journal_add.py"),
             "--vault", vault_dir, "--title", "Final decision",
             "--field", "Decision=Final decision",
             "--field", "Why=the only entry the recent window keeps"],
            check=True, capture_output=True)
        res = subprocess.run(
            [sys.executable, script_path, "--vault", vault_dir,
             "--entries", "1"],
            capture_output=True, text=True)
        out5 = res.stdout
        code5 = res.returncode
        t5_ok = (
            out5 != ""
            and code5 == 0
            and "Conventions session 2" in out5
            and "annotations and 'Kata: <slug>' docstrings" in out5
            and "Final decision" in out5
            and "Dropped the cache" not in out5.split("## All decisions")[0]
            and out5.find("Conventions session 2") < out5.find("Final decision")
        )
        if not t5_ok:
            all_pass = False
        print(
            ("PASS" if t5_ok else "FAIL")
            + " 5: expected the convention entry carried whole before the recent"
            " one with --entries 1; got code " + str(code5)
            + (", EMPTY OUTPUT" if out5 == "" else "")
        )

        if all_pass:
            print("AUTOTEST 5/5")
        return 0 if all_pass else 1
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
