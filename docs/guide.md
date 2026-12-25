# Guide: using and changing the harness

How each part works and why, what to do when something is wrong, how to change it. Installation is in `install.md`; what
lies where in the kit and what to adjust is in `../template/README.md`; the agents are in `agents.md`, skills and MCP in
`skills.md`, project documents and memory in `documents.md`.

`<python>` below is the interpreter of your project.

## If something is wrong

**The turn ended although the project is red.** Check in this order:
1. The third refusal in one turn is the gate's safety valve: the model was told to report the red to the human in the
   first line, and the turn was let go without another run. The next turn is checked again.
2. The hook did not start. Was the session started from the project root (from a subfolder no hook fires)? Does `/hooks`
   in a terminal `claude` show the Stop hook with the right path? Does the interpreter from `settings.json` run
   (`<python> --version`)? `onFailure` has no effect on a Stop hook: a failure to start silently lets the turn go.
3. The hook was killed by its timeout: the full run takes longer than the `timeout` of the Stop hook, and a killed hook
   gives no decision ("The gate", "Time budget").
4. pytest answered "no tests collected" (exit code 5) and there are no `tests/test_*.py` files: for the gate this is a
   project without tests.
5. The hooks were dropped silently: after an edit `settings.json` was rejected by the schema, or it has
   `disableAllHooks` ("settings.json"). The test is the harmless command from step 7 of `install.md`: no refusal means
   no hooks.
6. Your own hook refuses with exit code 2 and the text contains "No such file" or "can't open": such a refusal does not
   block. Refuse with JSON ("The gate").
7. The human interrupted the turn or an API error ended it: the Stop hook is not called then.

By hand: `echo '{"session_id": "probe"}' | <python> .claude/hooks/gate.py`. Red prints JSON with `"decision": "block"`,
green prints nothing; the full output is in a file in the temp folder, and the refusal names its path.

**Every call is refused, even reading.** `deny.py` is broken or the interpreter from `settings.json` is missing: the
command guard has `onFailure: block`, and a failure to start stops everything its matcher names. The assistant cannot
repair itself, the human does it outside Claude Code: `git checkout -- .claude/hooks/deny.py` in their own terminal (it
brings back the last committed version). If the hook is not committed yet, or the interpreter is the problem, fix the
file in an editor.

**Trying a hook by hand.** Use bash. In PowerShell 5.1 with `$OutputEncoding` set to UTF-8 with a BOM that invisible
character gets into the pipe, and the hook answers `ask`. `<file>` is any `.py` of the project, with forward slashes.
- `echo '{"tool_name":"Bash","tool_input":{"command":"rm -rf ./tmp"}}' | <python> .claude/hooks/deny.py` prints JSON
  with `"permissionDecision": "deny"`.
- `echo '{"tool_name":"Edit","tool_input":{"file_path":"<file>"},"transcript_path":"<an empty file>"}' | <python> .claude/hooks/skill_guard.py`
  prints `deny` too.
- Add the line `import os, sys` to `<file>`, then run
  `echo '{"tool_name":"Edit","tool_input":{"file_path":"<file>"}}' | <python> .claude/hooks/check_file.py`: exit code 2
  and the ruff findings. Remove the line.
- `echo '{"tool_name":"Write","tool_input":{"file_path":".claude/settings.json","content":"{"}}' | <python> .claude/hooks/settings_guard.py`
  prints `deny`: with such a file the next session would start without any hooks.
- To see the gate red, put a temporary failing test into `tests/`, then delete it.

**I fixed it and the gate is red again.** The gate stops at the first red step, so later ones stay hidden until the
first is fixed. Run it until it is green. By hand look at what `gate.py` prints: its exit code is 0 for red too, and
green prints nothing.

**Red at the end of a turn although I touched no code.** Do not end a turn while your own background test run, a
before/after comparison with temporarily reverted code or another long run is still going: the Stop hook would check the
temporarily changed tree. Give parallel runs their own temp folder (`TMP` and `TEMP`, on Linux and macOS `TMPDIR`): the
counters and marks of the hooks are kept there by session id, and runs with the same id get in each other's way.

**I need a new audit in the gate.**
1. `tools/` is locked: you need the lock open and the human's yes ("Changing the harness").
2. Create `tools/audit_<name>.py`; the gate finds it by the mask. Exit codes: 0 clean, 1 found something, 2 broke itself
   (the gate is red on any non-zero code). Print findings as `path:line: code text`, and report your own failure loudly
   instead of returning a quiet zero.
