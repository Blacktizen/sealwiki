#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""close_cmd.py - the closing pass: run the vault check, then say if the handoff is ready."""

import os
import re
import json
import datetime
import sys
import subprocess
import tempfile
import shutil

BIN = os.path.dirname(os.path.abspath(__file__))

USAGE_MSG = "usage: close_cmd.py [--vault DIR] [--repo DIR ...] | --notice | --autotest"

NOTICE = (
    "NAME      close_cmd.py - the closing pass: runs vault_check.py, counts the sealed journal entries and says if the handoff is ready.\n"
    "READS     --vault DIR (default: ./vault) and --repo DIR, repeatable (default: the folder holding the vault); the output of vault_check.py.\n"
    "WRITES    the check lines, then one closing line; when the handoff is ready, <first --repo>/.sealwiki/point.json {ts, entrees}. Exit 0 ready, 2 usage, 3 no vault, else the exit code of vault_check.py (6 when a check failed).\n"
    "EXAMPLE   python3 close_cmd.py --vault ~/projects/demo/vault --repo ~/projects/demo --repo ~/projects/other\n"
    "PITFALLS  2026-11-12 the closing pass was a list of commands to remember by heart; it is now one command that prints whether the handoff is ready.\n"
)

PASS_LOG = re.compile(r"^PASS LOG (\d+) entries chained$")


def git_env():
    """Return an environment holding no variable that starts with GIT_, for the git subprocesses."""
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def git_repo(directory, message="x"):
    """Create a minimal git repository and return the HEAD sha. The message keeps the sha distinct from another fixture repository made in the same second."""
    subprocess.run(["git", "init", "-q", directory], check=True, env=git_env())
    subprocess.run(
        ["git", "-C", directory, "-c", "user.name=t", "-c", "user.email=t@t",
         "commit", "-q", "--allow-empty", "-m", message],
        check=True, env=git_env()
    )
    return subprocess.run(
        ["git", "-C", directory, "rev-parse", "HEAD"],
        capture_output=True, text=True, env=git_env()
    ).stdout.strip()


def main(argv):
    """Parse arguments, run the vault check, print the closing line, return the exit code."""
    vault_dir = None
    repo_dirs = []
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
        elif arg == "--repo":
            i += 1
            if i >= len(argv):
                print(USAGE_MSG)
                return 2
            repo_dirs.append(argv[i])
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
    if not repo_dirs:
        repo_dirs = [os.path.dirname(os.path.abspath(vault_dir))]

    if not os.path.isdir(vault_dir):
        print("NO VAULT: " + vault_dir)
        return 3

    check_cmd = [sys.executable, "-I", os.path.join(BIN, "vault_check.py"), "--vault", vault_dir]
    for repo_dir in repo_dirs:
        check_cmd += ["--repo", repo_dir]
    result = subprocess.run(check_cmd, capture_output=True, text=True)
    sys.stdout.write(result.stdout)

    if result.returncode != 0:
        print("Closing not done: fix the FAIL lines above, then run python3 " + os.path.join(BIN, "close_cmd.py") + " again.")
        return result.returncode

    entries = 0
    for line in result.stdout.splitlines():
        match = PASS_LOG.match(line)
        if match:
            entries = int(match.group(1))
            break
    word = "decision" if entries == 1 else "decisions"
    print(str(entries) + " " + word + " sealed, handoff ready: python3 " + os.path.join(BIN, "resume_cmd.py"))
    try:
        point_dir = os.path.join(repo_dirs[0], ".sealwiki")
        os.makedirs(point_dir, exist_ok=True)
        point = {"ts": datetime.datetime.now().isoformat(timespec="seconds"), "entrees": entries}
        with open(os.path.join(point_dir, "point.json"), "w", encoding="utf-8") as handle:
            json.dump(point, handle, ensure_ascii=False)
    except OSError as exc:
        sys.stderr.write("could not write point.json: " + str(exc) + "\n")
    return 0


