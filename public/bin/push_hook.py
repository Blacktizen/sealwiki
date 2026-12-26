#!/usr/bin/env python3
"""push_hook.py - run by git before each push (pre-push): refuses to send the memory of a project to a server (0.6.0).

Git itself says which commits leave, so aliases, scripts, tags, worktrees and pushes typed by the user are all seen.
local_only.arm() copies this file into the git folder of the project, beside push_hook.json: it imports nothing of
sealwiki, and keeps working when the plugin is updated or removed."""
import json
import os
import re
import subprocess
import sys


def git(*args, given=None):
    """(worked, output) of a git command run where the push runs."""
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    try:
        done = subprocess.run(["git"] + list(args), input=given, capture_output=True, text=True, errors="replace", env=env)
    except OSError:
        return False, ""
    return done.returncode == 0, done.stdout


def is_local(url):
    return url.startswith(("/", ".", "~", "file:")) or (":" not in url and "@" not in url)


def on_this_computer(name, url):
    """True when the push goes to another disk of the user, as the address is written and as git reads it."""
    urls = [url] + ([name] if re.search("[/:]", name) else [])  # an address given on the command line, as it was typed
    for key in ("url", "pushurl"):
        urls += git("config", "--get-all", "remote." + name + "." + key)[1].split("\n") if name != url else []
    if name == url:  # typed as an address: the one git made of it can hide a server
        for line in git("config", "--get-regexp", r"^url\..*\.(push)?insteadof$")[1].split("\n"):
            key, _, short = line.partition(" ")
            if short and url.startswith(key[len("url."):].rsplit(".", 1)[0]):
                urls.append(short)
    return all(is_local(u) for u in urls if u)


def ident(text):
    """What tells one memory from all others: the seal of its first entry (projets_connus.memory_id)."""
    found = re.search(r"^<!-- chain (.*)$", text, re.M)
    return found.group(0).split("=")[-1].split(" ")[0].strip() if found else ""


def carried(shas, without, note):
    """The first (commit, file) of a memory that these commits and their past hold, leaving out what the remote has."""
    rels = [r for r in note.get("rels", []) if r != "."]
    paths = [":(top,glob)**/log.md"] + [":(top,literal)" + r for r in rels]
    if "." in note.get("rels", []):
        paths = ["."]
    revs = "".join(s + "\n" for s in shas) + "".join("^" + w + "\n" for w in without)
    fine, out = git("-c", "core.quotepath=false", "-c", "log.showRoot=true", "log", "--stdin", "--format=%x01%H", "-c", "--name-only", "--no-renames", "--", *paths, given=revs)
    if not fine:
        raise OSError("git log")
    for block in out.split("\x01")[1:]:
        lines = [l.strip('"') for l in block.split("\n") if l]
        for path in lines[1:]:
            ours = "." in note.get("rels", []) or any(path == r or path.startswith(r + "/") for r in rels)
            if not ours and not (os.path.basename(path) == "log.md" and note.get("ids")):
                continue
            there, text = git("cat-file", "blob", lines[0] + ":" + path)
            if there and (ours or ident(text) in note["ids"]):
                return lines[0][:9], path
    return None


def judge(name, url, refs, note):
    """(commit, file, True when the remote is ahead of us) of a memory that must not leave, or None."""
    if on_this_computer(name, url):
        return None
    shas, without = [], []
    for line in refs.splitlines():
        words = line.split()
        if len(words) != 4 or not words[1].strip("0"):
            continue  # a branch deleted on the remote
        fine, sha = git("rev-parse", "-q", "--verify", words[1] + "^{commit}")
        if fine:
            shas.append(sha.strip())
        if words[3].strip("0") and git("cat-file", "-e", words[3] + "^{commit}")[0]:
            without.append(words[3])
    if not shas or not carried(shas, without, note):
        return None
    # it may be there already: ask the remote itself, what we remember of it can be another address
    fine, out = git("ls-remote", url)
    if not fine:
        raise OSError("git ls-remote")
    theirs = sorted({l.split()[0] for l in out.splitlines() if l.strip()})
    known = [k.split() for k in git("cat-file", "--batch-check", given="\n".join(theirs) + "\n")[1].splitlines()] if theirs else []
    found = carried(shas, without + [k[0] for k in known if len(k) == 3 and k[1] in ("commit", "tag")], note)
    return found and found + (any(k[-1] == "missing" for k in known),)


def main():
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "push_hook.json"), "r", encoding="utf-8") as handle:
        note = json.load(handle)
    name, url = (sys.argv[1:] + ["", ""])[:2]
    try:
        found = judge(name, url, sys.stdin.read(), note)
    except Exception as error:
        sys.stderr.write(note["unsure"] + str(error) + "\n")
        return 1
    if found:
        sys.stderr.write(note["refused"].replace("%FILE%", found[1]).replace("%COMMIT%", found[0]) + (note["fetch"] if found[2] else "") + "\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
