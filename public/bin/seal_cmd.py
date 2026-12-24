#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""seal_cmd.py - close --seal: seal a closing with a manifest; check verifies that manifest."""

import datetime
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import shutil

BIN = os.path.dirname(os.path.abspath(__file__))
if BIN not in sys.path:
    sys.path.insert(0, BIN)

import chain_rules
import close_check
import requests_record
import vault_locate

USAGE_MSG = "usage: seal_cmd.py seal [--project DIR] [--session ID] | verify [--project DIR] | --notice | --autotest"

NOTICE = (
    "NAME      seal_cmd.py - close --seal writes <project>/.sealwiki/manifest.json (log sha, entry count, sha of every raw file, sha of overview.md) and appends one sealed clôture entry naming that manifest; check compares each raw file with the manifest.\n"
    "READS     --project (default: current folder), vault/log.md, every file under vault/raw except .keep, <project>/.sealwiki/manifest.json.\n"
    "WRITES    <project>/.sealwiki/manifest.json and one clôture entry through journal_add.py, only when the closing check passes; a refusal writes nothing. Exit 0 sealed or already sealed, 2 usage, 6 closing not done, 7 raw modified since the seal, 8 manifest present but unreadable, 9 journal amputated since the seal.\n"
    "EXAMPLE   python3 sealwiki.py close --seal --project ~/projects/demo\n"
    "PITFALLS  2026-12-03 a sealed closing meant nothing if raw/ could still be edited afterwards; check now refuses on any raw file that no longer matches the manifest.\n"
    "PITFALLS  2026-12-09 (0.4.8 lot 21) a manifest that was present but unreadable, invalid JSON, or not an object was read as 'no manifest' and check said OK; it now fails with MANIFESTE ILLISIBLE (code 8).\n"
    "PITFALLS  2026-12-09 (0.4.8 lot 22) a manifest object without a raw key, or whose raw was not an object, was still read as 'no manifest'; it now fails with MANIFESTE ILLISIBLE (code 8).\n"
    "PITFALLS  2026-12-09 (0.4.8 lot 27) close --seal now appends one \"Demandes de la session\" entry per session holding new user requests (requests_record.py) before the manifest is computed; such an entry settles no gesture and no decision, and its fields are never Session or Renvoi.\n"
    "PITFALLS  2026-12-09 (0.4.8 lot 28) a failure inside requests_record.record never prevents the seal: the recording is attempted, an error is passed over.\n"
    "PITFALLS  2026-12-09 (0.4.8 lot 29) a journal whose END disappeared after a seal (rollback, old copy, sync) still passed every check: the manifest now records log_bytes, the byte length of the log it fingerprints, and check fails with JOURNAL AMPUTÉ (code 9) when the current log no longer starts with those bytes; an old manifest without log_bytes falls back to its entries count.\n"
    "PITFALLS  2026-12-10 (lot 40) close --seal refused --session and judged every session of the day: a gesture of ANOTHER session blocked the seal and no entry of the current session could settle it; close --seal now takes --session ID and judges exactly the same perimeter as close --check --session ID (same function, same result).\n"
)

TITLE = "clôture"
HEAD = re.compile(r"^## \[\d{4}-\d\d-\d\d \d\d:\d\d\] (.*)$")


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _vault_and_log(project):
    """Return (vault, log text) for project, or ("", None) when no log is found."""
    vault = vault_locate.resolve(project)[1]
    if not vault:
        return "", None
    path = os.path.join(vault, "log.md")
    if not os.path.isfile(path):
        return vault, None
    with open(path, "r", encoding="utf-8") as handle:
        return vault, handle.read()


def _manifest_path(project):
    return os.path.join(project, ".sealwiki", "manifest.json")


def _bodies(text):
    """A short print of each entry, date aside: sealed entries put back in another order are still there."""
    return [hashlib.sha256(chain_rules.plain(e["body"]).encode("utf-8")).hexdigest()[:12] for e in chain_rules.entries(text)]


def _all_there(stored, data):
    """True when every sealed entry is in the log, wherever it stands (2026-12-24, 0.5.9)."""
    from collections import Counter
    bodies = stored.get("bodies")
    return isinstance(bodies, list) and bool(bodies) and not Counter(bodies) - Counter(_bodies(data.decode("utf-8", "replace")))


