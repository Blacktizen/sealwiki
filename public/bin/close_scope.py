"""
NAME
    close_scope - Détermination de session et vérification stricte de clôture pour sealwiki.

READS
    - session_log.sessions_root() : racine des journaux de session (JSONL par date).
    - r1_rules.project_root(path) : racine du projet (dossier contenant vault/).
    - vault_locate.resolve(project) : tuple dont [1] est le chemin absolu du vault.
    - close_check.check(project, session) : (code, lignes) de vérification de clôture.
    - vault_check.py (script voisin) : validation du vault (PASS/FAIL/SKIP).
    - <project>/.sealwiki/manques.jsonl : lignes d'anomalies manuelles.
    - <project>/.sealwiki/manifest.json : empreinte overview_sha256 posée par le dernier sceau.
    - vault/overview.md et vault/log.md : décisions journalisées depuis le dernier sceau.

WRITES
    (rien)

PITFALLS
    2026-12-03 close --check jugeait la session la plus récente de n'importe quel projet,
    ignorait le vault (commits cités, index) et close --seal ne jugeait aucune session.
    2026-12-04 cinq décisions MySQL journalisées, overview restée sur SQLite, clôture VERTE :
    des décisions depuis le dernier sceau sans mouvement de l'overview bloquent désormais.
    2026-12-08 lot 5 : close --check sans --session ne jugeait QUE la session la plus récente
    (le geste d'une autre session du projet passait) ; une exception dans le contrôle levait
    avant que 'lignes' existe (UnboundLocalError) ; la dernière clôture se cherchait au titre
    exactement 'clôture' alors que verrou.py écrit 'clôture scellée'.
    2026-12-08 lot 7 : verrou.py close écrit 'clôture scellée' sans contrôle strict ; une
    entrée ne compte comme clôture que si son corps porte une ligne 'Manifeste:' — seule
    close --seal (seal_cmd.py) l'écrit, donc seule elle déplace la fenêtre des sessions.
    Autotest : python3 close_scope.py --autotest.
"""

import os
import sys
import json
import re
import glob
import hashlib
import datetime
import subprocess

# Permet d'importer les modules frères (session_log, r1_rules, vault_locate, close_check)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import session_log
import r1_rules
import vault_locate
import close_check
import chain_rules


def nested_project(root: str, cwd_abs: str) -> bool:
    """True when the folder a session ran in belongs to a project NESTED in `root`: a folder
    strictly under root -- the folder itself or one of its parents down to root -- resolves to
    its own vault (2026-12-08, lot 13). Such a session is judged by the nested project's
    close, never by the parent's: the parent's close holds neither its gestures nor its vault."""
    if cwd_abs == root or not cwd_abs.startswith(root + os.sep):
        return False
    resolved = vault_locate.resolve(cwd_abs)
    proj = os.path.abspath(resolved[0]) if resolved[0] else ""
    if not proj or proj == root:
        return False
    return proj.startswith(root + os.sep)


def session_for_project(project: str) -> str | None:
    """
    Retourne le nom (sans .jsonl) du fichier de session le plus récent qui concerne le projet,
    ou None si aucun.
    """
    root = r1_rules.project_root(project)
    if root is None:
        return None
    root = os.path.abspath(root)

    vault_tuple = vault_locate.resolve(project)
    vault = os.path.abspath(vault_tuple[1])

    sessions_root = session_log.sessions_root()
    pattern = os.path.join(sessions_root, "*", "*.jsonl")
    candidates = glob.glob(pattern)

    relevant = []
    for filepath in candidates:
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue

                    # Critères d'appartenance
                    if obj.get("vault") and os.path.abspath(obj["vault"]) == vault:
                        relevant.append(filepath)
                        break
                    cwd = obj.get("cwd")
                    if cwd:
                        cwd_abs = os.path.abspath(cwd)
                        if cwd_abs == root or cwd_abs.startswith(root + os.sep):
                            if not nested_project(root, cwd_abs):
                                # a session run inside a nested project (a folder under root
                                # holding its own vault) is not the parent's to judge
                                # (2026-12-08, lot 13)
                                relevant.append(filepath)
                                break
                    inp = obj.get("input")
                    if isinstance(inp, str) and vault in inp:
                        relevant.append(filepath)
                        break
        except OSError:
            continue

    if not relevant:
        return None

    # Le plus récent par mtime
    latest = max(relevant, key=os.path.getmtime)
    name = os.path.basename(latest)
    if name.endswith(".jsonl"):
        name = name[:-6]
    return name


