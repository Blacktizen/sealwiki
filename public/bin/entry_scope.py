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
"""

import os
from typing import List, Any


def settle(write_paths: List[str], command: str) -> List[str]:
    """
    Retourne les chemins que l'entrée NE NOMME PAS.

    Un chemin est "nommé" si `command` contient (sous-chaîne, sensible à la casse)
    son nom de fichier (os.path.basename). Le nom du dossier parent ne nomme plus
    le chemin : une entrée "src/alpha.py" ne solde pas src/beta.py (2026-12-08, lot 1).

    Si `command` n'est pas une str, retourne une copie de `write_paths`.
    Ne lève jamais d'exception.
    """
    if not isinstance(command, str):
        return list(write_paths)

    result: List[str] = []
    for path in write_paths:
        try:
            basename = os.path.basename(path)
            if not (basename and basename in command):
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


def _plain_word(tok: str, verb: str) -> str:
    """Le mot d'un token, en minuscules, guillemets retires : "" s'il compte moins de
    4 caracteres, s'il est "git", le verbe, ou une option (commence par un tiret)."""
    word = tok.strip("\"'").lower()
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


def names_gesture(gesture: str, text: str) -> bool:
    """
    Rend True si `text` nomme le geste.

    Le verbe du geste est rendu par _gesture_verb.

    Les mots distinctifs du geste sont ses mots d'au moins 4 caracteres qui ne sont ni
    "git", ni le verbe, ni une option (commence par un tiret), guillemets retires
    ("feat-beta", "origin", "main"...). Un mot en snake_case ("write_file", "execute_sql")
    est une action, pas une cible : il compte comme le verbe, pas comme distinctif.

    2026-12-08 lot 1 : si le geste a au moins un mot distinctif, text doit en contenir
    un (minuscules). Le verbe seul ne solde plus un geste dont l'entree nomme une autre
    cible precise : quand aucun distinctif n'apparait, le verbe ne suffit que si text ne
    nomme aucune cible. Si le geste n'a aucun distinctif ("git tag v1"), le verbe suffit
    comme avant.

    Ne leve jamais d'exception (text non str : False).
    """
    if not isinstance(gesture, str) or not isinstance(text, str):
        return False
    try:
        tokens = gesture.split()
        if not tokens:
            return False

        verb = _gesture_verb(tokens)
        low = text.lower()

        distinctive = []
        for tok in tokens:
            word = _plain_word(tok, verb)
            if not word or "_" in word:
                continue
            distinctive.append(word)

        if not distinctive:
            return bool(verb and verb in low)

        if any(word in low for word in distinctive):
            return True
        if not (verb and verb in low):
            return False
        return not _names_a_target(text, verb)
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
