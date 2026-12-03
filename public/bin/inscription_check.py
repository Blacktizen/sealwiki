"""
NAME
    inscription_check - vérifie l'inscription de sealwiki et l'absence de restes prédécesseurs

READS
    - {config_dir}/settings.json
    - {config_dir}/CLAUDE.md (si présent)
    - {sealwiki_home}/anciens.json (si présent)
    - variables d'environnement (via paramètre environ)

WRITES
    rien

PITFALLS
    2026-12-03 sealwiki se disait seule mémoire alors que CLAUDE.md décrivait encore l'ancien journal,
    qu'un crochet de démarrage lançait l'ancien outil et qu'une variable de l'ancien outil restait dans
    settings.json ; les noms des prédécesseurs restent dans anciens.json, local
"""

import json
import os
from typing import Any


def state(home: str, config_dir: str, sealwiki_home: str, environ: dict[str, str]) -> tuple[str, str, str, str]:
    problemes: list[str] = []

    if home is None or config_dir is None or sealwiki_home is None or environ is None:
        return (
            "ROUGE",
            "inscription",
            "contrôle impossible : argument None reçu",
            "relancer doctor",
        )

    settings: dict[str, Any] = {}
    settings_path = os.path.join(config_dir, "settings.json")

    try:
        with open(settings_path, "r", encoding="utf-8") as f:
            content = f.read()
        settings = json.loads(content)
        if not isinstance(settings, dict):
            problemes.append("settings.json illisible")
            settings = {}
    except FileNotFoundError:
        problemes.append("settings.json absent")
        settings = {}
    except (json.JSONDecodeError, OSError):
        problemes.append("settings.json illisible")
        settings = {}

    enabled_plugins = settings.get("enabledPlugins")
    if not isinstance(enabled_plugins, dict) or not any(
        k.startswith("sealwiki@") and v is True for k, v in enabled_plugins.items()
    ):
        problemes.append("plugin sealwiki non activé dans settings.json")

    anciens_path = os.path.join(sealwiki_home, "anciens.json")
    variables_prefixes: list[str] = []
    dossiers_chemins: list[str] = []
    motifs: list[str] = []

    if os.path.exists(anciens_path):
        try:
            with open(anciens_path, "r", encoding="utf-8") as f:
                anciens = json.loads(f.read())
            if not isinstance(anciens, dict):
                raise ValueError("pas un objet")
            vp = anciens.get("variables")
            dc = anciens.get("dossiers")
            mt = anciens.get("motifs")
            if vp is not None and not (isinstance(vp, list) and all(isinstance(x, str) for x in vp)):
                raise ValueError("variables invalide")
            if dc is not None and not (isinstance(dc, list) and all(isinstance(x, str) for x in dc)):
                raise ValueError("dossiers invalide")
            if mt is not None and not (isinstance(mt, list) and all(isinstance(x, str) for x in mt)):
                raise ValueError("motifs invalide")
            variables_prefixes = vp or []
            dossiers_chemins = dc or []
            motifs = mt or []
        except (json.JSONDecodeError, OSError, ValueError):
            problemes.append("anciens.json illisible")
            variables_prefixes = []
            dossiers_chemins = []
            motifs = []

    for prefix in variables_prefixes:
        for key in environ:
            if key.startswith(prefix):
                problemes.append(f"variable {key} (environnement)")
        env_settings = settings.get("env")
        if isinstance(env_settings, dict):
            for key in env_settings:
                if key.startswith(prefix):
                    problemes.append(f"variable {key} (settings.json)")

    for chemin in dossiers_chemins:
        expanded = chemin
        if chemin.startswith("~"):
            expanded = home + chemin[1:]
        if os.path.exists(expanded):
            problemes.append(f"dossier {chemin}")

    claude_md_path = os.path.join(config_dir, "CLAUDE.md")
    if os.path.exists(claude_md_path):
        try:
            with open(claude_md_path, "r", encoding="utf-8") as f:
                lines = f.readlines()
            for i, line in enumerate(lines, 1):
                for motif in motifs:
                    if motif in line:
                        problemes.append(f"CLAUDE.md:{i} cite {motif}")
        except OSError:
            pass

    hooks = settings.get("hooks")
    if isinstance(hooks, dict):
        for evenement, liste in hooks.items():
            if not isinstance(liste, list):
                continue
            for item in liste:
                if not isinstance(item, dict):
                    continue
                hook_list = item.get("hooks")
                if not isinstance(hook_list, list):
                    continue
                for hook in hook_list:
                    if not isinstance(hook, dict):
                        continue
                    command = hook.get("command")
                    if not isinstance(command, str):
                        continue
                    for motif in motifs:
                        if motif in command:
                            problemes.append(f"crochet {evenement} cite {motif}")

    if not problemes:
        return (
            "VERT",
            "inscription",
            "plugin activé, aucun reste de prédécesseur",
            "",
        )

    detail = "; ".join(problemes)
    correctif = (
        "voir docs/INSTALL.md (inscription) : retirer chaque reste ; "
        "settings.json et CLAUDE.md appartiennent à l'utilisateur, sealwiki ne les modifie pas"
    )
    return ("ROUGE", "inscription", detail, correctif)
