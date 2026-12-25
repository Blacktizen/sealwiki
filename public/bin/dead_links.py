"""dead_links.py - Trouve les liens [[...]] morts dans un vault Markdown."""

import os
import re


def _collect_pages(vault):
    pages = set()
    page_map = {}
    for root, dirs, files in os.walk(vault):
        dirs[:] = sorted(d for d in dirs if d != "raw" and not d.startswith("."))
        for fname in sorted(files):
            if not fname.endswith(".md"):
                continue
            if fname.startswith("."):
                continue
            full = os.path.join(root, fname)
            rel = os.path.relpath(full, vault).replace(os.sep, "/")
            name = fname[:-3]
            pages.add(name)
            page_map[rel] = name
    return pages, page_map


def find(vault):
    if vault is None:
        return []
    if not isinstance(vault, str) or not os.path.isdir(vault):
        return []
    results = []
    try:
        pages, page_map = _collect_pages(vault)
        pages_lower = set()
        for p in pages:
            pages_lower.add(p.lower())

        for rel in sorted(page_map.keys()):
            full = os.path.join(vault, rel)
            try:
                with open(full, "r", encoding="utf-8") as fh:
                    lines = fh.readlines()
            except Exception:
                continue

            in_block = False
            for ln, raw in enumerate(lines, 1):
                line = raw.rstrip("\r\n")

                if line.startswith("```"):
                    in_block = not in_block
                    continue

                if in_block:
                    continue

                cleaned = re.sub(r"`[^`]*`", "", line)

                for m in re.finditer(r"\[\[(.*?)\]\]", cleaned):
                    content = m.group(1)
                    target = content.split("|")[0].split("#")[0].strip()
                    if not target:
                        continue
                    if target not in pages and target.lower() not in pages_lower:
                        results.append((rel, ln, target))

        results.sort(key=lambda t: (t[0], t[1]))
        formatted = []
        for r, ln, tgt in results:
            formatted.append(r + ":" + str(ln) + ": [[" + tgt + "]]")
        return formatted
    except Exception:
        partial = []
        for r, ln, tgt in results:
            partial.append(r + ":" + str(ln) + ": [[" + tgt + "]]")
        return partial


def warnings(vault):
    try:
        links = find(vault)
        out = []
        prefix = "AVERTISSEMENT lien mort : "
        for link in links:
            out.append(prefix + link)
        return out
    except Exception:
        return []
