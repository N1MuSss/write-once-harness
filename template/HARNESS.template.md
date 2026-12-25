# Harness of <project>: a map

How the Claude Code harness works in this project today. Details and numbers are in the headers of the files themselves:
when you change how something works, edit the file's header, and come here only if a line of the map changes. The size
limit is in "Budgets" of `CLAUDE.md`.

There is no changelog here: a harness edit is a commit message, a human's decision is an entry in the decisions, work
not done is an entry in the plan, a defect is a register entry (create those documents when the first such thing
appears).

## Where things live

- Rules for the assistant: `CLAUDE.md`; the glossary: `CONTEXT.md` <if any>; rules for kinds of files:
  `.claude/rules/*.md` (the `paths:` field, loaded only when working with those files).
- Hooks: `.claude/hooks/`, connected in `.claude/settings.json`; local settings: `.claude/settings.local.json`.
- Agents: `.claude/agents/` (`scout`, `skeptic`, `reviewer`); the reviewer's memory: `.claude/agent-memory/reviewer/`;
  project skills: `.claude/skills/` (`full-check`, `iron-rules`); personal skills: `~/.claude/skills` (carried to a new
  machine by hand).
- Snapshot of ruff findings: `.claude/ruff-baseline.txt` (a clean project has none); how and when to rewrite it is in
  the header of `.claude/hooks/_ruff_snapshot.py`.
- Permission flags: `.claude/live-approvals.toml`; the assistant never edits it.
- Gate checks: `tools/audit_*.py` <if any>; MCP: `.mcp.json`; harness tests: `tests/test_harness_hooks.py`.

## Hooks

All in Python, run as a command with arguments, without a shell; `env` (`PYTHONUTF8=1`) goes to the hooks and to the
Bash tool. `/hooks` in a terminal `claude` shows what is really connected. A session started from a subfolder does not
see the hooks.
- `deny.py`: PreToolUse on the shell, editing and reading. Destructive commands, secrets, harness edits while the lock
  is closed, the flags file. It stops accidents, it is not a sandbox. If it fails to start, the call is blocked
  (`onFailure`): when every call is refused, the human runs `git checkout -- .claude/hooks/deny.py` in their own
  terminal. The app itself is the second layer for secret files: `permissions.deny` in `settings.json`.
- `skill_guard.py`: PreToolUse on editing. A file from the `RULES` table may be edited only after the needed skill was
  called (now `.py` needs `python-anti-patterns` and `iron-rules`; the latter is preloaded into `reviewer` and
  `skeptic`).
- `settings_guard.py`: PreToolUse on editing `settings.json`. Refuses an edit after which the app would reject the file,
  silently drop the hooks or leave a required hook powerless (a wrong path, running in the background, a timeout shorter
  than its work).
- `check_file.py`: PostToolUse. ruff on the touched files beyond the snapshot; an alarm about a harness edit without the
  lock; the reminder "the lock is open".
- `gate.py`: Stop. The turn does not end while the project is red; after the third refusal in a row the model tells the
  human about it and the turn is let go. Steps and time limits: the header and constants of the file.

## The harness lock

- Locked: `.claude/**` and `tools/**` in the root (except what is inside `.claude/agent-memory/`) and any `CLAUDE.md`;
  outside the project, in any folder of the disk: the rule files (`.claude/hooks`, `settings.json`,
  `settings.local.json`, `agents`, `skills`, `rules`, `CLAUDE.md`).
- Open while `.claude/harness-unlock` exists; only the human creates and removes it, by hand (the hook forbids creating
  it while the lock is closed; deleting it closes the lock).
- An open lock is not a permission: the harness is a critical zone, it is edited only after the human's yes.

## How to change the harness

1. The lock is open and the human said yes.
2. How it works goes into the header of the touched file, a rule for the assistant into `CLAUDE.md`; a line of this map
   changes only if what it names has changed.
3. Editing a hook's `.py`: first the skills `python-anti-patterns` and `iron-rules` (otherwise `skill_guard` refuses),
   afterwards the harness tests `tests/test_harness_hooks.py`: they also hold the agreement between the lists in
   `deny.py` and `check_file.py` and the time budgets. An edited agent is checked in a new session.
4. A live trial of the Stop hook needs a new turn: refusals are counted inside one turn, and after the third the turn is
   let go.
5. The gate, `reviewer`, a commit; a human's decision becomes an entry in the decisions.

## Accepted limits

What was decided not to fix: a permanent number (code and tests may refer to it), who accepted it and when, and why.
1. <Reading commands in `deny.py` does not catch a deliberate bypass: it stops accidents, it is not a sandbox. Accepted
   by: ...>
2. <What rests on discipline only: the order of reviewers, the reviewer's promise to edit nothing, and other rules whose
   meaning hooks cannot see. Accepted by: ...>
