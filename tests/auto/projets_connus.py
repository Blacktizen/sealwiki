"""Self-tests of public/bin/projets_connus.py: python3 tests/run.py projets_connus"""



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


ENTRY = _autotest
