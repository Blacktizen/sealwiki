#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""sealwiki.py - command line of sealwiki; for now one subcommand: doctor."""

import json
import os
import shutil
import subprocess
import sys
import tempfile

BIN = os.path.dirname(os.path.abspath(__file__))
if BIN not in sys.path:
    sys.path.insert(0, BIN)

REPO = os.path.dirname(os.path.dirname(BIN))
HOOKS_JSON = os.path.join(REPO, "hooks", "hooks.json")

NO_PROJECT = ("sealwiki : le dossier %s n'appartient à aucun projet connu (aucun vault trouvé). "
              "Avant tout autre geste, demande à l'utilisateur : « nouveau projet ou existant ? ». "
              "Nouveau : python3 %s --root %s --name <nom>. "
              "Existant : écrire dans %s/.memoire le chemin absolu du vault de ce projet (une ligne).")
USAGE_MSG = "usage: sealwiki.py doctor [--project DIR | --hook] | init [--project DIR] [--name NAME] | check [--project DIR] | seal-history LOG | close --check [--project DIR] [--session ID] | --notice | --autotest"

NOTICE = (
    "NAME      sealwiki.py - command line of sealwiki; the subcommand doctor prints five VERT/ROUGE lines: R1, R2 chaîne, vault, manques, dernière clôture.\n"
    "READS     hooks/hooks.json, public/bin/r1_guard.py, $SEALWIKI_HOME (default ~/.sealwiki)/preferences.json, <project>/vault/log.md, <project>/.sealwiki/manques.jsonl and point.json; with --hook the SessionStart JSON on stdin.\n"
    "WRITES    five lines on stdout (exit 0 when all VERT, else 1); with --hook one JSON line {systemMessage} and always exit 0, nothing when the folder has no project. Usage on stderr, exit 2.\n"
    "EXAMPLE   python3 sealwiki.py doctor --project ~/projects/demo\n"
    "PITFALLS  2026-12-03 a guard unplugged from hooks.json looked healthy because nothing ran it; doctor reads the wiring itself, and each ROUGE line says how to fix it.\n"
)

NAMES = ("R1", "R2 chaîne", "vault", "manques", "dernière clôture")


def _home():
    return os.environ.get("SEALWIKI_HOME") or os.path.join(os.path.expanduser("~"), ".sealwiki")


def _load_hooks():
    with open(HOOKS_JSON, "r", encoding="utf-8") as handle:
        doc = json.load(handle)
    return doc["hooks"]


def _commands(hooks, event):
    out = []
    for group in hooks.get(event, []):
        for item in group.get("hooks", []):
            out.append(str(item.get("command", "")))
    return out


def _read_json(path):
    """Return the JSON object at path, or None if the file is absent or unreadable."""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            doc = json.load(handle)
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    return doc if isinstance(doc, dict) else None


def _stop_commands(doc):
    """Return the commands under hooks.Stop of a settings document."""
    if not isinstance(doc, dict):
        return []
    hooks = doc.get("hooks")
    if not isinstance(hooks, dict):
        return []
    out = []
    for group in hooks.get("Stop", []):
        if not isinstance(group, dict):
            continue
        for item in group.get("hooks", []):
            if isinstance(item, dict):
                out.append(str(item.get("command", "")))
    return out


def _claude_installed(directory):
    """True if Claude Code really has the sealwiki hooks installed for this project."""
    home = os.path.expanduser("~")
    user_settings = _read_json(os.path.join(home, ".claude", "settings.json"))
    if user_settings is not None:
        enabled = user_settings.get("enabledPlugins")
        if isinstance(enabled, dict):
            keys = [k for k, v in enabled.items()
                    if isinstance(k, str) and k.startswith("sealwiki@") and v is True]
            if keys:
                installed = _read_json(os.path.join(home, ".claude", "plugins", "installed_plugins.json"))
                plugins = installed.get("plugins") if installed is not None else None
                if isinstance(plugins, dict) and any(k in plugins for k in keys):
                    return True
    for path in (os.path.join(home, ".claude", "settings.json"),
                 os.path.join(directory, ".claude", "settings.json"),
                 os.path.join(directory, ".claude", "settings.local.json")):
        if any("r1_guard.py" in c for c in _stop_commands(_read_json(path))):
            return True
    return False


def _vault_fix(directory):
    return ("python3 " + os.path.join(BIN, "vault_new.py") + " --root " + os.path.abspath(directory)
            + " --name " + os.path.basename(os.path.abspath(directory)))