def _raw_sha_map(raw_dir):
    """Return dict relative path -> sha256 hex for every file under raw_dir except .keep."""
    raw = {}
    if os.path.isdir(raw_dir):
        for dirpath, _dirnames, filenames in os.walk(raw_dir):
            for name in filenames:
                if name == ".keep":
                    continue
                full = os.path.join(dirpath, name)
                rel = os.path.relpath(full, raw_dir).replace(os.sep, "/")
                with open(full, "rb") as handle:
                    raw[rel] = _sha(handle.read())
    return raw


def manifest(project):
    """Return the manifest dict of project."""
    project = os.path.abspath(project)
    vault, text = _vault_and_log(project)
    text = text or ""
    _ok, n, _bad, _reason = chain_rules.verify(text)
    log_data = text.encode("utf-8")
    man = {
        "format_version": 1,
        "ts": datetime.datetime.now().isoformat(timespec="seconds"),
        "log_sha256": _sha(log_data),
        # 2026-12-09 (0.4.8 lot 29): the byte length of the log whose sha is recorded - the
        # verify side can tell a log that merely grew from a log whose end was cut away.
        "log_bytes": len(log_data),
        "entries": n,
        "bodies": _bodies(text),
        "raw": _raw_sha_map(os.path.join(vault, "raw")),
    }
    # 2026-12-04: the seal also records the sha256 of overview.md, so the strict check
    # can tell whether the overview moved since the last seal.
    overview_path = os.path.join(vault, "overview.md") if vault else ""
    if overview_path and os.path.isfile(overview_path):
        with open(overview_path, "rb") as handle:
            man["overview_sha256"] = _sha(handle.read())
    return man


def _last_entry_manifest(project):
    """Return the Manifeste field of the last journal entry when its title starts with
    the closing title (clôture, clôture scellée, closing), else None."""
    _vault, text = _vault_and_log(project)
    if text is None:
        return None
    ents = chain_rules.entries(text)
    if not ents:
        return None
    lines = ents[-1]["body"].split("\n")
    m = HEAD.match(lines[0])
    if not m or not m.group(1).startswith((TITLE, "closing")):
        return None
    for line in lines[1:]:
        if line.startswith("Manifeste: "):
            return line[len("Manifeste: "):].strip()
    return None


def _last_seal_partial(project):
    """True when the last journal entry is a seal that judged one session only."""
    import close_scope
    _vault, text = _vault_and_log(project)
    ents = chain_rules.entries(text or "")
    return bool(ents) and any(l.startswith(close_scope.PARTIAL_PREFIX) for l in ents[-1]["body"].split("\n")[1:])


