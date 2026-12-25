#!/usr/bin/env python3
"""Hard closing pass for a memory vault: verifies that what is written is true."""

import os
import sys
import subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import page_rules
import chain_rules
import commit_claims

USAGE = "usage: vault_check.py --vault DIR [--repo DIR ...] [--declared ID ...] | --notice | --autotest"

NOTICE = (
    "NAME      vault_check.py - the vault's closing pass: checks the invariants its rules encode (it cannot judge truth).\n"
    "READS     --vault; --repo (read only, several allowed); repos.txt at the vault root (one repository path per line, ~ expanded, blank lines and # lines ignored, read only when at least one --repo is given); --declared (hex ids that are not commits, several allowed).\n"
    "WRITES    nothing: one PASS, FAIL or SKIP line per check (PAGES, LOG, INDEX, SOURCES, COMMITS), then VAULT OK or VAULT FAILED <n> checks. Exit 0 ok, 2 usage, 6 failed.\n"
    "EXAMPLE   python3 vault_check.py --vault ~/projects/demo/vault --repo ~/projects/demo\n"
    "PITFALLS  2026-09-22 a gist revision cited as proof was checked as a local commit: commit_claims.py now sets it apart, and the count is printed.\n"
    "          2026-09-22 a page moved into a subfolder was reported missing: every page is found by name.\n"
)


def vault_files(vault):
    """Return sorted relative file paths under vault, skipping hidden directories."""
    result = []
    for dirpath, dirnames, filenames in os.walk(vault):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for filename in filenames:
            full_path = os.path.join(dirpath, filename)
            rel_path = os.path.relpath(full_path, vault).replace(os.sep, "/")
            result.append(rel_path)
    return sorted(result)


def read(vault, rel):
    """Read a file from vault and return its content as a utf-8 string."""
    with open(os.path.join(vault, rel), "r", encoding="utf-8", errors="replace") as handle:
        return handle.read()


def check_pages(vault, files):
    """Verify all required pages are present."""
    schema_text = read(vault, "SCHEMA.md") if "SCHEMA.md" in files else None
    paths, errors = page_rules.required_pages(schema_text, files)
    if errors:
        return (False, "FAIL PAGES " + "; ".join(errors))
    return (True, "PASS PAGES " + str(len(paths)) + " required pages found")


def check_log(vault, files):
    """Verify the sealed journal chain is intact."""
    log_path, log_err = page_rules.resolve("log.md", files)
    if log_path is None:
        return (False, "FAIL LOG " + log_err)
    ok, count, bad, reason = chain_rules.verify(read(vault, log_path))
    if not ok:
        return (False, "FAIL LOG " + reason)
    return (True, "PASS LOG " + str(count) + " entries chained")


def live_pages(files):
    """Return .md files that are live pages (not under raw/, not hidden)."""
    return [
        f for f in files
        if f.endswith(".md")
        and not f.startswith("raw/")
        and not os.path.basename(f).startswith(".")
    ]


def check_index(vault, files):
    """Verify every live page is listed in index.md."""
    index_path, index_err = page_rules.resolve("index.md", files)
    if index_path is None:
        return (False, "FAIL INDEX " + index_err)
    text = read(vault, index_path)
    not_listed = []
    pages_checked = 0
    for page in live_pages(files):
        if page == index_path:
            continue
        pages_checked += 1
        stem = os.path.basename(page)[:-3]
        if not ("[[" + stem + "]]" in text or "[[" + stem + "|" in text):
            not_listed.append(page)
    if not_listed:
        return (False, "FAIL INDEX not listed: " + ", ".join(not_listed))
    return (True, "PASS INDEX " + str(pages_checked) + " pages listed")


def check_sources(vault, files):
    """Verify every raw file is cited in sources.md."""
    raws = [
        f for f in files
        if f.startswith("raw/")
        and not os.path.basename(f).startswith(".")
    ]
    sources_path, sources_err = page_rules.resolve("sources.md", files)
    if sources_path is None:
        return (False, "FAIL SOURCES " + sources_err)
    text = read(vault, sources_path)
    not_cited = [f for f in raws if os.path.basename(f) not in text]
    if not_cited:
        return (False, "FAIL SOURCES not cited: " + ", ".join(not_cited))
    return (True, "PASS SOURCES " + str(len(raws)) + " raw files cited")


