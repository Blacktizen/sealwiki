"""
NAME
    install_check - vérifie que les copies installées du plugin correspondent à la source

READS
    <config_dir>/plugins/installed_plugins.json pour chaque dossier de config
    <source_root>/hooks/hooks.json
    <source_root>/public/bin/*.py

WRITES
    rien

PITFALLS
    2026-12-03 le plugin tournait depuis une copie en cache du matin (commit 5c7c2e7)
    alors que la source avait reçu tous les correctifs du soir ; claude plugin update
    répondait « rien à mettre à jour » car la version n'avait pas bougé.
"""

import os
import json
from pathlib import Path
from typing import Iterator


def _read_registry(config_dir: str) -> dict | None:
    """Lit le registre des plugins installés. Retourne None si absent/illisible."""
    registry_path = Path(config_dir) / "plugins" / "installed_plugins.json"
    try:
        with registry_path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def _iter_sealwiki_installations(registry: dict) -> Iterator[dict]:
    """Yield chaque installation pour les clés commençant par 'sealwiki@'."""
    plugins_table = registry.get("plugins", registry)
    for key, installations in plugins_table.items():
        if not isinstance(key, str) or not key.startswith("sealwiki@"):
            continue
        if not isinstance(installations, list):
            continue
        for inst in installations:
            if isinstance(inst, dict) and isinstance(inst.get("installPath"), str):
                yield inst


def _files_to_compare(source_root: Path) -> list[Path]:
    """Retourne la liste des fichiers à comparer (chemins relatifs à source_root)."""
    files = []
    hooks_json = source_root / "hooks" / "hooks.json"
    if hooks_json.is_file():
        files.append(Path("hooks") / "hooks.json")
    public_bin = source_root / "public" / "bin"
    if public_bin.is_dir():
        for py_file in public_bin.glob("*.py"):
            if py_file.is_file():
                files.append(Path("public") / "bin" / py_file.name)
    return files


def _files_differ(path1: Path, path2: Path) -> bool:
    """Compare deux fichiers octet par octet. True si différents ou si l'un manque."""
    try:
        with path1.open("rb") as f1, path2.open("rb") as f2:
            return f1.read() != f2.read()
    except OSError:
        return True


def state(source_root: str, config_dirs: list) -> tuple[str, str, str, str]:
    source_root = Path(source_root).resolve()
    rel_files = _files_to_compare(source_root)

    differences: list[tuple[str, int, str]] = []
    total_installations = 0

    for config_dir in config_dirs:
        if not isinstance(config_dir, str):
            continue
        registry = _read_registry(config_dir)
        if registry is None:
            continue

        for inst in _iter_sealwiki_installations(registry):
            total_installations += 1
            install_path = Path(inst["installPath"]).resolve()

            if install_path == source_root:
                continue

            diff_count = 0
            first_diff = ""
            for rel in rel_files:
                src_file = source_root / rel
                dst_file = install_path / rel
                if _files_differ(src_file, dst_file):
                    diff_count += 1
                    if not first_diff:
                        first_diff = str(rel)

            if diff_count > 0:
                differences.append((config_dir, diff_count, first_diff))

    if total_installations == 0:
        return ("VERT", "plugin installé", "aucune installation à comparer", "")

    if not differences:
        return (
            "VERT",
            "plugin installé",
            f"{total_installations} installation(s) identique(s) à la source",
            "",
        )

    details = "; ".join(
        f"{cfg} ({k} fichier(s), ex. {nom})" for cfg, k, nom in differences
    )
    msg = f"copie installée différente de la source : {details}"
    action = (
        "augmenter la version dans .claude-plugin/plugin.json et marketplace.json, "
        "puis : claude plugin marketplace update sealwiki && "
        "claude plugin update sealwiki@sealwiki "
        "(CLAUDE_CONFIG_DIR=<dossier> pour chaque dossier de config)"
    )
    return ("ROUGE", "plugin installé", msg, action)
