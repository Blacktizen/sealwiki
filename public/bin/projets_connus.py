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


def _write_registry(entries):
    """Ecriture atomique du registre : fichier temporaire dans le meme dossier puis os.replace."""
    path = _registry_path()
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix="projets-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(entries, handle, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def memory_id(vault):
    """What stays the same when a project is renamed: the seal of the first entry of its log ("" if unreadable)."""
    try:
        with open(os.path.join(vault, "log.md"), "r", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("<!-- chain "):
                    return line.split("=")[-1].split(" ")[0].strip()
    except (OSError, UnicodeDecodeError):
        pass
    return ""


def _state(name):
    """A small JSON object kept in the sealwiki home, {} when absent."""
    try:
        with open(os.path.join(_home(), name), "r", encoding="utf-8") as handle:
            found = json.load(handle)
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def _keep_state(name, found):
    path = os.path.join(_home(), name)
    draft = path + "." + str(os.getpid())
    with open(draft, "w", encoding="utf-8") as handle:
        json.dump(found, handle, ensure_ascii=False)
    os.replace(draft, path)


def _remember_gone(entries):
    """The projects whose folder disappeared: renamed, perhaps (2026-12-24, 0.5.9)."""
    try:
        gone = _state("projets_partis.json")
        for p in entries:
            if p.get("id") and p.get("vault"):
                gone[p["vault"]] = p["id"]
        _keep_state("projets_partis.json", gone)
    except OSError:
        pass


def _follow_rename(entry):
    """The same memory under another folder, while the old folder is gone: what was said there follows it."""
    gone = _state("projets_partis.json")
    old = [v for v, i in gone.items() if i and i == entry["id"] and not os.path.isdir(v)]
    if len(old) != 1:
        return
    moved = _state("projets_renommes.json")
    for vault in old:
        gone.pop(vault)
        moved[vault] = entry["vault"]
    _keep_state("projets_renommes.json", moved)
    _keep_state("projets_partis.json", gone)
    import requests_record
    requests_record.follow(old, entry["vault"])


def moved_to(vault):
    """Where the memory once at this path lives now (the path itself when it never moved)."""
    moved, seen = _state("projets_renommes.json"), set()
    while vault in moved and vault not in seen and not os.path.isdir(vault):
        seen.add(vault)
        vault = moved[vault]
    return vault


def known():
    """La liste lue dans le registre, sans les projets dont le dossier n'existe plus ;
    [] si le fichier est absent ou illisible. Un projet retiré est réécrit du registre."""
    try:
        with open(_registry_path(), "r", encoding="utf-8") as handle:
            doc = json.load(handle)
    except (OSError, ValueError, UnicodeDecodeError):
        return []
    if not isinstance(doc, list):
        return []
    entries = [p for p in doc if isinstance(p, dict)
               and isinstance(p.get("root"), str) and isinstance(p.get("name"), str)]
    alive = [p for p in entries if os.path.isdir(p["root"])]
    if len(alive) != len(entries):
        _remember_gone([p for p in entries if p not in alive])
        try:
            _write_registry(alive)
        except Exception:
            pass
    return alive


def record(root, vault):
    """Ajoute ou met à jour l'objet du projet (cle = root). Ecriture atomique. Ne leve jamais.
    Le dossier personnel (HOME) n'est jamais inscrit comme projet."""
    try:
        root = os.path.abspath(root)
        import personal
        if os.path.realpath(root) == os.path.realpath(os.path.expanduser("~")) or personal.is_personal(root):
            return
        entry = {"name": os.path.basename(root), "root": root, "vault": vault, "id": memory_id(vault)}
        entries = known()
        # a memory already known did not move; an id several memories share (made before 0.5.9) proves nothing
        if entry["id"] and not any(p.get("root") == root or (p.get("id") == entry["id"] and os.path.isdir(str(p.get("vault")))) for p in entries):
            _follow_rename(entry)
        updated = [entry if p.get("root") == root else p for p in entries]
        if not any(p.get("root") == root for p in updated):
            updated.append(entry)
        _write_registry(updated)
    except Exception:
        return


def match(text):
    """Les projets connus dont le name apparait dans text comme MOT ENTIER, sans casse ni accents.
    Un nom collé à un / (dans un chemin) ne compte pas ; un nom en texte libre compte toujours."""
    folded = _fold(text)
    found = []
    for p in known():
        needle = _fold(p["name"])
        if not needle:
            continue
        for m in re.finditer(r"(?<!\w)" + re.escape(needle) + r"(?!\w)", folded):
            before = folded[m.start() - 1] if m.start() > 0 else ""
            after = folded[m.end()] if m.end() < len(folded) else ""
            if before != "/" and after != "/":
                found.append(p)
                break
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

DRIVER_GONE = """import json, os, sys
sys.path.insert(0, sys.argv[1])
import projets_connus as pc
home, present, gone = sys.argv[2], sys.argv[3], sys.argv[4]
ok = True
if sorted(p["name"] for p in pc.known()) != ["present"]:
    ok = False
try:
    reg = json.load(open(os.path.join(home, "projets.json"), encoding="utf-8"))
    if sorted(p.get("name") for p in reg) != ["present"]:
        ok = False
except (OSError, ValueError):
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

    # Epreuve 6 : un projet dont le dossier n'existe plus est oublié (known, registre, hook)
    home6 = os.path.join(tmp, "home6")
    os.makedirs(home6)
    present = os.path.join(tmp, "present")
    os.makedirs(present)
    gone = os.path.join(tmp, "disparu")
    with open(os.path.join(home6, "projets.json"), "w", encoding="utf-8") as handle:
        json.dump([{"name": "disparu", "root": gone, "vault": gone + "/vault"},
                   {"name": "present", "root": present, "vault": present + "/vault"}], handle)
    env6 = dict(env)
    env6["SEALWIKI_HOME"] = home6
    import subprocess
    driver6 = os.path.join(tmp, "driver6.py")
    with open(driver6, "w", encoding="utf-8") as handle:
        handle.write(DRIVER_GONE)
    r6 = subprocess.run([sys.executable, "-I", driver6, os.path.dirname(os.path.abspath(__file__)),
                         home6, present, gone], capture_output=True, text=True, env=env6, cwd=tmp)
    ok6 = r6.returncode == 0 and r6.stdout.strip() == "OK"
    hg1 = _run_sub_hook(json.dumps({"session_id": "t6", "cwd": hors, "hook_event_name": "UserPromptSubmit",
                                    "prompt": "On reprend le projet disparu ?"}), env6, hors)
    hg2 = _run_sub_hook(json.dumps({"session_id": "t6", "cwd": hors, "hook_event_name": "UserPromptSubmit",
                                    "prompt": "On reprend le projet present ?"}), env6, hors)
    ok6 = (ok6 and hg1.returncode == 0 and hg1.stdout.strip() == ""
           and hg2.returncode == 0 and len(hg2.stdout.strip().splitlines()) == 1)
    results.append(("PASS" if ok6 else "FAIL", 6, "code 0 et OK ; hook : disparu rien, present une ligne",
                    "code=" + str(r6.returncode) + " stdout=" + repr(r6.stdout[:120]) + repr(r6.stderr[:120])
                    + " hook_disparu=" + repr(hg1.stdout[:80]) + " hook_present=" + repr(hg2.stdout[:80])))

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
    print("PITFALLS: 2026-12-04 hors projet, un message qui nommait un projet ouvert une seule fois ne disait rien a l'assistant ; le registre s'ecrit a chaque demarrage dans un projet, le crochet ne parle que hors projet, et un mot qui contient le nom (recettesX) ne compte pas ; un nom collé a un / (dans un chemin) ne compte pas, HOME n'est jamais inscrit comme projet, et un projet dont le dossier a disparu est élagué par known().")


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
    if "--autotest" not in sys.argv:
        import i18n
        i18n.install()  # English unless the user or the system is French (0.3.0)
    main()
