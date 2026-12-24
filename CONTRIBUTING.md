# Contributing to sealwiki

Thank you for helping. sealwiki stays small on purpose: Python standard library only, no model call, no network beyond the version check.

## Ground rules

- **A test first.** Every fix comes with a test that is red before the fix and green after it.
- **Every module checks itself.** `python3 public/bin/<module>.py --autotest` must print only `PASS` lines.
- **No new dependency**, no network access beyond the version check, no telemetry.
- **The journal is append-only.** Never change the format of `log.md` without a migration path.

## Run the tests

```
cd public/bin
python3 sealwiki.py --autotest
for f in *.py; do python3 "$f" --autotest </dev/null | grep -q FAIL && echo "FAIL $f"; done
```

The CI runs the same on Linux and macOS with Python 3.10 and 3.12.

## Pull requests

One change per pull request, a line in `CHANGELOG.md`, and the test output in the description.