def _locate(directory):
    """Return (root, vault, has_log)."""
    import vault_locate
    root, vault = vault_locate.resolve(directory)
    if not root:
        return "", "", False
    return root, vault, os.path.isfile(os.path.join(vault, "log.md"))


def _check_r1(directory):
    if not _claude_installed(directory):
        return ("ROUGE", "R1", "crochets non installés dans Claude Code",
                "claude plugin install sealwiki@sealwiki")
    hooks = None
    try:
        hooks = _load_hooks()
    except (OSError, ValueError, KeyError, TypeError):
        hooks = None
    if hooks is None or not isinstance(hooks, dict) or not any("r1_guard.py" in c for c in _commands(hooks, "Stop")):
        return ("ROUGE", "R1", "la garde du Stop n'est pas branchée",
                "rebrancher r1_guard.py sur Stop dans " + HOOKS_JSON)
    guard = os.path.join(BIN, "r1_guard.py")
    fix = "restaurer " + guard + " (git checkout)"
    if not os.path.isfile(guard):
        return ("ROUGE", "R1", "r1_guard.py est absent", fix)
    run = subprocess.run([sys.executable, "-I", guard, "--notice"], capture_output=True, text=True, cwd=BIN)
    if run.returncode != 0:
        return ("ROUGE", "R1", "r1_guard.py --notice sort " + str(run.returncode), fix)
    import switch_read
    enabled, mode = switch_read.read_switch(_home())
    if not enabled or mode == "observe":
        return ("ROUGE", "R1", "l'interrupteur est coupé ou en mode observe",
                "mettre switch.enabled à true et mode à active dans " + os.path.join(_home(), "preferences.json"))
    return ("VERT", "R1", "garde du Stop branchée, mode " + mode, "")


def _check_r2(directory):
    hooks = None
    try:
        hooks = _load_hooks()
    except (OSError, ValueError, KeyError, TypeError):
        hooks = None
    if hooks is None or not isinstance(hooks, dict) or not any("session_resume.py" in c for c in _commands(hooks, "SessionStart")):
        return ("ROUGE", "R2 chaîne", "la reprise n'est pas branchée",
                "rebrancher session_resume.py sur SessionStart dans " + HOOKS_JSON)
    root, vault, has_log = _locate(directory)
    if not has_log:
        return ("ROUGE", "R2 chaîne", "pas de vault", _vault_fix(directory))
    import chain_rules
    with open(os.path.join(vault, "log.md"), "r", encoding="utf-8") as handle:
        text = handle.read()
    ok, n, bad, reason = chain_rules.verify(text)
    if not ok:
        import history_seal
        if not history_seal.has_seal(text):
            fix = "sceller l'historique : python3 " + os.path.abspath(__file__) + " seal-history " + os.path.join(vault, "log.md")
        else:
            fix = "restaurer " + os.path.join(vault, "log.md") + " depuis git"
        return ("ROUGE", "R2 chaîne", "log.md : chaîne cassée à l'entrée " + str(bad) + " (" + reason + ")",
                fix)
    return ("VERT", "R2 chaîne", str(n) + " entrées scellées, reprise branchée", "")


def _check_vault(directory):
    root, vault, has_log = _locate(directory)
    if not has_log:
        return ("ROUGE", "vault", "pas de vault avec log.md", _vault_fix(directory))
    detail = vault
    if root != os.path.abspath(directory):
        detail += " (trouvé dans un parent, hors du dossier courant : " + root + ")"
    return ("VERT", "vault", detail, "")


def _check_manques(directory):
    root, vault, has_log = _locate(directory)
    if not has_log:
        return ("ROUGE", "manques", "pas de vault", _vault_fix(directory))
    path = os.path.join(root, ".sealwiki", "manques.jsonl")
    try:
        with open(path, "r", encoding="utf-8") as handle:
            lines = [ln for ln in handle.read().splitlines() if ln.strip()]
    except FileNotFoundError:
        lines = []
    if not lines:
        return ("VERT", "manques", "aucun manque", "")
    try:
        first = str(json.loads(lines[0]).get("geste", lines[0]))
    except (ValueError, AttributeError):
        first = lines[0]
    return ("ROUGE", "manques", str(len(lines)) + " manque(s), le plus ancien : " + first,
            "écrire l'entrée avec python3 " + os.path.join(BIN, "journal_add.py") + " --vault " + vault
            + ", puis retirer la ligne de " + path)


