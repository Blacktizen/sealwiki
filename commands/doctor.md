---
description: Check that sealwiki is plugged in and healthy (one OK/FAIL line per component, with the fix)
allowed-tools: Bash(python3:*)
---

!`python3 "${CLAUDE_PLUGIN_ROOT}/public/bin/sealwiki.py" doctor`

Show the lines above to the user as they are. For every FAIL line, explain the fix in one sentence and offer to apply it.
