---
description: Close the session the sealwiki way (check that nothing is missing, then seal the vault)
allowed-tools: Bash(python3:*), Read, Edit
---

Close this session with sealwiki:

1. Bring `vault/overview.md` up to date in a few lines (what the project is, where it stands, what is next) and tick what is done in `vault/todo.md`, in a single step. These two pages need no journal entry.
2. Then run ONE command in the project folder: `python3 "${CLAUDE_PLUGIN_ROOT}/public/bin/sealwiki.py" close --seal`. It checks that nothing is missing, seals the session and keeps a second copy of the memory on this computer. The memory never goes into git: never add, commit or push it. If you know the current session id, add `--session ID`: a gap of another session then never blocks this seal.
3. If it reports a gesture without an entry, write the missing journal entry (tool `journal_add`, naming the files it settles); if it reports OVERVIEW TO REVIEW, bring `vault/overview.md` in line with the decisions logged since the last seal. Then run the same command again.
4. Tell the user in one or two plain lines: the session is saved in the project memory, and what was kept.
