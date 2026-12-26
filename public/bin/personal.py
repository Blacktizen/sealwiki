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


# words that say nothing of the subject, days included: "Friday" is in a release date and in a dentist appointment
EMPTY = set("""the and for are was has had his her its not but you our out now get got can also this that with from have will been they them
 then than your mine ours about into just please note noted remember remind save keep since because going want need must should there here
 decide decided decision decisions decides choose chose chosen unrelated project personal personally thing things nothing way
 today tomorrow monday tuesday wednesday thursday friday saturday sunday day week month year morning evening afternoon next
 les des une est pas que qui mon mes ses aux par sur ton tes vos nos toi moi lui elle ils passage rien voir avec pour dans cette cela sont sera
 etre avoir mais donc aussi alors comme notre votre leur leurs chez vous nous maintenant noter notez retiens rappelle souviens parce
 decidons decidee choisi choisis choisit choix projet perso personnel personnelle chose autre sujet
 aujourd hui demain lundi mardi mercredi jeudi vendredi samedi dimanche jour semaine mois annee matin soir midi heure heures prochain
 los las una uno por con para recuerda anota apunta decidimos decidido tambien esta este porque proyecto
 lunes martes miercoles jueves viernes sabado domingo dia hoy manana mes ano""".split())
# the user speaks of themselves, or asks to remember
SELF = re.compile(r"(?i)\b(my|me|i|mon|ma|mes|moi|je|j|mi|mis|yo|remember|remind|rappelle|souviens|retiens|recuerda|personal(ly)?|perso(nnel(le)?(ment)?)?"
                  r"|unrelated|nothing to do with|rien [àa] voir|sans rapport)\b")
SAID = re.compile(r"(?i)\W*(?:(?:and|also|et|aussi|y)\W+)?(?:personal(?:ly)?|perso|personnel)\s?:")  # "Personal: ..."
END = re.compile(r"[.!?;](?=\s)|\n")
CUT = re.compile(r"(?i)[.!?;,](?=\s)|[\n()—–]|\s(?=-\s)|\s(?=(?:and|et|y|also|but|mais|pero|because|then|puis|ensuite|luego|sinon|au passage|by the way|btw)\s)|\s(?=(?:personal|perso)\s?:)")


def _words(text):
    plain = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))
    return {w for w in re.findall(r"[^\W_]{3,}|\d+", plain) if w not in EMPTY}


def share(text, note):
    """(what of this text is for the project, what is personal), knowing what was noted in the personal memory. A piece
    leaves the project only when the user speaks of themselves in it and most of its words are in that note, or when they
    say "personal: ...". In doubt it stays: nothing said in the project may leave it on a guess."""
    noted, cuts = _words(note), [0] + [m.end() for m in CUT.finditer(text)] + [len(text)]
    pieces = [text[i:j] for i, j in zip(cuts, cuts[1:]) if j > i]
    mine, follows = [], False
    for piece in pieces:
        words = _words(piece)
        spoken = SELF.search(piece) and len(words & noted) * 3 >= len(words) * 2
        goes_on = follows and words <= noted  # ", at the hospital": same sentence, and every word of it was noted
        mine.append(True if SAID.match(piece) else None if not words else bool(spoken or goes_on))
        follows = (mine[-1] or mine[-1] is None and follows) and not END.search(piece + " ")
    if True not in mine:
        return text, ""
    before = None  # a piece that says nothing by itself goes with the one it ends, or with the one it opens
    for i, piece in enumerate(pieces):
        if mine[i] is None and END.search(piece + " "):
            mine[i] = before or False  # "OK, do it." first: for the project
        before = mine[i] if mine[i] is not None else before
    after = None
    for i in range(len(pieces) - 1, -1, -1):
        after = mine[i] = after if mine[i] is None else mine[i]
    last = [m for m in mine if m is not None][-1]
    mine = [last if m is None else m for m in mine]
    if False not in mine:
        return "", text
    return tuple("".join(p for p, m in zip(pieces, mine) if m is who).strip() for who in (False, True))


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
