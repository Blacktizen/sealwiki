#!/usr/bin/env python3
"""run.py - plays the self-tests of the modules: python3 tests/run.py [module ...]

The tests live in tests/auto/, out of what is installed. Each one is glued to its module in a temporary copy of the
tool and played there, in its own process: a test sees the module from the inside, and the tool itself carries none."""
import concurrent.futures
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
CALL = '\nif __name__ == "__main__" and "--autotest" in sys.argv:\n    _code = ENTRY()\n    sys.exit(1 if _code is False else 0 if _code in (None, True) else _code)\n'


def one(name):
    room = os.path.realpath(tempfile.mkdtemp())
    try:
        for part in ("public", "hooks", ".claude-plugin", "commands", "examples", "docs"):
            if os.path.isdir(os.path.join(REPO, part)):
                shutil.copytree(os.path.join(REPO, part), os.path.join(room, "repo", part), ignore=shutil.ignore_patterns("__pycache__"))
        path = os.path.join(room, "repo", "public", "bin", name + ".py")
        with open(path, "r", encoding="utf-8") as handle:
            module = handle.read()
        with open(os.path.join(HERE, "auto", name + ".py"), "r", encoding="utf-8") as handle:
            test = handle.read()
        head, mark, tail = module.partition('\nif __name__ == "__main__":')
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(head + "\n\n" + test + (CALL if re.search(r"^ENTRY = ", test, re.M) else "") + mark + tail)
        env = dict(os.environ, SEALWIKI_HOME=os.path.join(room, "home"), PYTHONDONTWRITEBYTECODE="1")  # never the real one
        done = subprocess.run([sys.executable, path, "--autotest"], capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env)
    finally:
        shutil.rmtree(room, ignore_errors=True)
    bad = [l for l in done.stdout.splitlines() if l.startswith("FAIL")]
    played = "PASS" in done.stdout or "VERT" in done.stdout
    return name, done.returncode != 0 or bool(bad) or not played, bad or (done.stdout + done.stderr).splitlines()[-4:]


def main(names):
    names = names or sorted(f[:-3] for f in os.listdir(os.path.join(HERE, "auto")) if f.endswith(".py"))
    red = 0
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        for name, failed, lines in pool.map(one, names):
            red += failed
            print(("FAIL " if failed else "PASS ") + name + ("" if not failed else "\n  " + "\n  ".join(l[:300] for l in lines[:6])))
    print("ALL PASS (%d)" % len(names) if not red else "FAIL (%d of %d)" % (red, len(names)))
    return 1 if red else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