# Un titre de cloture commence par l'un de ces prefix(es) : seal_cmd.py ecrit
# "cl\u00f4ture", verrou.py ecrit "cl\u00f4ture scellee", un sceau anglais "closing".
# Le titre ne suffit pas (lot 7) : l'entree ne compte comme cloture scellee que si son corps
# porte une ligne "Manifeste:" : seule close --seal (seal_cmd.py) l'ecrit.
# Les litteraux du code restent non accentues : l'accent vient de l'echappement.
CLOSING_PREFIXES = ("cl\u00f4ture", "closing")
CONCLUSION_PREFIXES = ("CL\u00d4TURE FAITE", "CL\u00d4TURE INCOMPL\u00c8TE")
MANIFESTE_PREFIX = "Manifeste:"
PARTIAL_PREFIX = "Session scell\u00e9e:"  # a seal set with --session judged that session only


def is_sealed_closing(title: str, body_lines: list) -> bool:
    """True when the entry is a sealed closing : its title starts with a closing prefix AND
    its body lines carry a 'Manifeste:' line. verrou.py close writes 'cl\u00f4ture scellee'
    without the strict check and without a Manifeste : it is not a closing (lot 7)."""
    return (title.strip().startswith(CLOSING_PREFIXES)
            and any(line.startswith(MANIFESTE_PREFIX) for line in body_lines))


def last_closing_time(log_path: str) -> datetime.datetime | None:
    """Minute de la dernière entrée de clôture scellée (titre de clôture + ligne Manifeste),
    None si le journal n'en contient aucune."""
    when, mine = None, None
    import chain_rules
    import note_keep
    known, found = note_keep.instants(os.path.dirname(os.path.abspath(log_path))), close_check.log_entries(log_path)
    bodies = []
    if known:
        with open(log_path, "r", encoding="utf-8") as handle:
            bodies = [e["body"] for e in chain_rules.entries(handle.read())]
    for rank, (minute, text) in enumerate(found):
        lines = text.split("\n")
        if is_sealed_closing(lines[0], lines[1:]) and not any(l.startswith(PARTIAL_PREFIX) for l in lines[1:]):
            when = minute  # 2026-12-24 (0.5.9): the seal of one session says nothing about the others
            if len(bodies) == len(found) and bodies[rank] in known:
                mine = minute  # sealed on this machine
    if when and when > datetime.datetime.now():
        return mine  # sealed on another clock (a colleague in another time zone): it says nothing about our sessions
    return when


CLOSING = re.compile(r"sealwiki\S*\s+close\b|close_cmd\.py|close_scope\.py|seal_cmd\.py|sealwiki__close")


def _fresh(ts):
    """Asked less than ten minutes ago: an interrupted call is not a window that is closing."""
    try:
        asked = datetime.datetime.fromisoformat(str(ts))
        return abs((datetime.datetime.now(asked.tzinfo) - asked).total_seconds()) < 600
    except ValueError:
        return False


def window_asking(project: str) -> str | None:
    """The session whose own command is closing the project right now: a call with "close" that has not come back."""
    for name in sessions_for_project(project):
        entries = close_check.r1_guard.load_entries(name)
        done = {e.get("id") for e in entries if e.get("event") == "tool_after"}
        if any(e.get("event") == "tool_before" and e.get("id") not in done and _fresh(e.get("ts"))
               and CLOSING.search(str(e.get("tool")) + " " + str(e.get("input"))) for e in entries[-20:]):
            return name
    return None


