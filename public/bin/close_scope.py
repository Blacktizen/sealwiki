"""
NAME
    close_scope - Détermination de session et vérification stricte de clôture pour sealwiki.

READS
    - session_log.sessions_root() : racine des journaux de session (JSONL par date).
    - r1_rules.project_root(path) : racine du projet (dossier contenant vault/).
    - vault_locate.resolve(project) : tuple dont [1] est le chemin absolu du vault.
    - close_check.check(project, session) : (code, lignes) de vérification de clôture.
    - vault_check.py (script voisin) : validation du vault (PASS/FAIL/SKIP).
    - <project>/.sealwiki/manques.jsonl : lignes d'anomalies manuelles.
    - <project>/.sealwiki/manifest.json : empreinte overview_sha256 posée par le dernier sceau.
    - vault/overview.md et vault/log.md : décisions journalisées depuis le dernier sceau.

WRITES
    (rien)

PITFALLS
    2026-12-03 close --check jugeait la session la plus récente de n'importe quel projet,
    ignorait le vault (commits cités, index) et close --seal ne jugeait aucune session.
    2026-12-04 cinq décisions MySQL journalisées, overview restée sur SQLite, clôture VERTE :
    des décisions depuis le dernier sceau sans mouvement de l'overview bloquent désormais.
"""

import os
import sys
import json
import re
import glob
import hashlib
import subprocess

# Permet d'importer les modules frères (session_log, r1_rules, vault_locate, close_check)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import session_log
import r1_rules
import vault_locate
import close_check
import chain_rules


def session_for_project(project: str) -> str | None:
    """
    Retourne le nom (sans .jsonl) du fichier de session le plus récent qui concerne le projet,
    ou None si aucun.
    """
    root = r1_rules.project_root(project)
    if root is None:
        return None
    root = os.path.abspath(root)

    vault_tuple = vault_locate.resolve(project)
    vault = os.path.abspath(vault_tuple[1])

    sessions_root = session_log.sessions_root()
    pattern = os.path.join(sessions_root, "*", "*.jsonl")
    candidates = glob.glob(pattern)

    relevant = []
    for filepath in candidates:
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue

                    # Critères d'appartenance
                    if obj.get("vault") and os.path.abspath(obj["vault"]) == vault:
                        relevant.append(filepath)
                        break
                    cwd = obj.get("cwd")
                    if cwd:
                        cwd_abs = os.path.abspath(cwd)
                        if cwd_abs == root or cwd_abs.startswith(root + os.sep):
                            relevant.append(filepath)
                            break
                    inp = obj.get("input")
                    if isinstance(inp, str) and vault in inp:
                        relevant.append(filepath)
                        break
        except OSError:
            continue

    if not relevant:
        return None

    # Le plus récent par mtime
    latest = max(relevant, key=os.path.getmtime)
    name = os.path.basename(latest)
    if name.endswith(".jsonl"):
        name = name[:-6]
    return name


def manques_illisibles(project: str) -> list[str]:
    """
    Lit <root>/.sealwiki/manques.jsonl et signale les lignes non-JSON valides.
    """
    root = r1_rules.project_root(project)
    if root is None:
        return []
    path = os.path.join(root, ".sealwiki", "manques.jsonl")
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            lines = f.readlines()
    except OSError:
        return ["MANQUES ILLISIBLES : fichier"]

    out = []
    for i, line in enumerate(lines, 1):
        line = line.rstrip("\n")
        if not line.strip():
            continue
        try:
            json.loads(line)
        except json.JSONDecodeError:
            out.append(f"MANQUES ILLISIBLES : ligne {i}")
    return out


HEAD = re.compile(r"^## \[\d{4}-\d\d-\d\d \d\d:\d\d\] (.*)$")


