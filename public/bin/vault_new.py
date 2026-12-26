import os
import sys
import datetime
import shlex

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chain_rules

DIRS = ["raw", "01-context", "02-decisions", "03-measures", "04-pitfalls", "05-reference"]

SCHEMA = "format_version: 1\n\n# SCHEMA - the rules of {name}'s memory\n\n<!-- REQUIRED-READING\noverview.md\ntodo.md\n-->\n\n## Rules\n- \u26d4\u26d4 One fact lives in one place: link to it, never copy it.\n- \u26d4\u26d4 raw/ is immutable: a source is never edited.\n- \u26d4 log.md is append-only and sealed: add entries with journal_add.py, never edit one.\n- \u26d4 Every live page is listed in index.md, every raw/ file is cited in sources.md.\n- \u2b50\u2b50 Before writing in the vault, read overview.md again with the Read tool (verrou.py refuses otherwise).\n"
OVERVIEW = "# {name} - where we stand\nupdated: {today}\n\n- \u2b50\u2b50 Vault created on {today}. Nothing decided yet.\n"
TODO = "# {name} - todo\n\nEach line says who decides: (me) or (operator).\n\n- [ ] (me) Describe the project in overview.md at the first close.\n"
INDEX = "# Index\n\n- [[SCHEMA]] the rules\n- [[overview]] where we stand\n- [[todo]] the only list\n- [[log]] the sealed log\n- [[sources]] every raw file\n"
SOURCES = "# Sources\n\nEvery file of raw/ is cited here by its name.\n"
LOG_HEAD = "# Log - append-only, sealed\n\n"

USAGE = "usage: vault_new.py --root DIR --name NAME [--today YYYY-MM-DD] | --notice"

NOTICE = (
    "NAME      vault_new.py - mounts a new project's memory vault in one command: folders, rules, todo, sealed log, index and sources.\n"
    "READS     --root, --name, --today (default: today's date).\n"
    "WRITES    <root>/vault and nothing else; a vault that exists and is not empty is refused, nothing written; "
    "an empty --name or one holding /, a newline or a carriage return is refused on stderr, nothing written. "
    "Exit 0 created, 2 usage or invalid name, 3 refused.\n"
    "EXAMPLE   python3 vault_new.py --root ~/projects/demo --name demo\n"
    "PITFALLS  2026-09-22 vaults made by hand forgot the todo or the index, and the closing check failed on day one.\n"
    "          Every vault now starts complete, with a sealed log, and passes vault_check.py as created."
)


def templates(name, today):
    """Return a dict of relative-path to content for all 12 vault files."""
    d = {}
    d["SCHEMA.md"] = SCHEMA.replace("{name}", name).replace("{today}", today)
    d["overview.md"] = OVERVIEW.replace("{name}", name).replace("{today}", today)
    d["todo.md"] = TODO.replace("{name}", name).replace("{today}", today)
    d["index.md"] = INDEX.replace("{name}", name).replace("{today}", today)
    d["sources.md"] = SOURCES.replace("{name}", name).replace("{today}", today)
    d["log.md"] = LOG_HEAD + chain_rules.render(
        chain_rules.GENESIS, today + " 00:00", "setup",
        [("Decision", "vault created by vault_new.py"),
         ("Id", os.urandom(6).hex())])  # two memories created the same day are never taken for one (0.5.9)
    for dir_name in DIRS:
        d[dir_name + "/.keep"] = ""
    return d


def create(root, name, today):
    """Create the vault under root/vault. Raise FileExistsError if vault is non-empty."""
    vault = os.path.join(root, "vault")
    if os.path.isdir(vault) and os.listdir(vault):
        raise FileExistsError(vault)
    files = templates(name, today)
    for rel_path, content in files.items():
        full_path = os.path.join(vault, rel_path)
        parent = os.path.dirname(full_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(full_path, "w", encoding="utf-8") as f:
            f.write(content)
    import local_only
    local_only.hide(vault)  # the memory never goes into git (0.6.0)
    local_only.arm(vault)
    return sorted(files.keys())


def place(root):
    """The folder that will hold vault/: root, or root/project-memory when root/vault belongs to another tool."""
    import vault_locate
    vault = os.path.join(root, "vault")
    if os.path.isdir(vault) and os.listdir(vault) and not vault_locate.is_memory(vault):
        return os.path.join(root, "project-memory")
    return root


def point_to(root, home):
    """Tell sealwiki where the memory is when it is not root/vault."""
    if home != root:
        with open(os.path.join(root, ".memoire"), "w", encoding="utf-8") as handle:
            handle.write(os.path.relpath(os.path.join(home, "vault"), root) + "\n")


def next_step(vault):
    """La commande exacte de la première note : sans elle l'assistant devait la chercher."""
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "journal_add.py")
    return ("Log each file written or commit with one entry: python3 " + shlex.quote(script)
            + " --vault " + shlex.quote(vault) + " --title T --field Decision=D")


def keep_state_out_of_git(root):
    os.makedirs(os.path.join(root, ".sealwiki"), exist_ok=True)
    with open(os.path.join(root, ".sealwiki", ".gitignore"), "w", encoding="utf-8") as handle:
        handle.write("*\n")


def main():
    args = sys.argv[1:]
    if args == ["--notice"]:
        print(NOTICE)
        sys.exit(0)

    root = None
    name = None
    today = None
    i = 0
    while i < len(args):
        if args[i] == "--root":
            i += 1
            if i >= len(args):
                print(USAGE)
                sys.exit(2)
            root = args[i]
        elif args[i] == "--name":
            i += 1
            if i >= len(args):
                print(USAGE)
                sys.exit(2)
            name = args[i]
        elif args[i] == "--today":
            i += 1
            if i >= len(args):
                print(USAGE)
                sys.exit(2)
            today = args[i]
        else:
            print(USAGE)
            sys.exit(2)
        i += 1

    if root is None or name is None:
        print(USAGE)
        sys.exit(2)

    if name == "" or "/" in name or "\n" in name or "\r" in name:
        sys.stderr.write("REFUS : nom invalide\n")
        sys.exit(2)

    if today is None:
        today = datetime.date.today().isoformat()

    root = os.path.abspath(root)
    home = place(root)
    vault = os.path.join(home, "vault")
    try:
        create(home, name, today)
        point_to(root, home)
        # 2026-12-17 : l'état local de sealwiki reste hors de git, sans toucher au .gitignore de
        # l'utilisateur (sinon le commit de la mémoire n'est plus un commit du vault seul).
        keep_state_out_of_git(root)
        # 2026-12-24 : connu tout de suite, sinon un deuxième projet ouvert le même jour n'est comparé à rien.
        import projets_connus
        projets_connus.record(root, os.path.abspath(vault))
        print("CREATED the project memory in " + vault)
        print(next_step(vault))
        sys.exit(0)
    except FileExistsError:
        print("REFUSED " + vault + " is not empty: nothing written")
        sys.exit(3)


if __name__ == "__main__":
    import exit_log
    exit_log.run(main, "vault_new", sys.argv[1:])