def _check_close(directory):
    root, vault, has_log = _locate(directory)
    if not has_log:
        return ("ROUGE", "dernière clôture", "pas de vault", _vault_fix(directory))
    try:
        with open(os.path.join(root, ".sealwiki", "point.json"), "r", encoding="utf-8") as handle:
            ts = json.load(handle).get("ts")
    except (OSError, ValueError, AttributeError):
        ts = None
    if not ts:
        return ("ROUGE", "dernière clôture", "aucune clôture enregistrée",
                "python3 " + os.path.join(BIN, "close_cmd.py") + " --vault " + vault + " --repo " + root)
    return ("VERT", "dernière clôture", str(ts), "")


CHECKS = (_check_r1, _check_r2, _check_vault, _check_manques, _check_close)


def doctor_lines(directory):
    """Return (lines, all_green)."""
    lines = []
    green = True
    for name, check in zip(NAMES, CHECKS):
        try:
            state, label, detail, fix = check(directory)
        except Exception as exc:  # a failing check is a ROUGE line, never a crash
            state, label, detail, fix = ("ROUGE", name, str(exc) or exc.__class__.__name__,
                                         "relancer sealwiki.py doctor et lire cette erreur")
        if state == "VERT":
            lines.append("VERT  " + label + " : " + detail)
        else:
            green = False
            lines.append("ROUGE " + label + " : " + detail + ". Pour corriger : " + fix)
    return lines, green


def _doctor_hook():
    try:
        payload = json.loads(sys.stdin.read() or "{}")
        cwd = payload.get("cwd") if isinstance(payload, dict) else None
        if not cwd:
            return 0
        import r1_rules
        if not r1_rules.project_root(cwd):
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": NO_PROJECT % (cwd, os.path.join(BIN, "vault_new.py"), cwd, cwd)}}, ensure_ascii=False))
            return 0
        lines, _ = doctor_lines(cwd)
        print(json.dumps({"systemMessage": "sealwiki doctor\n" + "\n".join(lines)}, ensure_ascii=False))
    except Exception:
        return 0
    return 0


def _parse_project_name(argv):
    """Parse [--project DIR] [--name NAME]. Return (project, name) or (None, None) on bad usage."""
    rest = argv[1:]
    project = os.path.abspath(os.getcwd())
    name = None
    i = 0
    while i < len(rest):
        if rest[i] == "--project" and i + 1 < len(rest):
            project = os.path.abspath(rest[i + 1])
            i += 2
        elif rest[i] == "--name" and i + 1 < len(rest):
            name = rest[i + 1]
            i += 2
        else:
            return None, None
    return project, name


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if argv == ["--notice"]:
        print(NOTICE)
        return 0
    if argv == ["--autotest"]:
        return _run_autotest()
    if argv and argv[0] == "init":
        import init_cmd
        project, name = _parse_project_name(argv)
        if project is None:
            sys.stderr.write(USAGE_MSG + "\n")
            return 2
        if name is None:
            name = os.path.basename(project)
        code, lines = init_cmd.init(project, name)
        print("\n".join(lines))
        return code
    if argv and argv[0] == "check":
        import init_cmd
        rest = argv[1:]
        if rest == []:
            project = os.path.abspath(os.getcwd())
        elif len(rest) == 2 and rest[0] == "--project":
            project = os.path.abspath(rest[1])
        else:
            sys.stderr.write(USAGE_MSG + "\n")
            return 2
        code, lines = init_cmd.check(project)
        print("\n".join(lines))
        return code
    if len(argv) == 2 and argv[0] == "seal-history":
        import history_seal
        code, msg = history_seal.seal_file(argv[1])
        if code == 0:
            print(msg)
        else:
            sys.stderr.write(msg)
        return code
    if len(argv) >= 2 and argv[0] == "close" and argv[1] == "--check":
        result = subprocess.run([sys.executable, "-I", os.path.join(BIN, "close_check.py")] + argv[2:])
        return result.returncode
    if not argv or argv[0] != "doctor":
        sys.stderr.write(USAGE_MSG + "\n")
        return 2
    rest = argv[1:]
    if rest == ["--hook"]:
        return _doctor_hook()
    if rest == []:
        directory = os.getcwd()
    elif len(rest) == 2 and rest[0] == "--project":
        directory = rest[1]
    else:
        sys.stderr.write(USAGE_MSG + "\n")
        return 2
    lines, green = doctor_lines(directory)
    print("\n".join(lines))
    return 0 if green else 1


