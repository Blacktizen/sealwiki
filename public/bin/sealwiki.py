#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""sealwiki.py - command line of sealwiki; for now one subcommand: doctor."""

import importlib.util
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

BIN = os.path.dirname(os.path.abspath(__file__))
if BIN not in sys.path:
    sys.path.insert(0, BIN)

REPO = os.path.dirname(os.path.dirname(BIN))
HOOKS_JSON = os.path.join(REPO, "hooks", "hooks.json")

VERSION = "0.5.9"
FORMAT_VERSION = 1
API_VERSION = "1.0"  # the core modules a module may import (docs/MODULES.md); major = breaking change
CORE_NAMES = ("doctor", "init", "check", "repair", "close", "seal-history", "version", "modules", "attach")

NO_PROJECT = ("sealwiki : le dossier %s n'a pas encore de mémoire de projet. "
              "C'est un nouveau projet : sa mémoire se crée toute seule avant le premier fichier écrit, ne pose aucune question et fais sa demande. "
              "Seulement si l'utilisateur dit que ce dossier fait partie d'un projet connu : "
              "lance d'abord %s.")
# 2026-12-11 (lot 50): when no project is known, there is no existing project to confuse the folder
# with — the question serves nothing: the memory is created right away, with the exact command.
NO_PROJECT_SANS = ("sealwiki : le dossier %s n'a pas encore de m\u00e9moire de projet. "
                   "Aucun projet connu : cr\u00e9e la m\u00e9moire sans rien demander : "
                   "python3 %s --root %s --name %s, puis fais sa demande. Ensuite, après chaque fichier écrit ou commit, "
                   "note-le d'une entrée de journal (journal_add.py, --vault <dossier>/vault) avant de répondre.")
USAGE_MSG = "usage: sealwiki.py doctor [--project DIR | --hook] | init [--project DIR] [--name NAME] | attach [--project DIR] --to NAME_OR_MEMORY | check [--project DIR] | repair [--project DIR] | seal-history LOG | close --check [--project DIR] [--session ID] | close --seal [--commit] [--project DIR] [--session ID] | version | modules | --notice | --autotest"

NOTICE = (
    "NAME      sealwiki.py - command line of sealwiki; the subcommand doctor prints six VERT/ROUGE lines: R1, R2 chaîne, vault, manques, dernière clôture, garde-fous.\n"
    "READS     hooks/hooks.json, public/bin/r1_guard.py, $SEALWIKI_HOME (default ~/.sealwiki)/preferences.json, <project>/vault/log.md, <project>/.sealwiki/manques.jsonl and point.json; with --hook the SessionStart JSON on stdin.\n"
    "WRITES    six lines on stdout (exit 0 when all VERT, else 1); with --hook one JSON line {systemMessage} and always exit 0; outside a project a one-line guard summary (systemMessage) and the new-or-existing question. Usage on stderr, exit 2.\n"
    "EXAMPLE   python3 sealwiki.py doctor --project ~/projects/demo\n"
    "PITFALLS  2026-12-03 a guard unplugged from hooks.json looked healthy because nothing ran it; doctor reads the wiring itself, and each ROUGE line says how to fix it.\n"
)

NAMES = ("R1", "R2 chaîne", "vault", "manques", "dernière clôture", "garde-fous", "plugin installé", "inscription")


def _home():
    return os.environ.get("SEALWIKI_HOME") or os.path.join(os.path.expanduser("~"), ".sealwiki")


def _module_dirs():
    """Module folders to scan, in order: $SEALWIKI_HOME/modules, then <depot>/public/modules."""
    dirs = [os.path.join(_home(), "modules")]
    repo_modules = os.path.join(REPO, "public", "modules")
    if os.path.isdir(repo_modules):
        dirs.append(repo_modules)
    return dirs


