#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""init_cmd.py - subcommands init and check of sealwiki: mount a vault in a project, verify its chain."""

import datetime
import os
import shlex
import subprocess
import sys

BIN = os.path.dirname(os.path.abspath(__file__))
if BIN not in sys.path:
    sys.path.insert(0, BIN)

import chain_rules
import seal_cmd
import subject_rules
import vault_new


def _git_env():
    """Environment without any GIT_ variable."""
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def _ensure_gitignore(project):
    """List .sealwiki/ in the project's .gitignore: create the file if missing, never twice.

    sealwiki's own local state (chained git hooks, gaps) must never reach git (lot 5, 2026-12-08).
    """
    path = os.path.join(project, ".gitignore")
    try:
        with open(path, "r", encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except OSError:
        lines = []
    if any(line.strip() == ".sealwiki/" for line in lines):
        return
    text = "\n".join(lines)
    if text and not text.endswith("\n"):
        text += "\n"
    text += ".sealwiki/\n"
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def init(project, name):
    """Mount a vault in project. Return (code, lines)."""
    project = os.path.abspath(project)
    home = vault_new.place(project)
    vault = os.path.join(home, "vault")
    import vault_locate
    link, parent = os.path.join(project, ".memoire"), vault_locate.resolve(os.path.dirname(project))[1]
    if os.path.isdir(os.path.join(project, ".git")) and os.path.isfile(link) and parent \
            and os.path.realpath(vault_locate.resolve(project)[1] or os.sep) == os.path.realpath(parent):
        os.remove(link)  # a repository joined to the project around it, now asked to be a project of its own (0.5.9)
    if (os.path.isdir(vault) and os.listdir(vault)) or os.path.exists(link):
        return (3, ["REFUS : vault déjà présent : " + vault])
    env = _git_env()
    top = subprocess.run(["git", "-C", project, "rev-parse", "--show-toplevel"], capture_output=True, text=True, env=env)
    above = top.returncode == 0 and os.path.realpath(top.stdout.strip()) != os.path.realpath(project) \
        and subprocess.run(["git", "-C", project, "check-ignore", "-q", "."], env=env).returncode != 0
    if top.returncode != 0 or (not above and not os.path.exists(os.path.join(project, ".git"))):
        if subprocess.run(["git", "-C", project, "init", "-q"], env=env).returncode != 0:
            return (4, ["ÉCHEC : git init dans " + project])
    today = datetime.date.today().isoformat()
    try:
        vault_new.create(home, name, today)
    except FileExistsError:
        return (3, ["REFUS : vault déjà présent : " + vault])
    with open(os.path.join(project, ".memoire"), "w", encoding="utf-8") as handle:
        handle.write(os.path.relpath(vault, project) + "\n")
    _ensure_gitignore(project)  # .sealwiki/ (hooks chaines, manques) reste hors de git (lot 5)
    if above:  # a sub-folder of a repository: no nested repository, and that repository keeps its own hooks (0.5.9)
        return (0, ["INIT FAIT : " + vault + " (" + name + ")"])
    import hooks_chain  # existing git hooks are chained, git errors reported (2026-12-03)
    # 2026-12-24 (0.5.9): the folder name is never written in the hook (a "$" in it was executed, a renamed project
    # refused every commit), and a plugin updated or removed never blocks the user's commits
    own = shlex.quote(os.path.join(BIN, "sealwiki.py"))
    own = ("if [ -f " + own + " ]; then python3 " + own + " check --project \"$(git rev-parse --show-toplevel)\"; code=$?; "
           "[ $code -eq 0 ] || [ $code -eq 3 ] || exit $code; fi")  # 3: this branch holds no memory, nothing to check
    code, lines = hooks_chain.install(project, own, env)
    if code != 0:
        return (code, lines)
    return (0, ["INIT FAIT : " + vault + " (" + name + ")"] + lines)


def check(project):
    """Verify the seal chain of project/vault/log.md. Return (code, lines)."""
    import vault_locate
    project = os.path.abspath(project)
    vault = vault_locate.resolve(project)[1] or os.path.join(project, "vault")
    log_path = os.path.join(vault, "log.md")
    if not os.path.isfile(log_path):
        return (3, ["CHECK : pas de journal sous " + vault])
    with open(log_path, "r", encoding="utf-8") as handle:
        text = handle.read()
    ok, n, bad, reason = chain_rules.verify(text)
    if not ok:
        return (4, ["CHECK ROUGE : chaîne cassée à l'entrée " + str(bad) + " (" + reason + ")",
                    "Pour corriger sans perdre une seule entrée : sealwiki.py repair --project " + shlex.quote(project)])
    dups = subject_rules.duplicates(text)
    if dups:
        return (5, ["CHECK ROUGE : sujet " + s + " : " + str(count) + " entrées actives"
                    for s, count in dups])
    code, lignes = seal_cmd.verify_manifest(project)
    if code != 0:
        return (code, lignes)
    return (0, ["CHECK OK : " + str(n) + " entrées scellées"])
