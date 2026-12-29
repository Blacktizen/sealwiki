"""personal.py - the personal memory: one vault of its own, for what belongs to no project (2026-12-24, 0.5.9).

The place decides (2026-12-28, 0.6.2): what is said in a project stays in its memory, whatever it is about; what is
said outside any project goes to the one project its turn worked on, or else (health, family, an idea) here. Never into git. It is not listed among the projects a folder can be attached to."""
import datetime
import glob
import os
import tempfile

ALIVE_SECONDS = 1800  # like verrou.ALIVE_MINUTES


def root():
    return os.path.abspath(os.path.expanduser(os.environ.get("SEALWIKI_PERSONAL") or "~/sealwiki-personal"))


def vault():
    return os.path.join(root(), "vault")


def exists():
    return os.path.isfile(os.path.join(vault(), "log.md"))


def is_personal(folder):
    """True for the personal memory folder or anything inside it."""
    real, mine = os.path.realpath(folder), os.path.realpath(root())
    return real == mine or real.startswith(mine + os.sep)


def ensure():
    """Create the personal memory if needed; return its vault."""
    import local_only
    if exists():
        local_only.hide(root())
        local_only.hide(vault())
    else:
        import vault_new
        os.makedirs(root(), exist_ok=True)
        local_only.hide(root())
        vault_new.create(root(), "personal", datetime.date.today().isoformat())
        vault_new.keep_state_out_of_git(root())
    return vault()


def place(cwd, opened=""):
    """The memory of what is said in cwd, "" outside any project. A clone without a memory, inside the project the
    session was opened in, belongs to that project; a folder marked "none" does not (0.6.2)."""
    import vault_locate
    found = vault_locate.resolve(cwd)[1]
    if not found and opened and os.path.realpath(cwd).startswith(os.path.realpath(opened) + os.sep):
        import accueil_guard
        if not accueil_guard.refused_memory(cwd):
            found = vault_locate.resolve(opened)[1]
    return found or ""


def temporary(cwd):
    """True for a temporary folder: automatic runs, not the user's life."""
    real, home = os.path.realpath(cwd), os.path.realpath(os.path.expanduser("~"))
    if real == home or real.startswith(home + os.sep):
        return False
    return any(real == t or real.startswith(t + os.sep)
               for t in {os.path.realpath(p) for p in (tempfile.gettempdir(), "/tmp", "/var/tmp")})


def left_behind(current):
    """Sessions that stopped without an end (window closed, crash): the ones touched since the last look that recorded them all, whatever the time spent away. The first look goes back one day."""
    import session_log
    home = os.environ.get("SEALWIKI_HOME") or os.path.expanduser("~/.sealwiki")
    stamp, now, out = os.path.join(home, "rattrapage-sessions"), datetime.datetime.now().timestamp(), []
    try:
        since = os.path.getmtime(stamp) - ALIVE_SECONDS
    except OSError:
        since = now - 86400
    for path in glob.glob(os.path.join(session_log.sessions_root(), "*", "*.jsonl")):
        name = os.path.splitext(os.path.basename(path))[0]
        try:
            touched = os.path.getmtime(path)
        except OSError:
            continue
        if name != current and since <= touched < now - ALIVE_SECONDS:
            out.append(name)
    return out


def looked():
    """The sessions left_behind() gave are recorded: the next look starts here."""
    home = os.environ.get("SEALWIKI_HOME") or os.path.expanduser("~/.sealwiki")
    try:
        with open(os.path.join(home, "rattrapage-sessions"), "w", encoding="utf-8"):
            pass
    except OSError:
        pass
