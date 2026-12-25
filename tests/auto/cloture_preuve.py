"""Self-tests of public/bin/cloture_preuve.py: python3 tests/run.py cloture_preuve"""
import sys
import tempfile
import shutil
import subprocess


def seal(root, vault, session, when):
    pages = page_digest(vault)
    seal_dir = os.path.join(root, ".sealwiki")
    os.makedirs(seal_dir, exist_ok=True)
    target = os.path.join(seal_dir, "cloture.json")
    payload = {"ts": when, "session": session, "pages": pages}
    fd, tmp = tempfile.mkstemp(dir=seal_dir)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(payload, f)
        os.replace(tmp, target)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return pages


def _run_autotest():
    tmp = tempfile.mkdtemp()
    ok = True
    try:
        root = os.path.join(tmp, "proj")
        vault = os.path.join(root, "vault")
        os.makedirs(vault, exist_ok=True)

        PAGES = {
            "overview.md": "# demo\n",
            "log.md": "# Log\n",
            "notes.md": "# notes\n",
            "raw/brut.md": "brut\n",
            ".cache/x.md": "x\n",
            "a/b.md": "# b\n",
        }
        for rel, content in PAGES.items():
            full = os.path.join(vault, rel.replace("/", os.sep))
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w") as f:
                f.write(content)

        # Epreuve 1
        digest = page_digest(vault)
        expected_keys = sorted(["a/b.md", "notes.md", "overview.md"])
        got_keys = sorted(digest.keys())
        expected_val = hashlib.sha256(b"# notes\n").hexdigest()
        got_val = digest.get("notes.md", "")
        pass1 = got_keys == expected_keys and got_val == expected_val
        if not pass1:
            ok = False
        print("PASS 1: attendu={} obtenu={}".format(
            expected_keys, got_keys) if pass1 else
            "FAIL 1: attendu={} obtenu={}".format(
            expected_keys, got_keys))

        # Epreuve 2
        got2a = changed_pages(root, vault, None)
        expected2a = ["a/b.md", "notes.md", "overview.md"]
        future = (datetime.datetime.now() + datetime.timedelta(hours=1)).isoformat()
        got2b = changed_pages(root, vault, future)
        expected2b = []
        pass2 = got2a == expected2a and got2b == expected2b
        if not pass2:
            ok = False
        print("PASS 2: attendu={} / {} obtenu={} / {}".format(
            expected2a, expected2b, got2a, got2b) if pass2 else
            "FAIL 2: attendu={} / {} obtenu={} / {}".format(
            expected2a, expected2b, got2a, got2b))

        # Epreuve 3
        seal(root, vault, "s1", "2026-12-03T10:00:00")
        sealed = last_seal(root)
        pass3a = sealed is not None and sealed["session"] == "s1" and len(sealed["pages"]) == 3
        got3 = changed_pages(root, vault, None)
        expected3 = []
        pass3 = pass3a and got3 == expected3
        if not pass3:
            ok = False
        print("PASS 3: session='s1' pages=3 attendu=[] obtenu={}".format(got3)
              if pass3 else
              "FAIL 3: attendu=[] obtenu={}".format(got3))

        # Epreuve 4
        with open(os.path.join(vault, "notes.md"), "w") as f:
            f.write("# notes\nv2\n")
        with open(os.path.join(vault, "c.md"), "w") as f:
            f.write("# c\n")
        os.remove(os.path.join(vault, "a", "b.md"))
        os.rmdir(os.path.join(vault, "a"))
        got4 = changed_pages(root, vault, None)
        expected4 = ["a/b.md", "c.md", "notes.md"]
        pass4 = got4 == expected4
        if not pass4:
            ok = False
        print("PASS 4: attendu={} obtenu={}".format(expected4, got4)
              if pass4 else
              "FAIL 4: attendu={} obtenu={}".format(expected4, got4))

        # Epreuve 5
        cache5 = os.path.join(tmp, "pycache5")
        os.makedirs(cache5, exist_ok=True)
        env5 = dict(os.environ)
        env5["PYTHONPYCACHEPREFIX"] = cache5
        r1 = subprocess.run(
            [sys.executable, "-I", __file__, "--bogus"],
            env=env5, capture_output=True)
        r2 = subprocess.run(
            [sys.executable, "-I", __file__, "--notice"],
            env=env5, capture_output=True)
        expected5 = (2, 0)
        got5 = (r1.returncode, r2.returncode)
        pass5 = got5 == expected5
        if not pass5:
            ok = False
        print("PASS 5: attendu={} obtenu={}".format(expected5, got5)
              if pass5 else
              "FAIL 5: attendu={} obtenu={}".format(expected5, got5))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return ok


def main():
    args = sys.argv[1:]
    if args == ["--notice"]:
        print("NAME: cloture_preuve.py")
        print("READS: vault (.md), .sealwiki/cloture.json")
        print("WRITES: .sealwiki/cloture.json uniquement")
        print("EXAMPLE: --autotest")
        sys.exit(0)
    elif args == ["--autotest"]:
        ok = _run_autotest()
        sys.exit(0 if ok else 1)
    else:
        sys.stderr.write("usage: cloture_preuve.py --notice | --autotest\n")
        sys.exit(2)


if __name__ == "__main__":
    main()
