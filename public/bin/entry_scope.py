"""
NAME
    public.bin.entry_scope

READS
    (nothing)

WRITES
    (nothing)

PITFALLS
    2026-12-03 une seule entrée soldait toutes les écritures en attente, et un titre
    écrit "…\\$V…" n'était jamais reconnu (barre oblique gardée).
    2026-12-08 une entree acceptee soldait aussi tous les gestes git en attente, meme
    ceux qu'elle ne nommait pas : names_gesture borne la solde a ce que l'entree nomme.
    2026-12-08 lot 1: le verbe seul soldait un geste qu'une entree ne nommait pas
    ("commit feat-alpha" soldait "git commit -qm feat-beta"), et le nom du dossier
    parent tenait un chemin pour nomme ("src/alpha.py" soldait src/beta.py).
    2026-12-08 lot 7 : les mots distinctifs pris dans TOUTE la commande ne soldaient
    plus un commit -F ni un merge -C : "status" et "$D/m81.txt" devenaient distinctifs
    de "git -C $W commit -q -F $D/m81.txt && git -C $W status --short", et le chemin
    entier tenait "origin/fix/0.4.2" pour nomme. Les distinctifs viennent desormais du
    seul morceau qui court le geste.
    2026-12-08 lot 8 : une ecriture a cible inconnue ne se soldait plus en nommant son
    dossier : son nom de fichier est "<cible inconnue>", et le message de blocage dit
    "nomme le dossier <dossier> dans l entree". Un tel chemin est nomme quand la
    commande contient le nom de son dossier parent ; les autres chemins gardent la
    regle du lot 1 (nom de fichier seulement).
    2026-12-08 lot 10 : un mot commun a deux gestes soldait les deux ("auth alpha
    committed" soldait aussi le commit auth beta), et "not_app.py" soldait app.py par
    sous-chaine. Un nom de fichier est desormais nomme par sa borne de mot (pas une
    sous-chaine) ; un mot partage par plusieurs gestes en attente ne solde aucun d'eux
    a lui seul (names_gesture recoit shared/extra).
    2026-12-09 0.4.7 : une entree qui nommait l id d une session ne soldait que les
    commandes qu elle citait : 64 des 94 manques de la session f1183959 restaient ouverts.
    names_session reconnut l id entier, ou son prefixe de 8 caracteres hexadecimaux.
    2026-12-09 0.4.8 lot 21 : ce prefixe seul soldait tout par accident — 8 caracteres
    rencontres dans un texte sans rapport. names_session ne reconnait plus qu un CHAMP
    "Renvoi:" ou "Session:" dont la valeur porte l id complet (uuid) ; l id dans le titre
    ou un autre champ ne solde rien de plus.
    2026-12-08 lot 18 : la meme commande git merge --ff-only fix/0.4.0 lancee deux fois
    n'etait soldee par l'entree qui nommait fix/0.4.0 (le mot etait partage avec un autre
    geste en attente). Deux gestes au texte IDENTIQUE sont le meme geste repete : une
    entree qui nomme le geste entier — tous ses mots distinctifs et son verbe — les solde
    tous ; un geste dont l'entree ne nomme pas tous les mots distinctifs reste en attente.
"""

import os
import re
from typing import List, Any

# r1_rules.UNKNOWN_TARGET : l'écriture dont la cible vient d'une variable (2026-12-04).
# Le littéral est repris ici : entry_scope reste sans dépendance (r1_rules l'importe déjà).
UNKNOWN_TARGET = "<cible inconnue>"

# 2026-12-09 (0.4.8 lot 27) : l'entree "Demandes de la session" (requests_record.py), ecrite
# par la cloture scellee, enregistre les demandes de l'utilisateur. Elle ne solde aucun geste
# ni aucune decision : toute comparaison aux gestes l'ignore (settle, names_gesture,
# names_session, r1_rules.settles_decision). Son champ n'est jamais nomme Session ni Renvoi :
# ces deux champs soldent toutes les manques d'une session (close_check.py).
REQUESTS_TITLE = "Demandes de la session"


def is_requests_entry(text) -> bool:
    """True quand `text` est une entree de demandes : sa premiere ligne est le titre,
    nu (format des entrees lues par close_check.log_entries et r1_rules.entry_named) ou
    porte par son en-tete de journal `## [YYYY-MM-DD HH:MM] ` (format brut d'un log.md)."""
    if not isinstance(text, str):
        return False
    first = text.split("\n", 1)[0].strip()
    if first == REQUESTS_TITLE:
        return True
    m = re.match(r"^## \[\d{4}-\d\d-\d\d \d\d:\d\d\]\s*(.*)$", first)
    return bool(m and m.group(1).strip() == REQUESTS_TITLE)


