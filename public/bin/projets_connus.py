#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""projets_connus.py - registre des projets connus ; hors projet, reconnaît celui dont parle le message."""

import json
import os
import re
import sys
import tempfile
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _home():
    return os.environ.get("SEALWIKI_HOME") or os.path.join(os.path.expanduser("~"), ".sealwiki")


def _registry_path():
    return os.path.join(_home(), "projets.json")


def _fold(text):
    """minuscules, accents retirés : comparaison sans tenir compte de la casse ni des accents."""
    decomposed = unicodedata.normalize("NFD", str(text))
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def known():
    """La liste lue dans le registre ; [] si le fichier est absent ou illisible."""
    try:
        with open(_registry_path(), "r", encoding="utf-8") as handle:
            doc = json.load(handle)
    except (OSError, ValueError, UnicodeDecodeError):
        return []
    if not isinstance(doc, list):
        return []
    return [p for p in doc if isinstance(p, dict)
            and isinstance(p.get("root"), str) and isinstance(p.get("name"), str)]


def record(root, vault):
    """Ajoute ou met à jour l'objet du projet (cle = root). Ecriture atomique. Ne leve jamais."""
    try:
        root = os.path.abspath(root)
        entry = {"name": os.path.basename(root), "root": root, "vault": vault}
        entries = known()
        updated = [entry if p.get("root") == root else p for p in entries]
        if not any(p.get("root") == root for p in updated):
            updated.append(entry)
        path = _registry_path()
        folder = os.path.dirname(path)
        os.makedirs(folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=folder, prefix="projets-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(updated, handle, ensure_ascii=False)
            os.replace(tmp, path)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    except Exception:
        return


def match(text):
    """Les projets connus dont le name apparait dans text comme MOT ENTIER, sans casse ni accents."""
    folded = _fold(text)
    found = []
    for p in known():
        needle = _fold(p["name"])
        if not needle:
            continue
        if re.search(r"(?<!\w)" + re.escape(needle) + r"(?!\w)", folded):
            found.append(p)
    return found


def _hook():
    """Crochet UserPromptSubmit : hors projet, dit a l'assistant quel projet connu le message nomme."""
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return
    if not isinstance(payload, dict):
        return
    import r1_rules
    if r1_rules.project_root(payload.get("cwd") or ""):
        return
    prompt = payload.get("prompt")
    if not isinstance(prompt, str):
        return
    found = match(prompt)
    if not found:
        return
    lines = []
    for p in found:
        lines.append("Ce message semble parler du projet " + p["name"] + " (vault " + str(p.get("vault", ""))
                     + "). Propose à l'utilisateur d'y travailler : ouvre la session dans " + p["root"] + ".")
    out = {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": "\n".join(lines)}}
    print(json.dumps(out, ensure_ascii=False))


DRIVER = """import os, sys
sys.path.insert(0, sys.argv[1])
import projets_connus as pc
proj, cafe = sys.argv[2], sys.argv[3]
ok = True
pc.record(proj, os.path.join(proj, "vault"))
pc.record(proj, os.path.join(proj, "vault2"))
lst = [p for p in pc.known() if p.get("root") == proj]
if len(lst) != 1 or lst[0].get("vault") != os.path.join(proj, "vault2"):
    ok = False
if not lst or lst[0].get("name") != os.path.basename(proj):
    ok = False
pc.record(cafe, os.path.join(cafe, "vault"))
if len(pc.known()) != 2:
    ok = False
if len(pc.match("On reprend le projet Recettes ?")) != 1:
    ok = False
if len(pc.match("le fichier recettesX.txt")) != 0:
    ok = False
if len(pc.match("un cafe et un café")) != 1:
    ok = False
if len(pc.match("rien a dire ici")) != 0:
    ok = False
print("OK" if ok else "FAUX")
"""


def _run_sub_hook(payload_text, env, cwd):
    import subprocess
    return subprocess.run([sys.executable, "-I", os.path.abspath(__file__), "--hook"],
                          input=payload_text, capture_output=True, text=True, env=env, cwd=cwd)


def _autotest_body(tmp):
    home = os.path.join(tmp, "home")
    os.makedirs(home)
    proj = os.path.join(tmp, "recettes")
    os.makedirs(os.path.join(proj, "vault"))
    hors = os.path.join(tmp, "ailleurs")
    os.makedirs(hors)

    old_home = os.environ.get("SEALWIKI_HOME")
    os.environ["SEALWIKI_HOME"] = home
    try:
        record(proj, os.path.join(proj, "vault"))
    finally:
        if old_home is None:
            os.environ.pop("SEALWIKI_HOME", None)
        else:
            os.environ["SEALWIKI_HOME"] = old_home

    env = {k: v for k, v in os.environ.items() if not k.startswith(("SEALWIKI", "GIT_", "CLAUDE_"))}
    env["SEALWIKI_HOME"] = home
    results = []

    # Epreuve 1 : hors projet, un message qui nomme le projet connu -> code 0, une ligne
    p1 = json.dumps({"session_id": "t1", "cwd": hors, "hook_event_name": "UserPromptSubmit",
                     "prompt": "On reprend l'application Recettes ? il faut ajouter les desserts."})
    r1 = _run_sub_hook(p1, env, hors)
    lines1 = r1.stdout.strip().splitlines()
    ctx1 = ""
    try:
        ctx1 = json.loads(lines1[0])["hookSpecificOutput"]["additionalContext"]
    except (ValueError, KeyError, IndexError):
        pass
    ok1 = (r1.returncode == 0 and len(lines1) == 1 and "recettes" in ctx1
           and os.path.join(proj, "vault") in ctx1 and "propose" in ctx1.lower())
    results.append(("PASS" if ok1 else "FAIL", 1, "code 0, une ligne avec nom + vault + propose",
                    "code=" + str(r1.returncode) + " stdout=" + repr(r1.stdout[:160])))

    # Epreuve 2 : message sans lien -> code 0, rien
    p2 = json.dumps({"session_id": "t1", "cwd": hors, "hook_event_name": "UserPromptSubmit",
                     "prompt": "Quelle heure est-il a Tokyo ?"})
    r2 = _run_sub_hook(p2, env, hors)
    ok2 = r2.returncode == 0 and r2.stdout.strip() == ""
    results.append(("PASS" if ok2 else "FAIL", 2, "code 0 et rien",
                    "code=" + str(r2.returncode) + " stdout=" + repr(r2.stdout[:160])))

    # Epreuve 3 : entree qui n'est pas du JSON -> code 0, rien
    r3 = _run_sub_hook("ceci n'est pas du JSON", env, hors)
    ok3 = r3.returncode == 0 and r3.stdout.strip() == ""
    results.append(("PASS" if ok3 else "FAIL", 3, "code 0 et rien",
                    "code=" + str(r3.returncode) + " stdout=" + repr(r3.stdout[:160])))

    # Epreuve 4 : dans le projet -> code 0, rien
    p4 = json.dumps({"session_id": "t1", "cwd": proj, "hook_event_name": "UserPromptSubmit",
                     "prompt": "On reprend recettes."})
    r4 = _run_sub_hook(p4, env, proj)
    ok4 = r4.returncode == 0 and r4.stdout.strip() == ""
    results.append(("PASS" if ok4 else "FAIL", 4, "code 0 et rien",
                    "code=" + str(r4.returncode) + " stdout=" + repr(r4.stdout[:160])))

    # Epreuve 5 : record/known/match en sous-processus (mise a jour, mot entier, casse, accents)
    home2 = os.path.join(tmp, "home2")
    os.makedirs(home2)
    cafe = os.path.join(tmp, "café")
    os.makedirs(os.path.join(cafe, "vault"))
    driver = os.path.join(tmp, "driver.py")
    with open(driver, "w", encoding="utf-8") as handle:
        handle.write(DRIVER)
    env5 = dict(env)
    env5["SEALWIKI_HOME"] = home2
    import subprocess
    r5 = subprocess.run([sys.executable, "-I", driver, os.path.dirname(os.path.abspath(__file__)), proj, cafe],
                        capture_output=True, text=True, env=env5, cwd=tmp)
    ok5 = r5.returncode == 0 and r5.stdout.strip() == "OK"
    results.append(("PASS" if ok5 else "FAIL", 5, "code 0 et OK (record, known, match)",
                    "code=" + str(r5.returncode) + " stdout=" + repr(r5.stdout[:160]) + repr(r5.stderr[:160])))

    all_pass = True
    for status, num, expected, obtained in results:
        print(status + " Epreuve " + str(num) + ": attendu " + expected + " | obtenu " + obtained)
        if status == "FAIL":
            all_pass = False
    sys.exit(0 if all_pass else 1)


def _autotest():
    tmp = tempfile.mkdtemp()
    try:
        _autotest_body(tmp)
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


def _notice():
    print("NAME: projets_connus.py - registre des projets connus, reconnus hors projet")
    print("READS: $SEALWIKI_HOME/projets.json (defaut ~/.sealwiki) ; UserPromptSubmit JSON sur stdin (--hook)")
    print("WRITES: $SEALWIKI_HOME/projets.json (record : fichier temporaire puis os.replace)")
    print("EXAMPLE: python3 projets_connus.py --hook < message.json")
    print("PITFALLS: 2026-12-04 hors projet, un message qui nommait un projet ouvert une seule fois ne disait rien a l'assistant ; le registre s'ecrit a chaque demarrage dans un projet, le crochet ne parle que hors projet, et un mot qui contient le nom (recettesX) ne compte pas.")


def _usage():
    print("Usage: python3 projets_connus.py --hook | --notice | --autotest")


def main():
    args = sys.argv[1:]
    if not args:
        _usage()
        sys.exit(2)
    if args[0] == "--hook":
        try:
            _hook()
        except Exception:
            pass
        sys.exit(0)
    elif args[0] == "--notice":
        _notice()
        sys.exit(0)
    elif args[0] == "--autotest":
        _autotest()
    else:
        _usage()
        sys.exit(2)


if __name__ == "__main__":
    main()
