# Contributing to sealwiki

Thank you for helping. sealwiki stays small on purpose: Python standard library only, no model call, no network beyond the version check.

## Ground rules

- **A test first.** Every fix comes with a test that is red before the fix and green after it.
- **Every module has its self-test** in `tests/auto/`, out of what is installed. `python3 tests/run.py` must end with `ALL PASS`.
- **No new dependency**, no network access beyond the version check, no telemetry.
- **The journal is append-only.** Never change the format of `log.md` without a migration path.

## Run the tests

```
python3 tests/run.py            # or: python3 tests/run.py r1_rules
python3 bench/hooks_bench.py
python3 bench/memory_bench.py
```

The CI runs the same on Linux and macOS with Python 3.10 and 3.12.

## Pull requests

One change per pull request, a line in `CHANGELOG.md`, and the test output in the description.
