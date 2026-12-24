"""
NAME
    snap_writes - Ce qu'un appel Bash a vraiment change, vu par deux instantanes du projet.

READS
    vault_locate.resolve
    git status --porcelain -uall -z, lance dans la racine du projet
    git ls-files -o -i --exclude-standard -- :(glob)* config/ : les fichiers ignores de la racine
      (profondeur 1) et de config/ seulement
    git for-each-ref refs/heads refs/tags + git rev-parse HEAD : l'etat des refs du meme instantane

WRITES
    <racine du projet>/.sealwiki/instantanes/<tool_use_id>.json : l'instantane d'avant (fichiers et
    refs), efface a la fin de l'appel, ou a la fin du tour quand l'appel n'a jamais rendu (drop_unreturned)
    <sessions>/instantanes-index/<tool_use_id>.txt : le dossier ou l'appel a commence, ecrit par take,
    lu puis efface par finish_full, efface par drop_unreturned quand l'appel n'a jamais rendu

PITFALLS
    2026-12-08 0.4.2 lot 3 : terminal_writes lit la commande, pas ses effets. "python3 scripts/upd.py"
      et "find . -name '*.tmp' -delete" ne nommaient aucun fichier. Deux instantanes encadrent l'appel :
      ce qui a change entre les deux est une ecriture.
    2026-12-08 un commit fait pendant l'appel vide le status : un fichier sorti du status sans etre
      supprime du disque n'est pas une ecriture (son contenu est inchange).
    2026-12-08 0.4.2 lot 4 : finish rendait [] aussi bien pour "pas d'instantane" que pour "aucun
      changement" ; finish_framed rend (chemins, encadre) pour que l'appel qui n'a rien change se
      distingue de l'appel jamais encadre.
    2026-12-08 lot 9 : l'appel refuse au PreToolUse n'a jamais de second instantane ; son premier
      restait sur le disque un jour entier (_prune ne voit qu'un fichier ancien). drop_unreturned
      le retire a la fin du tour, pour les appels de cette session qui n'ont jamais rendu.
    2026-12-08 lot 11 : un commit, un merge ou un tag fait PAR UN SCRIPT (bash ci.sh) ne parait
      dans aucune commande et vide le status sans changer un octet : les fichiers ne le voyaient
      pas. Le meme instantane lit aussi HEAD et les refs (for-each-ref refs/heads refs/tags) :
      une ref de branche ou HEAD qui tient un autre commit, ou un tag apparu, est un geste.
    2026-12-08 lot 12 : SEALWIKI_SNAP_LIMIT (secondes) deplace la date limite de l'instantane ; 0 = le
      delai est deja depasse, aucun instantane n'est pris. L'appel jamais encadre se nomme par sa
      commande dans r1_rules (jamais un silence).
    2026-12-08 lot 15 : un fichier ignore par .gitignore ne parait dans aucun status ; un script qui
      ecrit .env a la racine ou config/app.toml ne changeait rien aux yeux de l'instantane. Le meme
      instantane ajoute desormais les ignores de la racine (profondeur 1) et de config/ seulement
      (git ls-files -o -i --exclude-standard -- :(glob)* config/, le meme sha256) : .env et
      config/app.toml sont vus ; build/x.o et node_modules/ restent hors du listing. Le reste ignore
      (build/, *.pyc au fond de l'arbre) reste invisible ici.
    2026-12-09 0.4.8 lot 28 : une commande qui commence dans un projet et cd dans un autre rend son
      tool_after avec l'autre dossier ; l'instantane d'avant etait cherche dans le mauvais projet,
      l'appel passait pour jamais encadre et une commande en lecture seule devenait un geste opaque
      (55 des 80 refus mesures le 09/12). take ecrit aussi l'index du dossier de depart sous
      <sessions>/instantanes-index/ ; finish_full le lit puis l'efface et retrouve l'instantane ;
      sans index, le cwd du payload gagne comme avant.
    Une ref creee sur un commit qui existait deja (git branch x main) ne deplace rien : pas un geste.
"""

import os
import re
import sys
import json
import glob
import time
import hashlib
import subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