3. After the first audit set `AUDITS_REQUIRED = True` in `gate.py`: missing audits become red.
4. Every step shares the gate's time budget; if it does not fit, the gate tells you to raise the budget.
5. Put a test for the audit into `tests/`, like `tests/test_harness_hooks.py` (run it as a separate process): a clean
   case, a finding, its own failure.

## Where to put a rule

```
must ALWAYS be carried out                  -> hook        (deny, skill_guard, settings_guard, check_file, gate)
knowledge needed IN SOME SITUATIONS         -> skill       (tdd, python-anti-patterns, your domain)
work that CLUTTERS the main conversation    -> subagent    (scout, skeptic, reviewer)
must ALWAYS be known                        -> CLAUDE.md   (rules, zones, commands)
a rule for one kind of files                -> .claude/rules/*.md with paths:
access to the OUTSIDE                       -> MCP         (Context7, Grep)
a number or address that MUST MATCH the code -> a program in the gate (snapshot, audit, generator)
a one-time inconvenience                    -> nothing
```

A hook is carried out by the program, a line in `CLAUDE.md` is a request to the model. Keep each thing in one layer.

Before you add a rule, skill, hook or MCP, answer in writing:
1. Which real, repeated failure does it cure?
2. Is this the smallest mechanism that is enough?
3. Does something already do it: Claude Code itself, this harness, a proven ready-made tool?
4. How will you check that it works?
5. Which duplicate instruction can go in exchange?
6. How will you know that it is time to throw it out?

"Another harness has it" is not a reason.

## Growing and pruning

- Keep a **log of mistakes**: date, what went wrong, how many times, where it belongs. The second mix-up of the same
  convention becomes a line in `CLAUDE.md`; the third time the same multi-step procedure is explained, a skill;
  something that must happen every time without asking, a hook; an objective defect, a test or a linter rule.
- A part that caught no real mistake in a week of work is a candidate for removal. `/skill-doctor` shows unused skills.
- Tie a revision to an event (before a large piece of work, after a new check), not to the calendar.
- Instructions hold the rule, its reason and the latest measurement with a date. Their history belongs to git: the model
  reads it every session and cannot act on it.

## The path of one task

```
grilling        questions about the idea        skill, main thread
scout           how it works now                subagent
ready-made      first the project, then the outside world
plan mode       the plan                        main agent
skeptic         an attack on the plan           subagent
code            the implementation              main agent, the only one who writes
the gate        ruff, import, audits, tests     Stop hook, deterministic
reviewer        review of the diff              subagent
commit          the undo button                 git
```

The full path pays off for tasks of three files or more and for critical zones; two files need `scout`, one file only
the boundary named in words, a one-line fix elsewhere only the gate (the list is in `CLAUDE.md`). Check the findings of
`skeptic` and `reviewer` against the code before fixing anything; never agree out of politeness.

Two habits the files cannot replace:
- **Plan mode before a non-trivial task.** Read the plan before you approve it, otherwise the step is wasted.
- **Two corrections, not three.** If the same thing was corrected twice and is still wrong, `/clear` and describe the
  task again with what you have learned.

## CLAUDE.md and rules

- The template is `template/CLAUDE.template.md`. The Claude Code documentation advises fewer than 200 lines: longer
  files are followed less well.
- "Do exactly what the human asked" and "name the boundary and wait for a yes" come first. They are for the main
  assistant: a subagent cannot get a yes.
- Link the project map with a plain link. `@path` loads the whole file into every session.
- No numbers that describe the state of the code (tests, findings): `CLAUDE.md` is locked, so every update would need
  the lock open.
- `.claude/rules/*.md` with `paths:` load when Claude reads or edits a matching file with its own tools. An edit from
  the shell (`sed -i`) does not load the rule, and a YAML mistake in `paths` turns it into a rule that always loads.
- In old code lift a rule such as "public functions have annotations" explicitly: "lifted for now because X; put it back
  when Y". Otherwise every review (and the gate, if a linter rule checks it) complains forever, or the rule quietly
  stops being checked and trust in the whole file drops.

## settings.json