def settle(write_paths: List[str], command: str) -> List[str]:
    """
    Retourne les chemins que l'entrée NE NOMME PAS.

    Un chemin est nomme si `command` contient son nom de fichier (os.path.basename)
    comme un mot exact — jamais comme une sous-chaine d'un nom plus long (2026-12-08,
    lot 10) : "not_app.py" ne nomme pas app.py, "myapp.py" ne nomme pas app.py.
    Le nom du dossier parent ne nomme plus le chemin : une entree "src/alpha.py" ne
    solde pas src/beta.py (2026-12-08, lot 1). Nommer le chemin complet nomme le fichier.

    Exception (2026-12-08, lot 8) : une écriture à cible inconnue se solde en nommant
    son dossier — son nom de fichier est exactement "<cible inconnue>", et le message
    de blocage demande justement de nommer ce dossier. Le chemin est nommé quand
    `command` contient os.path.basename(os.path.dirname(path)).

    Exception (2026-12-09, 0.4.8 lot 27) : une entree "Demandes de la session" ne solde
    aucun chemin : ses textes citent des demandes, jamais des écritures.

    Si `command` n'est pas une str, retourne une copie de `write_paths`.
    Ne lève jamais d'exception.
    """
    if not isinstance(command, str):
        return list(write_paths)
    if is_requests_entry(command):
        # 2026-12-09 (0.4.8 lot 27) : une entree de demandes ne nomme aucun chemin,
        # meme quand son texte porte le nom du fichier (le texte de la demande).
        return list(write_paths)

    result: List[str] = []
    for path in write_paths:
        try:
            basename = os.path.basename(path)
            if basename == UNKNOWN_TARGET:
                folder = os.path.basename(os.path.dirname(path))
                if not (folder and folder in command):
                    result.append(path)
            elif not (basename and re.search(
                    r"(?<![A-Za-z0-9_])" + re.escape(basename) + r"(?![A-Za-z0-9_])", command)):
                # 2026-12-08 lot 10 : le nom compte comme un mot, pas comme une sous-chaine
                result.append(path)
        except Exception:
            # En cas de chemin bizarre, on le considère comme non nommé (conservatif)
            result.append(path)

    return result


def unescape_double_quoted(text: Any) -> Any:
    """
    Applique les règles d'échappement bash pour les guillemets doubles.

    À l'intérieur de "..." : un backslash suivi de l'un des caractères $ ` " \
    est retiré (le caractère reste) ; tout autre backslash reste tel quel.

    Exemple : 'a \\$V b' (caractères : a, espace, backslash, $, V, espace, b)
    devient 'a $V b'.

    Si `text` n'est pas une str, le retourne tel quel.
    Ne lève jamais d'exception.
    """
    if not isinstance(text, str):
        return text

    # Les caractères qui "consomment" le backslash précédent dans bash ""
    special_chars = {'$', '`', '"', '\\'}

    result_chars = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == '\\' and i + 1 < n and text[i + 1] in special_chars:
            # On saute le backslash, on garde le caractère suivant
            result_chars.append(text[i + 1])
            i += 2
        else:
            result_chars.append(ch)
            i += 1

    return ''.join(result_chars)


GIT_VERBS = ("commit", "merge", "push", "rebase", "reset", "revert", "cherry-pick", "tag")


def _gesture_verb(tokens: List[str]) -> str:
    """Le verbe du geste : le mot qui suit "git" (commit, tag, push...); quand une option
    globale ou une commande composee se glisse entre les deux, c'est le premier verbe git
    connu apres un "git". Sans "git", le verbe est le premier mot."""
    git_positions = [i for i, tok in enumerate(tokens) if tok == "git"]
    verb = ""
    if git_positions:
        for i in git_positions:
            if i + 1 < len(tokens) and tokens[i + 1].lower() in GIT_VERBS:
                verb = tokens[i + 1].lower()
                break
        if not verb:
            # git -C /repo push : le verbe suit les options globales
            for i in git_positions:
                for tok in tokens[i + 1:]:
                    if tok.lower() in GIT_VERBS:
                        verb = tok.lower()
                        break
                if verb:
                    break
        if not verb and git_positions[0] + 1 < len(tokens):
            verb = tokens[git_positions[0] + 1].lower()
    else:
        verb = tokens[0].lower()
    return verb