def seal(project, session=None):
    """Seal the closing of project with a manifest. Return (code, lines).
    2026-12-10 (lot 40): with a session, seal judges exactly the same perimeter as
    close --check --session (close_scope.strict_check(project, session))."""
    project = os.path.abspath(project)
    import close_scope
    code, lignes = close_scope.strict_check(project, session)  # same full check as close --check (2026-12-03)
    if code != 0:
        return (6, lignes + ["SCEAU REFUSÉ : clôture non faite"])
    said = [l for l in lignes if l.startswith(close_scope.OTHER_WINDOW)]
    if said:  # the seal of this window alone: what the other one still owes stays asked for
        session = close_scope.window_asking(project)
    said += [l for l in lignes if l.startswith("À VÉRIFIER")]
    # 2026-12-09 (0.4.8 lot 27) : every user request of the project's sessions reaches the
    # journal before the manifest is computed, so the seal counts those entries too.
    try:
        requests_record.FAILED.clear()
        requests_record.record(project)
    except Exception:
        requests_record.FAILED.add("?")  # 2026-12-09 (0.4.8 lot 28): a request-recording error never prevents the seal
    if requests_record.FAILED:  # ... but it is said (2026-12-24)
        said.append("DEMANDES NON ENREGISTRÉES : elles restent dans le journal de session et seront reprises")
    path = _manifest_path(project)
    man = manifest(project)
    if os.path.isfile(path):
        with open(path, "rb") as handle:
            data = handle.read()
        try:
            stored = json.loads(data.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            stored = None
        if (isinstance(stored, dict) and stored.get("raw") == man["raw"]
                and stored.get("overview_sha256") == man.get("overview_sha256")
                and _last_entry_manifest(project) == _sha(data)
                and (session is not None or not _last_seal_partial(project))):
            return (0, said + ["DÉJÀ SCELLÉ"])
    text = json.dumps(man, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    vault = vault_locate.resolve(project)[1]
    proc = subprocess.run(
        [sys.executable, "-I", os.path.join(BIN, "journal_add.py"),
         "--vault", vault, "--title", TITLE,
         "--field", "Décision=clôture scellée",
         "--field", "Manifeste=" + _sha(text.encode("utf-8"))]
        + (["--field", close_scope.PARTIAL_PREFIX[:-1] + "=" + session] if session else []),
        capture_output=True, text=True)
    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout).strip()
        return (6, ["SCEAU REFUSÉ : entrée refusée par journal_add : " + msg])
    return (0, said + ["SCEAU POSÉ : " + str(man["entries"]) + " entrées, "
                + str(len(man["raw"])) + " fichiers raw"])


def _kept_in_git(vault, size, sha):
    """True when the session only changed branch: the log is the one committed on the current branch (or that one with
    entries added), and a commit of another branch still holds the sealed log. A log cut on its own branch no longer
    starts with what HEAD holds: it is reported."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        head = subprocess.run(["git", "-C", vault, "show", "HEAD:./log.md"], capture_output=True, env=env, timeout=10)
        with open(os.path.join(vault, "log.md"), "rb") as handle:
            now = handle.read()
        if head.returncode != 0 or not head.stdout or not now.startswith(head.stdout):
            return False
        found = subprocess.run(["git", "-C", vault, "log", "--branches", "--remotes", "--tags", "-n", "60", "--format=%H", "--", "log.md"],
                               capture_output=True, text=True, env=env, timeout=10)
        for commit in found.stdout.split():
            data = subprocess.run(["git", "-C", vault, "show", commit + ":./log.md"], capture_output=True, env=env, timeout=10).stdout
            if len(data) >= size and _sha(data[:size]) == sha:
                return True
    except (OSError, subprocess.SubprocessError):
        pass
    return False


def _raw_kept_in_git(vault, rel, sha):
    """True when a raw file differs from the seal only because another branch is checked out: the disk holds what HEAD
    holds (or neither has it), and a commit that is NOT in HEAD's history holds the sealed file."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    path = "./raw/" + rel

    def git(*args):
        return subprocess.run(["git", "-C", vault] + list(args), capture_output=True, env=env, timeout=10)

    try:
        head, full = git("show", "HEAD:" + path), os.path.join(vault, "raw", rel)
        now = None
        if os.path.isfile(full):
            with open(full, "rb") as handle:
                now = handle.read()
        if now != (head.stdout if head.returncode == 0 else None):
            return False
        found = git("log", "--branches", "--remotes", "--tags", "-n", "60", "--format=%H", "--not", "HEAD", "--", path)
        return any(_sha(git("show", c + ":" + path).stdout) == sha for c in found.stdout.decode().split())
    except (OSError, subprocess.SubprocessError):
        return False


def find_lost(project):
    """What was sealed and is not on disk any more, looked for in the whole git history, deleted branches and stashes
    included (2026-12-24, 0.5.9). Return (log text or None, {raw file: bytes}, [raw files not found]), or None when
    nothing sealed is missing."""
    vault = vault_locate.resolve(project)[1]
    try:
        with open(_manifest_path(project), "r", encoding="utf-8") as handle:
            stored = json.load(handle)
        size, sha, raw = stored.get("log_bytes"), stored.get("log_sha256"), stored.get("raw") or {}
        with open(os.path.join(vault, "log.md"), "rb") as handle:
            now = handle.read()
    except (OSError, ValueError, AttributeError):
        return None
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}

    def versions(path):
        found = subprocess.run(["git", "-C", vault, "log", "--all", "--reflog", "-n", "300", "--format=%H", "--", path],
                               capture_output=True, text=True, env=env, timeout=30)
        for commit in found.stdout.split():
            yield subprocess.run(["git", "-C", vault, "show", commit + ":./" + path], capture_output=True, env=env, timeout=10).stdout

    cut = isinstance(size, int) and _sha(now[:size]) != sha and not _all_there(stored, now)
    def sealed(rel):
        try:
            with open(os.path.join(vault, "raw", rel), "rb") as handle:
                return _sha(handle.read()) == raw[rel]
        except OSError:
            return False

    gone = [rel for rel in raw if not sealed(rel) and not _raw_kept_in_git(vault, rel, raw[rel])]
    if not cut and not gone:
        return None
    text, files = None, {}
    try:
        if cut:
            text = next((d.decode("utf-8") for d in versions("log.md") if len(d) >= size and _sha(d[:size]) == sha), None)
        for rel in gone:
            data = next((d for d in versions("raw/" + rel) if _sha(d) == raw[rel]), None)
            if data is not None:
                files[rel] = data
    except (OSError, UnicodeDecodeError, subprocess.SubprocessError):
        pass
    return text, files, [rel for rel in gone if rel not in files]