def _run_autotest():
    """Five proofs: close on a fresh vault, close without a vault, point.json, two --repo, usage."""
    tmp_dir = tempfile.mkdtemp()
    try:
        failures = 0

        # Proof 1: a vault made by vault_new.py closes with exit 0 and the sealed line.
        proj_dir = os.path.join(tmp_dir, "PROJ")
        vault_dir = os.path.join(proj_dir, "vault")
        new = subprocess.run(
            [sys.executable, "-I", os.path.join(BIN, "vault_new.py"),
             "--root", proj_dir, "--name", "demo"],
            capture_output=True, text=True
        )
        close = subprocess.run(
            [sys.executable, "-I", os.path.abspath(__file__), "--vault", vault_dir],
            capture_output=True, text=True
        )
        ok1 = (
            new.returncode == 0
            and close.returncode == 0
            and "VAULT OK" in close.stdout
            and "sealed" in close.stdout
            and "resume_cmd.py" in close.stdout
        )
        if not ok1:
            failures += 1
        print(("PASS" if ok1 else "FAIL") + " proof 1: close on a fresh vault: expected exit 0 + sealed, got exit "
              + str(close.returncode) + " and " + repr(close.stdout.splitlines()[-1] if close.stdout else ""))

        # Proof 2: a vault that does not exist is refused with exit 3.
        missing = subprocess.run(
            [sys.executable, "-I", os.path.abspath(__file__),
             "--vault", os.path.join(tmp_dir, "absent")],
            capture_output=True, text=True
        )
        ok2 = missing.returncode == 3 and "NO VAULT" in missing.stdout
        if not ok2:
            failures += 1
        print(("PASS" if ok2 else "FAIL") + " proof 2: close without a vault: expected exit 3 + NO VAULT, got exit "
              + str(missing.returncode))

        # Proof 3: the ready close left point.json with ts and the entry count; the refused close wrote none.
        point_path = os.path.join(proj_dir, ".sealwiki", "point.json")
        try:
            with open(point_path, "r", encoding="utf-8") as handle:
                point = json.load(handle)
        except (OSError, ValueError):
            point = {}
        ok3 = (bool(point.get("ts")) and isinstance(point.get("entrees"), int)
               and not os.path.exists(os.path.join(tmp_dir, ".sealwiki")))
        if not ok3:
            failures += 1
        print(("PASS" if ok3 else "FAIL") + " proof 3: point.json after a ready close: expected ts + entrees and none after a refusal, got "
              + repr(point))

        # Proof 4: two --repo go to vault_check.py in order; a hash held only by the second one passes,
        # and point.json lands in the first repository of the list.
        proj4_dir = os.path.join(tmp_dir, "PROJ4")
        vault4_dir = os.path.join(proj4_dir, "vault")
        subprocess.run(
            [sys.executable, "-I", os.path.join(BIN, "vault_new.py"),
             "--root", proj4_dir, "--name", "demo"],
            capture_output=True, text=True
        )
        repo4_one = os.path.join(tmp_dir, "repo4one")
        repo4_two = os.path.join(tmp_dir, "repo4two")
        os.makedirs(repo4_one)
        os.makedirs(repo4_two)
        git_repo(repo4_one, "first repository")
        sha4_two = git_repo(repo4_two, "second repository")
        with open(os.path.join(vault4_dir, "overview.md"), "a", encoding="utf-8") as handle:
            handle.write("Done in `" + sha4_two + "`.\n")

        close4 = subprocess.run(
            [sys.executable, "-I", os.path.abspath(__file__), "--vault", vault4_dir,
             "--repo", repo4_one, "--repo", repo4_two],
            capture_output=True, text=True, env=git_env()
        )
        # the same vault with the second repository left out: the hash is unknown, exit 6
        close4_only = subprocess.run(
            [sys.executable, "-I", os.path.abspath(__file__), "--vault", vault4_dir,
             "--repo", repo4_one],
            capture_output=True, text=True, env=git_env()
        )
        ok4 = (
            close4.returncode == 0
            and "PASS COMMITS 1 claims found, 0 set apart" in close4.stdout
            and "VAULT OK" in close4.stdout
            and close4_only.returncode == 6
            and "FAIL COMMITS unknown: " + sha4_two in close4_only.stdout
            and os.path.isfile(os.path.join(repo4_one, ".sealwiki", "point.json"))
            and not os.path.exists(os.path.join(repo4_two, ".sealwiki"))
        )
        if not ok4:
            failures += 1
        print(("PASS" if ok4 else "FAIL") + " proof 4: two --repo: expected exit 0 with PASS COMMITS and point.json in the first repo, exit 6 with the second repo left out, got exit "
              + str(close4.returncode) + " and exit " + str(close4_only.returncode)
              + " (point in first=" + str(os.path.isfile(os.path.join(repo4_one, ".sealwiki", "point.json")))
              + ", point in second=" + str(os.path.exists(os.path.join(repo4_two, ".sealwiki"))) + ")")

        # Proof 5: a bad option and a --repo without value are refused with exit 2.
        bad_option = subprocess.run(
            [sys.executable, "-I", os.path.abspath(__file__), "--nope"],
            capture_output=True, text=True
        )
        no_value = subprocess.run(
            [sys.executable, "-I", os.path.abspath(__file__), "--repo"],
            capture_output=True, text=True
        )
        ok5 = (
            bad_option.returncode == 2 and bad_option.stdout == USAGE_MSG + "\n"
            and no_value.returncode == 2 and no_value.stdout == USAGE_MSG + "\n"
        )
        if not ok5:
            failures += 1
        print(("PASS" if ok5 else "FAIL") + " proof 5: expected exit 2 with the usage line for a bad option and for --repo without value, got exit "
              + str(bad_option.returncode) + " and exit " + str(no_value.returncode))

        return 0 if failures == 0 else 1
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
