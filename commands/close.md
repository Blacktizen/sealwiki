---
description: Close the session the sealwiki way (check that nothing is missing, then seal the vault)
allowed-tools: Bash(python3:*), Read, Edit
---

Close this session with sealwiki:

1. Run `python3 "${CLAUDE_PLUGIN_ROOT}/public/bin/sealwiki.py" close --check` in the project folder.
2. If it reports a gesture without an entry, write the missing journal entry (tool `journal_add`, naming the files it settles); if it reports OVERVIEW TO REVIEW, reread `vault/overview.md` and bring it in line with the decisions logged since the last seal. Then run the check again.
3. When the check says CLOSE DONE, run `python3 "${CLAUDE_PLUGIN_ROOT}/public/bin/sealwiki.py" close --seal`.
4. Tell the user in two lines: the session is sealed, and how many entries the journal holds.