DELAY = 5.0  # seconds: past it there is no snapshot at all, and the tool is never blocked
ABSENT = "absent"  # the value of a file the status lists but the disk no longer holds
STATUS = b" MARCUTD!?~TV"  # porcelain status letters (space = unchanged in that column)
KEEP = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-_"
IN_FLIGHT = 900  # seconds: a call can run for 10 minutes, and outlive the turn when a sub-agent made it
STALE = 24 * 3600  # a snapshot left by a call that never came back is dropped after a day
SNAP_DIR = os.path.join(".sealwiki", "instantanes")
INDEX_DIR = "instantanes-index"  # under sessions_root(): call id -> the folder the call started in


class _TooLate(Exception):
    pass


def _limit():
    """The instantane deadline. SEALWIKI_SNAP_LIMIT (seconds) moves DELAY; 0 means the delay is
    already over, so no snapshot is taken at all (2026-12-08, lot 12). A value that cannot be
    read as a number keeps DELAY."""
    delay = DELAY
    try:
        delay = float(os.environ.get("SEALWIKI_SNAP_LIMIT", ""))
    except (TypeError, ValueError):
        pass
    return time.monotonic() + delay


def _project(cwd):
    """(root, vault) of the project cwd belongs to; ("", "") outside a project that has a vault."""
    try:
        import vault_locate
        root, vault = vault_locate.resolve(cwd or os.getcwd())
    except Exception:
        return ("", "")
    if not root or not vault:
        return ("", "")
    return (root, vault)


def _listed(raw):
    """Relative paths listed by `git status --porcelain -uall -z`, in order.
    A rename or a copy emits a second record without a status prefix: it is skipped."""
    rels = []
    skip = False
    for record in raw.split(b"\0"):
        if not record:
            continue
        if skip:
            skip = False
            continue
        if len(record) < 4 or record[2:3] != b" ":
            continue
        status = record[:2]
        if any(byte not in STATUS for byte in status):
            continue
        try:
            rel = record[3:].decode("utf-8")
        except UnicodeDecodeError:
            continue
        if status[:1] in (b"R", b"C"):
            skip = True
        rels.append(rel)
    return rels


def _ignored(root, limit):
    """Relative paths of the git-ignored untracked files the instantane must see (2026-12-08, lot 15):
    the root at depth 1 and config/ only. git ls-files -o -i --exclude-standard lists every ignored
    file; the pathspecs :(glob)* (never across a /) and config/ keep the rest of the tree out of the
    listing. None when git fails or the delay is over: the whole instantane is then missing, as for
    the status listing."""
    if limit - time.monotonic() <= 0:
        return None
    try:
        proc = subprocess.run(
            ["git", "-C", root, "ls-files", "-o", "-i", "--exclude-standard", "-z",
             "--", ":(glob)*", "config/"],
            capture_output=True, timeout=min(4.0, limit - time.monotonic()),
            env=dict(os.environ, GIT_OPTIONAL_LOCKS="0", LC_ALL="C"))
        if proc.returncode != 0:
            return None
        rels = []
        for record in proc.stdout.split(b"\0"):
            if not record:
                continue
            try:
                rel = record.decode("utf-8")
            except UnicodeDecodeError:
                continue
            if "/" not in rel or rel.startswith("config/"):
                rels.append(rel)
        return rels
    except Exception:
        return None


def _sha(path, limit):
    """sha256 of the file bytes, or ABSENT when the disk does not hold it."""
    try:
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            while True:
                if time.monotonic() > limit:
                    raise _TooLate()
                chunk = handle.read(1 << 20)
                if not chunk:
                    break
                digest.update(chunk)
        return digest.hexdigest()
    except _TooLate:
        raise
    except OSError:
        return ABSENT


SKIP = {".git", ".sealwiki", "node_modules", "__pycache__", ".venv", "venv", "Library", ".cache"}
MOST = 20000  # files: past it, no snapshot


def _in_git(root):
    here = os.path.abspath(root)
    while True:
        if os.path.exists(os.path.join(here, ".git")):
            return True
        parent = os.path.dirname(here)
        if parent == here:
            return False
        here = parent


