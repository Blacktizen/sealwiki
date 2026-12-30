# Changelog

## 0.7.0 — unreleased
- **The bridge: one notepad shared by all your projects.** A plain file on your computer, `~/sealwiki-bridge/notes.md`. Say "note in the bridge that..." from any project: every project sees it at its next start. What several projects need to know, a list, a problem to fix elsewhere. Correct or erase a line like in any notepad. It never goes into git.
- A project opens faster when many past sessions are kept: only the folders of the others are read.
- In a home folder kept in git, the session journals (`~/.sealwiki`) no longer go into git.

## 0.6.2 — 2026-12-29
- **The place decides.** What you say in a project stays in the memory of that project, even personal; what you say outside any project goes to the one project Claude worked on to answer, or else to your personal memory. sealwiki no longer tries to guess which half of a message is personal.
- What you say or decide while Claude is in a repository cloned inside your project stays in that project.
- A folder that holds several projects (`~/dev`) no longer gets a memory of its own because Claude worked in one of them.
- Outside any project, a project reached with `cd dev/shop` is recognized, as with its full path.
- Running a program no longer asks for a note about the files it leaves (`__pycache__`, `.DS_Store`).
- Two windows writing for more than 10 seconds could write the same request twice. Nothing is written without its turn any more, even when a window is killed or uses another `TMPDIR`; what had to wait is taken again at the next start.
- `SECURITY.md` no longer advises to push the memory to a remote: it stays on your computer.

## 0.6.1 — 2026-12-27
- After `keep-local`, git lets you leave a branch made before it. sealwiki writes nothing by itself on such a branch, and a note taken there follows you to the next branch. (0.6.0 needed `git checkout -f`.)
- A merge in conflict that hides the memory for a while no longer makes a second, empty one.
- A refused push names a way that keeps the commits others have sent.

## 0.6.0 — 2026-12-26
- **The memory of a project is personal: it stays on your computer, never in git nor on GitHub.** Git ignores it, the close no longer commits it (`--commit` is accepted and does nothing), and git itself refuses a push that would carry it (a `pre-push` hook; yours keep running). `keep-local` takes out of git a memory that an older version put there.
- **What git erases comes back.** A copy, refreshed at each turn and before each git command, is kept inside `.git` and put back after a `git clean -x`, a switch to an old branch, a merge or a pull. Every close makes another one in `~/.sealwiki/copies`.
- A message half for the project and half personal is shared between the two memories. In doubt it stays in the project, and what leaves it leaves a trace there.
- Git ignores the memory, but a search (grep, ripgrep) finds it.
- Known limit: after `keep-local`, git may refuse to leave a branch made before it (“local changes would be overwritten”). `git checkout -f main` goes back, and the memory returns whole; commit your own code changes first.
- The `pre-commit` hook that checked the seal is gone: the memory is no longer committed. The hooks your project had are given back their place.
- Lighter: 22,749 lines installed become about 13,000, for the same behaviour. The self-tests move to `tests/` (`python3 tests/run.py`), out of what is installed; what nothing used is removed.
- One program per gesture instead of three. A check that breaks never silences the others.
- Work left unlogged by an earlier session is settled by the entry that names it; a second command was needed, and the end of every turn was held until then.
- `pip install` was missing one module.

