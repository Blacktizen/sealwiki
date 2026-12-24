"""
NAME: hooks_chain
READS: git config core.hooksPath, fichiers exécutables dans le dossier de crochets précédent
WRITES: <projet>/.sealwiki/hooks/pre-commit, wrappers pour les autres crochets, git config core.hooksPath
PITFALLS: « 2026-12-03 init écrasait core.hooksPath : les crochets existants (pre-commit, Husky, Lefthook) ne tournaient plus, et les codes de retour de git étaient ignorés »
"""

import os
import shlex
import subprocess
from typing import Dict, List, Tuple


def previous_hooks_dir(project: str, env: Dict[str, str]) -> str:
    result = subprocess.run(
        ["git", "-C", project, "config", "--get", "core.hooksPath"],
        capture_output=True,
        text=True,
        env=env,
    )
    if result.returncode == 0 and result.stdout.strip():
        path = os.path.expanduser(result.stdout.strip())
        if not os.path.isabs(path):
            path = os.path.join(project, path)
        return os.path.abspath(path)
    return os.path.abspath(os.path.join(project, ".git", "hooks"))


def install(project: str, own_command: str, env: Dict[str, str]) -> Tuple[int, List[str]]:
    try:
        hooks_dir = os.path.join(project, ".sealwiki", "hooks")
        os.makedirs(hooks_dir, exist_ok=True)

        prev = previous_hooks_dir(project, env)
        if os.path.realpath(prev) == os.path.realpath(hooks_dir):
            prev = None

        chained: List[str] = []

        if prev and os.path.isdir(prev):
            for name in sorted(os.listdir(prev)):
                old_path = os.path.join(prev, name)
                if (
                    os.path.isfile(old_path)
                    and os.access(old_path, os.X_OK)
                    and not name.endswith(".sample")
                ):
                    if name == "pre-commit":
                        chained.append(name)
                    else:
                        wrapper_path = os.path.join(hooks_dir, name)
                        with open(wrapper_path, "w") as f:
                            f.write(f'#!/bin/sh\nexec {shlex.quote(os.path.abspath(old_path))} "$@"\n')
                        os.chmod(wrapper_path, 0o755)
                        chained.append(name)

        pre_commit_path = os.path.join(hooks_dir, "pre-commit")
        content = "#!/bin/sh\n" + own_command + ("\n" if own_command.startswith("if ") else " || exit $?\n")
        if "pre-commit" in chained and prev:
            content += "exec " + shlex.quote(os.path.join(prev, "pre-commit")) + ' "$@"\n'
        with open(pre_commit_path, "w") as f:
            f.write(content)
        os.chmod(pre_commit_path, 0o755)

        result = subprocess.run(
            ["git", "-C", project, "config", "core.hooksPath", ".sealwiki/hooks"],
            capture_output=True,
            text=True,
            env=env,
        )
        if result.returncode != 0:
            return (4, ["ÉCHEC : git config core.hooksPath : " + result.stderr.strip()])

        messages = ["core.hooksPath -> .sealwiki/hooks"]
        if chained:
            messages.append(
                "crochets existants chaînés : " + ", ".join(chained) + " (depuis " + prev + ")"
            )
        return (0, messages)

    except Exception as exc:
        return (4, ["ÉCHEC : installation des crochets : " + type(exc).__name__ + ": " + str(exc)])
