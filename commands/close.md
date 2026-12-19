---
description: Close the session the sealwiki way (check that nothing is missing, then seal the vault)
allowed-tools: Bash(python3:*), Read, Edit
---

Close this session with sealwiki:

1. Bring `vault/overview.md` up to date in a few lines (what the project is, where it stands, what is next) and tick what is done in `vault/todo.md`, and, once they are written (not in the same step), write one journal entry naming `overview.md` and `todo.md`. Then run `python3 "${CLAUDE_PLUGIN_ROOT}/public/bin/sealwiki.py" close --check` in the project folder.
2. If it reports a gesture without an entry, write the missing journal entry (tool `journal_add`, naming the files it settles); if it reports OVERVIEW TO REVIEW, reread `vault/overview.md` and bring it in line with the decisions logged since the last seal. Then run the check again.
3. When the check says CLOSE DONE, run `python3 "${CLAUDE_PLUGIN_ROOT}/public/bin/sealwiki.py" close --seal`. If you know the current session id (the check was run with `--session ID`, or the id appears in the hook context), run `close --seal --session ID` instead: it judges exactly the session the check judged, and a gap of another session never blocks this seal.
4. Tell the user in one or two plain lines: the session is saved in the project memory, and what was kept.