def _walk(root, limit):
    """Without git (2026-12-24, 0.5.9): every file with its size and time, so a file made or deleted by a script is
    seen. None past the delay or MOST files."""
    out = {}
    for folder, names, files in os.walk(root):
        names[:] = [n for n in names if n not in SKIP]
        if time.monotonic() > limit or len(out) > MOST:
            return None
        for name in files:
            path = os.path.join(folder, name)
            try:
                info = os.lstat(path)
            except OSError:
                continue
            out[os.path.relpath(path, root)] = "%d:%d" % (info.st_size, info.st_mtime_ns)
    return out


def snapshot(root, limit=None):
    """{relative path: sha256 or ABSENT} for every file the status lists in root, plus the ignored
    files of the root (depth 1) and of config/ (2026-12-08, lot 15).
    None when git fails (no git project), or when the delay is over: no snapshot, never a block."""
    if limit is None:
        limit = _limit()
    remaining = limit - time.monotonic()
    if remaining <= 0:
        return None
    try:
        proc = subprocess.run(
            ["git", "-C", root, "status", "--porcelain", "-uall", "-z"],
            capture_output=True, timeout=min(4.0, remaining),
            env=dict(os.environ, GIT_OPTIONAL_LOCKS="0", LC_ALL="C"))
        if proc.returncode != 0:
            return _walk(root, limit) if not _in_git(root) else None
        files = _listed(proc.stdout)
        ignored = _ignored(root, limit)
        if ignored is None:
            return None
        result = {}
        for rel in files + ignored:
            result[rel] = _sha(os.path.join(root, rel), limit)
        return result
    except Exception:
        return None


HEAD_REF = "HEAD"  # the checked-out commit, apart from the branch refs
BRANCHES = "refs/heads/"
TAGS = "refs/tags/"


def refs_state(root, limit=None):
    """{refname: sha} for refs/heads and refs/tags, plus HEAD.
    None when git fails or the delay is over: no ref reading, never a block."""
    if limit is None:
        limit = _limit()
    if limit - time.monotonic() <= 0:
        return None
    try:
        proc = subprocess.run(
            ["git", "-C", root, "for-each-ref", "--format=%(refname) %(objectname)",
             "refs/heads", "refs/tags"],
            capture_output=True, timeout=min(2.0, limit - time.monotonic()),
            env=dict(os.environ, GIT_OPTIONAL_LOCKS="0", LC_ALL="C"))
        if proc.returncode != 0:
            return None
        state = {}
        for line in proc.stdout.decode("utf-8", "replace").splitlines():
            name, _, sha = line.partition(" ")
            name, sha = name.strip(), sha.strip()
            if name and sha:
                state[name] = sha
        if limit - time.monotonic() > 0:
            head = subprocess.run(
                ["git", "-C", root, "rev-parse", HEAD_REF],
                capture_output=True, timeout=min(2.0, limit - time.monotonic()),
                env=dict(os.environ, GIT_OPTIONAL_LOCKS="0", LC_ALL="C"))
            if head.returncode == 0 and head.stdout.strip():
                state[HEAD_REF] = head.stdout.decode("ascii", "replace").strip()
        return state
    except Exception:
        return None


def _subject(root, sha, limit):
    """The first line of a commit message, spaces folded, 60 characters at most. "" when unreadable."""
    try:
        if limit - time.monotonic() <= 0:
            return ""
        proc = subprocess.run(
            ["git", "-C", root, "log", "-1", "--format=%s", sha],
            capture_output=True, timeout=min(2.0, limit - time.monotonic()),
            env=dict(os.environ, GIT_OPTIONAL_LOCKS="0", LC_ALL="C"))
        if proc.returncode != 0:
            return ""
        return " ".join(proc.stdout.decode("utf-8", "replace").split())[:60]
    except Exception:
        return ""


