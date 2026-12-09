#!/usr/bin/env python3
"""
write_guard.py — PreToolUse hook for Claude Code (sealwiki).

Refuses tool calls that write, delete, move, or disarm protected sealwiki files.
"""

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

# Ensure local modules are importable
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import journal_guard
import session_log


# 2026-12-09 (0.4.8 lot 22): the text a command hands to another shell -- bash -c, sh -c, zsh -c,
# eval -- is a command like the one that wraps it. It is cut into segments and judged by the same
# rule, recursively (three wrappings deep at most, like the gestures in r1_rules.py). A git wipe
# wrapped in bash -c passed every guard: "bash -c 'git reset --hard'" reached neither the git
# branch below (the segment starts with bash) nor journal_guard.touched (no path visible).
WRAP_SHELLS = ("sh", "bash", "zsh")
WRAP_DEPTH = 3


def _wrapped_text(seg):
    """The text a bash -c, sh -c, zsh -c or eval segment hands to the shell, outer quotes dropped;
    None when the segment is not such a wrapper or shlex cannot read it."""
    try:
        words = shlex.split(seg)
    except ValueError:
        return None
    for i, word in enumerate(words):
        name = word.rsplit("/", 1)[-1]
        if name in WRAP_SHELLS and i + 2 < len(words) and words[i + 1] == "-c":
            return words[i + 2]
        if name == "eval" and i + 1 < len(words):
            return " ".join(words[i + 1:])
    return None


def _git_only_segments(segments, depth):
    """True when every segment is git (or cd/pushd/popd), the text wrapped in bash -c, sh -c,
    zsh -c or eval expanded recursively."""
    import shell_split
    for seg in segments:
        inner = _wrapped_text(seg) if depth > 0 else None
        if inner is not None:
            if not _git_only_segments(shell_split.split_segments(inner), depth - 1):
                return False
            continue
        # Allow git, git ..., cd ..., pushd ..., popd ...
        if seg == 'git' or seg.startswith('git '):
            continue
        if seg.startswith('cd ') or seg.startswith('pushd ') or seg.startswith('popd '):
            continue
        return False
    return True


def is_git_only(command: str) -> bool:
    """
    Return True if the command consists ONLY of git (and cd/pushd/popd) operations.
    Cut on &&, ||, ;, |, & and newlines, quotes respected. Each non-empty segment must start with
    "git " or be exactly "git", or start with "cd ", "pushd ", or "popd ", or be a bash -c, sh -c,
    zsh -c or eval whose wrapped text is itself git-only (2026-12-09, 0.4.8 lot 22).
    Any redirection character (>, <) anywhere in the command makes it NOT git-only.
    """
    if not command or not isinstance(command, str):
        return False

    # Any redirection disqualifies
    if '>' in command or '<' in command:
        return False

    import shell_split
    return _git_only_segments(shell_split.split_segments(command), WRAP_DEPTH)


def refusal(reason: str) -> str:
    """The PreToolUse JSON that refuses the call."""
    return json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason
        }
    })


# 2026-12-09 (0.4.8 lot 20): git commands that can rewrite the working tree. A command made only of
# git never reaches journal_guard.touched (P5), so "git checkout -- vault/log.md" passed every guard,
# erased a sealed journal entry and left close --check green. They are judged here, refused like a
# direct write to a protected path. Every other git command (commit, push, log, diff, status, add,
# branch, switch, merge, fetch, pull) passes as before.
GIT_WIPE = {"checkout", "restore", "rm", "mv", "stash", "clean", "reset"}
GIT_WIPE_STATUS = {"reset", "stash", "clean"}  # judged on git status when no path is named
STASH_READERS = ("list", "show", "drop")       # stash verbs that leave the working tree alone
SEALWIKI_DIR_NAME = ".sealwiki"


def _git_path_words(rest):
    """The words of a git sub-command that name paths: plain words, plus everything after a --."""
    if "--" in rest:
        after = rest[rest.index("--") + 1:]
        before = rest[:rest.index("--")]
    else:
        after, before = [], rest
    return after + [w for w in before if not w.startswith("-")]


def _status_dirty(base, cwd):
    """Paths shown by git status --porcelain that name a vault journal or a .sealwiki file.
    Used for the commands that rewrite everything they cover: git reset --hard, git stash,
    git clean, and a checkout of a branch that names no path."""
    try:
        import snap_writes
        r = subprocess.run(["git", "-C", base, "status", "--porcelain", "-uall", "-z"],
                           capture_output=True, timeout=8, cwd=cwd)
    except Exception:
        return []
    if r.returncode != 0 or not r.stdout:
        return []
    hits = []
    for rel in snap_writes._listed(r.stdout):
        parts = rel.replace("\\", "/").split("/")
        if any(p.casefold() == SEALWIKI_DIR_NAME for p in parts):
            hits.append(os.path.join(base, rel))
        elif journal_guard.is_vault_journal(os.path.join(base, rel)):
            hits.append(os.path.join(base, rel))
    return hits