def reseal_manifest(project, entries_before):
    """After a repair, the manifest follows the re-chained log, unless entries sealed before are missing from it."""
    path = _manifest_path(project)
    vault = vault_locate.resolve(project)[1]
    try:
        with open(path, "r", encoding="utf-8") as handle:
            stored = json.load(handle)
        with open(os.path.join(vault, "log.md"), "rb") as handle:
            data = handle.read()
        if entries_before < (stored.get("entries") or 0):
            return
        stored.update(log_sha256=_sha(data), log_bytes=len(data), entries=entries_before, bodies=_bodies(data.decode("utf-8")))
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(stored, handle, ensure_ascii=False, indent=2)
    except (OSError, ValueError, AttributeError):
        return


def unsaved_worktrees(project):
    """One line per other worktree of the same repository whose memory holds notes git does not have yet: removing that
    worktree would lose them (2026-12-24, 0.5.9)."""
    root, _vault = vault_locate.resolve(os.path.abspath(project))
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    run = lambda *args: subprocess.run(["git"] + list(args), capture_output=True, text=True, env=env, timeout=10).stdout
    out = []
    try:
        for line in run("-C", root, "worktree", "list", "--porcelain").splitlines() if root else ():
            tree = line[len("worktree "):] if line.startswith("worktree ") else ""
            if not tree or os.path.realpath(tree) == os.path.realpath(root) or not os.path.isfile(os.path.join(tree, "vault", "log.md")):
                continue
            if run("-C", tree, "status", "--porcelain", "--", "vault").strip():
                out.append("MÉMOIRE NON COMMITÉE : " + tree + " (worktree) -> close --seal --commit --project " + shlex.quote(tree))
    except (OSError, subprocess.SubprocessError):
        pass
    return out


