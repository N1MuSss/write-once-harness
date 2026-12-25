# The kit

What is in the kit, where it goes in your project and what to adjust. The order of installation is in
`../docs/install.md`, the reason for each part in `../docs/guide.md`.

The kit is for Python projects: the gate knows only ruff and pytest, code in another language does not exist for it (a
broken `.js` file means a green gate). The hooks need Python 3.10+; set `target-version` in `pyproject.harness.toml` to
the lowest Python version your project supports (`requires-python`).

## What goes where

| File of the kit | Place in the project | What it does |
|---|---|---|
| `dot-claude/settings.json` | `.claude/settings.json` | connects the five hooks; `onFailure: block` for the command guard; `permissions.deny` for secret files |
| `dot-claude/hooks/deny.py` | `.claude/hooks/` | PreToolUse: destructive commands, secrets, harness edits while the lock is closed, the flags file |
| `dot-claude/hooks/skill_guard.py` | `.claude/hooks/` | PreToolUse: `.py` is edited only after `python-anti-patterns` and `iron-rules` were called |
| `dot-claude/hooks/settings_guard.py` | `.claude/hooks/` | PreToolUse: refuses an edit of `settings.json` after which the app would silently drop the hooks |
| `dot-claude/hooks/check_file.py` | `.claude/hooks/` | PostToolUse: ruff on the touched file beyond the snapshot; the alarm about harness edits; "the lock is open" |
| `dot-claude/hooks/gate.py` | `.claude/hooks/` | Stop: ruff, import, `tools/audit_*.py`, pytest; refuses with JSON |
| `dot-claude/hooks/_ruff_snapshot.py` | `.claude/hooks/` | the format of the ruff snapshot; `--write` by hand rewrites it |
| `dot-claude/agents/*.md` | `.claude/agents/` | `scout`, `skeptic`, `reviewer`: `../docs/agents.md` |
| `dot-claude/skills/full-check/SKILL.md` | `.claude/skills/full-check/` | the full check by hand before handing over |
| `dot-claude/skills/iron-rules/SKILL.md` | `.claude/skills/iron-rules/` | four rules for writing code; the guard requires it before a `.py` edit |
| `dot-claude/rules/python.md` | `.claude/rules/` | Python rules, loaded only when working with `.py` |
| `dot-claude/live-approvals.example.toml` | `.claude/live-approvals.toml` | flags for "what may be done for real"; only the human changes them |
| `CLAUDE.template.md` | `CLAUDE.md` | the project's rules for the assistant |
| `HARNESS.template.md` | `HARNESS.md` | the map of the harness in the project |
| `mcp.json` | `.mcp.json` | Context7 and Grep: `../docs/skills.md` |
| `pyproject.harness.toml` | inside `pyproject.toml` | an explicit rule set for ruff, pytest settings |
| `tests/test_harness_hooks.py` | `tests/` | tests of the hooks: a hook runs as a separate process with JSON on stdin; the long list of commands goes through one process to save time |

**Why `dot-claude/` and not `.claude/`.** The copy in this folder must not act as a live harness, and a working guard
locks rule files (`.claude/hooks/`, `agents/`, `skills/`, `rules/`, `settings.json`) anywhere on the disk.
`CLAUDE.template.md` has another name for the same reason.

## Traps during installation

- Put `settings.json` in last: once the guard is on, it locks `.claude/**` and `CLAUDE.md`, and copying the flags file
  into place counts as editing it. Then do step 7 of `../docs/install.md`. Install from a session opened in
  the new project itself: the guard of another project locks rule files, `settings.json` and `CLAUDE.md` in any folder
  of the disk. It refuses the flags file even with its lock open; the human copies that one.
- The first shell command after the installation will say "The harness was edited without the human's permission" and
  advise to roll back: that is about the kit's files put in place less than three minutes ago. Do not roll back; after
  the commit of the installation the alarm is gone.
- Nothing notices that the flags file `.claude/live-approvals.toml` is missing, while `CLAUDE.md` orders to read it.
  Commit the installation only when it is in place.
- Merge with files the project already has (`CLAUDE.md`, `.claude/settings.json`, `.mcp.json`, `pyproject.toml`,
  `.gitignore`) and show the human the result. Two `[tool.ruff]` sections crash ruff and the gate turns red. An existing
  `tools/` folder will be under the lock, and its `audit_*.py` will join the gate. Your own hooks in `settings.json`
  stay next to the kit's.