WORD_PUNCT = ";,()\"'"
VAR_PREFIX = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def _plain_word(tok: str, verb: str) -> str:
    """Le mot d'un token, en minuscules : guillemets et ponctuation collees retires
    ("v.out;" devient "v.out"), prefixe VAR= d'une affectation retire ("O=/x/v.out"
    devient "/x/v.out", 2026-12-10 lot 42) : "" s'il compte moins de 4 caracteres,
    s'il est "git", le verbe, ou une option (commence par un tiret)."""
    word = tok.strip(WORD_PUNCT).lower()
    while VAR_PREFIX.match(word):
        word = word.split("=", 1)[1].strip(WORD_PUNCT)
    if len(word) < 4 or word == "git" or word == verb or word.startswith("-"):
        return ""
    return word


def _names_a_target(text: str, verb: str) -> bool:
    """True si text nomme une cible precise : un mot (minuscules, guillemets retires)
    qui porte un separateur de chemin ou d'identifiant (- . _ /) ou un chiffre —
    "feat-beta", "one.txt", "src/a.py". Un mot ordinaire ne nomme rien de precis."""
    for tok in text.split():
        word = _plain_word(tok, verb)
        if not word:
            continue
        if any(c in word for c in "-._/") or any(c.isdigit() for c in word):
            return True
    return False


PIECE_SEPARATORS = re.compile(r"&&|\|\||;|\||\n")
# options dont la valeur n'est pas un mot distinctif du geste (2026-12-08, lot 7)
GIT_VALUE_OPTIONS = frozenset(("-F", "--file", "-C", "-c", "--git-dir", "--work-tree"))


def _gesture_piece(tokens: List[str], gesture: str, verb: str) -> List[str]:
    """Le morceau de commande qui court le geste : coupe sur &&, ||, ;, | et saut de
    ligne ; le morceau ou "git" est suivi du verbe. Sans tel morceau, toute la commande
    compte (2026-12-08, lot 7)."""
    try:
        for piece in PIECE_SEPARATORS.split(gesture):
            ptoks = piece.split()
            if ptoks and "git" in ptoks and _gesture_verb(ptoks) == verb:
                return ptoks
    except Exception:
        pass
    return tokens


def _distinctive_words(tokens: List[str], verb: str) -> List[str]:
    """Les mots distinctifs du geste, dans SON morceau seulement (2026-12-08, lot 7) :
    la valeur qui suit -F, --file, -C, -c, --git-dir, --work-tree est ignoree, comme
    tout mot contenant "$". Un mot contenant "/" ne compte que par sa derniere partie
    apres le dernier "/" (au moins 4 caracteres, sinon le mot est ignore). Le reste de
    la regle du lot 1 ne change pas (au moins 4 caracteres, pas une option, pas git,
    pas le verbe ; un mot en snake_case est une action, pas une cible)."""
    words: List[str] = []
    skip_value = False
    for tok in tokens:
        if skip_value:
            skip_value = False
            continue
        if tok in GIT_VALUE_OPTIONS:
            skip_value = True
            continue
        word = _plain_word(tok, verb)
        if not word or "_" in word or "$" in word:
            continue
        if "/" in word:
            word = word.rsplit("/", 1)[-1]
            if len(word) < 4:
                continue
        words.append(word)
    return words


def distinctive_words(gesture: str) -> List[str]:
    """Les mots distinctifs d'un geste, selon la regle de names_gesture (morceau qui
    court le geste, options et "$" ignores). Retourne [] si gesture n'est pas une str.
    Sert a r1_rules pour savoir quels mots sont partages par plusieurs gestes en
    attente (2026-12-08, lot 10). Ne leve jamais d'exception."""
    if not isinstance(gesture, str):
        return []
    try:
        tokens = gesture.split()
        if not tokens:
            return []
        verb = _gesture_verb(tokens)
        return _distinctive_words(_gesture_piece(tokens, gesture, verb), verb)
    except Exception:
        return []


