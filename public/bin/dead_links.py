"""dead_links.py - Trouve les liens [[...]] morts dans un vault Markdown."""

import os
import sys
import re
import tempfile
import subprocess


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


def _make_fixture():
    tmpdir = tempfile.mkdtemp()
    vault = os.path.join(tmpdir, "vault")
    os.makedirs(vault)
    with open(os.path.join(vault, "todo.md"), "w", encoding="utf-8") as f:
        f.write("x\n")
    with open(os.path.join(vault, "overview.md"), "w", encoding="utf-8") as f:
        f.write("[[todo]] [[todo#A]] [[todo|t]] [[absente]]\n")
        f.write("`[[code]]`\n")
        f.write("```\n")
        f.write("[[bloc]]\n")
        f.write("```\n")
        f.write("[[Todo]]\n")
        f.write("[[ ]]\n")
    return tmpdir, vault


def _run_autotest():
    tmpdir, vault = _make_fixture()
    all_pass = True

    # Epreuve 1
    expected = ["overview.md:1: [[absente]]"]
    obtained = find(vault)
    if obtained == expected:
        print("PASS Epreuve 1: attendu " + str(expected) + " obtenu " + str(obtained))
    else:
        print("FAIL Epreuve 1: attendu " + str(expected) + " obtenu " + str(obtained))
        all_pass = False

    # Epreuve 2
    expected2 = []
    obtained2a = find(None)
    obtained2b = find(os.path.join(tmpdir, "chemin_absent_xyz"))
    if obtained2a == expected2 and obtained2b == expected2:
        print("PASS Epreuve 2: attendu " + str(expected2) + " obtenu " + str(obtained2a) + " et " + str(obtained2b))
    else:
        print("FAIL Epreuve 2: attendu " + str(expected2) + " obtenu " + str(obtained2a) + " et " + str(obtained2b))
        all_pass = False

    # Epreuve 3
    expected3 = ["AVERTISSEMENT lien mort : overview.md:1: [[absente]]"]
    obtained3 = warnings(vault)
    if obtained3 == expected3:
        print("PASS Epreuve 3: attendu " + str(expected3) + " obtenu " + str(obtained3))
    else:
        print("FAIL Epreuve 3: attendu " + str(expected3) + " obtenu " + str(obtained3))
        all_pass = False

    # Epreuve 4 : relance en sous-processus
    script = os.path.abspath(__file__)
    proc = subprocess.run(
        [sys.executable, script, "--vault", vault],
        capture_output=True,
        text=True,
    )
    expected4 = "AVERTISSEMENT lien mort : overview.md:1: [[absente]]"
    obtained4 = proc.stdout.strip()
    if obtained4 == expected4 and proc.returncode == 0:
        print("PASS Epreuve 4: attendu " + expected4 + " obtenu " + obtained4)
    else:
        print("FAIL Epreuve 4: attendu " + expected4 + " obtenu " + obtained4 + " (rc=" + str(proc.returncode) + ")")
        all_pass = False

    sys.exit(0 if all_pass else 1)


def _notice():
    print("NAME: dead_links.py")
    print("READS: fichiers .md sous le vault passe")
    print("WRITES: rien")
    print("EXAMPLE: python dead_links.py --vault ./mon_vault")
    print("PITFALLS: 2026-12-04 un lien vers une page absente passait la cloture sans un mot ; il est desormais averti, sans bloquer.")


def _usage():
    print("Usage: python dead_links.py --autotest | --vault <dossier> | --notice")


def main():
    args = sys.argv[1:]
    if not args:
        _usage()
        sys.exit(2)
    if args[0] == "--autotest":
        _run_autotest()
    elif args[0] == "--vault":
        vault_path = args[1] if len(args) > 1 else None
        for line in warnings(vault_path):
            print(line)
        sys.exit(0)
    elif args[0] == "--notice":
        _notice()
        sys.exit(0)
    else:
        _usage()
        sys.exit(2)


if __name__ == "__main__":
    main()
