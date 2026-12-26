import os


def is_memory(vault):
    """True for a memory folder: it holds a log.md or a SCHEMA.md, or it is empty (being created). Another tool's
    vault/ (Hashicorp, Ansible) is not ours (2026-12-24, 0.5.9): taking it for ours left the user stuck."""
    if not os.path.isdir(vault):
        return False
    if os.path.isfile(os.path.join(vault, "log.md")) or os.path.isfile(os.path.join(vault, "SCHEMA.md")):
        return True
    try:
        return not os.listdir(vault)
    except OSError:
        return True


def _sealed(vault):
    """A wiki/ folder is ours only with a sealed log or a SCHEMA.md: a wiki/log.md can be the user's own page."""
    log = os.path.join(vault, "log.md")
    if not os.path.isfile(log):
        return False
    if os.path.isfile(os.path.join(vault, "SCHEMA.md")):
        return True
    try:
        with open(log, "r", encoding="utf-8", errors="replace") as handle:
            return any(line.startswith("<!-- chain ") for line in handle)
    except OSError:
        return True


def _main_checkout(folder):
    """The folder a git worktree was made from, "" when this is not a worktree."""
    try:
        with open(os.path.join(folder, ".git"), "r", encoding="utf-8") as handle:
            own = os.path.join(folder, handle.readline().split(":", 1)[1].strip())
        with open(os.path.join(own, "commondir"), "r", encoding="utf-8") as handle:
            return os.path.dirname(os.path.normpath(os.path.join(own, handle.read().strip())))
    except (OSError, IndexError, ValueError):
        return ""


def vault_of(folder):
    if not folder:
        return ""
    memoire = os.path.join(folder, ".memoire")
    if os.path.isfile(memoire):
        try:
            with open(memoire, "r", encoding="utf-8") as f:
                for line in f:
                    stripped = line.strip()
                    if stripped and not stripped.startswith("#"):
                        target = os.path.expanduser(stripped)
                        if not os.path.isabs(target):
                            target = os.path.join(folder, target)
                        target = os.path.normpath(target)
                        target = os.path.abspath(target)
                        main = _main_checkout(folder) if not os.path.exists(target) and not os.path.isabs(os.path.expanduser(stripped)) else ""
                        if main:  # a worktree: the memory is not in git, it stays beside the first checkout (0.6.0)
                            target = os.path.normpath(os.path.join(main, stripped))
                        if not os.path.exists(target):  # a renamed project, already seen under its new name
                            import projets_connus
                            target = projets_connus.moved_to(target)
                        if os.path.isfile(os.path.join(target, "wiki", "log.md")):
                            return os.path.join(target, "wiki")
                        if os.path.isfile(os.path.join(target, "vault", "log.md")):
                            return os.path.join(target, "vault")
                        if os.path.isfile(os.path.join(target, "log.md")):
                            return target
                        break
        except OSError:
            pass
    if is_memory(os.path.join(folder, "vault")):
        return os.path.join(folder, "vault")
    if _sealed(os.path.join(folder, "wiki")):
        return os.path.join(folder, "wiki")
    if os.path.isfile(os.path.join(folder, "SCHEMA.md")) and os.path.isfile(os.path.join(folder, "log.md")):
        return folder
    return ""


def closed_here(folder):
    """True when the .memoire of this folder says "none", or names a memory that is not there any more."""
    try:
        with open(os.path.join(folder, ".memoire"), "r", encoding="utf-8") as handle:
            lines = [l.strip() for l in handle if l.strip() and not l.startswith("#")]
    except (OSError, ValueError):
        return False
    if not lines:
        return False
    if lines[0].lower() in ("none", "aucune"):
        return True
    word = os.path.normpath(os.path.expanduser(lines[0]))
    if not os.path.isabs(word) and not word.startswith("..") and os.path.exists(os.path.join(folder, ".git")):
        return False  # a clone: the memory stayed on the computer it was made on, this copy starts its own (0.6.0)
    return not os.path.exists(os.path.join(folder, word))


def resolve(folder):
    if folder is None or folder == "":
        return ("", "")
    current = os.path.abspath(folder)
    home = os.path.abspath(os.path.expanduser("~"))
    under_home = current == home or current.startswith(home + os.sep)
    while True:
        # 2026-12-19 (0.5.4) : le dossier personnel n'est jamais un projet. Son .memoire ou son
        # vault couvrait tous les dossiers en dessous (DINO ecrivait dans le journal de sealwiki).
        if under_home and current == home:
            return ("", "")
        vault = vault_of(current)
        if vault != "":
            if vault == current and vault_of(os.path.dirname(current)) == current:
                return (os.path.dirname(current), vault)
            return (current, vault)
        if closed_here(current):  # "none", or a memory that moved: never the memory of the parent (0.5.9)
            return ("", "")
        if os.path.exists(os.path.join(current, ".git")):
            # 2026-12-08 lot 5 : un .git FICHIER (worktree git, submodule) est une frontiere
            # comme un dossier .git : le projet attache ne remonte pas au vault du parent.
            return ("", "")
        if under_home and current == home:
            return ("", "")
        parent = os.path.dirname(current)
        if parent == current:
            return ("", "")
        current = parent
