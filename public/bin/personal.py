"""personal.py - the personal memory: one vault of its own, for what belongs to no project (2026-12-24, 0.5.9).

One vault, one project, and nothing else in it. What is said outside any project (health, family, an idea) goes
here, never into a project, and never into git. It is not listed among the projects a folder can be attached to."""
import datetime
import glob
import os
import re
import tempfile
import unicodedata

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


# words that say nothing of the subject, days included: "Friday" is in a release date and in a dentist appointment
EMPTY = set("""also and this that with from have will been they them then than your mine ours about into just please note noted remember remind
 save keep decide decided decision decisions decides choose chose chosen going want need unrelated project personal personally thing things nothing
 passage rien voir avec pour dans cette cela sont sera etre avoir mais donc aussi alors comme notre votre leur leurs maintenant note noter
 notez retiens rappelle souviens decide decidons decidee choisi choisis choisit choix projet perso personnel personnelle chose autre sujet
 today tomorrow monday tuesday wednesday thursday friday saturday sunday week month year morning evening afternoon
 aujourd demain lundi mardi mercredi jeudi vendredi samedi dimanche semaine mois annee matin soir midi heure heures""".split())
MARK = re.compile(r"(?i)\b(personal(ly)?|perso(nnel(le)?(ment)?)?|unrelated|nothing to do with|rien [àa] voir|sans rapport)\b")
CUT = re.compile(r"(?i)(?<=[.!?;\n])\s+|\n+|,?\s+(?=(?:and|et|also|but|mais|sinon|au passage|by the way|btw)\s)|\s+(?=(?:personal|perso)\b)")


def _words(text):
    plain = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))
    return {w for w in re.findall(r"[^\W_]{4,}", plain) if w not in EMPTY}


def share(text, note):
    """(what of this text is for the project, what is personal), knowing what was noted in the personal memory. Judged
    piece by piece; in doubt it is for the project: nothing said there may leave it on a guess."""
    noted, own, project, marked = _words(note), [], [], False
    for piece in [p for p in CUT.split(text) if p and p.strip()]:
        words = _words(piece)
        both = len(words & noted)
        mine = both >= 2 or both and both * 2 >= len(words)
        if mine or marked and not words or MARK.search(piece) and (both or not words):
            own.append(piece)
        elif not words and not project and not own:
            own.append(piece)  # "By the way," before the first real words
        else:
            project.append(piece)
        marked = bool(MARK.search(piece)) or marked and not re.search(r"[.!?;]\s*$", piece)
    if not any(_words(p) & noted for p in own):
        return text, ""  # nothing here is what was noted
    if not any(_words(p) for p in project):
        return "", text
    return " ".join(p.strip() for p in project), " ".join(p.strip() for p in own)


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