def overview_decision_problem(root: str, vault: str) -> list[str]:
    """
    OVERVIEW À REVOIR : le manifeste du dernier sceau existe avec overview_sha256,
    des entrées portent une ligne Décision:/Decision: depuis la dernière entrée au titre
    exactement clôture, et overview.md n'a pas bougé depuis ce sceau. Jamais de faux rouge sur un
    ancien sceau sans cette cle.
    """
    mpath = os.path.join(os.path.abspath(root), ".sealwiki", "manifest.json")
    if not os.path.isfile(mpath):
        return []
    try:
        with open(mpath, "r", encoding="utf-8") as f:
            stored = json.load(f)
    except (OSError, ValueError):
        return []
    if not isinstance(stored, dict):
        return []
    sealed_sha = stored.get("overview_sha256")
    if not sealed_sha:
        return []

    overview_path = os.path.join(vault, "overview.md")
    if not os.path.isfile(overview_path):
        return []
    try:
        with open(overview_path, "rb") as f:
            current_sha = hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return []
    if current_sha != sealed_sha:
        return []

    log_path = os.path.join(vault, "log.md")
    try:
        with open(log_path, "r", encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return []
    ents = chain_rules.entries(text)

    # index de la dernière entrée dont le titre est exactement clôture (le sceau)
    last_seal = -1
    for i, ent in enumerate(ents):
        m = HEAD.match(ent["body"].split("\n", 1)[0])
        if m and m.group(1) == "clôture":
            last_seal = i

    n = 0
    for ent in ents[last_seal + 1:]:
        for line in ent["body"].split("\n")[1:]:
            if line.startswith("Décision:") or line.startswith("Decision:"):
                n += 1
                break

    if n == 0:
        return []
    return ["OVERVIEW À REVOIR : " + str(n) + " décision(s) journalisée(s) depuis le dernier sceau, "
            "overview.md n'a pas bougé : relis-la et mets-la d'accord avec elles."]


def strict_check(project: str, session: str | None = None) -> tuple[int, list[str]]:
    """
    Vérification stricte de clôture : close_check + manques illisibles + vault_check.
    Retourne (code, lignes) où code 0 = propre, 1 = incomplet, 3 = pas de vault.
    """
    if session is None:
        session = session_for_project(project)

    try:
        code, lignes = close_check.check(project, session)
        if code == 3:
            return (3, lignes)

        # Retirer la dernière ligne de conclusion si présente
        if lignes and (
            lignes[-1].startswith("CLÔTURE FAITE")
            or lignes[-1].startswith("CLÔTURE INCOMPLÈTE")
        ):
            lignes = lignes[:-1]

        # Ajouter manques illisibles
        lignes.extend(manques_illisibles(project))

        # Vault check
        vault_tuple = vault_locate.resolve(project)
        vault = vault_tuple[1]
        root = r1_rules.project_root(project)
        root = os.path.abspath(root) if root else None

        script_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vault_check.py")
        cmd = [sys.executable, "-I", script_path, "--vault", vault]
        if root and os.path.isdir(os.path.join(root, ".git")):
            cmd.extend(["--repo", root])

        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            if res.returncode not in (0, 6):
                lignes.append("VAULT : contrôle impossible")
            else:
                for out_line in res.stdout.splitlines():
                    if out_line.startswith("FAIL"):
                        lignes.append("VAULT : " + out_line)
        except Exception:
            lignes.append("VAULT : contrôle impossible")

        # Liens [[…]] morts : signalés sans bloquer la clôture (décision de l'opérateur, 2026-12-04)
        try:
            import dead_links
            lignes.extend(dead_links.warnings(vault))
        except Exception:
            pass

        # Décisions journalisées depuis le dernier sceau sans mouvement de l'overview (2026-12-04)
        if root:
            lignes.extend(overview_decision_problem(root, vault))

        # Déterminer les problèmes
        problem_prefixes = (
            "GESTE SANS ENTRÉE",
            "MANQUE",
            "MANQUES ILLISIBLES",
            "VAULT : ",
            "OVERVIEW À REVOIR",
        )
        problemes = [l for l in lignes if l.startswith(problem_prefixes)]

        if not problemes:
            session_label = session if session else "aucune"
            lignes.append(f"CLÔTURE FAITE : contrôle complet (session {session_label})")
            return (0, lignes)
        else:
            lignes.append(f"CLÔTURE INCOMPLÈTE : {len(problemes)} problème(s)")
            return (1, lignes)

    except Exception as e:
        # En cas d'erreur inattendue, on renvoie ce qu'on a + message
        err_line = f"CLÔTURE INCOMPLÈTE : erreur interne {type(e).__name__}"
        return (1, lignes + [err_line])