def _git_segments(text, depth):
    """The git segments of a command: its own git segments plus the git segments of every text
    wrapped in bash -c, sh -c, zsh -c or eval, recursively (2026-12-09, 0.4.8 lot 22)."""
    import shell_split
    out = []
    for seg in shell_split.split_segments(text):
        if seg == "git" or seg.startswith("git "):
            out.append(seg)
        if depth > 0:
            inner = _wrapped_text(seg)
            if inner is not None:
                out.extend(_git_segments(inner, depth - 1))
    return out


def git_rewrites_protected(command, protected, cwd):
    """Paths a git-only command can rewrite: a protected path, a folder holding one, or a folder
    of .sealwiki. [] when the command rewrites nothing protected.
    For git reset --hard, git stash, git clean and a checkout of a branch that names no path, the
    refusal needs git status to show vault/log.md or a .sealwiki file modified or not tracked.
    The git segments hidden in bash -c, sh -c, zsh -c or eval are judged like direct ones."""
    import git_vault_rules
    hits = []
    for seg in _git_segments(str(command), WRAP_DEPTH):
        try:
            words = shlex.split(seg)
        except ValueError:
            hits.append("<unknown>")
            continue
        parsed = git_vault_rules.parse_git(words[1:], cwd)
        sub = parsed["sub"]
        if not sub or sub[0] not in GIT_WIPE:
            continue
        verb, rest = sub[0], sub[1:]
        if verb == "reset" and not any(w in ("--hard", "--keep", "--merge") for w in rest):
            continue  # git reset --soft/--mixed moves HEAD only
        if verb == "stash":
            action = next((w for w in rest if not w.startswith("-")), "push")
            if action in STASH_READERS:
                continue
        if verb == "rm" and "--cached" in rest:
            continue  # the index only: the working tree stays as it is
        base = parsed["worktree"] if parsed["worktree"] is not None else parsed["dir"]
        if base is None:
            hits.append("<unknown>")  # git -C <unreadable>: judged fail closed
            continue
        named = []
        for word in _git_path_words(rest):
            full = git_vault_rules._resolve(word, base)
            parts = full.replace("\\", "/").split("/")
            if any(p.casefold() == SEALWIKI_DIR_NAME for p in parts):
                named.append(full)
                continue
            if journal_guard.is_protected(full, protected, cwd):
                named.append(full)
                continue
            if os.path.isdir(full) and journal_guard.tree_holds_protected(full, protected, cwd):
                named.append(full)
        for path in named:
            if path not in hits:
                hits.append(path)
        if named:
            continue
        # no path named (or none that exists as a path): the whole tree the command covers
        status_verbs = verb in GIT_WIPE_STATUS or (
            verb in ("checkout", "restore") and not any(os.path.exists(git_vault_rules._resolve(w, base))
                                                       for w in _git_path_words(rest)))
        if status_verbs:
            for path in _status_dirty(base, cwd):
                if path not in hits:
                    hits.append(path)
    return hits