def commit_memory(project):
    """After the seal, commit the memory folder and nothing else (2026-12-24, 0.5.9). One line of report, never an
    error: the seal is already set. Only when the memory lives inside the project's own git repository; what the
    user staged elsewhere stays staged."""
    root, vault = vault_locate.resolve(os.path.abspath(project))
    import personal
    if not root or not vault:
        return []
    if personal.is_personal(vault):
        return ["Mémoire personnelle : jamais mise dans git"]
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") or k.startswith(("GIT_AUTHOR", "GIT_COMMITTER"))}

    def git(*args):
        return subprocess.run(["git", "-C", root] + list(args), capture_output=True, text=True, env=env, timeout=60)

    try:
        top = git("rev-parse", "--show-toplevel")
        real = os.path.realpath(vault)
        over = os.path.realpath(top.stdout.strip()) if top.returncode == 0 else ""
        # a project in a sub-folder of a repository is committed there, except in a repository of the whole home folder
        if not over or over == os.path.realpath(os.path.expanduser("~")) or not real.startswith(os.path.realpath(root) + os.sep):
            return ["MÉMOIRE NON COMMITÉE : elle n'est pas dans un dépôt git du projet ; elle est bien enregistrée sur le disque"]
        if git("check-ignore", "-q", "--", real).returncode == 0:
            return ["MÉMOIRE NON COMMITÉE : git l'ignore (.gitignore) ; elle est bien enregistrée sur le disque"]
        for state in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "rebase-merge", "rebase-apply"):  # REBASE_HEAD outlives the rebase
            if os.path.exists(os.path.join(root, git("rev-parse", "--git-path", state).stdout.strip())):
                return ["MÉMOIRE NON COMMITÉE : une fusion (git merge, rebase) est en cours ; elle est bien enregistrée sur le disque"]
        if git("symbolic-ref", "-q", "HEAD").returncode != 0:
            return ["MÉMOIRE NON COMMITÉE : git n'est sur aucune branche (HEAD détachée) ; elle est bien enregistrée sur le disque"]
        staged = git("diff", "--cached", "--quiet", "--", real).returncode != 0
        done = git("add", "--", real)
        if done.returncode == 0 and git("diff", "--cached", "--quiet", "--", real).returncode == 0:
            return []
        if done.returncode == 0:
            done = git("commit", "-q", "-m", "Project memory: session closed", "--", real)
        if done.returncode == 0:
            return ["MÉMOIRE COMMITÉE"]
        if not staged:  # never left for the user's next commit
            git("reset", "-q", "--", real)
        return ["MÉMOIRE NON COMMITÉE : " + " ".join((done.stderr or done.stdout).split())[:200]]
    except (OSError, subprocess.SubprocessError) as error:
        return ["MÉMOIRE NON COMMITÉE : " + str(error)[:200]]


def verify_manifest(project):
    """Compare each raw file listed in the manifest with its recorded sha, then the journal.
    Return (code, lines).
    2026-12-09 (0.4.8 lot 21): a manifest that is present but unreadable, invalid JSON, or not an
    object fails the check (code 8, MANIFESTE ILLISIBLE). 2026-12-09 (0.4.8 lot 22): so does one
    that holds no raw object. An absent manifest stays (0, []).
    2026-12-09 (0.4.8 lot 29): the journal is checked after the raw files. With log_bytes in the
    manifest, the current log must hold at least that many bytes and its first log_bytes bytes must
    hash to log_sha256; an old manifest without log_bytes falls back to its entries count (the
    current log must hold at least that many entries). A log that GREW since the seal is normal.
    A log that no longer holds what was sealed fails with code 9."""
    project = os.path.abspath(project)
    path = _manifest_path(project)
    if not os.path.isfile(path):
        return (0, [])
    try:
        with open(path, "r", encoding="utf-8") as handle:
            stored = json.load(handle)
    except (OSError, ValueError, UnicodeDecodeError):
        # 2026-12-09 (0.4.8 lot 21): a manifest that is THERE and cannot be read is not "no
        # manifest" — the seal it announces cannot be verified, so the check fails (code 8).
        return (8, ["MANIFESTE ILLISIBLE : " + path])
    if not isinstance(stored, dict):
        return (8, ["MANIFESTE ILLISIBLE : " + path])
    raw = stored.get("raw")
    if not isinstance(raw, dict):
        # 2026-12-09 (0.4.8 lot 22): a manifest that is there but holds no raw object is not "no
        # manifest" either -- the seal it announces cannot be verified, so the check fails (code 8).
        return (8, ["MANIFESTE ILLISIBLE : " + path])
    vault = vault_locate.resolve(project)[1]
    lignes = []
    for rel in sorted(raw):
        full = os.path.join(vault, "raw", rel) if vault else ""
        same = False
        if full and os.path.isfile(full):
            with open(full, "rb") as handle:
                same = _sha(handle.read()) == raw[rel]
        if not same and not (vault and _raw_kept_in_git(vault, rel, raw[rel])):
            lignes.append("CHECK ROUGE : raw modifié : " + rel)
    if lignes:
        return (7, lignes + ["Pour corriger sans perdre une seule entrée : sealwiki.py repair --project " + shlex.quote(project)])
    # 2026-12-09 (0.4.8 lot 29): the END of the journal gone since the seal is seen. The manifest
    # records log_bytes, the byte length of the log whose sha it records: a log that merely grew
    # (entries added at the end) stays normal; a log whose tail was cut away no longer starts with
    # those bytes and fails with code 9. An old manifest without log_bytes falls back to its
    # entries count: the current log must hold at least that many entries.
    log_text = ""
    if vault:
        log_path = os.path.join(vault, "log.md")
        if os.path.isfile(log_path):
            with open(log_path, "r", encoding="utf-8") as handle:
                log_text = handle.read()
    sealed_bytes = stored.get("log_bytes")
    sealed_entries = stored.get("entries")
    _ok, n_now, _bad, _reason = chain_rules.verify(log_text)
    amputated = False
    if isinstance(sealed_bytes, int):
        data = log_text.encode("utf-8")
        if (len(data) < sealed_bytes or _sha(data[:sealed_bytes]) != stored.get("log_sha256")) and not _all_there(stored, data):
            amputated = True
    elif isinstance(sealed_entries, int) and n_now < sealed_entries:
        amputated = True
    if amputated and isinstance(sealed_bytes, int) and _kept_in_git(vault, sealed_bytes, stored.get("log_sha256")):
        amputated = False  # 2026-12-24 (0.5.9): another branch holds the sealed log, nothing is lost
    if amputated:
        return (9, ["JOURNAL AMPUT\u00c9 : le journal ne contient plus ce qui a \u00e9t\u00e9 "
                    "scell\u00e9 (" + str(sealed_entries) + " entr\u00e9es scell\u00e9es, "
                    + str(n_now) + " aujourd'hui) \u2014 "
                    + "pour corriger sans perdre une seule entr\u00e9e : sealwiki.py repair --project " + shlex.quote(project)])
    return (0, [])


