"""local_only.py - the memory of a project is personal: it stays on this computer and never reaches GitHub (0.6.0).

A new memory holds a .gitignore that ignores everything, so git never sees it. A push that would send a memory to a
remote server is refused by git itself: arm() puts push_hook.py in the git folder of each project. A memory that an
older sealwiki put in git is taken out by `sealwiki.py keep-local`. The copies are made by memory_copy.py."""
import json
import os
import re
import shlex
import subprocess

BIN = os.path.dirname(os.path.abspath(__file__))
# "[!/]*" and not "*": git ignores everything the same way, but the grep and ripgrep of the assistant, which obey "*",
# would find nothing in the memory; .ignore says it to ripgrep, git does not read it
ALL = "[!/]*"
IGNORE = "# the memory of this project stays on this computer: never in git\n" + ALL + "\n"


def git(folder, *args, index=""):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") or k.startswith(("GIT_AUTHOR", "GIT_COMMITTER"))}
    if index:
        env["GIT_INDEX_FILE"] = index
    try:
        done = subprocess.run(["git", "-C", folder] + list(args), capture_output=True, text=True, errors="replace", env=env, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def tracked(vault):
    """True when git holds files of this memory."""
    return bool(git(vault, "ls-files", "--", "."))


def hide(vault):
    """Git never sees this memory, but a search does. One that git already holds is left as it is: keep-local is the
    user's choice."""
    path, seen = os.path.join(vault, ".gitignore"), os.path.join(vault, ".ignore")
    text = _text(path)
    lines = text.splitlines()
    if ALL in lines and os.path.exists(seen) or ALL not in lines and tracked(vault):
        return
    try:
        if ALL not in lines:
            kept = "\n".join(l for l in lines if l != "*" and l + "\n" not in IGNORE)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write((kept.rstrip("\n") + "\n" if kept.strip() else "") + IGNORE)
        if not os.path.exists(seen):
            with open(seen, "w", encoding="utf-8") as handle:
                handle.write("!*\n")
    except OSError:
        pass


# --- where git keeps a project

def checkouts(folder):
    """[(top, git folder)] of the checkout that holds this folder, then of the main one. Runs no program."""
    here = os.path.realpath(folder)
    while not os.path.lexists(os.path.join(here, ".git")):
        if os.path.dirname(here) == here:
            return []
        here = os.path.dirname(here)
    dot = os.path.join(here, ".git")
    if os.path.isdir(dot):
        return [(here, dot)] if os.path.exists(os.path.join(dot, "HEAD")) else []
    try:
        with open(dot, "r", encoding="utf-8") as handle:
            own = os.path.normpath(os.path.join(here, handle.readline().split(":", 1)[1].strip()))
    except (OSError, IndexError, ValueError):
        return []
    if not os.path.isdir(own):
        return []
    common = _common(own)
    return [(here, own)] + ([(os.path.dirname(common), common)] if common != own and os.path.basename(common) == ".git" else [])


def _common(gitdir):
    """The git folder all the worktrees of a repository share."""
    try:
        with open(os.path.join(gitdir, "commondir"), "r", encoding="utf-8") as handle:
            return os.path.normpath(os.path.join(gitdir, handle.read().strip()))
    except OSError:
        return gitdir


def memories(top, *more):
    """The memories that live in this very checkout, as paths git understands."""
    import projets_connus
    found = {v for v in more if v} | {str(p.get("vault") or "") for p in projets_connus.known()}
    top, out = os.path.realpath(top), set()
    for vault in found:
        real = os.path.realpath(vault) if vault else ""
        if (real == top or real.startswith(top + os.sep)) and (checkouts(real) or [("",)])[0][0] == top:
            out.add(os.path.relpath(real, top))
    return sorted(out)


# --- the push

HOOK = """#!/bin/sh
# sealwiki: the memory of a project never leaves this computer
base="$(git rev-parse --git-common-dir)"
refs="$(cat)"
if [ -f "$base/sealwiki/push_hook.py" ] && command -v python3 >/dev/null 2>&1; then
  printf '%s\\n' "$refs" | python3 -I "$base/sealwiki/push_hook.py" "$@" || exit 1
fi
NEXT
[ -x "$next" ] || exit 0
if [ -n "$refs" ]; then printf '%s\\n' "$refs" | "$next" "$@"; else "$next" "$@" </dev/null; fi
"""
KEPT = 'next="$base/hooks/pre-push.before-sealwiki"'
# the folder the project gave its hooks, read when they run: Husky, or the user, may change it at any time
THEIRS = """dir="$(git config --type=path --get-all core.hooksPath | grep -v '/sealwiki/hooks$' | tail -n 1)"
[ -n "$dir" ] || dir="$base/hooks"
next="$dir/$(basename "$0")\""""
PASS = '#!/bin/sh\n# sealwiki: the hook of the project, unchanged\nbase="$(git rev-parse --git-common-dir)"\n' + THEIRS + '\n[ -x "$next" ] || exit 0\nexec "$next" "$@"\n'
NAMES = ("applypatch-msg pre-applypatch post-applypatch pre-commit pre-merge-commit prepare-commit-msg commit-msg post-commit "
         "pre-rebase post-checkout post-merge post-rewrite pre-auto-gc sendemail-validate").split()
MARK = "# sealwiki: the "


def _text(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return ""


def _write(path, text, mode=0o644):
    if _text(path) == text and os.access(path, os.X_OK) == bool(mode & 0o100):
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    draft = path + "." + str(os.getpid())
    with open(draft, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.chmod(draft, mode)
    os.replace(draft, path)


def _leave_old_place(top):
    """Before 0.6.0 the hooks were in .sealwiki/hooks, which git clean erases: give the project its own ones back."""
    old, before = os.path.join(top, ".sealwiki", "hooks"), ""
    for name in os.listdir(old) if os.path.isdir(old) else ():
        for word in re.findall(r"^exec (.+) \"\$@\"$", _text(os.path.join(old, name)), re.M):
            before = os.path.dirname(shlex.split(word)[0])
    if before and not before.endswith("/.git/hooks"):
        git(top, "config", "core.hooksPath", os.path.relpath(before, top) if before.startswith(top + os.sep) else before)
    else:
        git(top, "config", "--unset-all", "core.hooksPath")


def arm(folder, light=False):
    """Git refuses, in this repository, a push that would carry a memory. light: nothing is done when it is already
    armed. Return "" or what went wrong."""
    found = checkouts(folder)
    if not found:
        return ""
    top, common = found[0][0], _common(found[0][1])
    note = os.path.join(common, "sealwiki", "push_hook.json")
    try:
        code = _text(os.path.join(BIN, "push_hook.py"))
        ours, plain = os.path.join(common, "sealwiki", "hooks"), os.path.join(common, "hooks", "pre-push")
        used = git(top, "config", "--get", "core.hooksPath")  # what git obeys, wherever it is written
        if light and (used == ours and os.path.exists(os.path.join(ours, "pre-push")) if used else MARK in _text(plain) + _text(plain + ".legacy")) and _text(os.path.join(common, "sealwiki", "push_hook.py")) == code and os.path.exists(note):
            return ""
        import i18n
        import projets_connus
        import vault_locate
        known = [str(p.get("vault") or "") for p in projets_connus.known()]
        rels = [r for t, _g in found for r in memories(t, vault_locate.resolve(folder)[1], vault_locate.resolve(t)[1])]
        try:
            old = json.loads(_text(note) or "{}")
        except ValueError:
            old = {}
        new = {"rels": sorted(set(old.get("rels", [])) | set(rels)),
               "ids": sorted(set(old.get("ids", [])) | ({projets_connus.memory_id(v) for v in known + [vault_locate.resolve(folder)[1]] if v} - {""})),
               "refused": i18n.tr(REFUSED + _command(found[-1][0]) + REGROUP), "unsure": i18n.tr(UNSURE), "fetch": i18n.tr(FETCH)}
        for vault in {os.path.join(t, r) for t, _g in found for r in new["rels"]}:
            if os.path.isfile(os.path.join(vault, "log.md")):
                hide(vault)
        _write(note, json.dumps(new, ensure_ascii=False, indent=1))
        _write(os.path.join(common, "sealwiki", "push_hook.py"), code)
        config = os.path.join(common, "config")
        if git(top, "config", "--file", config, "--get", "core.hooksPath") == ".sealwiki/hooks":
            _leave_old_place(top)
        asked = [p for p in (git(top, "config", "--get-all", "core.hooksPath") or "").split("\n") if p and not p.endswith("/sealwiki/hooks")]
        included = "sealwiki/config" in (git(top, "config", "--file", config, "--get-all", "include.path") or "").split("\n")
        if asked or re.search(r'husky|core\.hooksPath', _text(os.path.join(top, "package.json"))):
            # the project has its hooks elsewhere (Husky, a folder shared by every repository): ours stand in front of
            # them, by a setting read after its own, which a new `npm install` does not undo
            for name in NAMES:
                _write(os.path.join(ours, name), PASS, 0o755)
            _write(os.path.join(ours, "pre-push"), HOOK.replace("NEXT", THEIRS), 0o755)
            git(top, "config", "--file", os.path.join(common, "sealwiki", "config"), "core.hooksPath", ours)
            if not included and git(top, "config", "--file", config, "--add", "include.path", "sealwiki/config") is None:
                return "git config include.path"
            if git(top, "config", "--get", "core.hooksPath") != ours:  # the settings of a worktree are read after ours
                own = os.path.join(found[0][1], "config.worktree")
                if os.path.exists(own):
                    git(top, "config", "--file", own, "--add", "include.path", os.path.join(common, "sealwiki", "config"))
                if git(top, "config", "--get", "core.hooksPath") != ours:
                    return "core.hooksPath"
            return ""
        if included:
            git(top, "config", "--file", config, "--unset-all", "include.path", "^sealwiki/config$")
        hook = plain
        if MARK in _text(hook + ".legacy") and MARK not in _text(hook):
            _write(hook + ".legacy", HOOK.replace("NEXT", KEPT), 0o755)  # pre-commit put itself in front and calls ours
            return ""
        if os.path.lexists(hook) and MARK not in _text(hook):
            kept = hook + ".before-sealwiki"
            if os.path.lexists(kept):  # another hook took our place since: the older one is never lost
                os.replace(kept, kept + "." + str(int(os.stat(kept).st_mtime)))
            os.replace(hook, kept)
        _write(hook, HOOK.replace("NEXT", KEPT), 0o755)
    except (OSError, ValueError) as error:
        return str(error)
    return ""


def arm_known():
    """Every known project, once per version: a push can start in any of them."""
    import projets_connus
    for project in projets_connus.known():
        arm(str(project.get("vault") or project["root"]), light=True)


REFUSED = "sealwiki : envoi refusé, la mémoire du projet partirait avec (%FILE%, commit %COMMIT%). Elle est personnelle et ne quitte jamais cet ordinateur. Pour la sortir de git sans rien perdre : "
REGROUP = " ; si des commits pas encore envoyés la contiennent, envoie leur travail sans elle, après accord de l'utilisateur : git checkout <ta branche> ; git fetch ; git checkout -b envoi <branche distante> ; git merge --squash <ta branche> ; git rm -rq --cached --ignore-unmatch <dossier de la mémoire> ; git commit ; vérifie que git diff --stat <branche distante> HEAD -- . ':!<dossier de la mémoire>' ne montre que ce travail (s'il ne montre rien, n'envoie pas) ; git push origin envoi:<nom de la branche sur le serveur>. Fais fusion, git rm et commit dans une seule commande."
FETCH = " Le dépôt distant a des commits que ce dossier ne connaît pas encore : essaie d'abord git fetch, puis relance l'envoi."
UNSURE = "sealwiki : envoi refusé, impossible de vérifier que la mémoire du projet ne part pas avec : "


def _calls(command, cwd):
    """[(folder, words after git)] of the git and gh calls of a command, moves between folders followed."""
    out, here = [], cwd
    for part in re.split(r"[;&|\n()]+", command):
        try:
            words = shlex.split(part)
        except ValueError:
            words = part.replace('"', " ").replace("'", " ").split()
        while words and (re.match(r"\w+=", words[0]) or words[0] in ("sudo", "env", "command", "time", "nohup", "rtk", "then", "do", "!", "{")):
            words.pop(0)
        if not words:
            continue
        folder = lambda w, base: os.path.normpath(os.path.join(base, os.path.expanduser(os.path.expandvars(w))))
        head = os.path.basename(words[0])
        if head == "cd" and len(words) > 1:
            here = folder(words[1], here)
        elif head == "gh":
            out.append((here, words))
        elif head == "git":
            where, rest = here, words[1:]
            while rest and rest[0].startswith("-"):
                if rest[0] == "-C" and len(rest) > 1:
                    where = folder(rest[1], where)
                rest = rest[2 if rest[0] in ("-C", "-c", "--git-dir", "--work-tree") else 1:]
            if rest:
                out.append((where, rest))
    return out


def _carries(top):
    """True when git holds, or ever held, a memory of this repository."""
    import vault_locate
    rels = memories(top, vault_locate.resolve(top)[1])
    return bool(rels) and bool(git(top, "ls-files", "--", *rels) or git(top, "log", "--all", "-n", "1", "--format=%h", "--", *rels))


def refusal(command, cwd):
    """Before a command that may push: the hook of git is put in place, it is the judge. Refused here: only what
    goes around it. Return why, or ""."""
    if not isinstance(command, str) or not re.search(r"push|\bgh\b", command):
        return ""
    cwd = cwd or os.getcwd()
    calls = _calls(command, cwd)
    for folder in {cwd} | {f for f, _w in calls}:
        wrong = arm(folder)
        if wrong and _carries(checkouts(folder)[0][0]):
            return UNSURE + wrong
    said = re.sub(r"""(\s(-m|--message)[ =]?|\becho\s+)("[^"]*"|'[^']*')|\becho\s[^;&|\n]*""", " ", command)  # words, not a command
    hidden = "journal_add" not in command and re.search(r"\bgit\b[^;&|\n]*\bpush\b[^;&|\n]*--no-verify", said)  # also inside bash -c, timeout, if
    calls += [(f, ["around"]) for f in {cwd} | {f for f, _w in calls}] if hidden else []
    for folder, words in calls:
        if words[0] == "gh" and words[1:2] in (["gist"], ["release"]):
            import projets_connus
            for word in words[2:] + re.findall(r"[^\s\"'|;&<>]+", command):
                path = os.path.realpath(os.path.join(folder, os.path.expanduser(word)))
                if any(p.get("vault") and (path + os.sep).startswith(os.path.realpath(p["vault"]) + os.sep) for p in projets_connus.known()):
                    return "sealwiki : envoi refusé, ce fichier est dans la mémoire du projet (" + word + "). Elle est personnelle et ne quitte jamais cet ordinateur."
        around = words == ["around"] or "push" in words and re.search(r"core\.hookspath|include\.path", command, re.I)
        top = (checkouts(folder) or [("",)])[0][0]
        if around and top and (_carries(top) or re.search(r"add\s[^;&|]*(-f\b|--force)", command)):
            return "sealwiki : envoi refusé : git a déjà contenu la mémoire du projet, relance l'envoi sans contourner les crochets de git (--no-verify, core.hooksPath)."
    return ""


def _command(root):
    return "python3 " + shlex.quote(os.path.join(BIN, "sealwiki.py")) + " keep-local --project " + shlex.quote(root)


# --- the close, and taking a memory out of git

def ignore(top, line):
    """A line of .git/info/exclude: ignored on this computer, without touching the .gitignore of the user."""
    path = os.path.join(_common(checkouts(top)[0][1]), "info", "exclude")
    text = _text(path)
    if line not in text.splitlines():
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(("" if not text or text.endswith("\n") else "\n") + line + "\n")


def after_close(project):
    """The lines a close adds: the second copy, and a word when git still holds the memory."""
    import vault_locate
    root, vault = vault_locate.resolve(os.path.abspath(project))
    if not vault:
        return []
    hide(vault)
    arm(vault)
    import memory_copy
    memory_copy.sync(vault, full=True)
    out = [] if memory_copy.in_home(root, vault) else ["COPIE DE SECOURS IMPOSSIBLE : " + os.path.join(os.environ.get("SEALWIKI_HOME") or os.path.expanduser("~/.sealwiki"), "copies")]
    if tracked(vault):
        out.append("MÉMOIRE ENCORE DANS GIT : elle partirait avec un envoi sur GitHub. Dis-le à l'utilisateur et propose : " + _command(root))
    return out


def keep_local(project):
    """Take the memory out of git, without touching the files on disk. Return (code, lines)."""
    import memory_copy
    import vault_locate
    root, vault = vault_locate.resolve(os.path.abspath(project))
    if not vault:
        return 3, ["REFUS : aucune mémoire dans " + project]
    arm(vault)
    memory_copy.sync(vault)
    if not tracked(vault):
        hide(vault)
        return 0, ["La mémoire est déjà hors de git"]
    if not memory_copy.in_home(root, vault):
        return 4, ["REFUS : la copie de secours n'a pas pu être faite, rien n'est changé"]
    top = git(vault, "rev-parse", "--show-toplevel")
    rel = os.path.relpath(os.path.realpath(vault), os.path.realpath(top))
    out_too = [rel] + [r for r in (os.path.relpath(os.path.join(os.path.realpath(root), ".memoire"), os.path.realpath(top)),) if git(top, "ls-files", "--", r)]
    for state in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "rebase-merge", "rebase-apply"):
        if os.path.exists(os.path.join(top, git(top, "rev-parse", "--git-path", state) or "?")):
            return 4, ["REFUS : une fusion git est en cours, rien n'est changé"]
    if git(top, "ls-tree", "-r", "--name-only", "HEAD", "--", *out_too):  # its own commit, made aside: what the user staged stays staged
        index = os.path.join(git(top, "rev-parse", "--absolute-git-dir"), "sealwiki-index")
        try:
            tree = "" if git(top, "read-tree", "HEAD", index=index) is None else (
                None if git(top, "rm", "-r", "-q", "--cached", "--ignore-unmatch", "--", *out_too, index=index) is None else git(top, "write-tree", index=index))
            made = git(top, "commit-tree", tree, "-p", "HEAD", "-m", "Project memory kept on this computer only") if tree else ""
            if not made or git(top, "update-ref", "HEAD", made) is None:
                return 4, ["REFUS : git n'a pas pu sortir la mémoire, rien n'est changé"]
        finally:
            if os.path.exists(index):
                os.remove(index)
    if git(top, "rm", "-r", "-q", "--cached", "-f", "--", *out_too) is None:
        return 4, ["REFUS : git n'a pas pu sortir la mémoire du prochain commit ; elle est intacte sur le disque"]
    hide(vault)
    if len(out_too) > 1:
        ignore(top, "/" + out_too[1])
    memory_copy.sync(vault)  # from now on this copy is the good one, whatever old commit is looked at
    out = ["FAIT : la mémoire est sortie de git, elle reste sur le disque (" + vault + ")"]
    if git(top, "log", "-n", "1", "--format=%h", "--remotes", "--", rel):
        out.append("À DIRE À L'UTILISATEUR : les anciennes versions déjà envoyées la contiennent encore ; seule une réécriture de l'historique les efface.")
    elif git(top, "log", "-n", "1", "--format=%h", "HEAD~1", "--", rel):
        out.append("À DIRE À L'UTILISATEUR : d'anciens commits, jamais envoyés, la contiennent encore ; un envoi sera refusé tant qu'ils ne sont pas regroupés sans elle.")
    return 0, out
