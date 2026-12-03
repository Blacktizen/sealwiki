"""
NAME
    shell_writes - Détection des écritures filesystem issues d'une commande Bash.

READS
    journal_guard.write_targets
    r1_rules.is_log_call
    r1_rules.counts_as_write
    r1_rules.has_vault

WRITES
    (rien)

PITFALLS
    2026-12-03 une écriture faite par le terminal (sed -i, >, tee, rm, python en ligne) n'était pas un geste R1 : seuls Edit/Write l'étaient.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    import journal_guard
    import r1_rules
except Exception:  # pragma: no cover - defensive import guard
    journal_guard = None
    r1_rules = None


def terminal_writes(command: str, cwd: str) -> list[str]:
    """
    Retourne les chemins absolus qu'une commande Bash écrit dans un projet à vault,
    dans l'ordre, sans doublon.

    Règles :
    - command non str ou vide ⇒ [].
    - r1_rules.is_log_call(command) ⇒ [].
    - targets = journal_guard.write_targets("Bash", {"command": command}, cwd or os.getcwd()).
    - Pour chaque cible :
        * "<unknown>" ⇒ ajouter os.path.join(cwd, "<cible inconnue>") seulement si
          r1_rules.has_vault(cwd).
        * sinon ajouter la cible si r1_rules.counts_as_write(cible, cwd).
    - Toute exception ⇒ [] (ne jamais faire planter le garde R1).
    """
    if not isinstance(command, str) or not command:
        return []

    if journal_guard is None or r1_rules is None:
        return []

    try:
        if r1_rules.is_log_call(command):
            return []

        working_dir = cwd or os.getcwd()
        targets = journal_guard.write_targets("Bash", {"command": command}, working_dir)

        seen = set()
        result = []

        for target in targets:
            if target == "<unknown>":
                if r1_rules.has_vault(working_dir):
                    path = os.path.join(working_dir, "<cible inconnue>")
                    if path not in seen:
                        seen.add(path)
                        result.append(path)
            else:
                if r1_rules.counts_as_write(target, working_dir):
                    if target not in seen:
                        seen.add(target)
                        result.append(target)

        return result

    except Exception:
        return []
