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
