"""personal.py - the personal memory: one vault of its own, for what belongs to no project (2026-12-24, 0.5.9).

One vault, one project, and nothing else in it. What is said outside any project (health, family, an idea) goes
here, never into a project, and never into git: the folder holds a .gitignore that ignores everything, and
close --commit refuses to commit it. It is not listed among the projects a folder can be attached to."""
import datetime
import glob
import os
import sys
import tempfile

NOTICE = (
    "NAME      personal.py - where the personal memory lives (~/sealwiki-personal, or $SEALWIKI_PERSONAL), and its creation.\n"
    "READS     nothing but the folder itself.\n"
    "WRITES    ensure() creates <folder>/vault, <folder>/.gitignore (ignores everything) once.\n"
    "EXAMPLE   python3 personal.py --notice\n"
    "PITFALLS  2026-12-24 what was said in the home folder reached no vault, and a session opened there poured all its requests into the project it touched.\n"
)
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
    if not exists():
        import vault_new
        os.makedirs(root(), exist_ok=True)
        with open(os.path.join(root(), ".gitignore"), "w", encoding="utf-8") as handle:
            handle.write("# personal memory: never in git\n*\n")
        vault_new.create(root(), "personal", datetime.date.today().isoformat())
        vault_new.keep_state_out_of_git(root())
    return vault()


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


if __name__ == "__main__":
    if sys.argv[1:] == ["--notice"]:
        print(NOTICE)
        sys.exit(0)
    sys.stderr.write("usage: personal.py --notice\n")
    sys.exit(2)