def ref_gestures(before, after, root, limit=None):
    """What the refs did between two snapshots, as gestures to name (2026-12-08, lot 11):
    HEAD or a branch holding another commit than before - a commit, a merge or a reset made by
    a script - is "git commit <sha> <message>", one gesture per commit even when HEAD and its
    branch moved together; a tag ref that appeared is "git tag <name>". A branch created on a
    commit that already existed moves nothing: no gesture. HEAD moving to a commit a ref
    already held (git checkout main, git switch) is a branch change, not a commit: no gesture
    (2026-12-09, lot 36); HEAD moving to a NEW commit (commit on detached HEAD) stays one."""
    if not isinstance(before, dict) or not isinstance(after, dict):
        return []
    if limit is None:
        limit = _limit()
    shas = []
    tags = []
    known = set(before.values())  # commits a ref already held: nothing new appeared
    for name in sorted(after):
        sha = after[name]
        if name.startswith(TAGS):
            if name not in before:
                tags.append(name)
        elif name == HEAD_REF:
            # HEAD back on a commit a ref already held: the checked-out branch changed, no
            # commit was made (git checkout main, git switch) - not a gesture
            if before.get(name) != sha and sha not in shas and sha not in known:
                shas.append(sha)
        elif name.startswith(BRANCHES):
            if before.get(name) != sha and sha not in shas:
                # a NEW name on a commit a ref already held (git branch x main) moves nothing
                if name in before or sha not in known:
                    shas.append(sha)
    out = []
    for sha in shas:
        out.append(("git commit " + sha[:12] + " " + _subject(root, sha, limit)).strip())
    for name in tags:
        tag = name[len(TAGS):]
        if tag:
            out.append("git tag " + tag)
    return out


def _excluded(rel, root, vault):
    """A path under .sealwiki/, .git/ or the vault folder is never an R1 write."""
    parts = rel.replace("\\", "/").split("/")
    if ".sealwiki" in parts or ".git" in parts:
        return True
    if vault:
        vrel = os.path.relpath(vault, root).replace("\\", "/")
        if vrel not in (".", ".."):
            vparts = vrel.split("/")
            if parts[:len(vparts)] == vparts:
                return True
    return False


def diff(before, after, root, vault=""):
    """Absolute paths written between two snapshots, in path order.

    - listed after and not listed before, or listed with another content: an write.
    - listed before and gone from the status: a commit emptied the status. The file is an
      write only if the disk no longer holds it, or no longer holds the same bytes (2026-12-08).
    """
    out = []
    limit = _limit()
    for rel in sorted(set(before) | set(after)):
        if not isinstance(rel, str) or not rel:
            continue
        if _excluded(rel, root, vault):
            continue
        was = before.get(rel)
        now = after.get(rel)
        if now is not None:
            if now != was:
                out.append(os.path.realpath(os.path.join(root, rel)))
            continue
        try:
            disk = _sha(os.path.join(root, rel), limit)
        except _TooLate:
            continue  # too slow to judge: say nothing rather than block a tool
        if disk != ABSENT and disk == was:
            continue  # committed during the call: the content is unchanged
        out.append(os.path.realpath(os.path.join(root, rel)))
    return out


def _snap_folder(root):
    return os.path.join(root, SNAP_DIR)


def _safe_name(call_id):
    raw = str(call_id if call_id is not None else "")
    safe = "".join(c for c in raw if c in KEEP)
    if not safe:
        safe = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return safe[:80]


def _snap_name(call_id):
    return _safe_name(call_id) + ".json"


def _index_folder():
    """The index folder under sessions_root(). session_log is imported here, not at the top of
    the module: session_log imports snap_writes for its own part (2026-12-09, 0.4.8 lot 28)."""
    import session_log
    return os.path.join(session_log.sessions_root(), INDEX_DIR)


def _prune(folder):
    """Drop snapshots left by calls that never came back (a tool denied at PreToolUse)."""
    cutoff = time.time() - STALE
    for path in glob.glob(os.path.join(folder, "*.json")):
        try:
            if os.path.getmtime(path) < cutoff:
                os.remove(path)
        except OSError:
            pass


def _path_named(name, command):
    """The name stands as a folder in the command (beta/x, ../beta, 'beta'), not as a plain word."""
    name = re.escape(name)
    return bool(re.search(r"/" + name + r"(?![\w-])|(?<![\w.-])" + name + r"/|(['\"])" + name + r"\1", command))