- The kit's tests: `<python> -m pytest -q tests/test_harness_hooks.py`, all green; ruff and pytest are needed. If you
  removed something from the lists in `deny.py` or from `RULES`, remove the test cases about it too.

## Adjust to your project

1. `settings.json`: replace `"command": "python"` with the full path to the project's interpreter if the packages live
   in a venv, with forward slashes, because a backslash breaks JSON (`D:/project/.venv/Scripts/python.exe` on Windows,
   `/path/.venv/bin/python` on Linux and macOS). Spaces in the path are fine. This is the default, tried in daily work.
   Such a path is right for one computer only, and `settings.json` is in git: for another person the guard would stop
   every call. If the project is opened on several computers, start the path from the project folder:
   `${CLAUDE_PROJECT_DIR}/.venv/Scripts/python.exe`. By the Claude Code documentation (December 2026) it is substituted
   in `command` as well as in `args`; we have not tried it in a live session, so do the first trial of step 7 right
   after the restart. Linux and macOS often have only `python3`; on a clean Windows `python` may be the Microsoft Store
   stub: check `<command> --version`. While the interpreter is missing, `onFailure: block` stops every call the guard's
   matcher names; fix that outside Claude Code.
2. `gate.py`: `IMPORT_CODE` is the import of your main module without side effects (empty: no such step). Name the
   module: `import <package>` with an empty `__init__.py` passes even when the code is broken. With a `src/` folder
   write `"import sys; sys.path.insert(0, 'src'); import <package>.<module>"`, otherwise a second copy of the tree
   checks the code of the first one (for the tests the line `pythonpath` in `pyproject.harness.toml` does the same);
   `AUDITS_REQUIRED = True` after the first `tools/audit_*.py`; `PYTEST_TIMEOUT_S` is 300, which is fine while your
   suite together with the kit's tests (they take about 30 s in one process) finishes within 100 s, later set it to
   about three times the measured time; `PYTEST_PARTS` is for a big suite, together with `pytest-xdist` in the
   dependencies. The budget and the timeout of the Stop hook: `../docs/guide.md`, "The gate".
3. Pin ruff: another version means other findings and another snapshot. If ruff has findings now, write the snapshot:
   `<python> .claude/hooks/_ruff_snapshot.py --write`. It is written only while the lock is open, so the installation
   pauses here: the human creates the key in their own terminal (`New-Item .claude\harness-unlock` in PowerShell,
   `touch .claude/harness-unlock` in bash) and removes it after the snapshot is written. The alarm about an edited
   harness that follows is about the snapshot just written, nothing needs to be undone.
4. Your dangerous commands. A subcommand (`terraform destroy`, `docker system prune`) is blocked by the app itself with
   a line in `permissions.deny`: `"Bash(terraform destroy *)"` and the same as `"PowerShell(...)"`; the rule also works
   inside a compound command. A whole program goes into `BLOCKED_NAMES` in `deny.py`, a dangerous combination of flags
   into `FLAG_RULES`: `"mytool": ({"a", "all"}, {"y", "yes"})` means "at least one of the first set and at least one of
   the second"; the refusal will say "recursive deletion", correct the text for your case. Add a line to `SHELL_CASES`
   of the tests for every rule. Your secret files go, in lower case, into `SECRET_DIRS`, `SECRET_NAMES`,
   `SECRET_SUFFIXES`, `SECRET_PATHS` (a file together with its folder), `SECRET_PROBES` (samples for masks), and a line
   `Read(//**/...)` into `permissions.deny`; a test of the kit checks that everything in the lists is there too, not the
   other way round. If your code has a folder `credentials/` or `*.key` files that are not secret, remove those entries
   from both places.
5. `skill_guard.py`: the table `RULES` says which files need which skill; the skill must be installed. If you removed a
   row, remove its test cases. If you removed or renamed a hook, correct `REQUIRED_HOOKS` in `settings_guard.py`.
6. `CLAUDE.template.md`, `HARNESS.template.md`: fill in every `<...>` (`<python>` is a short name for the interpreter,
   its value is given once, in "Commands"); if there is no value, remove the line and leave the flag `live_action` at
   `false`.
7. `mcp.json` is written for Windows (`cmd /c npx`); for Linux and macOS see `../docs/skills.md`, "MCP".
8. The project's `.gitignore`: `.env`, `.env.*`, `!.env.example`, `.venv/`, `venv/`, `.claude/harness-unlock`,
   `__pycache__/`, `.ruff_cache/`, `.pytest_cache/`, `*.egg-info/`. Edit it with the edit tool:
   `echo .env >> .gitignore` is refused by the guard, because the command names a secret file.
