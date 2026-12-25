#!/usr/bin/env python3
"""run.py - plays the self-tests of the modules, each in its own process: python3 tests/run.py [module ...]

The tests live in tests/auto/, out of what is installed; each one runs inside its module, as if it were written there."""
import concurrent.futures
import importlib
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BIN = os.path.join(os.path.dirname(HERE), "public", "bin")


def play(name):
    sys.path.insert(0, BIN)
    module = importlib.import_module(name)
    path = os.path.join(HERE, "auto", name + ".py")
    with open(path, "r", encoding="utf-8") as handle:
        exec(compile(handle.read(), path, "exec"), module.__dict__)
    code = module.ENTRY()
    return 1 if code is False else 0 if code in (None, True) else code


def one(name):
    import tempfile
    env = dict(os.environ, SEALWIKI_HOME=os.path.join(tempfile.mkdtemp(), "home"))  # never the real one
    done = subprocess.run([sys.executable, os.path.abspath(__file__), "--play", name], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, env=env)
    bad = [l for l in done.stdout.splitlines() if l.startswith("FAIL")]
    return name, done.returncode != 0 or bool(bad) or "PASS" not in done.stdout and "VERT" not in done.stdout, bad or (done.stdout + done.stderr).splitlines()[-4:]


def main(argv):
    if argv[:1] == ["--play"]:
        return play(argv[1])
    names = argv or sorted(f[:-3] for f in os.listdir(os.path.join(HERE, "auto")) if f.endswith(".py"))
    red = 0
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        for name, failed, lines in pool.map(one, names):
            red += failed
            print(("FAIL " if failed else "PASS ") + name + ("" if not failed else "\n  " + "\n  ".join(l[:300] for l in lines)))
    print("ALL PASS (%d)" % len(names) if not red else "FAIL (%d of %d)" % (red, len(names)))
    return 1 if red else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