def others(command, cwd):
    """Roots of the other projects a command names: "cd ../beta && sh gen.sh" writes in beta, and the snapshots of the
    project the session is open in saw nothing (2026-12-24, 0.5.9). Three at most, none for a command that only reads."""
    try:
        import projets_connus
        import r1_rules
        import safe_vars
        command = safe_vars.resolve(command)
        if not command or r1_rules.reads_only(command):
            return []
        named = [r1_rules.strip_outer_quotes(m.group(1)).replace("\\ ", " ") for rule in (r1_rules.CD_ARG, r1_rules.GIT_DIR_ARG) for m in rule.finditer(command)]
        folders = [os.path.join(cwd, os.path.expanduser(n)) for n in named]
        folders += [p["root"] for p in projets_connus.known()
                    if _path_named(os.path.basename(p["root"]), command)]
        mine, out = os.path.realpath(_project(cwd)[0] or os.sep), []
        for folder in folders:
            root = _project(folder)[0] if os.path.isdir(folder) else ""
            if root and os.path.realpath(root) not in [mine] + out:
                out.append(os.path.realpath(root))
        return out[:3]
    except Exception:
        return []


def _keep_before(root, vault, call_id):
    files = snapshot(root)
    if files is None:
        return False
    folder = _snap_folder(root)
    os.makedirs(folder, exist_ok=True)
    _prune(folder)
    with open(os.path.join(folder, _snap_name(call_id)), "w", encoding="utf-8") as handle:
        json.dump({"root": root, "vault": vault, "files": files, "refs": refs_state(root)}, handle, ensure_ascii=True, sort_keys=True)
    return True


def take_others(cwd, call_id, command):
    """The before snapshots of the other projects the command names; their roots are kept for finish_others()."""
    kept = [root for root in others(command, cwd) if _keep_before(root, _project(root)[1], call_id)]
    if kept:
        os.makedirs(_index_folder(), exist_ok=True)
        with open(os.path.join(_index_folder(), _safe_name(call_id) + ".others.txt"), "w", encoding="utf-8") as handle:
            handle.write("\n".join(kept))


def finish_others(call_id):
    """(paths written in the other projects, {ref gesture: the project it was made in})."""
    path = os.path.join(_index_folder(), _safe_name(call_id) + ".others.txt")
    if not os.path.isfile(path):
        return [], {}
    with open(path, "r", encoding="utf-8") as handle:
        roots = handle.read().split("\n")
    os.remove(path)
    paths, refs = [], {}
    for root in roots:
        found, _framed, gestures = finish_full(root, call_id)
        paths += found
        refs.update({text: root for text in gestures})
    return paths, refs


def take(cwd, call_id):
    """PreToolUse of a Bash call: keep the before snapshot of the project. Never raises."""
    try:
        root, vault = _project(cwd)
        if not root:
            return None
        files = snapshot(root)
        if files is None:
            return None
        folder = _snap_folder(root)
        os.makedirs(folder, exist_ok=True)
        _prune(folder)
        path = os.path.join(folder, _snap_name(call_id))
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"root": root, "vault": vault, "files": files, "refs": refs_state(root)},
                      handle, ensure_ascii=True, sort_keys=True)
        try:
            # 2026-12-09 (0.4.8 lot 28): the PostToolUse payload of a command that cd-s elsewhere
            # carries the other folder. The index names the folder this call started in, so
            # finish_full finds the before-snapshot back instead of declaring the call unframed.
            index_folder = _index_folder()
            os.makedirs(index_folder, exist_ok=True)
            cutoff = time.time() - STALE
            for old in glob.glob(os.path.join(index_folder, "*.txt")):  # an index left by a call
                try:  # that never came back and never reached drop_unreturned
                    if os.path.getmtime(old) < cutoff:
                        os.remove(old)
                except OSError:
                    pass
            with open(os.path.join(index_folder, _safe_name(call_id) + ".txt"), "w",
                      encoding="utf-8") as handle:
                handle.write(str(cwd))
        except Exception:
            pass  # the index is a help, never a condition: the snapshot stands without it
        return path
    except Exception:
        return None