def names_gesture(gesture: str, text: str, shared=None, extra=None) -> bool:
    """
    Rend True si `text` nomme le geste.

    Le verbe du geste est rendu par _gesture_verb.

    Les mots distinctifs du geste viennent du seul morceau de commande qui court le
    geste (coupe sur &&, ||, ;, | et saut de ligne ; 2026-12-08, lot 7) : des mots d'au
    moins 4 caracteres qui ne sont ni "git", ni le verbe, ni une option (commence par un
    tiret), guillemets retires ("feat-beta", "origin", "main"...). La valeur qui suit
    -F, --file, -C, -c, --git-dir, --work-tree est ignoree, comme tout mot contenant "$".
    Un mot contenant "/" ne compte que par sa derniere partie ("origin/fix/0.4.2" est
    nomme par "0.4.2"). Un mot en snake_case ("write_file", "execute_sql") est une
    action, pas une cible : il compte comme le verbe, pas comme distinctif.

    2026-12-08 lot 1 : si le geste a au moins un mot distinctif, text doit en contenir
    un (minuscules). Le verbe seul ne solde plus un geste dont l'entree nomme une autre
    cible precise : quand aucun distinctif n'apparait, le verbe ne suffit que si text ne
    nomme aucune cible. Si le geste n'a aucun distinctif ("git tag v1"), le verbe suffit
    comme avant.

    2026-12-08 lot 10 (identite exacte) : `shared` est l'ensemble des mots distinctifs
    partages par au moins DEUX gestes distincts en attente ; `extra` ajoute des mots
    propres a ce geste (la cible complete d'un appel MCP, query comprise). Un mot
    partage ne solde aucun des gestes qui le portent a lui seul : si text ne rencontre
    que des mots partages, le geste reste en attente, meme si le verbe y apparait.
    shared=None (appelant sans gestes multiples) garde le comportement d'avant.

    2026-12-08 lot 18 (geste repete) : quand seuls des mots partages rencontrent text, le
    geste se solde neanmoins si text nomme le geste entier — chacun de ses mots distinctifs
    et son verbe. Deux gestes au texte IDENTIQUE sont le meme geste repete : une entree qui
    le nomme les solde tous. Un geste dont text ne nomme pas tous les mots distinctifs
    reste en attente (lot 10 preserve).

    2026-12-09 lot 27 : une entree "Demandes de la session" ne nomme jamais un geste.

    Ne leve jamais d'exception (text non str : False).
    """
    if not isinstance(gesture, str) or not isinstance(text, str):
        return False
    if is_requests_entry(text):
        # 2026-12-09 (0.4.8 lot 27) : une entree de demandes ne nomme aucun geste.
        return False
    try:
        tokens = gesture.split()
        if not tokens:
            return False

        verb = _gesture_verb(tokens)
        low = text.lower()

        # 2026-12-11 (lot 47) : le texte que close --check MONTRE solde le geste qu'il a montre.
        # L'affichage coupe un geste long a 120 caracteres ; une entree qui recopie mot pour mot
        # ce texte montre (espaces reduits a un) nomme exactement le geste demande, meme quand la
        # coupe tombe au milieu d'un mot et que les mots distinctifs tombent apres la coupe.
        # Mesure 11/12 sur une vraie session : l'entree recopiant le texte montre laissait le
        # geste du; une seconde entree etait necessaire.
        shown = " ".join(tokens)[:120]
        if shown and shown.lower() in " ".join(text.split()).lower():
            return True

        distinctive = _distinctive_words(_gesture_piece(tokens, gesture, verb), verb)
        if extra:
            distinctive = distinctive + [w for w in extra if isinstance(w, str) and w]

        if not distinctive:
            return bool(verb and verb in low)

        exclusive = [w for w in distinctive if not (shared and w in shared)]
        if any(word in low for word in exclusive):
            return True
        if shared and any(word in low for word in distinctive):
            # 2026-12-08 lot 10 : seuls des mots communs a plusieurs gestes ont rencontre
            # l'entree — aucun geste ne se solde la-dessus, le verbe ne rattrape pas.
            # 2026-12-08 lot 18 : sauf si l'entree nomme le geste entier — chacun de ses
            # mots distinctifs et son verbe. Deux gestes au texte IDENTIQUE sont le meme
            # geste repete : une entree qui le nomme les solde tous ("commit same settled"
            # solde les deux "git commit -q --allow-empty -m same", meme quand "same" porte
            # aussi un autre geste en attente). Un geste dont l'entree ne nomme pas tous les
            # mots distinctifs reste en attente : "auth alpha committed" ne solde toujours
            # pas "git commit -qm auth beta" (le mot "beta" manque).
            if all(word in low for word in distinctive) and verb and verb in low:
                return True
            return False
        if not (verb and verb in low):
            return False
        return not _names_a_target(text, verb)
    except Exception:
        return False