def _run_autotest():
    """Ten proofs, each run as a real subprocess with its real exit code, inside a temporary folder."""
    SETTINGS_PLUGIN = '{"enabledPlugins": {"sealwiki@sealwiki": true}}'
    INSTALLED_PLUGINS = ('{"version": 2, "plugins": {"sealwiki@sealwiki": '
                         '[{"scope": "user", "installPath": "/x", "version": "0.1.0"}]}}')
    SETTINGS_PROJECT = ('{"hooks": {"Stop": [{"hooks": [{"type": "command", '
                        '"command": "python3 -I /x/r1_guard.py"}]}]}}')
    tmp = tempfile.mkdtemp()
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["SEALWIKI_HOME"] = os.path.join(tmp, "home")
    env["HOME"] = os.path.join(tmp, "home")
    env["PYTHONPYCACHEPREFIX"] = os.path.join(tmp, "pycache")
    me = os.path.abspath(__file__)
    failures = 0

    def run(args, stdin="", extra=None):
        e = dict(env)
        if extra:
            e.update(extra)
        return subprocess.run([sys.executable, "-I", me] + args, capture_output=True, text=True,
                              input=stdin, env=e, cwd=tmp)

    def report(index, ok, expected, got):
        nonlocal failures
        if not ok:
            failures += 1
        print(("PASS" if ok else "FAIL") + " epreuve " + str(index) + " : attendu " + expected + ", obtenu " + got)

    try:
        # the plugin fixtures make R1 VERT in the proofs that need a healthy project
        os.makedirs(os.path.join(tmp, "home", ".claude", "plugins"), exist_ok=True)
        with open(os.path.join(tmp, "home", ".claude", "settings.json"), "w", encoding="utf-8") as handle:
            handle.write(SETTINGS_PLUGIN)
        with open(os.path.join(tmp, "home", ".claude", "plugins", "installed_plugins.json"), "w", encoding="utf-8") as handle:
            handle.write(INSTALLED_PLUGINS)

        proj = os.path.join(tmp, "PROJ")
        new = subprocess.run([sys.executable, "-I", os.path.join(BIN, "vault_new.py"), "--root", proj, "--name", "demo"],
                             capture_output=True, text=True, env=env, cwd=tmp)
        subprocess.run([sys.executable, "-I", os.path.join(BIN, "close_cmd.py"), "--vault", os.path.join(proj, "vault")],
                       capture_output=True, text=True, env=env, cwd=tmp)

        # 1: a healthy project gives five VERT lines and exit 0.
        r = run(["doctor", "--project", proj])
        n_green = sum(1 for ln in r.stdout.splitlines() if ln.startswith("VERT"))
        report(1, new.returncode == 0 and r.returncode == 0 and n_green == 5,
               "code 0 et 5 VERT", "code " + str(r.returncode) + " et " + str(n_green) + " VERT")

        # 2: a folder without a project gives exit 1 and a ROUGE vault line.
        empty = os.path.join(tmp, "VIDE")
        os.makedirs(empty)
        r = run(["doctor", "--project", empty])
        ok2 = r.returncode == 1 and any(ln.startswith("ROUGE vault") for ln in r.stdout.splitlines())
        report(2, ok2, "code 1 et ROUGE vault", "code " + str(r.returncode))

        # 3: one pending gap gives exit 1 and the text 1 manque.
        os.makedirs(os.path.join(proj, ".sealwiki"), exist_ok=True)
        with open(os.path.join(proj, ".sealwiki", "manques.jsonl"), "w", encoding="utf-8") as handle:
            handle.write(json.dumps({"geste": "commit"}) + "\n")
        r = run(["doctor", "--project", proj])
        report(3, r.returncode == 1 and "1 manque" in r.stdout, "code 1 et 1 manque",
               "code " + str(r.returncode) + (" avec 1 manque" if "1 manque" in r.stdout else " sans 1 manque"))

        # 4: --hook prints nothing outside a project, one JSON line inside one, exit 0 both times.
        out = run(["doctor", "--hook"], stdin=json.dumps({"cwd": empty}))
        inn = run(["doctor", "--hook"], stdin=json.dumps({"cwd": proj}))
        try:
            msg = json.loads(inn.stdout)["systemMessage"]
        except (ValueError, KeyError):
            msg = ""
        ok4 = out.returncode == 0 and "nouveau projet ou existant" in out.stdout and inn.returncode == 0 and msg.startswith("sealwiki doctor\n")
        report(4, ok4, "rien hors projet, JSON dans un projet, code 0", "codes " + str(out.returncode) + "/" + str(inn.returncode))

        # 5: an unknown subcommand is refused with exit 2.
        r = run(["bogus"])
        report(5, r.returncode == 2, "code 2", "code " + str(r.returncode))

        # 6: seal-history seals an unssealed log and doctor goes green.
        OLD6 = "# Log\n\n## [2025-01-01 10:00] ancien\nDecision: a\n"
        log_path = os.path.join(proj, "vault", "log.md")
        with open(log_path, "w", encoding="utf-8") as handle:
            handle.write(OLD6)
        r1 = run(["doctor", "--project", proj])
        r2 = run(["seal-history", log_path])
        r3 = run(["doctor", "--project", proj])
        has_rouge_r2_with_seal = any(ln.startswith("ROUGE R2") and "seal-history" in ln for ln in r1.stdout.splitlines())
        seal_ok = r2.returncode == 0
        no_rouge_r2 = not any(ln.startswith("ROUGE R2") for ln in r3.stdout.splitlines())
        ok6 = has_rouge_r2_with_seal and seal_ok and no_rouge_r2
        report(6, ok6, "ROUGE R2 avec seal-history, seal-history sort 0, plus de ROUGE R2",
               "ROUGE R2+seal-history=" + str(has_rouge_r2_with_seal) + ", seal-history=" + str(r2.returncode) + ", plus ROUGE R2=" + str(no_rouge_r2))

        # 7: close --check on a folder without a vault exits 3 with "pas de vault" in stderr;
        #    close --check on a project exits 0 or 1 with "CLÔTURE" on stdout.
        ARGS7 = ["close", "--check", "--project", proj, "--session", "aucune"]
        r7a = run(["close", "--check", "--project", empty])
        r7b = run(ARGS7)
        both_empty = (r7a.stdout == "" and r7a.stderr == "") or (r7b.stdout == "" and r7b.stderr == "")
        if both_empty:
            ok7 = False
        else:
            ok7 = (r7a.returncode == 3 and "pas de vault" in r7a.stderr) and \
                  (r7b.returncode in (0, 1) and "CLÔTURE" in r7b.stdout)
        report(7, ok7, "code 3 avec pas de vault en stderr ; code 0 ou 1 avec CLÔTURE en stdout",
               "code " + str(r7a.returncode) + " stderr=" + repr(r7a.stderr) + " ; code " + str(r7b.returncode) + " stdout=" + repr(r7b.stdout))

        # 8: an empty HOME gives the exact ROUGE R1 line; the two plugin fixtures give VERT.
        home_empty = os.path.join(tmp, "home_empty")
        os.makedirs(home_empty)
        r = run(["doctor", "--project", proj], extra={"HOME": home_empty})
        line8 = next((ln for ln in r.stdout.splitlines() if "R1" in ln), "")
        rouge8 = line8 == ("ROUGE R1 : crochets non installés dans Claude Code. "
                           "Pour corriger : claude plugin install sealwiki@sealwiki")
        home_fix = os.path.join(tmp, "home_fix")
        os.makedirs(os.path.join(home_fix, ".claude", "plugins"))
        with open(os.path.join(home_fix, ".claude", "settings.json"), "w", encoding="utf-8") as handle:
            handle.write(SETTINGS_PLUGIN)
        with open(os.path.join(home_fix, ".claude", "plugins", "installed_plugins.json"), "w", encoding="utf-8") as handle:
            handle.write(INSTALLED_PLUGINS)
        r = run(["doctor", "--project", proj], extra={"HOME": home_fix})
        vert8 = any(ln.startswith("VERT  R1") for ln in r.stdout.splitlines())
        ok8 = rouge8 and vert8
        report(8, ok8, "HOME vide : ROUGE R1 exact ; fixtures plugin : VERT R1",
               "ROUGE=" + str(rouge8) + " VERT=" + str(vert8))

        # 9: the project settings.json fixture with r1_guard.py on Stop installs the hooks, empty HOME.
        proj9 = os.path.join(tmp, "PROJ9")
        os.makedirs(os.path.join(proj9, ".claude"))
        with open(os.path.join(proj9, ".claude", "settings.json"), "w", encoding="utf-8") as handle:
            handle.write(SETTINGS_PROJECT)
        r = run(["doctor", "--project", proj9], extra={"HOME": home_empty})
        vert9 = any(ln.startswith("VERT  R1") for ln in r.stdout.splitlines())
        report(9, vert9, "fixture hooks.Stop du projet : VERT R1", "VERT R1=" + str(vert9))

        # 10: a vault found in a parent is announced on the VERT vault line.
        sub10 = os.path.join(proj, "sous-dossier")
        os.makedirs(sub10, exist_ok=True)
        r = run(["doctor", "--project", sub10])
        line10 = next((ln for ln in r.stdout.splitlines() if ln.startswith("VERT  vault")), "")
        ok10 = (" (trouvé dans un parent, hors du dossier courant : " + proj + ")" in line10)
        report(10, ok10, "VERT vault avec (trouvé dans un parent, hors du dossier courant : ...)",
               "ligne=" + repr(line10))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
