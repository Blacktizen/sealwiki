#!/usr/bin/env python3
"""Journal bench: scale and tamper detection, no model needed.
- builds a journal of N entries (default 10000) through the real chain code and times `sealwiki.py check`;
- tampers with entries in every way (edit, delete, insert, swap, truncate the seal, rewrite the history block)
  and expects BOTH `sealwiki.py check` and the independent `tools/verify_log.py` to refuse each copy.
usage: python3 bench/journal_bench.py [N]   (exit 0 = all PASS)"""
import os, shutil, subprocess, sys, tempfile, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, "public", "bin")
sys.path.insert(0, BIN)
import chain_rules  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 10000
work = tempfile.mkdtemp(prefix="sealwiki-journal-bench-")
env = {k: v for k, v in os.environ.items() if not k.startswith("SEALWIKI")}
env.update(SEALWIKI_HOME=os.path.join(work, ".sw"), SEALWIKI_LANG="en")
results = []


def report(name, good, detail=""):
    results.append(good)
    print(("PASS " if good else "FAIL ") + name + ("" if good else " :: " + str(detail)[-300:]), flush=True)


def project(text, name):
    p = os.path.join(work, name)
    os.makedirs(os.path.join(p, "vault"))
    subprocess.run(["git", "init", "-q", p])
    with open(os.path.join(p, "vault", "log.md"), "w", encoding="utf-8") as handle:
        handle.write(text)
    for page in ("overview.md", "SCHEMA.md", "index.md", "todo.md"):
        open(os.path.join(p, "vault", page), "w").write("# " + page + "\n")
    return p


def check(p):
    t = time.time()
    r = subprocess.run([sys.executable, "-I", os.path.join(BIN, "sealwiki.py"), "check", "--project", p],
                       capture_output=True, text=True, env=env, timeout=600)
    return r.returncode, time.time() - t, r.stdout + r.stderr


def independent(p):
    r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "verify_log.py"), os.path.join(p, "vault", "log.md")],
                       capture_output=True, text=True, timeout=600)
    return r.returncode, r.stdout


# 1. a journal of N entries
prev, parts = chain_rules.GENESIS, ["# Log - append-only, sealed\n\n"]
for i in range(N):
    entry = chain_rules.render(prev, "2026-12-07 %02d:%02d" % (i // 60 % 24, i % 60), "entry %d" % i,
                               [("Decision", "value %d" % i), ("Why", "bench")])
    prev = entry.rsplit("hash=", 1)[1][:64]
    parts.append(entry + "\n")
good_text = "".join(parts)
p = project(good_text, "good")
code, seconds, out = check(p)
report("%d entries: sealwiki check accepts the intact journal" % N, code == 0, out)
report("%d entries: check runs in under 10 s (%.2f s)" % (N, seconds), seconds < 10, seconds)
icode, iout = independent(p)
report("%d entries: tools/verify_log.py accepts it" % N, icode == 0 and ("%d entries" % N) in iout, iout)

# 2. every way of tampering must be refused by both verifiers
blocks = good_text.split("\n\n")
mid = len(blocks) // 2
tampered = {
    "edit one value": good_text.replace("Decision: value %d\n" % (N // 2), "Decision: value 999999\n", 1),
    "delete one entry": "\n\n".join(blocks[:mid] + blocks[mid + 1:]),
    "insert a forged entry": "\n\n".join(blocks[:mid] + ["## [2026-12-07 12:00] forged\nDecision: x\n<!-- chain prev=" + "0" * 64 + " hash=" + "1" * 64 + " -->"] + blocks[mid:]),
    "swap two entries": "\n\n".join(blocks[:mid] + [blocks[mid + 1], blocks[mid]] + blocks[mid + 2:]),
    "remove a seal line": good_text.replace(blocks[mid].split("\n")[-1] + "\n", "", 1),
    "edit the last entry": good_text[: good_text.rfind("Decision: value")] + good_text[good_text.rfind("Decision: value"):].replace("value", "VALUE", 1),
}
for name, text in tampered.items():
    q = project(text, name.replace(" ", "-"))
    code, _s, out = check(q)
    icode, iout = independent(q)
    report("tamper '%s': sealwiki check refuses" % name, code != 0, out)
    report("tamper '%s': verify_log.py refuses" % name, icode != 0, iout)

shutil.rmtree(work, ignore_errors=True)
print("ALL PASS (%d)" % len(results) if all(results) else "FAILURES: %d of %d" % (results.count(False), len(results)))
sys.exit(0 if all(results) else 1)
