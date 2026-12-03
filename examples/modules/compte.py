#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""compte.py - module sealwiki : compte les entrées scellées du journal d'un vault."""

import os
import sys

SEALWIKI_MODULE = {"name": "compte", "requires_format": 1, "summary": "compte les entrées scellées du journal"}

USAGE = "usage: sealwiki compte [--project DIR]"


def run(argv):
    """sealwiki compte [--project DIR] : imprime "<n> entrées", code 0 ; sans vault, "aucun vault", code 3."""
    project = os.getcwd()
    i = 0
    while i < len(argv):
        if argv[i] == "--project" and i + 1 < len(argv):
            project = argv[i + 1]
            i += 2
        else:
            sys.stderr.write(USAGE + "\n")
            return 2
    import vault_locate
    import chain_rules
    root, vault = vault_locate.resolve(project)
    log_path = os.path.join(vault, "log.md") if vault else ""
    if not root or not os.path.isfile(log_path):
        print("aucun vault")
        return 3
    with open(log_path, "r", encoding="utf-8") as handle:
        text = handle.read()
    ok, n, bad, reason = chain_rules.verify(text)
    print(str(n) + " entrées")
    return 0
