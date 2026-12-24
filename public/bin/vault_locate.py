import os
import sys
import subprocess
import tempfile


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
    target = os.path.expanduser(lines[0])
    return os.path.isabs(target) and not os.path.exists(target)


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


def _autotest():
    T = os.path.realpath(tempfile.mkdtemp())

    FILES = ["cible/wiki/log.md", "plat/log.md", "plat/SCHEMA.md",
             "c/vault/log.md", "d/wiki/log.md", "e/vault/log.md"]
    DIRS = ["e/src/deep", "rien", "a", "b"]

    seal = "<!-- chain history sha256=" + "0" * 64 + " -->\n"
    for rel in FILES:
        path = os.path.join(T, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write("x\n" + (seal if rel == "d/wiki/log.md" else ""))

    for rel in DIRS:
        os.makedirs(os.path.join(T, rel), exist_ok=True)

    MEMOIRE_A = "# commentaire\n" + os.path.join(T, "cible") + "\n"
    MEMOIRE_B = os.path.join(T, "plat") + "\n"
    MEMOIRE_C = "# relatif\n./vault\n"

    with open(os.path.join(T, "a", ".memoire"), "w", encoding="utf-8") as f:
        f.write(MEMOIRE_A)
    with open(os.path.join(T, "b", ".memoire"), "w", encoding="utf-8") as f:
        f.write(MEMOIRE_B)
    with open(os.path.join(T, "c", ".memoire"), "w", encoding="utf-8") as f:
        f.write(MEMOIRE_C)

    os.makedirs(os.path.join(T, "_pycache"), exist_ok=True)

    def run(folder_arg=None):
        cmd = [sys.executable, "-I", os.path.abspath(__file__)]
        if folder_arg is not None:
            cmd.append(folder_arg)
        env = os.environ.copy()
        env["PYTHONPYCACHEPREFIX"] = os.path.join(T, "_pycache")
        for k in list(env.keys()):
            if k.startswith("GIT_"):
                del env[k]
        proc = subprocess.run(cmd, capture_output=True, text=True, env=env)
        return proc.stdout.strip(), proc.returncode

    all_pass = True

    # Epreuve 1
    exp1a = repr((os.path.realpath(os.path.join(T, "a")),
                  os.path.realpath(os.path.join(T, "cible", "wiki"))))
    exp1b = repr((os.path.realpath(os.path.join(T, "b")),
                  os.path.realpath(os.path.join(T, "plat"))))
    got1a, rc1a = run(os.path.join(T, "a"))
    got1b, rc1b = run(os.path.join(T, "b"))
    ok = (got1a == exp1a and rc1a == 0 and got1b == exp1b and rc1b == 0)
    if ok:
        print(f"PASS test1: {exp1a} | {exp1b}")
    else:
        print(f"FAIL test1: expected {exp1a} | {exp1b} got {got1a} | {got1b}")
        all_pass = False

    # Epreuve 2
    exp2a = repr((os.path.realpath(os.path.join(T, "c")),
                  os.path.realpath(os.path.join(T, "c", "vault"))))
    exp2b = repr((os.path.realpath(os.path.join(T, "d")),
                  os.path.realpath(os.path.join(T, "d", "wiki"))))
    got2a, rc2a = run(os.path.join(T, "c"))
    got2b, rc2b = run(os.path.join(T, "d"))
    ok = (got2a == exp2a and rc2a == 0 and got2b == exp2b and rc2b == 0)
    if ok:
        print(f"PASS test2: {exp2a} | {exp2b}")
    else:
        print(f"FAIL test2: expected {exp2a} | {exp2b} got {got2a} | {got2b}")
        all_pass = False

    # Epreuve 3
    exp3 = repr((os.path.realpath(os.path.join(T, "e")),
                 os.path.realpath(os.path.join(T, "e", "vault"))))
    got3, rc3 = run(os.path.join(T, "e", "src", "deep"))
    ok = (got3 == exp3 and rc3 == 0)
    if ok:
        print(f"PASS test3: {exp3}")
    else:
        print(f"FAIL test3: expected {exp3} got {got3}")
        all_pass = False

    # Epreuve 4
    exp4 = repr((os.path.realpath(os.path.join(T, "plat")),
                 os.path.realpath(os.path.join(T, "plat"))))
    got4, rc4 = run(os.path.join(T, "plat"))
    ok = (got4 == exp4 and rc4 == 0)
    if ok:
        print(f"PASS test4: {exp4}")
    else:
        print(f"FAIL test4: expected {exp4} got {got4}")
        all_pass = False

    # Epreuve 5
    exp5 = repr(("", ""))
    got5a, rc5a = run(os.path.join(T, "rien"))
    got5b, rc5b = run(None)
    ok = (got5a == exp5 and rc5a == 0 and rc5b == 2)
    if ok:
        print(f"PASS test5: {exp5} exit0; no-args exit2")
    else:
        print(f"FAIL test5: expected {exp5} exit0; no-args exit2 got {got5a} exit{rc5a}; no-args exit{rc5b}")
        all_pass = False

    # Epreuve 6 : la remontée s'arrête au premier dossier contenant .git (racine du dépôt)
    os.makedirs(os.path.join(T, "outer", "vault"), exist_ok=True)
    with open(os.path.join(T, "outer", "vault", "log.md"), "w", encoding="utf-8") as f:
        f.write("x\n")
    with open(os.path.join(T, "outer", ".memoire"), "w", encoding="utf-8") as f:
        f.write("vault\n")
    os.makedirs(os.path.join(T, "outer", "repo", ".git"), exist_ok=True)
    os.makedirs(os.path.join(T, "outer", "repo", "sub"), exist_ok=True)
    exp6 = repr(("", ""))
    got6, rc6 = run(os.path.join(T, "outer", "repo", "sub"))
    ok = (got6 == exp6 and rc6 == 0)
    if ok:
        print(f"PASS test6: {exp6}")
    else:
        print(f"FAIL test6: expected {exp6} got {got6} exit{rc6}")
        all_pass = False

    # Epreuve 7 : hors dépôt git, la remontée continue jusqu'au vault
    os.makedirs(os.path.join(T, "o4", "vault"), exist_ok=True)
    with open(os.path.join(T, "o4", "vault", "log.md"), "w", encoding="utf-8") as f:
        f.write("x\n")
    os.makedirs(os.path.join(T, "o4", "x", "y"), exist_ok=True)
    exp7 = repr((os.path.realpath(os.path.join(T, "o4")),
                 os.path.realpath(os.path.join(T, "o4", "vault"))))
    got7, rc7 = run(os.path.join(T, "o4", "x", "y"))
    ok = (got7 == exp7 and rc7 == 0)
    if ok:
        print(f"PASS test7: {exp7}")
    else:
        print(f"FAIL test7: expected {exp7} got {got7} exit{rc7}")
        all_pass = False

    # Epreuve 8 : un .git FICHIER (worktree git, submodule) est une frontiere, comme un dossier .git
    os.makedirs(os.path.join(T, "outer8", "vault"), exist_ok=True)
    with open(os.path.join(T, "outer8", "vault", "log.md"), "w", encoding="utf-8") as f:
        f.write("x\n")
    with open(os.path.join(T, "outer8", ".memoire"), "w", encoding="utf-8") as f:
        f.write("vault\n")
    os.makedirs(os.path.join(T, "outer8", "repo8"), exist_ok=True)
    with open(os.path.join(T, "outer8", "repo8", ".git"), "w", encoding="utf-8") as f:
        f.write("gitdir: ../.git/modules/repo8\n")
    os.makedirs(os.path.join(T, "outer8", "repo8", "sub8"), exist_ok=True)
    exp8 = repr(("", ""))
    got8, rc8 = run(os.path.join(T, "outer8", "repo8", "sub8"))
    ok = (got8 == exp8 and rc8 == 0)
    if ok:
        print(f"PASS test8: {exp8}")
    else:
        print(f"FAIL test8: expected {exp8} got {got8} exit{rc8}")
        all_pass = False

    # Epreuve 9 (2026-12-19, 0.5.4) : un .memoire dans le dossier personnel ne couvre PAS les
    # projets en dessous. Vecu : ~/.memoire envoyait DINO dans le journal de sealwiki.
    H = os.path.join(T, "maison")
    os.makedirs(os.path.join(H, "PROJETS", "dino"), exist_ok=True)
    with open(os.path.join(H, ".memoire"), "w", encoding="utf-8") as f:
        f.write(os.path.join(T, "plat") + "\n")
    env9 = os.environ.copy()
    env9["HOME"] = H
    env9["PYTHONPYCACHEPREFIX"] = os.path.join(T, "_pycache")
    for k in list(env9.keys()):
        if k.startswith("GIT_"):
            del env9[k]
    got9 = [subprocess.run([sys.executable, "-I", os.path.abspath(__file__), d], capture_output=True,
                           text=True, env=env9).stdout.strip()
            for d in (os.path.join(H, "PROJETS", "dino"), H)]
    if got9 == [repr(("", "")), repr(("", ""))]:
        print("PASS test9: ~/.memoire ignore (projet en dessous et ~ lui-meme)")
    else:
        print(f"FAIL test9: expected ('', '') twice, got {got9}")
        all_pass = False

    return 0 if all_pass else 1


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["--autotest"]:
        sys.exit(_autotest())
    elif len(args) == 1:
        print(repr(resolve(args[0])))
        sys.exit(0)
    else:
        print("usage: vault_locate.py DIR | --autotest", file=sys.stderr)
        sys.exit(2)
