"""Self-tests of public/bin/accueil_guard.py: python3 tests/run.py accueil_guard"""



NOTICE = (
    "NAME      accueil_guard.py - makes sure a folder that is worked in has a project memory.\n"
    "READS     the hook payload, $CLAUDE_PROJECT_DIR, <folder>/.memoire, the known projects (projets_connus.py), file dates at the end of a turn.\n"
    "WRITES    <folder>/vault when no other project is known; otherwise nothing: it refuses the write until the user has answered.\n"
    "EXAMPLE   called by verrou.py pre and verrou.py stop when the folder has no memory.\n"
    "PITFALLS  2026-12-24 the start-up text only ASKED the assistant to create the memory: told to be quick, it wrote the file and\n"
    "          created nothing, or asked after writing. The memory no longer depends on the assistant's goodwill.\n"
    "          2026-12-24 (0.5.7) it asked which project the code being worked on belonged to, in the middle of that very\n"
    "          project: a git worktree of a known project is now attached without a word, and the question tells what the\n"
    "          session already works on. After a sealed close, only later changes count.\n"
    "          A user who wants no memory in a folder writes the single word none (or aucune) in <folder>/.memoire.\n"
)


def _log_in(base, home, session):
    import glob
    return glob.glob(os.path.join(base, home, "sessions", "*", session + ".jsonl"))


def _started_in(base, home, session):
    with open(_log_in(base, home, session)[0], encoding="utf-8") as handle:
        return datetime.datetime.fromisoformat(json.loads(handle.readline())["ts"]).timestamp()


def _add_in(base, home, session, rows):
    found = _log_in(base, home, session)
    path = found[0] if found else os.path.join(base, home, "sessions", "2026-12-24", session + ".jsonl")
    if found and hasattr(os, "chflags"):
        os.chflags(path, 0)  # le journal de l'épreuve est en ajout seul
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def _seal_in(base, home, session, after):
    stamp = datetime.datetime.fromtimestamp(_started_in(base, home, session) + after).astimezone().isoformat()
    command = json.dumps({"command": "python3 " + os.path.join(BIN, "sealwiki.py") + " close --seal --project /p"})
    _add_in(base, home, session, [
        {"event": "tool_before", "tool": "Bash", "id": "z", "input": command, "cwd": "/p", "ts": stamp},
        {"event": "tool_after", "tool": "Bash", "id": "z", "response": '{"stdout": "SCEAU POSÉ : 3 entrées"}', "cwd": "/p", "ts": stamp}])


def _note_in(base, home, session, vault):
    stamp = datetime.datetime.now().astimezone().isoformat()
    command = json.dumps({"command": "python3 " + os.path.join(BIN, "journal_add.py") + " --vault " + vault + " --title t --field Decision=d"})
    _add_in(base, home, session, [
        {"event": "tool_before", "tool": "Bash", "id": "n", "input": command, "cwd": "/p", "ts": stamp},
        {"event": "tool_after", "tool": "Bash", "id": "n", "response": '{"stdout": "APPENDED entry 2 to log.md"}', "cwd": "/p", "ts": stamp}])