- Hooks are written in Python, not bash: no `jq`, no Git Bash, the same on Windows. The form `command` plus `args` runs
  without a shell and `${CLAUDE_PROJECT_DIR}` is substituted in `args`; `$HOME` is not expanded in hook paths. The
  `Stop` event has no matcher.
- `"env": {"PYTHONUTF8": "1"}` sets the encoding for the hooks and the Bash tool. A Windows console is not UTF-8, and
  broken JSON means "no decision" to Claude Code: without `onFailure: block` the ban silently stops working. The hooks
  therefore also switch their output to UTF-8 themselves.
- **The matcher names every tool that is physically able to do the thing, not the typical ones.** A secret file was once
  read through `Grep` and `Glob` because the guard's matcher did not name them. New app versions bring new tools: the
  terminal of the desktop app (`mcp__terminal__run_in_terminal`) is the same shell under another name. One exception in
  the kit: `check_file.py` is not connected to that terminal, what is written there is checked by the gate at the end of
  the turn.
- **A file the app rejects drops ALL hooks, and they are silent** (tried on 2026-11-13, Claude Code 2.1.312): at start a
  `//` comment, a trailing comma, a `timeout` or `permissions.deny` given as a string, `disableAllHooks: true`; in the
  middle of a session valid JSON that the schema rejects. The gate cannot tell you: it is gone too. So
  `settings_guard.py` checks the text that would result, before the write. It does not see writes from the shell; the
  lock holds those. After any edit of this file try the harmless command from step 7 of `install.md`.
- **The entry is there but the hook does not work**: background mode (`async`, `asyncRewake`), `if`, a foreign path in
  `args`, a `timeout` shorter than the script's work. The schema accepts all of these, so the guard compares the path
  and the smallest timeout of every required hook (`REQUIRED_HOOKS`).
- **If a hook itself fails**: exit code 1, a failure to start and a timeout do not block the call unless
  `"onFailure": "block"` is set (`command` and `http` hooks since Claude Code 2.1.295, `mcp_tool` since 2.1.328; it has
  no effect on Stop). The command guard has it. The price: a broken `deny.py` stops every call its matcher names,
  including its own repair ("If something is wrong").

## The command guard: `deny.py`

What it refuses is listed in the header of the file. Input it cannot read and its own failure become a question to the
human, not a silent pass.

**The lock.** Writing to `.claude/**` and `tools/**` in the project root and to any `CLAUDE.md` is refused until the
human creates `.claude/harness-unlock` by hand; the hook does not let the assistant create that file while the lock is
closed. Exempt is only what is inside `.claude/agent-memory/`, where `reviewer` keeps its notes. Outside the project, in
any folder of the disk, only the rule files are locked (`.claude/hooks`, `settings.json`, `settings.local.json`,
`agents`, `skills`, `rules`, `harness-unlock`, `CLAUDE.md`): the rest of `~/.claude` is the working state of Claude
Code. `pyproject.toml` is not locked, but with the lock closed a recent edit of it is reported after the next shell
command ("The quick check"). An open lock is not a permission: the human's yes is still needed. Nobody edits
`.claude/live-approvals.toml` through Claude, even with the lock open, and a command on the whole folder
(`rm -r .claude`, `cp -r x/. .claude/`) is refused: it would touch that file without naming it.

**The second layer for secrets is `permissions.deny`.** The hook reads the masks of `Grep` and `Glob`, but a `Grep`
without a mask walks the tree by itself and a secret file ends up in the output. The app's own rules `Read(...)` close
that: they hide the file from search, editing and recognised shell commands (`cat`, `head`, `sed`), but not from a
script that opens the file itself. `//**/name` covers the whole computer; without the prefix a rule counts from the
project folder. A `!` exception works only on rules above it and not on `//` rules, and a sample file such as
`.env.example` still disappears from folder searches: look into it by its path. Keep this list and the lists in
`deny.py` in step; a test of the kit checks that everything in `deny.py` is here, not the other way round.

**Limits** (tried on 2026-12-25). This stops accidents, it is not a sandbox, and native Windows has none. Reading the
text of a command does not catch:
- a command name or a path in a variable (`X=rm; $X -rf y`), escaping inside a word, backticks inside double quotes,
  `$(...)` in the body of a here-doc and after a backslash in PowerShell (`"C:\$(...)"`), `trap '...'`, `alias`,
  `$'\x2eenv'`, `.{e,x}nv`;
