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
"""

import os
from typing import List, Any


def settle(write_paths: List[str], command: str) -> List[str]:
    """
    Retourne les chemins que l'entrée NE NOMME PAS.

    Un chemin est "nommé" si `command` contient (sous-chaîne, sensible à la casse) :
      - son nom de fichier (os.path.basename), OU
      - le nom de son dossier parent (os.path.basename(os.path.dirname(path)))
        lorsque ce nom fait au moins 3 caractères.

    Si `command` n'est pas une str, retourne une copie de `write_paths`.
    Ne lève jamais d'exception.
    """
    if not isinstance(command, str):
        return list(write_paths)

    result: List[str] = []
    for path in write_paths:
        try:
            basename = os.path.basename(path)
            named = False

            if basename and basename in command:
                named = True
            else:
                parent_dir = os.path.basename(os.path.dirname(path))
                if len(parent_dir) >= 3 and parent_dir in command:
                    named = True

            if not named:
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


def names_gesture(gesture: str, text: str) -> bool:
    """
    Rend True si `text` nomme le geste.

    Le verbe du geste est le mot qui suit "git" (commit, tag, push...); quand une option
    globale ou une commande composee se glisse entre les deux, c'est le premier verbe git
    connu apres un "git". Sans "git", le verbe est le premier mot.

    True si text, mis en minuscules, contient le verbe (sous-chaine : "pushed" contient
    "push"), ou contient un des autres mots du geste d'au moins 4 caracteres qui ne
    commence pas par un tiret.

    Ne leve jamais d'exception (text non str : False).
    """
    if not isinstance(gesture, str) or not isinstance(text, str):
        return False
    try:
        tokens = gesture.split()
        if not tokens:
            return False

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

        low = text.lower()
        if verb and verb in low:
            return True
        for tok in tokens:
            word = tok.lower()
            if len(word) >= 4 and not word.startswith("-") and word in low:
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