def _started_in(cwd, call_id):
    """The folder the call started in: the index written by take() when one exists (read here,
    then erased), the payload cwd otherwise (2026-12-09, 0.4.8 lot 28)."""
    try:
        path = os.path.join(_index_folder(), _safe_name(call_id) + ".txt")
        if not os.path.isfile(path):
            return cwd
        with open(path, "r", encoding="utf-8") as handle:
            saved = handle.read().strip()
        try:
            os.remove(path)
        except OSError:
            pass
        return saved or cwd
    except Exception:
        return cwd


def finish_full(cwd, call_id):
    """PostToolUse of the same call: (paths written, framed, ref gestures).

    framed is True only when the call really was framed by the two snapshots: a before
    snapshot exists, reads back, and the new snapshot succeeded. An empty path list then
    means "no change" - not "no snapshot" (2026-12-08, 0.4.2 lot 4): the caller can tell a
    call that read only from a call that was never framed.

    The before-snapshot is looked for in the folder the call STARTED in (the index written by
    take), not in the payload cwd: a command that cd-s elsewhere answers with the other folder
    (2026-12-09, 0.4.8 lot 28).

    The ref gestures come from the same instantane as the file snapshot: HEAD and the
    branch/tag refs read before and after the call (2026-12-08, lot 11). A commit, a merge
    or a tag made by a script run by its name shows there and nowhere else."""
    try:
        root, vault = _project(_started_in(cwd, call_id))
        if not root:
            return ([], False, [])
        path = os.path.join(_snap_folder(root), _snap_name(call_id))
        if not os.path.isfile(path):
            return ([], False, [])
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except Exception:
            data = None
        try:
            os.remove(path)
        except OSError:
            pass
        if not isinstance(data, dict):
            return ([], False, [])
        before = data.get("files")
        if not isinstance(before, dict):
            return ([], False, [])
        base = data.get("root") or root
        after = snapshot(base)
        if after is None:
            # the new snapshot failed: say nothing rather than blame the tool, and say nothing framed
            return ([], False, [])
        limit = _limit()
        refs_after = refs_state(base, limit)
        gestures = ref_gestures(data.get("refs"), refs_after, base, limit)
        return (diff(before, after, base, data.get("vault") or vault), True, gestures)
    except Exception:
        return ([], False, [])


def finish_framed(cwd, call_id):
    """PostToolUse of the same call: (paths written, framed). See finish_full."""
    paths, framed, _gestures = finish_full(cwd, call_id)
    return (paths, framed)


def finish(cwd, call_id):
    """PostToolUse of the same call: the new snapshot, the difference, and the snapshot file erased."""
    return finish_framed(cwd, call_id)[0]


def drop_unreturned(cwd, entries):
    """Erase the before-snapshots of the calls of this session that never came back.

    A call refused at PreToolUse has a before-snapshot and no after-snapshot at all: it never
    ran, so its snapshot is not the trace of a gesture and would sit on the disk for a day
    (_prune drops only a snapshot older than STALE). Called at the end of the turn: an id
    this session never returned, older than IN_FLIGHT, is a call that never acted
    (2026-12-08, lot 9). Never raises."""
    try:
        root, vault = _project(cwd)
        if not root:
            return []
        folder = _snap_folder(root)
        if not os.path.isdir(folder):
            return []
        returned = set()
        started = []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            call_id = entry.get("id")
            event = entry.get("event")
            if call_id is None:
                continue
            if event == "tool_after":
                returned.add(call_id)
            elif event == "tool_before":
                started.append(call_id)
        gone = []
        for call_id in started:
            if call_id in returned:
                continue
            path = os.path.join(folder, _snap_name(call_id))
            try:
                if time.time() - os.path.getmtime(path) < IN_FLIGHT:
                    continue  # 2026-12-24 (0.5.9): a sub-agent may still run it after the main turn ended
                os.remove(path)
                gone.append(path)
            except OSError:
                pass
            try:  # 2026-12-09 (0.4.8 lot 28): the index of such a call would sit there forever
                os.remove(os.path.join(_index_folder(), _safe_name(call_id) + ".txt"))
            except Exception:
                pass
        return gone
    except Exception:
        return []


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