def _run_autotest():
    """Five proofs, each run as a real subprocess with its real exit code, inside a temporary folder."""
    tmp = tempfile.mkdtemp()
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["SEALWIKI_HOME"] = os.path.join(tmp, "home")
    env["SEALWIKI_SESSIONS"] = os.path.join(tmp, "sessions")
    env["PYTHONPYCACHEPREFIX"] = os.path.join(tmp, "pycache")
    me = os.path.abspath(__file__)
    sealwiki = os.path.join(BIN, "sealwiki.py")
    failures = 0

    def run(script, args):
        return subprocess.run([sys.executable, "-I", script] + args, capture_output=True, text=True,
                              env=env, cwd=tmp)

    def report(index, ok, expected, got):
        nonlocal failures
        if not ok:
            failures += 1
        print(("PASS" if ok else "FAIL") + " epreuve " + str(index) + " : attendu " + expected
              + ", obtenu " + got)

    def read_bytes(path):
        try:
            with open(path, "rb") as handle:
                return handle.read()
        except OSError:
            return None

    try:
        import vault_new

        proj = os.path.join(tmp, "PROJ")
        vault_new.create(proj, "demo", "2026-12-03")
        vault = os.path.join(proj, "vault")
        with open(os.path.join(vault, "raw", "a.txt"), "w", encoding="utf-8") as handle:
            handle.write("source\n")
        with open(os.path.join(vault, "sources.md"), "a", encoding="utf-8") as handle:
            handle.write("- raw/a.txt\n")  # a raw file must be cited: the seal runs vault_check since 2026-12-03
        log_path = os.path.join(vault, "log.md")
        manifest_path = os.path.join(proj, ".sealwiki", "manifest.json")

        # 1: seal on a fresh vault with the raw fixture: code 0, manifest.json holding raw a.txt,
        #    last journal entry titled clôture with Manifeste = sha256 of the manifest file.
        r = run(me, ["seal", "--project", proj])
        data = read_bytes(manifest_path)
        stored = None
        try:
            stored = json.loads(data.decode("utf-8"))
        except (AttributeError, ValueError, UnicodeDecodeError):
            pass
        sha_file = _sha(data) if data is not None else ""
        log_text = (read_bytes(log_path) or b"").decode("utf-8")
        ents = chain_rules.entries(log_text)
        last = ents[-1]["body"] if ents else ""
        ok1 = (r.returncode == 0 and isinstance(stored, dict)
               and stored.get("raw", {}).get("a.txt") == _sha(b"source\n")
               and "clôture" in last and "Manifeste: " + sha_file in last)
        report(1, ok1, "code 0, manifest.json avec raw a.txt, derniere entree cloture avec Manifeste=sha du fichier",
               "code " + str(r.returncode)
               + " raw=" + repr(stored.get("raw") if isinstance(stored, dict) else None)
               + " Manifeste=" + str("Manifeste: " + sha_file in last))

        # 2: a second seal: code 0, DÉJÀ SCELLÉ, log.md unchanged byte for byte.
        before2 = read_bytes(log_path)
        r = run(me, ["seal", "--project", proj])
        after2 = read_bytes(log_path)
        ok2 = r.returncode == 0 and "DÉJÀ SCELLÉ" in r.stdout and before2 == after2
        report(2, ok2, "code 0, DÉJÀ SCELLÉ, log.md inchangé octet pour octet",
               "code " + str(r.returncode) + " stdout=" + repr(r.stdout)
               + " inchangé=" + str(before2 == after2))

        # 3: a.txt modified: verify_manifest returns code 7 with the rouge line.
        with open(os.path.join(vault, "raw", "a.txt"), "w", encoding="utf-8") as handle:
            handle.write("modifié\n")
        r = run(me, ["verify", "--project", proj])
        ok3 = r.returncode == 7 and "CHECK ROUGE : raw modifié : a.txt" in r.stdout
        report(3, ok3, "code 7 avec CHECK ROUGE : raw modifié : a.txt",
               "code " + str(r.returncode) + " stdout=" + repr(r.stdout))

        # 4: with the manque fixture: seal returns 6, log.md unchanged.
        ts4 = (datetime.datetime.now() + datetime.timedelta(minutes=5)).isoformat()
        with open(os.path.join(proj, ".sealwiki", "manques.jsonl"), "w", encoding="utf-8") as handle:
            handle.write(json.dumps({"ts": ts4, "session": "s9", "geste": "git commit -m x"}) + "\n")
        before4 = read_bytes(log_path)
        r = run(me, ["seal", "--project", proj])
        after4 = read_bytes(log_path)
        ok4 = (r.returncode == 6 and before4 == after4
               and "SCEAU REFUSÉ : clôture non faite" in r.stdout)
        report(4, ok4, "code 6 avec SCEAU REFUSÉ, log.md inchangé octet pour octet",
               "code " + str(r.returncode) + " stdout=" + repr(r.stdout)
               + " inchangé=" + str(before4 == after4))

        # 5: sealwiki.py close --seal --project run as a subprocess: code 0.
        proj5 = os.path.join(tmp, "PROJ5")
        vault_new.create(proj5, "cinq", "2026-12-03")
        with open(os.path.join(proj5, "vault", "raw", "a.txt"), "w", encoding="utf-8") as handle:
            handle.write("source\n")
        with open(os.path.join(proj5, "vault", "sources.md"), "a", encoding="utf-8") as handle:
            handle.write("- raw/a.txt\n")
        r = run(sealwiki, ["close", "--seal", "--project", proj5])
        ok5 = r.returncode == 0 and "SCEAU POSÉ" in r.stdout
        report(5, ok5, "sealwiki.py close --seal --project : code 0",
               "code " + str(r.returncode) + " stdout=" + repr(r.stdout))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0 if failures == 0 else 1


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if argv == ["--notice"]:
        print(NOTICE)
        return 0
    if argv == ["--autotest"]:
        return _run_autotest()
    if not argv or argv[0] not in ("seal", "verify"):
        sys.stderr.write(USAGE_MSG + "\n")
        return 2
    cmd = argv[0]
    rest = argv[1:]
    project = os.path.abspath(os.getcwd())
    session = None
    i = 0
    while i < len(rest):
        if rest[i] == "--project" and i + 1 < len(rest):
            project = os.path.abspath(rest[i + 1])
            i += 2
        elif rest[i] == "--session" and i + 1 < len(rest):
            session = rest[i + 1]
            i += 2
        else:
            sys.stderr.write(USAGE_MSG + "\n")
            return 2
    if cmd == "verify" and session is not None:
        sys.stderr.write(USAGE_MSG + "\n")  # verify has no session: it checks the whole manifest
        return 2
    if cmd == "seal":
        code, lines = seal(project, session)
    else:
        code, lines = verify_manifest(project)
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    sys.exit(main())
