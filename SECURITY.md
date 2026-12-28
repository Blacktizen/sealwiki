# Security

sealwiki runs no model and sends nothing about your project. Its only network access is a read of the latest version
number on `raw.githubusercontent.com` (at most once a day after a successful check, 2 s timeout; `SEALWIKI_LATEST=` empty turns it off). Beyond that,
its attack surface is the local files it reads and writes.

**Threat model.** sealwiki protects the journal and its own settings from the assistant inside Claude Code
(`write_guard.py`) and makes any change to past journal entries visible (SHA-256 chain). It does **not** resist
someone with full rights on the account outside Claude Code: the hashes are not signed. The memory stays on your
computer, never on GitHub: for a second copy, back up `~/.sealwiki/copies` to a disk of yours.

**Reporting.** Please open a GitHub security advisory on this repository (Security → Report a vulnerability)
rather than a public issue. Describe the steps to reproduce and the version (`sealwiki.py --version` or `CHANGELOG.md`).
