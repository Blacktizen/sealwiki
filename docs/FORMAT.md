# The sealed journal format (`vault/log.md`)

This page is enough to verify a journal without sealwiki. [`tools/verify_log.py`](../tools/verify_log.py)
implements it in about 50 lines of standard-library Python.

## Entries

The file is UTF-8 text. Lines before the first entry (a title such as `# Log - append-only, sealed`) are not
part of the chain. Each entry is:

```
## [YYYY-MM-DD HH:MM] <title>
<Key>: <value>
<Key>: <value>
<!-- chain prev=<64 hex> hash=<64 hex> -->
```

followed by one empty line. Field lines are free text (`Decision: …`, `Why: …`, `Files: …`).

## The hash

- **body** = the header line and every field line of the entry, each followed by `\n`
  (the seal line and the empty line after it are not in the body).
- **hash** = `sha256( prev + "\n" + body )`, UTF-8, lowercase hex.
- **prev** of the first entry = 64 zeros (`000…0`); **prev** of every other entry = the **hash** of the entry before it.

An entry is valid when its `prev` equals the previous hash and its `hash` equals the formula above. Changing,
removing, inserting or reordering any entry breaks every following link, and the verifier names the first
broken entry.

## Sealed history (optional)

A journal that existed before sealwiki can be sealed in one block (`sealwiki.py seal-history LOG`). Everything above
the marker line

```
<!-- chain history sha256=<64 hex> -->
```

is hashed as one text (every line followed by `\n`), and that hash is the `prev` of the first entry below it.

## Closes

`close --seal` writes `<project>/.sealwiki/manifest.json` (sha256 of `log.md`, entry count, sha256 of
`overview.md` and of every file under `vault/raw/`), then adds an ordinary entry titled `clôture` with
`Décision: clôture scellée` and `Manifeste: <sha256 of manifest.json>`. Any entry whose title starts with `clôture`
or `closing` counts as a close; `doctor` reports the date of the last one.

## What the chain proves, and what it does not

It proves the journal was not changed **after** the fact without leaving a trace, as long as you hold a copy of a
recent hash (for example in a pushed Git history). It is not a signature: someone with write access who rewrites
the file **and** recomputes every hash produces a valid chain. A copy on a disk of yours, made at a known date, anchors it.