def _autotest():
    import shutil
    import subprocess
    base = os.path.realpath(tempfile.mkdtemp())
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SEALWIKI", "GIT_", "CLAUDE"))}
    env.update(HOME=os.path.join(base, "maison"), SEALWIKI_LANG="fr")
    os.makedirs(env["HOME"])
    results = []

    def hook(kind, home, folder, tool="", tool_input=None, session="s", opened="", **more):
        run_env = dict(env, SEALWIKI_HOME=os.path.join(base, home))
        if opened:
            run_env["CLAUDE_PROJECT_DIR"] = opened
        payload = dict({"cwd": folder, "session_id": session, "tool_name": tool, "tool_input": tool_input or {}}, **more)
        return subprocess.run([sys.executable, "-I", os.path.join(BIN, "verrou.py"), kind], input=json.dumps(payload),
                              capture_output=True, text=True, env=run_env).stdout

    def log(home, folder, event, session="s"):
        payload = {"session_id": session, "cwd": folder, "hook_event_name": event, "source": "startup",
                   "tool_name": "Bash", "tool_use_id": "t1", "tool_input": {"command": "python3 gen.py"}}
        subprocess.run([sys.executable, "-I", os.path.join(BIN, "session_log.py")], input=json.dumps(payload),
                       capture_output=True, text=True, env=dict(env, SEALWIKI_HOME=os.path.join(base, home)))

    def new(name):
        path = os.path.join(base, name)
        os.makedirs(path)
        return path

    def has(folder):
        return os.path.isfile(os.path.join(folder, "vault", "log.md"))

    def check(label, good, got=""):
        results.append(good)
        print(("PASS " if good else "FAIL ") + label + ("" if good else " :: " + repr(got)[:300]))

    try:
        one = new("un")
        out = hook("pre", "h1", one, "Read", {"file_path": os.path.join(one, "a")})
        check("1 lire ne crée rien", out == "" and not has(one), out)
        out = hook("pre", "h1", one, "Write", {"file_path": os.path.join(one, "a.py")})
        check("2 premier projet : la mémoire existe avant la première écriture", has(one) and "deny" not in out and "vient d'être créée" in out, out)
        out = hook("pre", "h1", one, "Bash", {"command": "echo x >> vault/log.md.txt"})
        check("3 la page montrée neuve compte comme lue", out == "", out)
        two = new("deux")
        out = hook("pre", "h1", two, "Write", {"file_path": os.path.join(two, "a.py")})
        check("4 deuxième projet, même jour : mémoire créée d'office, premier projet cité pour s'y rattacher",
              "deny" not in out and "rattache-le" in out and os.path.join(one, "vault") in out and has(two), out)
        out = hook("pre", "h1", two, "Bash", {"command": "echo a > a.py"})
        check("5 la suite passe sans un mot, par le terminal aussi", out == "", out)
        out = hook("pre", "h1", two, "Bash", {"command": "ls -la && cat a.py"})
        check("6 lire par le terminal reste libre", out == "", out)
        out = hook("pre", "h1", two, "Write", {"file_path": os.path.join(base, "h1", "x")})
        check("7 écrire ailleurs reste libre", out == "", out)
        out = hook("pre", "h1", two, "Write", {"file_path": os.path.join(two, ".memoire")})
        check("8 rattacher est permis", out == "", out)
        with open(os.path.join(two, ".memoire"), "w") as handle:
            handle.write(os.path.join(one, "vault") + "\n")
        out = hook("pre", "h1", two, "Write", {"file_path": os.path.join(two, "a.py")})
        check("9 rattaché après coup : l'écriture passe, la mémoire choisie l'emporte", "deny" not in out
              and vault_locate.resolve(two) == (two, os.path.join(one, "vault")), out)
        shutil.rmtree(os.path.join(two, "vault"))
        with open(os.path.join(two, ".memoire"), "w") as handle:
            handle.write("/nulle/part\n")
        out = hook("pre", "h1", two, "Write", {"file_path": os.path.join(two, "a.py")})
        check("10 rattaché à rien : la question revient", "deny" in out, out)
        with open(os.path.join(two, ".memoire"), "w") as handle:
            handle.write("none\n")
        out = hook("pre", "h1", two, "Write", {"file_path": os.path.join(two, "a.py")})
        check("11 l'utilisateur ne veut pas de mémoire : silence", out == "", out)
        three = new("trois")
        out = hook("pre", "h1", three, "Bash", {"command": "python3 " + os.path.join(BIN, "vault_new.py") + " --root " + three + " --name trois"})
        subprocess.run([sys.executable, "-I", os.path.join(BIN, "vault_new.py"), "--root", three, "--name", "trois"],
                       capture_output=True, env=dict(env, SEALWIKI_HOME=os.path.join(base, "h3")))
        note = {"command": "python3 journal_add.py --vault " + os.path.join(three, "vault") + " --title t"}
        first = hook("pre", "h1", three, "Bash", note)
        other = hook("pre", "h1", three, "Bash", note, session="autre")
        check("12 créer est permis, la première note passe, une autre session doit relire",
              out == "" and first == "" and "deny" in other, [out, first, other])
        four = new("quatre")
        out = hook("pre", "h3", four, "Write", {"file_path": os.path.join(four, "a")})
        check("13 un vault créé à la commande est connu tout de suite", "deny" not in out and "- trois : " in out, out)
        home = env["HOME"]
        out = hook("pre", "h4", home, "Write", {"file_path": os.path.join(home, "a")})
        check("14 le dossier personnel n'est jamais un projet", out == "" and not has(home), out)
        away = os.path.join(home, "Projets")
        os.makedirs(away)
        fresh = os.path.join(away, "neuf")
        for spot, label in ((os.path.join(away, "a.txt"), "un dossier déjà là"), (os.path.join(home, ".outil", "x"), "un dossier caché"),
                            ("/tmp/sealwiki-passage/x", "un fichier temporaire")):
            out = hook("pre", "h4", home, "Write", {"file_path": spot})
            check("14b depuis le dossier personnel, " + label + " reste libre", out == "" and not has(away), out)
        out = hook("pre", "h4", home, "Write", {"file_path": os.path.join(fresh, "src", "a.py")})
        check("14c depuis le dossier personnel, un dossier neuf reçoit sa mémoire, à sa racine", has(fresh) and "vient d'être créée" in out, out)
        other = os.path.join(away, "autre")
        out = hook("pre", "h4", home, "Bash", {"command": "mkdir -p " + other + " && echo x > " + other + "/a"})
        check("14d une commande qui crée elle-même son dossier passe, sans mémoire posée avant elle", out == "" and not os.path.exists(other), out)
        out = hook("pre", "h4", home, "Write", {"file_path": os.path.join(other, "a")})
        check("14d puis un deuxième projet : sa mémoire à lui", "deny" not in out and "- neuf : " in out and has(other), out)
        out = hook("pre", "h4", home, "Edit", {"file_path": os.path.join(fresh, "src", "a.py")})
        check("14e écrire dans un projet équipé reste libre", out == "", out)
        repo = new("depot")
        sub = new("depot/src")
        subprocess.run(["git", "init", "-q", repo], env=env)
        hook("pre", "h5", sub, "Write", {"file_path": os.path.join(sub, "a")})
        check("15 dans un sous-dossier git : la mémoire va à la racine du dépôt", has(repo) and not has(sub))
        flat = new("plat")
        deep = new("plat/src")
        hook("pre", "h6", deep, "Write", {"file_path": os.path.join(deep, "a")}, opened=flat)
        check("16 entré dans un sous-dossier : la mémoire va au dossier ouvert", has(flat) and not has(deep))
        for home_name, label in (("h7", "17 écriture invisible, premier projet : mémoire créée en fin de tour"),
                                 ("h1", "18 écriture invisible, autre projet connu : mémoire créée en fin de tour")):
            five = new("cinq-" + home_name)
            log(home_name, five, "SessionStart", home_name)
            calm = hook("stop", home_name, five, session=home_name)
            log(home_name, five, "PreToolUse", home_name)
            with open(os.path.join(five, "produit.txt"), "w") as handle:
                handle.write("x")
            out = hook("stop", home_name, five, session=home_name)
            again = hook("stop", home_name, five, session=home_name, stop_hook_active=True)
            good = calm == "" and '"block"' in out and again == "" and has(five) and ("rattache-le" in out) == (home_name == "h1")
            check(label, good, [calm, out, again])
        spaced = new("mon dossier")
        check("19 un dossier avec un espace : commande utilisable", "--vault '" + os.path.join(spaced, "vault") + "'" in
              hook("pre", "h1", spaced, "Write", {"file_path": os.path.join(spaced, "a")}))
        out = hook("pre", "h1", two + "x", "Write", "pas un objet")
        # 2026-12-24 (0.5.7) : le code du projet en cours n'est pas un projet inconnu
        code = new("code")
        subprocess.run("git init -q . && git -c user.name=a -c user.email=a@b commit -q --allow-empty -m x && git worktree add -q ../atelier"
                       " && git worktree add -q ../atelier2", shell=True, cwd=code, env=env)
        atelier, second = os.path.join(base, "atelier"), os.path.join(base, "atelier2")
        with open(os.path.join(atelier, ".memoire"), "w") as handle:
            handle.write(os.path.join(one, "vault") + "\n")
        with open(os.path.join(base, "h1", "projets.json"), "r+") as handle:
            rows = json.load(handle) + [{"name": "atelier", "root": atelier, "vault": os.path.join(one, "vault")}]
            handle.seek(0)
            json.dump(rows, handle)
        out = hook("pre", "h1", code, "Write", {"file_path": os.path.join(code, "a.py")})
        status = subprocess.run(["git", "-C", code, "status", "--porcelain"], capture_output=True, text=True, env=env).stdout
        check("21 même dépôt git qu'un dossier rattaché : rattaché sans question, rien à commiter",
              "deny" not in out and "rattaché" in out and vault_locate.resolve(code)[1] == os.path.join(one, "vault") and not status, [out, status])
        subprocess.run("git worktree add -q ../atelier3", shell=True, cwd=code, env=env)
        third = os.path.join(base, "atelier3")
        runs = [subprocess.Popen([sys.executable, "-I", os.path.join(BIN, name)] + more, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 text=True, env=dict(env, SEALWIKI_HOME=os.path.join(base, "h1"), SEALWIKI_LATEST=""))
                for name, more in (("verrou.py", ["start"]), ("sealwiki.py", ["doctor", "--hook"]), ("session_resume.py", ["--part", "1"]))]
        said = [r.communicate(json.dumps({"cwd": third, "session_id": "w3", "source": "startup", "hook_event_name": "SessionStart"}))[0] for r in runs]
        check("21b rattaché dès l'accueil, qui ne demande rien", vault_locate.resolve(third)[1] == os.path.join(one, "vault")
              and "pas encore de mémoire" not in "".join(said) and "nouveau projet" not in "".join(said) and said[2], said)
        log("h1", second, "SessionStart", "w2")
        log("h1", second, "PreToolUse", "w2")
        with open(os.path.join(second, "produit.txt"), "w") as handle:
            handle.write("x")
        out = hook("stop", "h1", second, session="w2")
        check("22 pareil en fin de tour", out == "" and vault_locate.resolve(second)[1] == os.path.join(one, "vault"), out)
        rows[0]["vault"], rows[0]["root"] = os.path.join(three, "vault"), code
        os.remove(os.path.join(code, ".memoire"))
        os.remove(os.path.join(second, ".memoire"))
        with open(os.path.join(base, "h1", "projets.json"), "w") as handle:
            json.dump(rows, handle)
        out = hook("pre", "h1", second, "Write", {"file_path": os.path.join(second, "a.py")})
        check("23 deux mémoires pour ce dépôt : on demande", "deny" in out, out)
        six = new("six")
        log("h1", six, "SessionStart", "fin")
        log("h1", six, "PreToolUse", "fin")
        with open(os.path.join(six, "a"), "w") as handle:
            handle.write("x")
        os.utime(os.path.join(six, "a"), (_started_in(base, "h1", "fin") + 5,) * 2)
        _seal_in(base, "h1", "fin", 60)
        after = hook("stop", "h1", six, session="fin") + str(has(six))
        os.utime(os.path.join(six, "a"), (_started_in(base, "h1", "fin") + 90,) * 2)
        later = hook("stop", "h1", six, session="fin")
        check("24 après une clôture scellée, rien pour ce qui la précède", after == "False" and "block" in later and has(six), [after, later])
        seven, eight = new("sept"), new("huit")
        with_work = hook("pre", "h1", seven, "Write", {"file_path": os.path.join(seven, "b")}, session="travail")
        _note_in(base, "h1", "travail", os.path.join(one, "vault"))
        worked = hook("pre", "h1", eight, "Write", {"file_path": os.path.join(eight, "b")}, session="travail")
        check("25 la session note déjà dans une mémoire : le message le dit", "deny" not in worked and "Cette session" in worked and "Cette session" not in with_work, worked)
        check("20 une entrée abîmée ne plante pas", "Traceback" not in out, out)
    finally:
        shutil.rmtree(base, ignore_errors=True)
    print("VERT" if all(results) else "ROUGE")
    return 0 if all(results) else 1


if __name__ == "__main__":
    if "--autotest" in sys.argv:
        sys.exit(_autotest())
    print(NOTICE)