## 0.5.9 — never released alone, part of 0.6.0
- A lighter close: one command, `close --seal --commit`, checks, seals and commits the memory folder alone (what you staged elsewhere stays staged). `overview.md` and `todo.md` no longer need a journal entry of their own.
- What you say is kept whole: a request was cut at 300 characters.
- A personal memory, `~/sealwiki-personal`, for what belongs to no project (health, family, ideas): shown only in the home folder, never committed, never offered as a project. A session opened outside any project files each request where its own turn worked.
- Each request goes to the memory of its own project; reading another project's memory no longer copies requests into it.
- A renamed project keeps what was said under its old name. Another tool's `vault/` folder is left alone: the memory goes to `project-memory/`.
- Without git, files made or deleted by a script are seen too; `--commit` says when nothing was committed, and why.
- Fewer false alarms: a text that quotes `vault/` and `>`, “a file never to change”, “I take a coffee”; an entry whose title holds a shell variable counts.
- The welcome no longer says “on” when the state folder cannot be written.
- A folder that holds projects (`~/Projects`) never becomes a project; a `wiki/log.md` of your own is left alone; a `.memoire` pointing to a moved project is reported instead of starting a second memory.
- The git hook no longer holds the folder name: a renamed project, or sealwiki updated or removed, never blocks your commits.
- A window closed without an end is caught up at the next start of any project, however long after. A sentence about two projects goes to the personal memory only.
- Ordinary talk (“let's go”, “I want the button blue”) no longer blocks the end of a turn: requests are kept whole anyway.
- Closing one window never buries the unlogged work of another one; back on main, what was noted and closed on another branch is not claimed again.
- A refused commit or a merge in progress never leaves the memory staged for your next commit; a broken journal names `repair`, not a restore.
- `init` in a sub-folder never nests a git repository.
- A file written by a sub-agent that outlives your turn is seen, and its scratch scripts are no longer claimed.
- `repair` also brings back, from the git history, what was sealed on a deleted branch or left in a stash. The memory is never committed on a detached HEAD.
- `~/Documents`, `~/Desktop`, `~/Projects`... never become a project; two memories created the same day are never taken for one; `none` in a sub-folder is respected; projects in iCloud Drive get their memory.
- An entry whose title holds quotes settles its work; `git stash` and `git stash pop` ask for nothing.
- After a crash, the last requests are written once and shown at the very next start. The text you write in a file never decides which project a request belongs to.
- Decisions: more ways to say them are read, and a question without its mark never blocks.
- A note really written counts, however its command is spelled: a quoted variable, a shell function, a loop, a script. The log itself is read.
- Projects kept in a folder of projects inside another (`~/Documents/GitHub/site`), or named `app` or `test`, get their own memory. Noting a file from such a folder settles it.
- Dozens of files made by a command in one folder (`node_modules/`, `site/`) are noted by the name of the folder, written with its `/`. Files written by hand are always named one by one. Files brought by a merge or a pull are not claimed again.
- `repair` brings a changed `raw/` file back as it was sealed and keeps your version aside.
- A command that makes its own project folder (`mkdir site && …`, `git clone URL site`) works: the memory is created right after it.
- A file written in another project is asked for in the memory of that project. A folder whose `.memoire` says `none` is never asked for a decision.
- Several commands running together (sub-agents): a commit or a file seen by all of them is claimed once.
- A commit made in another project (`git -C ../beta commit`) is noted in the memory of that project; what is decided outside any project is personal.
- Two projects in one session: a script run in the other project is seen, two files or folders of the same name are noted apart, and automatic notes are written one per project.
- "No, we keep SQLite" is a decision. Commits with the same message in two projects are noted apart, and a note in one project never settles the commit of another. `~/dev` with a README and several repositories keeps one memory per repository.
- A file or a commit made in a neighbour project is settled only by a note in its own memory. `dist/` beside `web/dist/` is noted by the name the message shows. Updating `overview.md` after the note no longer blocks. More decisions are heard ("let's keep", "vamos con"), fewer sentences are mistaken for one.
- `close` says which memory a gesture of another project belongs to, and names a worktree whose notes are not in git yet. `--vault vault` after a `cd` counts. A repository created inside a project, without a remote, is a part of that project.
- A new folder gets its own memory at once even when other projects are known: no more “new or existing?” question holding back the work. One line says how to attach it to another project, at any time: `sealwiki.py attach --to NAME` does it in one command and carries over what was already noted.
- A note is never lost to git: `git reset --hard`, `git restore .`, a revert or a dropped stash brings it back at the end of the turn, from a copy kept outside the project. A note held by another branch, a tag or a stash is left there; one committed on a branch deleted since, or written in a copy, a clone or a worktree that was then deleted, goes with it. A note taken out by hand on purpose (a password): `repair --forget`, and it never comes back.
- `attach` also brings the open tasks, says what was too long to copy, moves the folders attached before, and refuses loops.
- A folder deleted and made again for another project inherits nothing of what was said to the old one.
- `cd $VAR/x` in a command is read as the folder it names, no longer as a folder called `$VAR`.
- What you answer to a question of the assistant is kept like a request, and a decision given there is asked for.
- An unknown commit hash in the memory (squash, clone, another repository) is a warning, never a refusal to close.
- A clock that goes back (winter time, a flight, a colleague in another time zone) no longer blocks notes, writes and closings.
- Two windows on one project: one can close while the other works; what the other owes is still asked for.
- Right after a crash, or after a talk in a new folder, the next session is shown what was just said.
- No request is lost to a null byte, half an emoji or a first word like “Caveat:”; a note with Windows line ends no longer breaks the journal.
- When sealwiki cannot write its own state folder it says so, and never stops your work.
- `repair` keeps every entry after a git merge or a hand-changed line, instead of dropping what follows the break.
- Changing git branch after a close is no longer reported as a cut journal, and no longer blocks the next close.
- At start-up, decisions are no longer pushed out by requests and closings, and a replaced decision is marked as such.

## 0.5.8 — never released alone, part of 0.6.0
- An entry counts however its vault path is written: `--vault ~/…`, `$HOME/…` or a variable holding `~/…` was looked for in a folder that does not exist, so an entry really written settled nothing and the close kept refusing.
- A command that only reads and waits (`sleep`, `gh pr checks`, `gh run list`…, `while`/`until`/`if`/`case` around readers) is no longer asked for.
- In exchange, what a loop condition, a `case` branch or a `$( )` runs is now judged too: `until ./deploy.sh; do sleep 5; done` is work.

## 0.5.7 — unreleased
- No more “which project is this?” about the project you are working on. A git worktree of a known project is attached to its memory without a question (the `.memoire` file it writes is kept out of git). For any other folder the assistant is told what the session already works on, and asks only when in doubt.
- Once the session is closed and sealed, the question no longer comes back for what was done before.
- Attaching a folder in the middle of a session no longer asks for an entry for every past read there (git grep, curl, stat).
- At close, a gesture left by another session now says how to settle it (`Session=<id>`); naming the folder was not enough.

## 0.5.6 — unreleased
- Documentation corrected: since 0.5.5 sealwiki does read its latest version number from GitHub, so “no network” was no longer true. README, SECURITY, CONTRIBUTING and the demo say so, with how to turn it off (`SEALWIKI_LATEST=` empty).
- README figures completed: the flask run and the time cost (1.4–2.7×).
- The marketplace entry shows the same version as the plugin.
- A folder you work in always gets a memory. With no other project known, sealwiki creates it itself just before the first write; until now it only asked the assistant to, and a hurried request was enough to end up with none. With other projects known, the write waits until you say: attach to an existing project, or new and independent. Files made by a script are caught at the end of the turn.
- Same thing when Claude is opened in the home folder and the project is created elsewhere.
- A new memory is known at once, so a second project opened the same day gets the question too.
- A project folder with a space in its name works: its entries were never recognised, and the same ones were asked for again and again. Same fix for a vault path held in a quoted variable.
- “Seal, then commit” in one command works: the seal no longer refuses itself because of the commit still to come.
- A commit of the memory alone is no longer asked for when a code commit follows within two minutes.
- The first entry of a brand-new memory is no longer refused, and its exact command is given.
- No memory wanted in a folder: write the single word `none` in its `.memoire` file.

## 0.5.5 — unreleased
- The welcome line now says whether sealwiki is up to date: it reads the version published on GitHub (cached one day, 2 s at most, silent when offline). An older install shows 🔴 the installed and the available version, with the way to update: close, `claude plugin update sealwiki@sealwiki`, then /clear.
- The second line always says how to save: “close” saves to the project memory, the home folder included (no more “open a project folder”).

## 0.5.4 — unreleased
- A `.memoire` file or a vault in the home folder no longer covers every project below it. A project folder with no memory of its own now gets one, instead of writing into another project's log.

## 0.5.3 — unreleased
- Code is not a file name: JavaScript or Python held by a heredoc or by quotes (`=>`, `a > b`) no longer shows up as written files. The real target of `cat > file <<'E'`, files a script writes and heredocs run by `bash` are still seen.
- More real writes seen: an apostrophe in a heredoc or a comment used to make the whole command unreadable, so its writes were missed.
- A logged gesture is not asked again when the entry's text came from `$(cat file)`: the guard reads what `log.md` really holds.
- After a block, an attended session (app, terminal) is asked for one short line; under `claude -p`, where only the last message is shown, the full answer is still asked for.
- The start line and the MCP server show the right version again (0.5.2 still said 0.5.1).
- A two-line welcome: `➡️ 🦭 sealwiki 0.5.3 is on ✅` and `➡️ say “close” to save to the project memory`. Paths, guard counts, old gestures and the unplug command moved to `/sealwiki:doctor`; a third line `⚠️ to fix: …` appears only when something is broken.
- No welcome again after a context compaction, and a long overview is no longer sent twice at start-up.
- The home folder never becomes a project.
- At the close, Claude writes a few lines in `overview.md` (what the project is, where it stands, what is next): a new vault no longer stays at “Nothing decided yet”. Claude speaks of “the project memory”, not of hooks and seals.
- The close is right the first time again: pages first, then one entry naming them, then the check (blank-Claude bac: 2/10 → 10/10).
- A new folder's first session is told to log each file and commit: no first block. A new memory adds no file to your `.gitignore` and leaves `git status` clean.
- A short overview reaches Claude once, and Claude no longer recites it to you.
- Two windows on one project: a session that went on after an end event (compaction, resume) is alive, so the other window no longer has to catch up its gestures.

## 0.5.2 — 2026-12-12
- Smoother R1: a gesture already named as settled is not claimed again; a write in another project is settled in that project's vault; a refused chained command says that nothing of it ran.
- No regression: memory bench 250/250 (no case removed), blank-Claude bac 17/17 and 9/9, blocked turns 3 → 2.
- You can forget to close: requests and gestures are kept in the vault without a close (since 0.5.1); closing still seals the session.
- Measured on httpx and django: new machine → sealwiki 24/24 vs built-in memory 0–3/24; previous values 18/18 vs 0/18 for a one-off CLAUDE.md (see README).

## 0.5.1 — 2026-12-11
- Fewer false blocks: sealwiki called through a variable (`S=…/sealwiki.py`, `S=$(ls …)`, `"$S"`) is not a gesture; `grep … | sed` without `-i` and runs that only write under the scratchpad are reads.
- No lost answers: a question ("why had we decided…?") is not a decision, and the block message asks to write the entry then give the full answer again.
- Copying the text the block message shows settles the gesture.
- Memory bench 221/221 (one case per fix, red before, green after), hooks green.

## 0.5.0 — 2026-12-10
- Lighter: the shell-command guesser is replaced by a short rule (`journal_guard.py`, ~230 lines). It reads only the obvious writes (`>`, `>>`, `tee`, `rm`, `mv`, `cp`, `ln`, `touch`, `chmod`, `sed -i`). Anything else is left to the before/after snapshots, which see what really changed. 14 modules removed, −8 500 lines (26 763 → 18 250).
- Why: from 04/12 to 10/12 the guesser refused 49 commands, about 46 of them wrongly (`gh pr create --body "113/113"`, `cd … && git commit`), and never stopped a real mistake.
- The guard never refuses a command it cannot read. The vault journal, the session logs and sealwiki's own settings stay protected. `overview.md` and `SCHEMA.md` are no longer guarded against shell writes: an anti-tampering rule, outside the project's scope.
- Benches unchanged: memory 196/196, hooks green, journal 15/15.

## 0.4.9 — 2026-12-10
- Plain welcome: the start line reads "sealwiki 0.4.9 · on — project memory: <vault> · say “close” to save the session"; the close is recognised in any language.
- A folder without memory gets its vault without a question when the request already says it is a new project; otherwise one plain question.
- The resume lists every decision title (newest first, up to 40), not only the latest entries, and tells the assistant to search the log before saying it does not know. Found by a comparison bench: the client named in entry 2 was "unknown" the next day.
- No catch-up when nothing is missing: a session whose gestures all have their entry no longer blocks the next start.
- `bench/compare/`: the long-history comparison (8 sessions, 10 questions) and its results.

## 0.4.8 — 2026-12-09
- The close command (`sealwiki.py close`, `verrou.py close`) never counts itself as a gesture, whatever its path.
- A session's gaps are settled only by a `Renvoi` (or `Session`) field holding its full id; a prefix or a mention elsewhere no longer settles them.
- An unreadable or invalid manifest makes `check` fail (MANIFEST UNREADABLE).
- `close --check --session` ends with PARTIAL CHECK instead of a full-close line.
- The start banner shows the version.
- The close command is recognized only as the executable; a manifest without a `raw` object is unreadable.
- A turn that already wrote a journal entry after its last gesture is no longer blocked: the Stop guard adds a "Gestes du tour (auto)" entry naming the remaining gestures exactly. Decisions said in the prompt are never settled this way.
- Every user request reaches the vault: at the sealed close, one "Demandes de la session" entry per session lists the new requests. It settles nothing.
- A command that starts in one project and `cd`s into another keeps its two snapshots: read-only commands are no longer mistaken for gestures, the first cause of refused closes. `git tag` that only lists tags is not a gesture.
- A log whose end disappeared since the last seal is detected: `check` and `close --check` fail with JOURNAL AMPUTÉ, and the start-up resume says LOG CUT. The manifest now records `log_bytes`.
- Six false blocks found by running real Claude Code sessions in an isolated bench are gone:
  - an entry written by the MCP `journal_add` tool with an apostrophe in it now settles its gestures;
  - a journal call or a close command with a variable before `python3` (`X=1 python3 …`) or an option after it (`python3 -I …`) is recognized;
  - a field written `--field Key="value with spaces"` is read whole;
  - a commit that carries only the vault needs no entry, which ends the loop after a seal;
  - switching branch (`git checkout main`, `git switch`) is no longer taken for a commit.

## 0.4.7 — 2026-12-09
- A journal entry that names a session id (full, or its first 8 hex characters) settles every gap of that session.
- When the session being closed is known, gaps recorded by another session are listed as OTHER SESSION GAP and no longer block the close.
- The start sentence shows the sealwiki version.

## 0.4.6 — 2026-12-08

- A gesture made in a nested project is looked for in that project's own vault (bench case `ae`).
- Commands from sessions recorded before 0.4.5 are judged as before (case `af`).
- The same gesture repeated is settled by one entry naming it; a long pasted text is read at its start and end only (case `ag`).

## 0.4.5 — 2026-12-08

- Each gesture is settled only by its own name: a commit by its full message or SHA, a file by its exact name, an MCP call by its arguments; a word shared by two gestures settles neither (bench case `y`).
- Commits, tags and merges made by a script are seen: HEAD and refs are compared around each command (case `z`).
- A missing or expired snapshot makes the command one to note, never a silent pass (case `aa`).
- Fewer false stops: read-only SQL, tool names such as `compute`, a nested project with its own vault (case `ab`).
- More natural decisions are kept ("let's do it" in French forms); quotes in backticks are citations; the end of a long prompt is read (case `ac`).
- Files ignored by git are watched at the root and in `config/` (case `ad`).

## 0.4.4 — 2026-12-08

- A call refused by a guard never ran: it is not a gesture, and its snapshot is removed (bench case `x`).
- A `<` or `>` inside quotes (for example in a `grep` pattern) is not a redirection.

## 0.4.3 — 2026-12-08

- A git gesture is named by the words of its own command, not by what is chained after it (`&& git status`): an entry naming the commit or the branch (`fix/0.4.2` → `0.4.2`) settles it, even with `-C <dir>`, `-F <file>` or variables (bench case `w`).
- A write whose target is unknown is settled by naming its folder, as the message says.

## 0.4.2 — 2026-12-08

Every settlement is exact, and fewer turns are stopped for nothing (bench cases `o` to `v`).

- **An entry settles exactly what it names**: a commit by its message or a distinctive word, a file by its name (no longer by its folder), an MCP call by its target. One entry no longer settles two commits, two files of the same folder or two calls of the same tool.
- **A decision is settled by an entry about it**, sharing at least one of its words.
- **What a command really changes is seen**: a snapshot of the project before and after each terminal command catches what a script (`python3 script.py`, `bash build.sh`) or `find -delete` changes; a command that changes nothing is not a write.
- **More MCP tools seen**: actions such as `execute_sql` or `send_message`; read-only actions (`get_…`, `list_…`, `search_…`) are never gestures.
- **The project's own vault**: an entry written in another project's vault is no proof for this one.
- **Fewer false stops**: a quoted phrase, a conditional ("if someone asks…"), a request ("I want you to compare…") or a long pasted text is not a decision; plain choices ("je choisis…", "on prend…", "we pick…") are.
- The start banner carries the tool's name: `🦭 sealwiki · on`, the vault, and `/sealwiki:close` before you leave.

## 0.4.1 — 2026-12-08

- A gesture is named by its git verb even when the commit comes after 120 characters of command: an entry naming the commit settles it, at the end of the turn and at the close (bench case `n`).

## 0.4.0 — 2026-12-08

Memory that forgets nothing: every case of `bench/memory_bench.py` (new) is caught.

- **Decisions said in the conversation are kept**: a decision stated in a prompt ("we go with…", "from now on…") must reach the journal before the turn ends.
- **An entry settles only what it names**: git gestures and open gaps are settled by an entry that names them, never by any later entry; `doctor` and `close --check` agree on gaps.
- **More gestures seen**: commands inside `sh -c`, `bash -c`, `zsh -c`, `eval` and `echo … | sh`; MCP tools that write; writes in the same command as a journal call.
- **Every session of the project** since the last seal is checked at the close.
- **Crash-safe journals**: the session log sets aside a line cut by a crash and resumes its chain; entries are verified before being written and synced to disk; dates cannot go to the future or backwards; new `sealwiki.py repair` removes a torn last entry (a copy is kept in `.sealwiki/`).
- The gap lock fails closed on an unreadable gaps file; a `.git` file (submodule, worktree) is a project boundary; `init` adds `.sealwiki/` to `.gitignore`; only a sealed close (with its manifest) counts as a close.
- No false gestures: a `chmod`/`chown` mode is not a file; the Claude app's own UI tools are not writes.
- GitHub: issue forms (missed gesture, blocked turn, bug), Discussions, private security reports.

## 0.3.1 — 2026-12-07

- A brand-new vault (only its creation entry) no longer shows a red "no close recorded" at the first start: doctor says "new vault, nothing to close yet" (found by the fresh-install bench).
- The start banner names the close commands next to `/sealwiki:close`.

## 0.3.0 — 2026-12-07

- **English by default**: every message shown to the user (start banner, doctor, close, guards) is in English, or in French on a French system; `SEALWIKI_LANG=en|fr` or `"lang"` in `preferences.json` to choose. The journal itself is unchanged.
- **Slash commands** `/sealwiki:doctor` and `/sealwiki:close`; the start banner points to them.
- **Empty entries refused**: `journal_add` refuses an entry with no content (exit 5).
- **Verify without sealwiki**: the journal format is documented in `docs/FORMAT.md`; `tools/verify_log.py` checks a journal in ~50 lines.
- **Benches in the repository and in CI**: `bench/hooks_bench.py` (real hooks) and `bench/journal_bench.py` (10,000 entries, six kinds of tampering, two verifiers).
- README: animated demo (`docs/demo.svg`), example vault (`examples/demo/vault`), benches table.

## 0.2.15 — 2026-12-07

- R1: an entry written with the MCP tool `journal_add` settles the pending gestures, like the shell command.
- doctor: finds the plugin in `CLAUDE_CONFIG_DIR` when it is set (not only in `~/.claude`).
- Start banner: three short lines with a colour dot (🟢 all good, 🟠 something to fix, 🔴 per problem), says to close the session before leaving; the assistant gets the closing command.

## 0.2.14 — 2026-12-07

- doctor: the "dernière clôture" line reads the last closing entry of the vault log (the same source as the resume) instead of an old point.json, so a sealed closing shows VERT from any folder.

## 0.2.13 — 2026-12-04

- pip install: every module of public/bin is installed (close --check no longer fails with ModuleNotFoundError); --autotest skips the examples test when examples/ is absent; CI installs with pip and runs init and close --check.

## 0.2.12 — 2026-12-04

- R1: an entry written with --vault $PWD/vault (or after a cd) now settles gestures like an absolute path.

## 0.2.11 — 2026-12-04

- R1: a gesture whose target is unknown (a write to a name built from a variable) now says which folder to name in the entry to settle it.

## 0.2.10 — 2026-12-04

- README: a first section says what the user must know (the start line, closing is what updates the vault, how to turn it off).
- Known projects: a project whose folder is gone is forgotten; a name inside a path or URL is not a match; the home folder is never recorded as a project.

## 0.2.9 — 2026-12-04

- Closing refuses a vault that contradicts itself: decisions logged since the last seal while `overview.md` has not changed => `OVERVIEW À REVOIR` (the seal now records the overview's sha256).
- Known projects (`projets_connus.py`): every project opened once is listed; outside a project the start lists them, and a message that names one is recognised so the assistant offers to work in it.
- The doctor prescribes the single closing (`close --check`, then `close --seal`), never `close_cmd.py`.
- A catch-up only blocks the session that received it, not every session of the project.

## 0.2.8 — 2026-12-04

- Catch-up never targets a session that is still alive (no `end` event, active in the last 30 minutes): two sessions open on one vault no longer write entries for each other; the new one is told another session is open.

## 0.2.7 — 2026-12-04

- The assistant is told to open its first answer with the whole first line, word for word (a real session relayed only "sealwiki est branché" and dropped the closing part).

## 0.2.6 — 2026-12-04

- Session start: the first line the user sees says that sealwiki is on, keeps the memory, and that the vault is only updated at closing (with the closing command), then what is on and how to turn it off (`claude plugin disable sealwiki@sealwiki`).
- `dead_links.py`: dead `[[...]]` links are warned at closing, never blocking.

## 0.2.5 — 2026-12-04

- A gap noted in the same minute as the last log entry, but after it, stays open (writes stay locked until it is logged).

## 0.2.4 — 2026-12-04

- `write_guard`: a Write or Edit of a vault `overview.md` is no longer refused (the marker stays in place); deleting or moving it still is.

## 0.2.3 — 2026-12-03

- New vaults: `SCHEMA.md` names the real reading rule (`verrou.py`: read overview.md before writing the vault).

## 0.2.2 — 2026-12-03

- Concurrency: one writer at a time per vault (`journal_add.append_locked`, also used by `verrou close`); 24 simultaneous appends used to fork the journal chain and block every later write.
- The session anchor is written while the session log is still locked, so it never lags the head.

## 0.2.1 — 2026-12-03

- `doctor` line « inscription »: sealwiki enabled in settings.json, and no leftover of a predecessor memory tool listed by the user in the local `~/.sealwiki/anciens.json` (environment variables, folders, stale patterns in CLAUDE.md and settings hooks).
- `docs/INSTALL.md`: what installation writes and where, inscription checks, uninstall.
- Python 3.10: one f-string fixed (CI found it).

## 0.2.0 — 2026-12-03

After two external audits and a counter-review.

- The write guard is wired into the plugin: settings, session logs, anchors, plugin code and the vault
  journal can no longer be written by the assistant (`write_guard.py`). A command made only of git
  is never refused.
- A call whose outcome is unknown stays a gesture: `PostToolUseFailure` is recorded, and the last call
  of a killed session counts.
- One strict closing check for `close --check` and `close --seal`: the session of this project, open
  gaps, unreadable gap files, and the whole vault check (pages, index, sources, cited commits).
- Guards fail closed for writes (reads stay free); an open gap blocks writes and gestures until logged.
- Writes made through the terminal (`sed -i`, redirections, `tee`, `rm`, inline Python) are gestures.
- An entry settles only the writes it names (file or folder); titles with `\$` are read as the shell does.
- Long Bash commands are kept whole in the session log.
- `init` chains existing git hooks (`.git/hooks`, Husky, Lefthook) and checks git exit codes.
- `doctor`: seven lines, including every guard of `hooks.json` and a warning when the installed plugin
  copy differs from the source; a one-line guard summary is shown at startup, even outside a project.
- Modules: `format_min`/`format_max` and `api_version`; trust stated in `docs/MODULES.md`.
- README: one install path, platforms, what is and is not guaranteed.

## 0.1.0 — 2026-12-03

First public version.
