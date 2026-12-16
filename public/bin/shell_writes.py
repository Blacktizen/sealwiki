"""
NAME
    shell_writes - Détection des écritures filesystem issues d'une commande Bash.

READS
    journal_guard.write_targets
    r1_rules.is_log_call
    r1_rules.counts_as_write
    r1_rules.has_vault
    r1_rules.wrapped_payloads
    shell_split.split_segments

WRITES
    (rien)

PITFALLS
    2026-12-03 une écriture faite par le terminal (sed -i, >, tee, rm, python en ligne) n'était pas un geste R1 : seuls Edit/Write l'étaient.
    2026-12-08 une écriture cachée dans sh -c / bash -c / eval / echo | sh était invisible, et une commande contenant un appel journal_add rendait [] : elle masquait l'écriture posée à côté de cet appel.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    import journal_guard
    import r1_rules
    import shell_split
except Exception:  # pragma: no cover - defensive import guard
    journal_guard = None
    r1_rules = None
    shell_split = None


def terminal_writes(command: str, cwd: str, depth: int = 3) -> list[str]:
    """
    Retourne les chemins absolus qu'une commande Bash écrit dans un projet à vault,
    dans l'ordre, sans doublon.

    Règles :
    - command non str ou vide ⇒ [].
    - Une commande qui contient un appel de journal (r1_rules.is_log_call) ne rend plus [] :
      elle est coupée sur ;, &&, || et le saut de ligne, les morceaux qui sont des appels de
      journal sont ignorés, les écritures des autres morceaux comptent (2026-12-08).
    - Les textes cachés dans sh -c, bash -c, zsh -c, eval ou un echo pipé à sh sont jugés
      aussi, dans le même cwd (r1_rules.wrapped_payloads), trois niveaux au plus.
    - targets = journal_guard.write_targets("Bash", {"command": morceau}, cwd or os.getcwd()).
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
        working_dir = cwd or os.getcwd()
        seen = set()
        result = []

        def add(target):
            if target == "<unknown>":
                if r1_rules.has_vault(working_dir):
                    path = os.path.join(working_dir, r1_rules.UNKNOWN_TARGET)
                    if path not in seen:
                        seen.add(path)
                        result.append(path)
            elif r1_rules.counts_as_write(target, working_dir) and target not in seen:
                seen.add(target)
                result.append(target)

        pieces = [command]
        text, run_bodies = journal_guard.lift(command)  # code held by a heredoc is data (lot 58)
        if r1_rules.is_log_call(command) and shell_split is not None:
            # an entry written in the same command must not hide the writes beside it (2026-12-08)
            pieces = [piece for piece in shell_split.split_segments(text)
                      if not r1_rules.is_log_call(piece)] + run_bodies
        for piece in pieces:
            for target in journal_guard.write_targets("Bash", {"command": piece}, working_dir):
                add(target)

        if depth > 0:
            for payload in [w for t in [text] + run_bodies for w in r1_rules.wrapped_payloads(t)]:
                for path in terminal_writes(payload, working_dir, depth - 1):
                    add(path)

        return result

    except Exception:
        return []


def _autotest():
    import shutil
    import tempfile

    base = os.path.realpath(tempfile.mkdtemp(prefix="sealwiki-shell-writes-"))
    proj = os.path.join(base, "proj")
    os.makedirs(os.path.join(proj, "vault"))
    journal = "python3 " + os.path.join(os.path.dirname(os.path.abspath(__file__)), "journal_add.py")

    def full(name):
        return os.path.realpath(os.path.join(proj, name))

    cases = [
        # 1: a write hidden in bash -c is a write
        (terminal_writes("bash -c 'echo secret > b.txt'", proj), [full("b.txt")]),
        # 2: a write hidden in sh -c, and in an echo piped to sh
        (terminal_writes("sh -c 'echo x > g.txt'", proj), [full("g.txt")]),
        (terminal_writes("echo 'echo x > h.txt' | sh", proj), [full("h.txt")]),
        # 3: a write beside a journal call in the same command still counts
        (terminal_writes("echo hack > d.txt; " + journal + " --vault " + os.path.join(proj, "vault")
                         + " --title \"note\" --field Decision=nothing", proj), [full("d.txt")]),
        # 4: a lone journal call writes nothing R1 must see
        (terminal_writes(journal + " --vault " + os.path.join(proj, "vault")
                         + " --title \"note\" --field Decision=nothing", proj), []),
        # 5: nothing written, nothing to report; an unreadable command is left to the snapshots (0.5)
        (terminal_writes("ls -la", proj), []),
        (terminal_writes("echo 'unterminated", proj), []),
        (terminal_writes("", proj), []),
        (terminal_writes(None, proj), []),
    ]

    failures = 0
    for num, (got, expected) in enumerate(cases, 1):
        if got == expected:
            print("PASS %d: attendu %s obtenu %s" % (num, expected, got))
        else:
            print("FAIL %d: attendu %s obtenu %s" % (num, expected, got))
            failures += 1
    shutil.rmtree(base, ignore_errors=True)
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    if "--autotest" in sys.argv:
        sys.exit(_autotest())
    print("usage: shell_writes.py --autotest")
    sys.exit(2)