- commands that read a secret file without naming it: `findstr /s ... *`, `find ... -exec grep` and
  `find ... | xargs grep` without a name mask, `python -c`, `gc $_` over a list of files in PowerShell;
- a write whose target is hidden from the command: `curl -K`, `wget -i`, `curl -J`, `tar -C`, `unzip -d`, `7z x -o`,
  interpreter code (`python -c "open('.claude/...', 'w')"`; afterwards `check_file.py` raises the alarm);
- a harness path behind a variable or a substitution (`$PROJ/.claude/...`, `$(pwd)/tools/...`); under another spelling
  of the project root (an 8.3 short name, a junction, `\\localhost\d$\...`) only the rule files, `settings.json` and the
  key file are still recognised, `tools/**` is not;
- the body of a here-doc sent to `bash` or `ssh`;
- writing commands that are not in the lists (`perl -pi`, `sort -o`, `ruff --fix`): they get past the lock into
  `tools/**` and `.claude/**` (`sort` is left out because too many ordinary commands end with it). For `scp`, `rsync`
  and `sftp` only the destination, the last word, is judged; for .NET methods except the reading ones
  (`[IO.File]::WriteAllText`) every argument is, but not a path kept in a variable;
- the folder set by `cd` is remembered until the end of the command, so after `(cd tools && ls)` or `popd` a normal
  command may be refused while the lock is closed;
- secrets named not as a path or not at all: `cat .*`, `git show HEAD:.env`, `cp -r . ...`, `tar -czf x.tgz .`; names
  such as `prod.env` and `.env-prod` do not count as secrets, add yours to `SECRET_NAMES`;