def other_windows(project: str, mine: str) -> set:
    """The other sessions of the project still open: working within the last half hour, and not ended."""
    import time
    import verrou
    out = set()
    for name in sessions_for_project(project):
        if name == mine:
            continue
        entries = close_check.r1_guard.load_entries(name)
        ended = bool(entries) and entries[-1].get("event") == "end"
        if not ended and time.time() - os.path.getmtime(session_log.log_path(name)) < verrou.ALIVE_MINUTES * 60:
            out.add(name)
    return out


def sessions_for_project(project: str) -> list[str]:
    """Toutes les sessions qui concernent le projet (mêmes critères que session_for_project),
    de la plus récente à la plus ancienne.

    Seules celles modifiées après la dernière clôture scellée du vault restent : ce qui a été
    clos avant n'a plus à être jugé. Toutes quand le vault n'a encore aucune clôture.
    """
    root = r1_rules.project_root(project)
    if root is None:
        return []
    root = os.path.abspath(root)

    vault_tuple = vault_locate.resolve(project)
    vault = os.path.abspath(vault_tuple[1])

    sessions_root = session_log.sessions_root()
    pattern = os.path.join(sessions_root, "*", "*.jsonl")
    candidates = glob.glob(pattern)

    relevant = []
    for filepath in candidates:
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue

                    # Critères d'appartenance (identiques à session_for_project)
                    if obj.get("vault") and os.path.abspath(obj["vault"]) == vault:
                        relevant.append(filepath)
                        break
                    cwd = obj.get("cwd")
                    if cwd:
                        cwd_abs = os.path.abspath(cwd)
                        if cwd_abs == root or cwd_abs.startswith(root + os.sep):
                            if not nested_project(root, cwd_abs):
                                # a session run inside a nested project (a folder under root
                                # holding its own vault) is not the parent's to judge
                                # (2026-12-08, lot 13)
                                relevant.append(filepath)
                                break
                    inp = obj.get("input")
                    if isinstance(inp, str) and vault in inp:
                        relevant.append(filepath)
                        break
        except OSError:
            continue

    if not relevant:
        return []

    cutoff = last_closing_time(os.path.join(vault, "log.md"))
    if cutoff is not None:
        kept = []
        for filepath in relevant:
            try:
                modified = datetime.datetime.fromtimestamp(os.path.getmtime(filepath))
            except OSError:
                continue
            if modified > cutoff:
                kept.append(filepath)
        relevant = kept

    relevant.sort(key=os.path.getmtime, reverse=True)
    names = []
    for filepath in relevant:
        name = os.path.basename(filepath)
        if name.endswith(".jsonl"):
            name = name[:-6]
        names.append(name)
    return names


def manques_illisibles(project: str) -> list[str]:
    """
    Lit <root>/.sealwiki/manques.jsonl et signale les lignes non-JSON valides.
    """
    root = r1_rules.project_root(project)
    if root is None:
        return []
    path = os.path.join(root, ".sealwiki", "manques.jsonl")
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            lines = f.readlines()
    except OSError:
        return ["MANQUES ILLISIBLES : fichier"]

    out = []
    for i, line in enumerate(lines, 1):
        line = line.rstrip("\n")
        if not line.strip():
            continue
        try:
            json.loads(line)
        except json.JSONDecodeError:
            out.append(f"MANQUES ILLISIBLES : ligne {i}")
    return out


HEAD = re.compile(r"^## \[\d{4}-\d\d-\d\d \d\d:\d\d\] (.*)$")