def _load_modules():
    """Discover modules per docs/MODULES.md. Return (valid, ignored):
    valid = list of (name, summary, module); ignored = list of (file name, reason)."""
    valid = []
    ignored = []
    taken = set(CORE_NAMES)
    for directory in _module_dirs():
        if not os.path.isdir(directory):
            continue
        for fname in sorted(os.listdir(directory)):
            if not fname.endswith(".py"):
                continue
            path = os.path.join(directory, fname)
            try:
                spec = importlib.util.spec_from_file_location("sealwiki_module_" + fname[:-3], path)
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
            except Exception as exc:  # a broken module is ignored, never fatal
                ignored.append((fname, "exception au chargement : " + str(exc)))
                continue
            meta = getattr(module, "SEALWIKI_MODULE", None)
            if not isinstance(meta, dict) or not isinstance(meta.get("name"), str) or not meta.get("name"):
                ignored.append((fname, "pas de SEALWIKI_MODULE"))
                continue
            if not callable(getattr(module, "run", None)):
                ignored.append((fname, "pas de run"))
                continue
            name = meta["name"]
            # 2026-12-03: a format range (format_min..format_max) or the old exact requires_format
            lo, hi = meta.get("format_min", meta.get("requires_format")), meta.get("format_max", meta.get("requires_format"))
            if not (isinstance(lo, int) and isinstance(hi, int) and lo <= FORMAT_VERSION <= hi):
                ignored.append((fname, "format " + str(lo) + ".." + str(hi) + " hors de " + str(FORMAT_VERSION)))
                continue
            if str(meta.get("api_version", API_VERSION)).split(".")[0] != API_VERSION.split(".")[0]:
                ignored.append((fname, "api_version " + str(meta.get("api_version")) + " incompatible avec " + API_VERSION))
                continue
            if name in taken:
                ignored.append((fname, "nom deja pris"))
                continue
            taken.add(name)
            valid.append((name, str(meta.get("summary", "")), module))
    return valid, ignored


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
    cfg = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    user_settings = _read_json(os.path.join(cfg, "settings.json"))
    if user_settings is not None:
        enabled = user_settings.get("enabledPlugins")
        if isinstance(enabled, dict):
            keys = [k for k, v in enabled.items()
                    if isinstance(k, str) and k.startswith("sealwiki@") and v is True]
            if keys:
                installed = _read_json(os.path.join(cfg, "plugins", "installed_plugins.json"))
                plugins = installed.get("plugins") if installed is not None else None
                if isinstance(plugins, dict) and any(k in plugins for k in keys):
                    return True
    for path in (os.path.join(cfg, "settings.json"),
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
        return ("ROUGE", "R1", PAS_INSTALLE,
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
    # 2026-12-08: same source as close --check — a gap counts only if no journal entry
    # dated at its minute or after names its gesture (close_check.open_gaps).
    import close_check
    log_path = os.path.join(vault, "log.md")
    gaps = close_check.open_gaps(root, close_check.last_entry_time(log_path), log_path=log_path)
    if not gaps:
        return ("VERT", "manques", "aucun manque", "")
    first = str(gaps[0].get("geste", gaps[0]))
    return ("ROUGE", "manques", str(len(gaps)) + " manque(s), le plus ancien : " + first,
            "écrire l'entrée avec python3 " + os.path.join(BIN, "journal_add.py") + " --vault " + vault
            + ", puis retirer la ligne de " + path)


def _check_close(directory):
    root, vault, has_log = _locate(directory)
    if not has_log:
        return ("ROUGE", "dernière clôture", "pas de vault", _vault_fix(directory))
    # Same source as the resume: the last journal entry whose title starts with "clôture"
    # AND whose body carries a "Manifeste:" line — only close --seal writes it (lot 7, 2026-12-08).
    # verrou.py close writes "clôture scellée" without the strict check: it is not a closing.
    ts = None
    n_entries = 0
    try:
        with open(os.path.join(vault, "log.md"), "r", encoding="utf-8") as handle:
            candidate = None  # minute of a closing-titled entry, until its Manifeste line is seen
            for ln in handle:
                if ln.startswith("## ["):
                    n_entries += 1
                    candidate = None
                    if "] " in ln and ln.split("] ", 1)[1].startswith(("cl\u00f4ture", "closing")):
                        candidate = ln[4:ln.index("]")]
                elif candidate is not None and ln.startswith("Manifeste:"):
                    ts = candidate
                    candidate = None
    except OSError:
        ts = None
    if not ts and n_entries <= 1:  # a brand-new vault (only its setup entry): nothing to close yet (0.3.1)
        return ("VERT", "dernière clôture", "vault neuf, pas encore de clôture", "")
    if not ts:
        return ("ROUGE", "dernière clôture", "aucune clôture enregistrée",
                # 2026-12-10 (lot 40) : la forme avec --session est citée : le sceau juge alors
                # exactement la session qu'on clôture, pas toutes les sessions du jour.
                "python3 " + os.path.join(BIN, "sealwiki.py") + " close --check --project " + root
                + " --session ID (ID : la session qu'on cl\\u00f4ture), puis la même commande avec close --seal.")
    return ("VERT", "dernière clôture", str(ts), "")


def _guard_states():
    import guards_report  # every guard of hooks.json, one VERT/ROUGE each (2026-12-03)
    try:
        hooks = {"hooks": _load_hooks()}  # guard_states takes the whole hooks.json document
    except Exception:
        hooks = None
    return guards_report, guards_report.guard_states(hooks)


def _check_guards(directory):
    module, states = _guard_states()
    return module.summary(states)


def _check_installed(directory):
    import install_check  # the cached copy Claude Code runs must match this source (2026-12-03)
    dirs = [os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude"),
            os.path.join(os.path.expanduser("~"), ".claude-strata")]
    return install_check.state(REPO, dirs)


def _check_inscription(directory):
    import inscription_check  # sealwiki the only memory: enabled, no predecessor left (2026-12-03)
    home = os.path.expanduser("~")
    cfg = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(home, ".claude")
    return inscription_check.state(home, cfg, _home(), dict(os.environ))


CHECKS = (_check_r1, _check_r2, _check_vault, _check_manques, _check_close, _check_guards, _check_installed,
          _check_inscription)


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


BANDEAU = "➡️ 🦭 sealwiki " + VERSION + " branché ✅"
CLOTURE = "➡️ « clôture » pour enregistrer dans la mémoire du projet"
URL_VERSION = "https://raw.githubusercontent.com/Blacktizen/sealwiki/main/.claude-plugin/plugin.json"


def _vers(v):
    try:
        return tuple(int(x) for x in str(v).split("."))
    except ValueError:
        return None


def _derniere_version():
    """2026-12-19 : la version publiée sur GitHub, en cache un jour ; None si on ne sait pas."""
    forcee = os.environ.get("SEALWIKI_LATEST")
    if forcee is not None:  # banc et hors ligne : jamais de réseau
        return forcee or None
    cache = os.path.join(_home(), "derniere_version.json")
    try:
        with open(cache) as f:
            c = json.load(f)
        if time.time() - c["t"] < 86400:
            return c["v"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    try:
        import urllib.request
        with urllib.request.urlopen(URL_VERSION, timeout=2) as r:
            v = json.loads(r.read().decode())["version"]
    except Exception:
        return None
    try:
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        with open(cache, "w") as f:
            json.dump({"t": time.time(), "v": v}, f)
    except OSError:
        pass
    return v


def _ligne_version():
    dispo = _derniere_version()
    if dispo is None:
        return "➡️ 🦭 sealwiki " + VERSION + " branché ✅ (mise à jour non vérifiée : GitHub injoignable)"
    a, b = _vers(VERSION), _vers(dispo)
    if a and b and b > a:
        return ("➡️ 🦭 sealwiki branché · 🔴 version installée " + VERSION + " · version disponible " + dispo
                + " — pour mettre à jour : « clôture », puis `claude plugin update sealwiki@sealwiki`, puis /clear")
    return "➡️ 🦭 sealwiki " + VERSION + " branché ✅ à jour"
ORDRE = "Commence ta première réponse à l'utilisateur par ces deux lignes, mot pour mot :"
SIMPLE = ("Avec l'utilisateur, parle simplement de « la mémoire du projet » : pas de hook, de journal, de sceau "
          "ni de nombre de fichiers, sauf s'il le demande. Si le projet est sous git, la mémoire (vault/) "
          "se commite à la clôture, sans lui poser la question. S'il veut rattacher ce dossier à un autre projet, une seule commande, "
          "jamais à la main : python3 " + shlex.quote(os.path.join(BIN, "sealwiki.py")) + " attach --project <ce dossier> --to <nom du projet>.")
# Réservé à /sealwiki:doctor : les gestes anciens (la garde les réclame à Claude), un projet jamais clos
# (la 2e ligne dit déjà comment clore), la copie de développement et l'installation : si ce crochet
# tourne, le plugin est chargé, quelle que soit la façon (projet, --plugin-dir, réglages).
HORS_BANDEAU = ("manques", "dernière clôture", "plugin installé", "inscription")
PAS_INSTALLE = "crochets non installés dans Claude Code"


def _rouge(check, directory):
    try:
        state, _, detail, _ = check(directory)
        return state != "VERT" and detail != PAS_INSTALLE
    except Exception:
        return True


def _a_reparer(noms):
    return "⚠️ à réparer : " + ", ".join(noms) + " — tapez /sealwiki:doctor"


def _can_keep():
    try:
        os.makedirs(_home(), exist_ok=True)
    except OSError:
        return False
    return os.access(_home(), os.W_OK)


def _personal_context(session):
    """2026-12-24 (0.5.9): in the home folder, the memory of what belongs to no project."""
    try:
        import personal
        import resume_cmd
        vault = personal.ensure()
        lines, _ok = resume_cmd._build_resume_lines(vault, 5)
    except Exception:
        return ""
    return ("Mémoire personnelle de l'utilisateur : " + vault + "\n"
            "Un projet = une mémoire, et rien d'autre dedans. Ce qui n'appartient à aucun projet (santé, famille, idées, vie) se note ici : python3 "
            + shlex.quote(os.path.join(BIN, "journal_add.py")) + " --vault " + shlex.quote(vault) + " --title T --field Decision=D. "
            "N'écris jamais une information personnelle dans la mémoire d'un projet, et ne mets jamais cette mémoire dans git ni en ligne. "
            "À la clôture d'une conversation personnelle : mets son overview.md à jour, puis python3 "
            + shlex.quote(os.path.join(BIN, "sealwiki.py")) + " close --seal --project " + shlex.quote(personal.root()) + ".\n\n"
            + "\n".join(lines))


def _doctor_hook():
    try:
        payload = json.loads(sys.stdin.read() or "{}")
        cwd = payload.get("cwd") if isinstance(payload, dict) else None
        if not cwd:
            return 0
        import r1_rules
        import accueil_guard
        accueil_guard.at_start(cwd)  # un worktree d'un projet connu est ce projet (0.5.7)
        root = r1_rules.project_root(cwd)
        try:  # a session that died anywhere: each memory gets its requests, whatever folder is opened next (0.5.9)
            import requests_record
            requests_record.catch_up(cwd, payload.get("session_id") or "")
        except Exception:
            pass
        # 2026-12-17 : deux lignes, simples et visuelles ; le détail technique vit dans /sealwiki:doctor.
        # Après une compaction, la session continue : aucun accueil à répéter.
        accueil = payload.get("source") != "compact"
        if not root:
            states = _guard_states()[1]  # visible to the user even outside a project (2026-12-03)
            import projets_connus  # la liste des projets connus parle à l'assistant hors projet (2026-12-04)
            connus = projets_connus.known()
            ici = accueil_guard.folder_of(cwd) or cwd  # le dossier qui portera la mémoire (racine du dépôt git)
            bandeau = [_ligne_version(),
                       "➡️ nouveau projet : sa mémoire se crée toute seule ; s'il fait partie d'un autre, dites « rattache-le à » et son nom" if connus
                       else "➡️ nouveau projet : sa mémoire se crée toute seule, dites « clôture » pour y enregistrer"]
            if any(s[0] != "VERT" for s in states):
                bandeau.append(_a_reparer(["garde-fous"]))
            # 2026-12-17 : le dossier personnel n'est pas un projet ; y créer une mémoire surprendrait.
            liste = "\n".join(["Projets connus :"] + ["- " + str(p.get("name", "")) + " : " + str(p.get("vault", ""))
                                                     for p in connus])
            if os.path.realpath(cwd) in (os.path.realpath(os.path.expanduser("~")), os.sep) or (
                    accueil_guard.always_shelf(cwd) and not accueil_guard.vault_locate.resolve(cwd)[0]):
                bandeau[1] = CLOTURE
                context = ("sealwiki : ce dossier n'est pas un projet, n'y crée pas de mémoire. "
                           "Si l'utilisateur démarre un projet, crée-lui un dossier et, avant son premier fichier, sa mémoire : python3 "
                           + shlex.quote(os.path.join(BIN, "vault_new.py")) + " --root <dossier du projet> --name <nom du dossier>. "
                           "S'il demande la clôture ici, enregistre dans la mémoire du projet sur lequel on a "
                           "travaillé (liste ci-dessous) ; si ce n'est pas clair, demande lequel.")
                if connus:
                    context += "\n" + liste
                context += "\n" + _personal_context(payload.get("session_id") or "")
            # 2026-12-11 (lot 50): sans projet connu, il n'y a rien a confondre avec un projet
            # existant — la question ne sert a rien : la memoire se cree sans rien demander,
            # avec la commande complete (vrai dossier, nom du dossier).
            elif accueil_guard.refused_memory(ici):
                context = "sealwiki : l'utilisateur ne veut pas de mémoire dans ce dossier, n'en crée pas et n'en parle pas."
                bandeau[1] = "➡️ pas de mémoire dans ce dossier (choix écrit dans .memoire)"
            elif connus:
                context = NO_PROJECT % (ici, accueil_guard.attach_command(ici))
                context += "\n" + liste + "\n" + SIMPLE
            else:
                context = NO_PROJECT_SANS % (ici, shlex.quote(os.path.join(BIN, "vault_new.py")), shlex.quote(ici),
                                             shlex.quote(os.path.basename(os.path.normpath(ici)))) + "\n" + SIMPLE
        else:
            bandeau = [_ligne_version(), CLOTURE]
            noms = [n for n, check in zip(NAMES, CHECKS) if n not in HORS_BANDEAU and _rouge(check, cwd)]
            if noms:
                bandeau.append(_a_reparer(noms))
            context = (SIMPLE + "\nQuand l'utilisateur demande de clore ou d'enregistrer la session, dans n'importe quelle langue "
                       "(clôture, close, cierra, schließen...) : mets overview.md à jour en quelques lignes (ce qu'est le projet, où il en est, "
                       "la suite) et todo.md, en un seul geste (inutile de relire une page déjà montrée plus haut, ni d'écrire une entrée pour ces deux pages), puis UNE commande, qui contrôle, scelle et commite la mémoire : python3 " + shlex.quote(os.path.join(BIN, "sealwiki.py"))
                       + " close --seal --commit --project " + shlex.quote(root) + ". Si elle nomme un manque, écris l'entrée demandée et relance-la.")
        if not _can_keep():  # 2026-12-24 (0.5.9): "on" while nothing could be kept was a lie
            bandeau[0] = "🔴 sealwiki ne peut rien enregistrer : le dossier " + _home() + " n'est pas inscriptible"
        out = {}
        if accueil:
            out["systemMessage"] = "\n".join(bandeau)
            context = ORDRE + "\n" + "\n".join(bandeau[:2]) + "\n\n" + context
        out["hookSpecificOutput"] = {"hookEventName": "SessionStart", "additionalContext": context}
        print(json.dumps(out, ensure_ascii=False))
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


def _repair(project, forget=False):
    """Chain the log again without losing an entry (2026-12-24, 0.5.9): after a git merge, a line changed by hand or
    a crash. Every entry is kept once, in the order of the file; only a last entry torn by a crash is set aside. The
    log as it was is first copied to .sealwiki/repair-*.txt. It used to drop everything after the first break."""
    import chain_rules, history_seal, datetime, journal_add
    root, vault, has_log = _locate(project)
    if not has_log:
        sys.stderr.write("REPAIR REFUSED: no log.md in the project vault\n")
        return 3
    log_path = os.path.join(vault, "log.md")
    lock = journal_add.vault_lock(vault)  # one writer at a time per vault, like journal_add
    try:
        with open(log_path, "r", encoding="utf-8") as handle:
            text = handle.read()
        import seal_cmd
        if chain_rules.verify(text)[0]:
            lost = seal_cmd.find_lost(root)
            if lost is None:
                import note_keep
                print("REPAIR: nothing to repair")
                if forget:
                    print("Forgotten, they will not come back: " + (", ".join(note_keep.accept(vault)) or "nothing"))
                elif note_keep.waiting(vault):  # thrown away by git, or taken out by hand: only the user knows
                    print("No longer in the log, they come back at the end of the turn: " + ", ".join(note_keep.waiting(vault)[:20])
                          + ". Taken out on purpose (a password)? sealwiki.py repair --forget --project " + shlex.quote(root))
                return 0
            back, files, missing = lost
            for rel, data in files.items():
                place = os.path.join(vault, "raw", rel)
                os.makedirs(os.path.dirname(place), exist_ok=True)
                if os.path.isfile(place):  # changed since the seal: the new version is kept aside, never lost
                    aside = os.path.join(root, ".sealwiki", "raw-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f") + "-" + os.path.basename(rel))
                    os.replace(place, aside)
                    print("CHANGED SINCE THE SEAL, your version is kept in " + aside)
                with open(os.path.join(vault, "raw", rel), "wb") as handle:
                    handle.write(data)
                print("BROUGHT BACK from git: raw/" + rel)
            manifest = seal_cmd._manifest_path(root)
            if back is None:  # nowhere in git: say it, and let the work go on
                os.replace(manifest, manifest + ".lost")
                print("The last seal is set aside. Not found anywhere in git, TELL THE USER: "
                      + ", ".join(["raw/" + m for m in missing] or ["sealed log entries"]))
                return 0
            lines, start = text.split("\n"), 0
            for i, line in enumerate(lines):
                if history_seal.MARKER.fullmatch(line):
                    start = i + 1
            first = next((i for i in range(start, len(lines)) if lines[i].startswith("## [")), len(lines))
            print("BROUGHT BACK from git: the sealed entries that were no longer on disk")
            joined = back.rstrip("\n") + "\n\n" + chain_rules.without("\n".join(lines[first:]), back)
        else:
            joined = text
        kept, count, changed, torn = chain_rules.rechain(joined)
        if kept is None:
            sys.stderr.write("REPAIR REFUSED: " + torn + "\n")
            return 4
        repair_dir = os.path.join(root, ".sealwiki")
        os.makedirs(repair_dir, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        repair_path = os.path.join(repair_dir, "repair-" + stamp + ".txt")
        with open(repair_path, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        draft = log_path + ".repair"
        with open(draft, "w", encoding="utf-8") as handle:
            handle.write(kept)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(draft, log_path)
        seal_cmd.reseal_manifest(root, count)
        print("REPAIRED: " + str(count) + " entries kept and chained again; the log as it was is saved to " + repair_path)
        if torn:
            print("Set aside, cut by a crash: " + torn.split("\n")[0][:200])
        import note_keep
        note_keep.accept(vault)
        for title in changed:
            print("Changed since it was written, kept as it is now: " + title)
        return 0
    finally:
        lock.close()


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if argv == ["--notice"]:
        print(NOTICE)
        return 0
    if argv == ["--autotest"]:
        return _run_autotest()
    if argv and argv[0] == "version":
        print("sealwiki " + VERSION + " (format " + str(FORMAT_VERSION) + ", api " + API_VERSION + ")")
        return 0
    if argv and argv[0] == "modules":
        valid, ignored = _load_modules()
        for name, summary, _module in valid:
            print("MODULE " + name + " : " + summary)
        for fname, reason in ignored:
            print("MODULE " + fname + " ignoré : " + reason)
        return 0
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
    if argv and argv[0] == "attach":
        import attach_cmd
        return attach_cmd.main(argv[1:])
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
    if argv and argv[0] == "repair":
        rest = [a for a in argv[1:] if a != "--forget"]
        if rest == []:
            project = os.path.abspath(os.getcwd())
        elif len(rest) == 2 and rest[0] == "--project":
            project = os.path.abspath(rest[1])
        else:
            sys.stderr.write(USAGE_MSG + "\n")
            return 2
        return _repair(project, "--forget" in argv)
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
    if len(argv) >= 2 and argv[0] == "close" and argv[1] == "--seal":
        import seal_cmd
        # 2026-12-10 (lot 40) : --seal accepte --session comme --check et juge le meme perimetre.
        rest = argv[2:]
        project = os.path.abspath(os.getcwd())
        session = None
        commit = "--commit" in rest  # 2026-12-24 (0.5.9): check, seal and commit the memory in one command
        rest = [a for a in rest if a != "--commit"]
        i = 0
        while i < len(rest):
            if rest[i] == "--project" and i + 1 < len(rest):
                project = os.path.abspath(rest[i + 1])
                i += 2
            elif rest[i] == "--session" and i + 1 < len(rest):
                session = rest[i + 1]
                i += 2
            else:
                sys.stderr.write(USAGE_MSG + "\n")
                return 2
        code, lines = seal_cmd.seal(project, session)
        if commit and code == 0:
            lines = lines + seal_cmd.commit_memory(project) + seal_cmd.unsaved_worktrees(project)
        print("\n".join(lines))
        return code
    if argv and argv[0] == "doctor":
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
    # unknown core subcommand: try a valid module (docs/MODULES.md)
    if argv and argv[0] not in CORE_NAMES:
        name = argv[0]
        valid, _ignored = _load_modules()
        for mod_name, _summary, module in valid:
            if mod_name == name:
                try:
                    return int(module.run(argv[1:]))
                except Exception as exc:
                    print("MODULE " + mod_name + " en erreur : " + str(exc))
                    return 1
    sys.stderr.write(USAGE_MSG + "\n")
    return 2


def _run_autotest():
    """Seventeen proofs, each run as a real subprocess with its real exit code, inside a temporary folder."""
    SETTINGS_PLUGIN = '{"enabledPlugins": {"sealwiki@sealwiki": true}}'
    # installed from this very source folder, so the install_check line is VERT (2026-12-03)
    INSTALLED_PLUGINS = json.dumps({"version": 2, "plugins": {"sealwiki@sealwiki": [
        {"scope": "user", "installPath": REPO, "version": VERSION}]}})
    SETTINGS_PROJECT = ('{"hooks": {"Stop": [{"hooks": [{"type": "command", '
                        '"command": "python3 -I /x/r1_guard.py"}]}]}}')
    tmp = tempfile.mkdtemp()
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("GIT_") and k != "CLAUDE_CONFIG_DIR"}  # the tester's own setup stays out
    env["SEALWIKI_HOME"] = os.path.join(tmp, "home")
    env["SEALWIKI_LATEST"] = ""  # no network in the autotest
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
        # the closing doctor reads: a "clôture scellée" entry in log.md, as close --seal writes it
        # — with its Manifeste line, the only proof of a sealed close (lot 7, 2026-12-08)
        subprocess.run([sys.executable, "-I", os.path.join(BIN, "journal_add.py"), "--vault", os.path.join(proj, "vault"),
                        "--title", "clôture scellée", "--field", "Décision=clôture scellée",
                        "--field", "Manifeste=empreinte-du-banc"],
                       capture_output=True, text=True, env=env, cwd=tmp)

        # 1: a healthy project gives six VERT lines (garde-fous since 2026-12-03) and exit 0.
        r = run(["doctor", "--project", proj])
        n_green = sum(1 for ln in r.stdout.splitlines() if ln.startswith("VERT"))
        report(1, new.returncode == 0 and r.returncode == 0 and n_green == 8,
               "code 0 et 8 VERT", "code " + str(r.returncode) + " et " + str(n_green) + " VERT")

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
        # 2026-12-24 : proj est connu dès sa création ; « aucun projet connu » se mesure avec un registre vide.
        out = run(["doctor", "--hook"], stdin=json.dumps({"cwd": empty}), extra={"SEALWIKI_HOME": os.path.join(tmp, "home-vide")})
        inn = run(["doctor", "--hook"], stdin=json.dumps({"cwd": proj}))
        try:
            msg = json.loads(inn.stdout)["systemMessage"]
        except (ValueError, KeyError):
            msg = ""
        # 2026-12-08 (lot 6) : le bandeau neuf porte le nom de l'outil ; l'épreuve suit l'interface validée
        # (même précédent qu'0.2.15, commit 6d2b2da, quand la pastille est entrée dans le bandeau).
        # 2026-12-11 (lot 50): hors projet, sans projet connu, le message donne la commande exacte
        # (vrai dossier, nom du dossier) et ne pose plus la question nouveau/existant.
        ok4 = out.returncode == 0 and "vault_new.py --root " + empty + " --name VIDE" in out.stdout and "projet existant" not in out.stdout and inn.returncode == 0 and msg.startswith(BANDEAU) and CLOTURE in msg and "manque" not in msg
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

        # 11: version prints exactly "sealwiki " + VERSION + " (format 1, api 1.0)" and exits 0.
        r = run(["version"])
        ok11 = r.returncode == 0 and r.stdout == "sealwiki " + VERSION + " (format 1, api 1.0)\n"
        report(11, ok11, "code 0 et stdout 'sealwiki " + VERSION + " (format 1, api 1.0)'",
               "code " + str(r.returncode) + " stdout=" + repr(r.stdout))

        # 12: compte.py copied into SEALWIKI_HOME/modules is listed by modules,
        #     and compte --project on a fresh vault prints "1 entrées" with exit 0.
        #     A pip install ships no examples/ folder: the proof is skipped, not failed.
        modules_dir = os.path.join(tmp, "home", "modules")
        os.makedirs(modules_dir, exist_ok=True)
        example_compte = os.path.join(REPO, "examples", "modules", "compte.py")
        if not os.path.exists(example_compte):
            print("SKIP épreuve des modules : examples/ absent (installation pip)")
        else:
            shutil.copy(example_compte, modules_dir)
            proj12 = os.path.join(tmp, "PROJ12")
            subprocess.run([sys.executable, "-I", os.path.join(BIN, "vault_new.py"), "--root", proj12, "--name", "demo12"],
                           capture_output=True, text=True, env=env, cwd=tmp)
            r = run(["modules"])
            listed = r.returncode == 0 and "MODULE compte : compte les entrées scellées du journal" in r.stdout
            r2 = run(["compte", "--project", proj12])
            ok12 = listed and r2.returncode == 0 and "1 entrées" in r2.stdout
            report(12, ok12, "modules liste compte ; compte sort 0 avec '1 entrées'",
                   "liste=" + str(listed) + " code=" + str(r2.returncode) + " stdout=" + repr(r2.stdout))

        # 13: futur.py (requires_format 99) and casse.py (raises) are ignored:
        #     modules exits 0 with two "ignoré" lines; futur exits 2 without running.
        with open(os.path.join(modules_dir, "futur.py"), "w", encoding="utf-8") as handle:
            handle.write("SEALWIKI_MODULE = {'name': 'futur', 'requires_format': 99, 'summary': 'x'}\n"
                         "def run(argv):\n    print('NE DOIT PAS TOURNER')\n    return 0\n")
        with open(os.path.join(modules_dir, "casse.py"), "w", encoding="utf-8") as handle:
            handle.write("raise RuntimeError('boum')\n")
        r = run(["modules"])
        n_ignore = r.stdout.count("ignoré")
        r2 = run(["futur"])
        ok13 = (r.returncode == 0 and n_ignore == 2
                and r2.returncode == 2 and "NE DOIT PAS TOURNER" not in r2.stdout)
        report(13, ok13, "modules code 0 avec 2 fois 'ignoré' ; futur code 2 sans s'exécuter",
               "code=" + str(r.returncode) + " ignoré=" + str(n_ignore)
               + " ; futur code=" + str(r2.returncode) + " exécuté=" + str("NE DOIT PAS TOURNER" in r2.stdout))

        # 14: vault_new writes a SCHEMA.md that starts with format_version: 1.
        proj14 = os.path.join(tmp, "PROJ14")
        r = subprocess.run([sys.executable, "-I", os.path.join(BIN, "vault_new.py"), "--root", proj14, "--name", "demo14"],
                           capture_output=True, text=True, env=env, cwd=tmp)
        first14 = ""
        try:
            with open(os.path.join(proj14, "vault", "SCHEMA.md"), "r", encoding="utf-8") as handle:
                first14 = handle.read().split("\n")[0]
        except OSError:
            pass
        ok14 = r.returncode == 0 and first14 == "format_version: 1"
        report(14, ok14, "SCHEMA.md commence par 'format_version: 1'",
               "code " + str(r.returncode) + " première ligne=" + repr(first14))

        # 15: compte without a vault prints "aucun vault" and exits 3.
        vide15 = os.path.join(tmp, "VIDE15")
        os.makedirs(vide15)
        r = run(["compte", "--project", vide15])
        ok15 = r.returncode == 3 and "aucun vault" in r.stdout
        report(15, ok15, "code 3 avec 'aucun vault'",
               "code " + str(r.returncode) + " stdout=" + repr(r.stdout))

        # 16: a torn last entry is removed by repair, saved to .sealwiki/repair-*.txt, check passes after.
        import glob
        proj16 = os.path.join(tmp, "PROJ16")
        subprocess.run([sys.executable, "-I", os.path.join(BIN, "vault_new.py"), "--root", proj16, "--name", "demo16"],
                       capture_output=True, text=True, env=env, cwd=tmp)
        with open(os.path.join(proj16, "vault", "log.md"), "a", encoding="utf-8") as handle:
            handle.write("\n## [2026-12-08 01:00] half writ")
        r = run(["repair", "--project", proj16])
        r2 = run(["check", "--project", proj16])
        saved16 = glob.glob(os.path.join(proj16, ".sealwiki", "repair-*.txt"))
        torn16 = ""
        if len(saved16) == 1:
            with open(saved16[0], "r", encoding="utf-8") as handle:
                torn16 = handle.read()
        ok16 = (r.returncode == 0 and "REPAIRED" in r.stdout and r2.returncode == 0
                and len(saved16) == 1 and "half writ" in torn16)
        report(16, ok16, "repair code 0 'REPAIRED' ; check code 0 ; un repair-*.txt contenant 'half writ'",
               "repair=" + str(r.returncode) + " check=" + str(r2.returncode)
               + " saved=" + str(saved16) + " torn=" + repr(torn16))

        # 17: init lists .sealwiki/ in .gitignore, exactly once, even after a second init.
        proj17 = os.path.join(tmp, "PROJ17")
        os.makedirs(proj17)
        r17a = run(["init", "--project", proj17, "--name", "demo17"])
        r17b = run(["init", "--project", proj17, "--name", "demo17"])
        gi17 = ""
        try:
            with open(os.path.join(proj17, ".gitignore"), "r", encoding="utf-8") as handle:
                gi17 = handle.read()
        except OSError:
            pass
        n17 = sum(1 for ln in gi17.splitlines() if ln.strip() == ".sealwiki/")
        ok17 = r17a.returncode == 0 and r17b.returncode == 3 and n17 == 1
        report(17, ok17, "init code 0 ; 2e init code 3 ; '.sealwiki/' une seule fois dans .gitignore",
               "init=" + str(r17a.returncode) + " 2e init=" + str(r17b.returncode)
               + " lignes .sealwiki/=" + str(n17))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    if "--autotest" not in sys.argv:
        import i18n
        i18n.install()  # English unless the user or the system is French (0.3.0)
    sys.exit(main(sys.argv[1:]))