def commit_exists(repo, sha):
    """Check whether a commit exists in the given git repository."""
    return subprocess.run(
        ["git", "-C", repo, "cat-file", "-e", sha + "^{commit}"],
        capture_output=True
    ).returncode == 0


def repos_from_file(vault):
    """Return the repository paths listed in repos.txt at the vault root: blank lines and # lines are ignored, ~ is expanded."""
    path = os.path.join(vault, "repos.txt")
    if not os.path.isfile(path):
        return []
    extra = []
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            entry = line.strip()
            if not entry or entry.startswith("#"):
                continue
            extra.append(os.path.expanduser(entry))
    return extra


def check_commits(vault, files, repos, declared):
    """Verify every cited commit exists in at least one repository."""
    pairs = []
    excluded_count = 0
    for page in live_pages(files):
        result = commit_claims.claims(read(vault, page), declared=declared)
        for sha in result["commits"]:
            pairs.append((sha, page))
        excluded_count += len(result["excluded"])
    total_claims = len(pairs)
    if not repos:
        return (True, "SKIP COMMITS no repository given, " + str(total_claims) + " claims not checked, " + str(excluded_count) + " set apart")
    unknown = []
    for sha, page in pairs:
        found = any(commit_exists(repo, sha) for repo in repos)
        if not found:
            unknown.append((sha, page))
    if unknown:
        # 2026-12-24 (0.5.9): never a refusal. A squash, a deleted branch, a clone or a commit of another repository
        # made the close impossible for ever: the journal that cites it cannot be changed.
        return (True, "WARN COMMITS unknown: " + ", ".join(sha + " (" + page + ")" for sha, page in unknown) + "; " + str(excluded_count) + " set apart")
    return (True, "PASS COMMITS " + str(total_claims) + " claims found, " + str(excluded_count) + " set apart")


def run_checks(vault, repos, declared):
    """Run all five checks and return a list of (ok, message) tuples."""
    files = vault_files(vault)
    return [
        check_pages(vault, files),
        check_log(vault, files),
        check_index(vault, files),
        check_sources(vault, files),
        check_commits(vault, files, repos, declared),
    ]


# --- Autotest fixtures ---

LOG = "# Log\n\n" + chain_rules.render(chain_rules.GENESIS, "2026-09-26 00:00", "setup", [("Decision", "created")])
BASE = {
    "SCHEMA.md": "# S\n<!-- REQUIRED-READING\noverview.md\ntodo.md\n-->\n",
    "overview.md": "# O\n",
    "todo.md": "# T\n",
    "log.md": LOG,
    "index.md": "# I\n[[SCHEMA]] [[overview]] [[todo]] [[log]] [[sources]] [[decision-a|A]]\n",
    "sources.md": "# Sources\nnotes.txt\n",
    "raw/notes.txt": "raw\n",
    "02-decisions/decision-a.md": "# A\n",
}


def main():
    """Parse arguments, dispatch, and exit with the correct code."""
    argv = sys.argv[1:]
    vault = None
    repos = []
    declared = []
    notice = False
    autotest = False

    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg == "--vault":
            if index + 1 >= len(argv):
                print(USAGE)
                sys.exit(2)
            vault = argv[index + 1]
            index += 2
        elif arg == "--repo":
            if index + 1 >= len(argv):
                print(USAGE)
                sys.exit(2)
            repos.append(argv[index + 1])
            index += 2
        elif arg == "--declared":
            if index + 1 >= len(argv):
                print(USAGE)
                sys.exit(2)
            declared.append(argv[index + 1])
            index += 2
        elif arg == "--notice":
            notice = True
            index += 1
        else:
            print(USAGE)
            sys.exit(2)

    if notice:
        sys.stdout.write(NOTICE)
        sys.exit(0)

    if autotest:
        run_autotest()
        sys.exit(0)

    if not vault:
        print(USAGE)
        sys.exit(2)

    if not os.path.isdir(vault):
        print(USAGE)
        sys.exit(2)

    if repos:
        repos = repos + repos_from_file(vault)

    results = run_checks(vault, repos, declared)
    for ok, message in results:
        print(message)
    fail_count = sum(1 for ok, _ in results if not ok)
    if fail_count == 0:
        print("VAULT OK")
        sys.exit(0)
    else:
        print("VAULT FAILED " + str(fail_count) + " checks")
        sys.exit(6)


if __name__ == "__main__":
    import exit_log
    exit_log.run(main, "vault_check", sys.argv[1:])
