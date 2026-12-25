"""Self-tests of public/bin/i18n.py: python3 tests/run.py i18n"""


def _autotest():
    import tempfile
    ok = True
    def check(n, good, got):
        nonlocal ok
        ok = ok and good
        print(("PASS " if good else "FAIL ") + n + ("" if good else " :: " + repr(got)[:200]))
    _CACHE.clear(); os.environ["SEALWIKI_LANG"] = "en"
    s = tr("VERT  dernière clôture : 2026-12-07\nROUGE manques : 1 manque(s), le plus ancien : x. Pour corriger : y")
    check("1 en: VERT/ROUGE lines and labels", s.startswith("OK    last close") and "FAIL  missing" in s and "To fix" in s, s)
    _CACHE.clear(); os.environ["SEALWIKI_LANG"] = "fr"
    check("2 fr: unchanged", tr("VERT  dernière clôture") == "VERT  dernière clôture", tr("VERT  dernière clôture"))
    del os.environ["SEALWIKI_LANG"]; _CACHE.clear()
    d = tempfile.mkdtemp()
    with open(os.path.join(d, "preferences.json"), "w") as h:
        h.write('{"lang": "en"}')
    os.environ["SEALWIKI_HOME"] = d
    check("3 preferences.json lang=en wins over the system", lang() == "en", lang())
    _CACHE.clear(); os.environ.pop("SEALWIKI_HOME")
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        os.environ.pop(var, None)
    os.environ["LANG"] = "fr_FR.UTF-8"; os.environ["SEALWIKI_HOME"] = tempfile.mkdtemp()
    check("4 LANG=fr_FR gives fr", lang() == "fr", lang())
    _CACHE.clear(); os.environ["LANG"] = "en_US.UTF-8"
    check("5 LANG=en_US gives en", lang() == "en", lang())
    print("VERT" if ok else "ROUGE")
    return 0 if ok else 1


ENTRY = _autotest