- combinations the list does not know: after `cd $PROJ` a `git stash`, rolling back a folder and a search from the root
  (the hook cannot tell where the variable leads, it may be your own copy), SQL piped into a database client,
  `kill $(pgrep ...)`, `git push --force-with-lease` (it refuses by itself when the server has someone's new commits).

Files named in a prompt with `@path` are inserted without a tool call, so hooks do not see them; the `Read(...)` rules
do. On a server the real wall is a separate login that may not read the keys.

False refusals, on the safe side: the word `.env` in an ordinary command (`echo .env >> .gitignore`; edit `.gitignore`
with the edit tool); reading the flags file in the same command that writes something; rolling back the whole tree in
your own copy (`git -C <copy> restore .`; name the files or a folder) and `git stash` in a copy that lies inside the
project folder (keep it outside); copying out of the harness with the lock closed (`cp .claude/hooks/deny.py ...`; read
the file with the tool); the words `secrets` and `credentials` as a separate argument (`kubectl get secrets`) and a key
in `ssh -i ~/.ssh/...` (the human runs such a command).

**What it already knows, and why.** It began as a list of substrings and has become a small command parser. It looks at:
- combinations of flags, not substrings: deleting one file is work, `rm` is dangerous when recursive and forced,
  `Remove-Item`, `rmdir`, `rd` and `del` when recursive (`rm -Recurse` is `Remove-Item` too);
- wrappers are opened: `bash -c` and `-lc`, `cmd /c`, `powershell "..."` with or without `-Command`, `eval`, `sudo`,
  `env`, `timeout`, `xargs`, `ssh server '...'`. A word after an option may be its value (`sudo -u bob rm ...`), so both
  readings are judged; an encoded PowerShell command is refused, shortened forms (`-en`, `/enc`) included;
- parentheses, loops, conditions, PowerShell blocks, `$(...)` and `find ... -exec` are command boundaries too. This is a
  second look at the same command that can only add a refusal; on 242,794 past commands it added 42: 40 were real folder
  deletions, 2 were false. Opening the wrappers and refusing commands on the whole `.claude` was replayed on 51,850 of
  them (every command that has such a thing and a sample of the rest): 2 more refusals, both false (rolling back
  `.claude` in a copy of the tree whose path was in a variable), and no refusal was lost;
- git writes too: rolling back the tree, `stash drop` and a forced push destroy work just like `reset --hard`;
- a neighbour's work: parallel sessions share the tree and the computer, so rolling back a folder, `git stash` without
  file names and stopping programs by name are refused, while named files, a process id, and rolling back a folder or
  `git stash` in your own copy of the tree (`git worktree add`, `git -C <copy>`) are fine;
- masks and assignments: `.e*` and `F=.env; cat "$F"` lead to secrets;
- a search from the project root names no secret file but prints its lines: `grep -r KEY .` reads hidden and git-ignored
  files. The refusal names the replacement: `git grep`, named folders, `--include='*.py'`;
- a search pattern is harmless while the output goes on as text: `git ls-files | grep .env | head` is work,
  `ls -a | grep .env | xargs cat` reads secrets. The list holds the commands that are safe, not the dangerous ones;
- a download is a write: the target is the output flag, the last position or the name from the URL, not the URL itself;
- grep and rg have a model of their options, so `grep -rn .env docs/` counts as a search for text;
- a path after `cd` is judged in two readings, from the root and from the new folder, and that may only add refusals;
  the body of a here-doc is data.

Lessons from growing it: "unknown" means refuse, so list what is certainly safe; model an unknown option instead of
falling back to an older reading; take the case of options from the original text of the command.

## The skill guard: `skill_guard.py`

A skill's description says when to call it, but the model does not load it by itself before writing code. An edit of
`.py` is refused until `python-anti-patterns` and `iron-rules` were called after the human's last message and the last
compaction. The table `RULES` says which files need which skill. The session log is written with a delay, so a skill
call and an edit in one message are refused; repeat the edit in the next message. The guard sees the call, not whether
the rules were followed: that is checked by `reviewer` and `skeptic`. Edits by subagents go through.

The format of the session log is not a promise of Claude Code: check the guard after app updates.

## The quick check and the ruff snapshot

- `check_file.py` lints the edited file after Edit/Write/MultiEdit/NotebookEdit, and after Bash/PowerShell the files
  from `git status` touched in the last three minutes. The edit is already applied, but the model sees the findings at
  once. If the check could not run, it says so with exit code 2: silence would look green.
- It also raises the alarm "The harness was edited without the human's permission" and reminds about an open lock: once
  per session, and again after three hours or when the lock file is new. After a shell command with the lock closed the
  same alarm covers `pyproject.toml`, which is not locked but holds the linter settings; if the human asked for that
  edit, nothing needs to be undone.
- **The snapshot.** In a project with a history ruff reports legitimate findings from day one, and a hook that is red
  after every edit gets switched off. So only what is beyond `.claude/ruff-baseline.txt` counts. The gate is red on
  fewer findings too, so that the snapshot stays exact.
- `_ruff_snapshot.py --write` works only while the lock is open and writes whatever ruff sees. Run it without `--write`
  first and make sure nothing is new. Never fit the snapshot to hide new findings.

## The gate: `gate.py`

When Claude wants to end the turn, the full check runs. If it is red, the turn goes on and Claude gets the failure to
fix.

- **The refusal is JSON `{"decision": "block", "reason": ...}` on stdout with exit code 0.** Exit code 2 is not
  reliable: with empty stdout and "No such file" or "can't open" in stderr Claude Code takes it for a non-blocking
  error, and that phrase does occur in tool errors and failed tests. Exit code 1 does not block either, so a crash of
  the hook is turned into a refusal as well.
- **The safety valve.** The third refusal in a turn orders the model to stop fixing and to tell the human in the first
  line what is red and why; the next end of the turn is let go. Without it an error that cannot be fixed burns your
  limits; and letting go silently would let the model report "done" on red. The count lives inside one turn. Claude Code
  has its own cap of eight blocks in a row (`CLAUDE_CODE_STOP_HOOK_BLOCK_CAP`), but every tool call restarts that count.
  Leaving at once on `stop_hook_active`, as many examples do, allows exactly one attempt. A failure of the gate itself
  (it crashed, the project is not red) does not move the count: there only the cap of Claude Code remains.
- **The steps are not hard-coded**: every `tools/audit_*.py` is found by the mask.
- **Time budget.** A hook killed by its timeout gives no decision and the turn is let go. So the `timeout` of the Stop
  hook is larger than `HOOK_BUDGET_S`, and the limits of the steps add up to no more than the budget. Raise three
  numbers together: `HOOK_BUDGET_S`, the limit of `gate.py` in `REQUIRED_HOOKS` (`settings_guard.py`) and the `timeout`
  of the Stop hook. Tests have a limit of their own, because only the suite grows.
- **Red when something is missing.** No ruff is red. With `AUDITS_REQUIRED = True` it is red when every
  `tools/audit_*.py` is gone; the loss of one of several goes unnoticed. "No tests collected" is red when `tests/` holds
  `test_*.py` files; a test folder with another name is not looked for.
- The output of ruff and of the tests goes to a file, not a pipe: a child program keeps the pipe open after the stop,
  and the time limit would not hold.
- **A slow suite** can run in parts (`PYTEST_PARTS`, needs `pytest-xdist`). First make sure that tests do not share
  files and names in the temp folder. A process that dies after the last test makes `pytest-xdist` return 0 with the
  line `node down:`; the gate treats that as red.

## Changing the harness

The steps are in `template/HARNESS.template.md`, "How to change the harness". Why they are like that:
- the human's yes is needed even with the lock open; a lock that is always open protects nothing;
- how a file works is described in its own header, where the model reads it together with the code;
- every hook goes through the harness tests before a commit; an edited agent is checked in a new session;
- a live trial of the Stop hook needs a new turn: after the third refusal the hook lets the turn go, and the trial would
  falsely show that it does not block.

**Test guard code by running it, not by reading it.** Four ways, and each finds something the others miss:
1. Compare the old and the new hook on many generated commands: look for "was refused, now passes".
2. Compare with real programs (grep, ripgrep) in a temporary folder with a dummy secret file.
3. Break the code one line at a time in a copy and see whether a test goes red. A mutation that does not find its line
   must fail loudly.
4. Try obscured file names in a real Bash and a real PowerShell on a dummy file: only the shell can tell what it reads.

Also useful: replay the commands from your own session logs (`~/.claude/projects/<project>/*.jsonl`) through the old and
the new version without executing them. That shows false refusals nobody would think of. Prepare a new `deny.py` in a
copy of the folder and swap in the finished file: one forgotten import in the live file stops every call. Feed test
commands with downloaders (`certutil`, `bitsadmin`) to the hook through stdin from a script: Windows Defender blocks a
shell that has them on its command line.

## When the project grows

What proved useful in the project this kit comes from, not included here:
- a quick gate by hand (`tools/gate.sh`, without tests) that is judged by its exit code before every commit;
- snapshots instead of numbers in text, compared by kinds of findings and not by the total;
- `pylint --disable=all --enable=no-value-for-parameter,too-many-function-args,unexpected-keyword-arg,redundant-keyword-arg,missing-kwoa`
  as an audit: ruff does not see a call with a missing or extra argument;
- generated documents that the gate generates again and compares byte by byte;
- audits for `file:line` addresses, for the headers of agents and skills (a colon in YAML silently removes an agent),
  for modules that the code imports but git does not know;
- skipping the suite when the tree has not changed since the last real green run (a hash from `git write-tree` on a copy
  of the index plus the versions of Python and packages).

## Claude Code facts this relies on

Read in the documentation (`code.claude.com/docs/en/`) on 2026-10-28 and again on 2026-12-25 unless stated otherwise.
- Permission rules go deny, ask, allow; the first match wins. Path rules written for Write, NotebookEdit, Glob and Grep
  are accepted but do not match: `Edit(...)` covers editing, `Read(...)` covers search. `.claudeignore` has no effect.
- Several PreToolUse decisions: the strongest wins, in the order `deny`, `defer`, `ask`, `allow`. `ask` from a hook
  reaches the human in auto mode too.
- The model does not see stderr of a hook that exits with 0.
- Hooks from `.claude/settings.json` work only in a session started from the project root (measured on 2026-11-08,
  Windows, Claude Code 2.1.312: from a subfolder not one fired).
- Around a compaction: `SessionStart` with the matcher `compact`, `PreCompact`, `PostCompact`. After `/compact` the root
  `CLAUDE.md` is put into the context again.
- `/doctor prompt-audit [path]` (2.1.283+) checks `CLAUDE.md`, skills, agents and rules for advice meant for older
  models, dead references and contradictions.

## Not checked

- Linux and macOS: the kit was installed and tried only on Windows (2026-11-08, Claude Code 2.1.312). The kit's tests
  passed on Ubuntu 24.04 (WSL, Python 3.12) for a reader in December 2026; a live session there and macOS are unchecked.
- The approval window of a project `.mcp.json` and the download of skills to a clean machine.
- Whether `Read(//**/name/**)` for whole folders works: the documentation supports it, there was no live trial.