def main() -> int:
    # --notice mode
    if len(sys.argv) > 1 and sys.argv[1] == '--notice':
        print("NAME")
        print("    write_guard — PreToolUse hook protecting sealwiki files")
        print()
        print("READS")
        print("    stdin: JSON {tool_name, tool_input, cwd, ...}")
        print("    env: SEALWIKI_HOME (optional)")
        print("    modules: journal_guard, session_log (same directory)")
        print()
        print("WRITES")
        print("    stdout: JSON refusal on violation or error; nothing otherwise")
        print()
        print("EXAMPLE")
        print("    echo '{\"tool_name\":\"Write\",\"tool_input\":{\"file_path\":\"/home/user/.sealwiki/journal/2026-01-01.md\"},\"cwd\":\"/home/user\"}' | python write_guard.py")
        print()
        print("PITFALLS")
        print("    2026-12-03 journal_guard.py n'était appelé par aucun crochet : dans le plugin l'assistant pouvait couper R1 via preferences.json ou réécrire un journal de session")
        print("    2026-12-03 git -C, cd puis git, ou git lancé depuis public/bin était refusé dans le dépôt source : une commande faite uniquement de git (et de cd) passe")
        print("    2026-12-09 git checkout -- vault/log.md effacait une entree scellee sans que rien ne se declenche : une commande git qui peut reecrire un chemin protege est refusee, comme une ecriture directe")
        print("    2026-12-09 le dossier des journaux de session cree ou inscriptible est verifie d abord : sans lui R1 ne voit rien, la garde refuse au lieu de laisser passer")
        print("    2026-12-09 bash -c git reset --hard passait : le texte passe a bash -c, sh -c, zsh -c ou eval est coupe et juge comme une commande directe, recursivement")
        return 0

    # Read JSON from stdin
    try:
        raw = sys.stdin.read()
        if not raw.strip():
            # Empty input — not a tool call we care about
            return 0
        payload = json.loads(raw)
    except Exception as e:
        # Fall-closed: any JSON/parsing error -> refusal
        reason = f"sealwiki: write guard error: {e}"
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason
            }
        }))
        return 0

    # Payload must be an object
    if not isinstance(payload, dict):
        reason = "sealwiki: write guard error: payload is not an object"
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason
            }
        }))
        return 0

    tool_name = payload.get("tool_name")
    tool_input = payload.get("tool_input", {})
    cwd = payload.get("cwd", os.getcwd())

    # Only intercept relevant tools
    relevant_tools = {"Bash", "Write", "Edit", "MultiEdit", "NotebookEdit"}
    if tool_name not in relevant_tools:
        return 0

    # 2026-12-09 (0.4.8 lot 20): first, can the session log be written at all? When its folder
    # cannot be created or written, R1 records nothing and every later check is blind: close here.
    try:
        log_root = os.path.abspath(session_log.sessions_root())
    except Exception as e:
        print(refusal(f"sealwiki: write guard error: {e}"))
        return 0
    if not session_log.root_ready(log_root):
        print(refusal("sealwiki: refused: SESSION LOG UNAVAILABLE: " + log_root
                      + " - R1 cannot record anything here. Make this folder writable "
                      "(SEALWIKI_SESSIONS or SEALWIKI_HOME) before working."))
        return 0

    # Determine SEALWIKI_HOME
    home_env = os.environ.get("SEALWIKI_HOME", "").strip()
    if home_env:
        home = home_env
    else:
        home = os.path.join(os.path.expanduser("~"), ".sealwiki")

    # Build protected paths list
    try:
        protected = journal_guard.protected_paths(home, {})
    except Exception as e:
        reason = f"sealwiki: write guard error: {e}"
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason
            }
        }))
        return 0

    # Add session log roots if not already present
    try:
        sessions_root = os.path.abspath(session_log.sessions_root())
        anchors_root = os.path.abspath(session_log.anchors_root())
    except Exception as e:
        reason = f"sealwiki: write guard error: {e}"
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason
            }
        }))
        return 0

    for p in (sessions_root, anchors_root):
        if p not in protected:
            protected.append(p)

    # For Bash, check segment cap first
    command = None
    if tool_name == "Bash":
        command = tool_input.get("command") if isinstance(tool_input, dict) else None
        try:
            journal_guard.check_segment_cap(command)
        except journal_guard.TooManySegments as e:
            reason = f"sealwiki: refused: {e}"
            print(json.dumps({
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": reason
                }
            }))
            return 0
        except Exception as e:
            reason = f"sealwiki: write guard error: {e}"
            print(json.dumps({
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": reason
                }
            }))
            return 0

        # P5: a command made only of git (and cd) is not judged by journal_guard.touched: it is
        # judged here, where a git command that can rewrite a protected path is refused like a
        # direct write to it (2026-12-09, 0.4.8 lot 20). Every other git command passes as before.
        if command and is_git_only(command):
            try:
                wipe = git_rewrites_protected(command, protected, cwd)
            except Exception as e:
                print(refusal(f"sealwiki: write guard error: {e}"))
                return 0
            if wipe:
                cited = wipe[:3]
                paths_str = ", ".join(cited)
                if len(wipe) > 3:
                    paths_str += f" (+{len(wipe) - 3} more)"
                print(refusal("sealwiki: refused: git command can rewrite protected paths: " + paths_str))
                return 0
            return 0

    # Check for protected path hits
    try:
        hits = journal_guard.touched(tool_name, tool_input, protected, cwd)
    except Exception as e:
        reason = f"sealwiki: write guard error: {e}"
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason
            }
        }))
        return 0

    if hits:
        # Cite at most 3 paths
        cited = hits[:3]
        paths_str = ", ".join(cited)
        if len(hits) > 3:
            paths_str += f" (+{len(hits) - 3} more)"
        reason = f"sealwiki: refused: protected paths touched: {paths_str}"
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": reason
            }
        }))
        return 0

    # No violation — allow
    return 0


if __name__ == "__main__":
    if "--autotest" not in sys.argv:
        import i18n
        i18n.install()  # English unless the user or the system is French (0.3.0)
    sys.exit(main())