UUID_RE = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"


def names_session(session_id, text) -> bool:
    """
    Rend True si `text` renvoie la session `session_id` (2026-12-09, 0.4.8 lot 21).

    Le renvoi se DIT dans un CHAMP de l'entree : une ligne "Renvoi: ..." ou "Session: ..."
    dont la valeur porte l ID COMPLET (36 caracteres, format uuid), compte comme un mot
    exact (borne de mot). Un id complet rencontre ailleurs — dans le titre ou un autre
    champ — ne solde rien de plus qu'avant le lot 19 ; un prefixe de 8 caracteres
    hexadecimaux seul ne solde rien non plus : 8 caracteres ne sont pas une session, et
    rencontrer un id n'est pas renvoyer une session (audit 09/12 : 8 caracteres tombes par
    hasard dans un texte sans rapport soldaient toutes les manques de la session).

    La premiere ligne de `text` est le titre de l'entree : jamais un champ.
    `session_id` doit etre un uuid reel : un identifiant de test court ("s1") n'est pas
    une session et ne peut pas etre renvoyee par cette regle.

    2026-12-09 lot 27 : une entree "Demandes de la session" ne renvoie jamais une session.

    Ne leve jamais d'exception (texte ou id non str : False).
    """
    if not isinstance(session_id, str) or not isinstance(text, str):
        return False
    if is_requests_entry(text):
        # 2026-12-09 (0.4.8 lot 27) : l'entree de demandes porte l id de sa session dans
        # Demandes-de, jamais dans Session ou Renvoi : elle ne solde aucune manque.
        return False
    try:
        sid = session_id.strip()
        if not re.fullmatch(UUID_RE, sid):
            return False
        champ = re.compile(r"^\s*(renvoi|session)\s*:\s*(.*)$", re.IGNORECASE)
        for line in text.split("\n")[1:]:
            m = champ.match(line)
            if not m:
                continue
            if re.search(r"(?<![0-9A-Za-z_])" + re.escape(sid) + r"(?![0-9A-Za-z_])",
                         m.group(2), re.IGNORECASE):
                return True
        return False
    except Exception:
        return False


if __name__ == "__main__":
    import sys

    def _autotest():
        cases = [
            (names_gesture("git commit -qm feat-a", "feature a committed"), True),
            (names_gesture("git tag v1", "typo fixed"), False),
            (names_gesture("git push origin main", "pushed main"), True),
            # 2026-12-08 lot 1 : une entree ne solde que le geste qu'elle nomme
            (names_gesture("git commit -qm feat-beta", "commit feat-alpha"), False),
            (names_gesture("git commit -qm feat-beta", "commit feat-beta"), True),
            (names_gesture("git tag v1", "tagged v1"), True),
            # 2026-12-08 lot 7 : les distinctifs viennent du morceau qui court le geste
            (names_gesture("git -C $W commit -q -F $D/m81.txt && git -C $W log --oneline -1 && git -C $W status --short",
                           "commit 0.4.1 : gesture_text"), True),
            (names_gesture("git -C /a/b/sealwiki-public merge --ff-only origin/fix/0.4.2",
                           "git merge --ff-only de fix/0.4.2 dans main"), True),
            (names_gesture("git commit -qm feat-beta", "commit feat-alpha"), False),
            (settle(["/p/src/a.py", "/p/src/b.py"], "src/a.py"), ["/p/src/b.py"]),
            # 2026-12-08 lot 8 : une cible inconnue se solde en nommant son dossier
            (settle(["/p/proj/<cible inconnue>"], "commandes de banc dans proj"), []),
            (settle(["/p/proj/<cible inconnue>"], "commandes de banc ailleurs"),
             ["/p/proj/<cible inconnue>"]),
            (settle(["/p/src/a.py", "/p/src/b.py"], "src/a.py"), ["/p/src/b.py"]),
        ]
        failures = 0
        for num, (got, expected) in enumerate(cases, 1):
            if got == expected:
                print("PASS %d: attendu %s obtenu %s" % (num, expected, got))
            else:
                print("FAIL %d: attendu %s obtenu %s" % (num, expected, got))
                failures += 1
        return 0 if failures == 0 else 1

    if "--autotest" in sys.argv:
        sys.exit(_autotest())
    print("usage: entry_scope.py --autotest")
    sys.exit(2)