def overview_decision_problem(root: str, vault: str) -> list[str]:
    """
    OVERVIEW À REVOIR : le manifeste du dernier sceau existe avec overview_sha256,
    des entrées portent une ligne Décision:/Decision: depuis la dernière entrée au titre
    exactement clôture, et overview.md n'a pas bougé depuis ce sceau. Jamais de faux rouge sur un
    ancien sceau sans cette cle.
    """
    mpath = os.path.join(os.path.abspath(root), ".sealwiki", "manifest.json")
    if not os.path.isfile(mpath):
        return []
    try:
        with open(mpath, "r", encoding="utf-8") as f:
            stored = json.load(f)
    except (OSError, ValueError):
        return []
    if not isinstance(stored, dict):
        return []
    sealed_sha = stored.get("overview_sha256")
    if not sealed_sha:
        return []

    overview_path = os.path.join(vault, "overview.md")
    if not os.path.isfile(overview_path):
        return []
    try:
        with open(overview_path, "rb") as f:
            current_sha = hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return []
    if current_sha != sealed_sha:
        return []

    log_path = os.path.join(vault, "log.md")
    try:
        with open(log_path, "r", encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return []
    ents = chain_rules.entries(text)

    # index de la dernière cloture scellee (le sceau) : titre de cloture + ligne Manifeste (lot 7)
    last_seal = -1
    for i, ent in enumerate(ents):
        body_lines = ent["body"].split("\n")
        m = HEAD.match(body_lines[0])
        if m and is_sealed_closing(m.group(1), body_lines[1:]):
            last_seal = i

    if last_seal < 0:
        return []  # 2026-12-24 (0.5.9): the seal of the manifest was set on another git branch
    n = 0
    for ent in ents[last_seal + 1:]:
        for line in ent["body"].split("\n")[1:]:
            if line.startswith("Décision:") or line.startswith("Decision:"):
                n += 1
                break

    if n == 0:
        return []
    return ["OVERVIEW À REVOIR : " + str(n) + " décision(s) journalisée(s) depuis le dernier sceau, "
            "overview.md n'a pas bougé : relis-la et mets-la d'accord avec elles."]


OTHER_WINDOW = "AUTRE FENÊTRE"


def strict_check(project: str, session: str | None = None) -> tuple[int, list[str]]:
    """_strict_check(), and when it refuses only because another window of the project is still at work: that window
    will note its own gestures, this one may close (2026-12-24, 0.5.9)."""
    import note_keep
    note_keep.restore(vault_locate.resolve(project)[1])
    code, lignes = _strict_check(project, session)
    if code != 1 or session is not None:
        return code, lignes
    mine = window_asking(project)
    others = other_windows(project, mine) if mine else set()
    if not others:
        return code, lignes
    code2, lignes2 = _strict_check(project, None, others)
    if code2 != 0:
        return code, lignes
    return 0, [OTHER_WINDOW + " : encore au travail sur ce projet, elle notera elle-même ses gestes"] + lignes2


def _strict_check(project: str, session: str | None = None, leave: set = frozenset()) -> tuple[int, list[str]]:
    """
    Vérification stricte de clôture : close_check + manques illisibles + vault_check.
    Retourne (code, lignes) où code 0 = propre, 1 = incomplet, 3 = pas de vault.
    Sans session explicite, toutes les sessions du projet depuis la derniere cloture scellee
    sont jugees : le code retenu est le pire (3 > 1 > 0), les lignes fusionnees sans doublon.
    """
    lignes: list[str] = []  # existe avant le try : une exception ne lit pas une variable absente
    try:
        if session is not None:
            code, lignes = close_check.check(project, session)
            checked_label = session
        else:
            sessions = [s for s in sessions_for_project(project) if s not in leave]
            if sessions:
                codes = []
                merged = []
                seen = set()
                for name in sessions:
                    sub_code, sub_lines = close_check.check(project, name)
                    codes.append(sub_code)
                    for line in sub_lines:
                        if line.startswith(CONCLUSION_PREFIXES):
                            continue  # la conclusion d'une session ne conclut pas la cloture
                        if name != sessions[0] and line.startswith("GESTE SANS ENTRÉE : "):
                            # naming the gesture today settles nothing in another session: say what does
                            line += " (autre session : décris ce geste dans une entrée avec --field Session=" + name + ")"
                        if line not in seen:
                            seen.add(line)
                            merged.append(line)
                lignes = merged
                code = 3 if 3 in codes else (1 if 1 in codes else 0)
                checked_label = str(len(sessions)) + " session(s)"
            else:
                code, lignes = close_check.check(project, None)
                checked_label = "aucune"

        if code == 3:
            return (3, lignes)

        # Retirer les lignes de conclusion des controles juges
        lignes = [l for l in lignes if not l.startswith(CONCLUSION_PREFIXES)]

        # Ajouter manques illisibles
        lignes.extend(manques_illisibles(project))

        # Vault check
        vault_tuple = vault_locate.resolve(project)
        vault = vault_tuple[1]
        root = r1_rules.project_root(project)
        root = os.path.abspath(root) if root else None

        script_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vault_check.py")
        cmd = [sys.executable, "-I", script_path, "--vault", vault]
        if root and os.path.exists(os.path.join(root, ".git")):  # a file in a worktree
            cmd.extend(["--repo", root])

        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            if res.returncode not in (0, 6):
                lignes.append("VAULT : contrôle impossible")
            else:
                for out_line in res.stdout.splitlines():
                    if out_line.startswith("WARN"):
                        lignes.append("À VÉRIFIER : " + out_line)  # said, never a refusal
                    if out_line.startswith("FAIL"):
                        lignes.append("VAULT : " + out_line)
        except Exception:
            lignes.append("VAULT : contrôle impossible")

        # Liens [[…]] morts : signalés sans bloquer la clôture (décision de l'opérateur, 2026-12-04)
        try:
            import dead_links
            lignes.extend(dead_links.warnings(vault))
        except Exception:
            pass

        # Décisions journalisées depuis le dernier sceau sans mouvement de l'overview (2026-12-04)
        if root:
            lignes.extend(overview_decision_problem(root, vault))

        # Journal amputé depuis le sceau (2026-12-09, 0.4.8 lot 29) : le manifeste a enregistré
        # log_bytes/log_sha256/entries ; si le journal ne contient plus ce qui a été scellé,
        # la clôture est incomplète. Import dans la fonction : seal_cmd importe close_scope.
        import seal_cmd
        man_code, man_lignes = seal_cmd.verify_manifest(project)
        if man_code != 0:
            lignes.extend(man_lignes)

        # Déterminer les problèmes
        problem_prefixes = (
            "GESTE SANS ENTRÉE",
            "MANQUE",
            "MANQUES ILLISIBLES",
            "VAULT : ",
            "OVERVIEW À REVOIR",
            # 2026-12-09 (0.4.8 lot 29) : les lignes de seal_cmd.verify_manifest bloquent la clôture
            "JOURNAL AMPUT",
            "CHECK ROUGE",
            "MANIFESTE ILLISIBLE",
        )
        problemes = [l for l in lignes if l.startswith(problem_prefixes)]

        session_label = checked_label
        if not problemes:
            if session is not None:
                # 2026-12-09 (0.4.8 lot 21): --session judges ONE session's perimeter, not the
                # close. Saying "close done" from a partial perimeter is what let a clean session
                # green-light the close while the session being run still had gaps (audit 09/12).
                lignes.append("CONTR\u00d4LE PARTIEL : CL\u00d4TURE NON JUG\u00c9E (session " + session_label + ")")
            else:
                lignes.append(f"CLÔTURE FAITE : contrôle complet (session {session_label})")
            return (0, lignes)
        else:
            if session is not None:
                lignes.append("CONTR\u00d4LE PARTIEL : CL\u00d4TURE INCOMPL\u00c8TE : " + str(len(problemes))
                              + " probl\u00c8me(s) (session " + session_label + ")")
            else:
                lignes.append(f"CLÔTURE INCOMPLÈTE : {len(problemes)} problème(s)")
            return (1, lignes)

    except Exception as e:
        # 2026-12-08 lot 5 : 'lignes' existe toujours. Une erreur inattendue devient une ligne
        # et un code 1 ; avant, 'lignes' pouvait ne pas exister (UnboundLocalError).
        lignes.append("CLOSE CHECK ERROR: " + type(e).__name__)
        return (1, lignes)


def _run_autotest() -> int:
    """Epreuves de la portee de la cloture : toutes les sessions du projet sont jugees,
    une exception ne fait plus planter le controle, la derniere cloture se reconnait par
    son debut de titre et sa ligne Manifeste (lot 7)."""
    import tempfile
    import time

    tmp = tempfile.mkdtemp()
    env = dict(os.environ)
    for k in list(env):
        if k.startswith("GIT_"):
            del env[k]
    env["SEALWIKI_SESSIONS"] = os.path.join(tmp, "sessions")
    env["SEALWIKI_HOME"] = os.path.join(tmp, "home")
    env["PYTHONPYCACHEPREFIX"] = os.path.join(tmp, "pycache")
    # le controle se deroule dans ce processus : les memes chemins lui sont donnes
    os.environ["SEALWIKI_SESSIONS"] = env["SEALWIKI_SESSIONS"]
    os.environ["SEALWIKI_HOME"] = env["SEALWIKI_HOME"]

    import vault_new
    proj = os.path.join(tmp, "proj")
    os.makedirs(proj)
    vault_new.create(proj, "demo", "2026-12-08")
    vault = os.path.join(proj, "vault")
    journal = os.path.join(os.path.dirname(os.path.abspath(__file__)), "journal_add.py")

    sdir = os.path.join(tmp, "sessions", "2026-12-08")
    os.makedirs(sdir, exist_ok=True)
    now = time.time()

    def session_file(name, lines, mtime):
        path = os.path.join(sdir, name + ".jsonl")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        os.utime(path, (mtime, mtime))
        return path

    # s_old : une ecriture (Write) sans entree de journal
    w_before = json.dumps({"ts": "2026-12-08T10:00:00+01:00", "cwd": proj,
                           "event": "tool_before", "tool": "Write", "id": "w1",
                           "input": json.dumps({"file_path": os.path.join(proj, "notes.md"),
                                                "content": "x"})})
    w_after = json.dumps({"ts": "2026-12-08T10:00:01+01:00", "event": "tool_after",
                          "tool": "Write", "id": "w1"})
    session_file("s_old", [w_before, w_after], now - 3600)

    # s_new : une simple relecture, rien a solder
    r_before = json.dumps({"ts": "2026-12-08T11:00:00+01:00", "cwd": proj,
                           "event": "tool_before", "tool": "Read", "id": "r1",
                           "input": json.dumps({"file_path": os.path.join(vault, "overview.md")})})
    r_after = json.dumps({"ts": "2026-12-08T11:00:01+01:00", "event": "tool_after",
                          "tool": "Read", "id": "r1"})
    session_file("s_new", [r_before, r_after], now)

    results = []

    # Epreuve 1 : les deux sessions du projet sont listees, la plus recente d'abord
    got1 = sessions_for_project(proj)
    ok1 = got1 == ["s_new", "s_old"]
    results.append("PASS 1: 2 sessions listees (recente d'abord)" if ok1
                   else "FAIL 1: attendu ['s_new', 's_old'] obtenu " + repr(got1))

    # Epreuve 2 : le geste de l'autre session est vu, le code n'est pas 0, la ligne nomme le fichier
    code2, lignes2 = strict_check(proj)
    ok2 = code2 != 0 and any("notes.md" in l for l in lignes2)
    results.append("PASS 2: close --check voit la session l'autre (notes.md)" if ok2
                   else "FAIL 2: attendu code!=0 + notes.md obtenu code=" + str(code2)
                        + " lignes=" + repr(lignes2))

    # Epreuve 3 : session_for_project garde son comportement (autres appelants)
    got3 = session_for_project(proj)
    ok3 = got3 == "s_new"
    results.append("PASS 3: session_for_project inchangee" if ok3
                   else "FAIL 3: attendu 's_new' obtenu " + repr(got3))

    # Epreuve 4 : une exception devient une ligne CLOSE CHECK ERROR, code 1, jamais un plantage
    original_check = close_check.check

    def boom(project, session):
        raise RuntimeError("banc")

    close_check.check = boom
    try:
        code4, lignes4 = strict_check(proj)
    except Exception as exc:  # le filet doit manquer : ici il doit agir
        code4, lignes4 = -1, [type(exc).__name__]
    finally:
        close_check.check = original_check
    ok4 = code4 == 1 and any(l.startswith("CLOSE CHECK ERROR: ") and "RuntimeError" in l
                             for l in lignes4)
    results.append("PASS 4: exception -> CLOSE CHECK ERROR, code 1" if ok4
                   else "FAIL 4: attendu code=1 + CLOSE CHECK ERROR obtenu code=" + str(code4)
                        + " lignes=" + repr(lignes4))

    # Epreuve 5 : apres une cloture scellee (avec Manifeste, comme close --seal), seules les
    # sessions modifiees apres restent jugees
    subprocess.run([sys.executable, "-I", journal, "--vault", vault,
                    "--title", "cl\u00f4ture scell\u00e9e", "--field", "Decision=sceau du banc",
                    "--field", "Manifeste=sceau-du-banc"],
                   capture_output=True, text=True, env=env)
    os.utime(os.path.join(sdir, "s_new.jsonl"), (now + 120, now + 120))
    os.utime(os.path.join(sdir, "s_old.jsonl"), (now - 3600, now - 3600))
    got5 = sessions_for_project(proj)
    code5, lignes5 = strict_check(proj)
    ok5 = got5 == ["s_new"] and code5 == 0
    results.append("PASS 5: la cloture scellee arrete les sessions plus anciennes" if ok5
                   else "FAIL 5: attendu ['s_new'] + code=0 obtenu " + repr(got5)
                        + " code=" + str(code5) + " lignes=" + repr(lignes5))

    # Epreuve 6 (lot 7) : une entree "clôture scellée" SANS Manifeste n'est pas une cloture
    log6 = os.path.join(tmp, "log6.md")
    with open(log6, "w", encoding="utf-8") as f:
        f.write("## [2026-12-08 10:00] cl\u00f4ture scell\u00e9e\nDecision: sceau sans manifeste\n")
    got6 = last_closing_time(log6)
    results.append("PASS 6: cloture sans Manifeste -> None" if got6 is None
                   else "FAIL 6: attendu None obtenu " + repr(got6))

    # Epreuve 7 (lot 7) : une entree "clôture" portant "Manifeste: abc" est une cloture scellee
    log7 = os.path.join(tmp, "log7.md")
    with open(log7, "w", encoding="utf-8") as f:
        f.write("## [2026-12-08 11:00] cl\u00f4ture\nManifeste: abc\n")
    got7 = last_closing_time(log7)
    ok7 = got7 == datetime.datetime(2026, 12, 8, 11, 0)
    results.append("PASS 7: cloture avec Manifeste -> sa date" if ok7
                   else "FAIL 7: attendu 2026-12-08 11:00 obtenu " + repr(got7))

    for r in results:
        print(r)
    return 0 if all(r.startswith("PASS") for r in results) else 1


_USAGE = "usage: close_scope.py --autotest"

if __name__ == "__main__":
    if "--autotest" in sys.argv:
        sys.exit(_run_autotest())
    print(_USAGE, file=sys.stderr)
    sys.exit(2)
