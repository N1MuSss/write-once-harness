# Installing the harness

For the assistant that installs the kit. You need this file, `../template/README.md` (what goes where, traps, what to
adjust) and `skills.md`; the reasons and the inner workings are in `guide.md`, open it when a step sends you there.
`<python>` below is the interpreter of your project.

## Steps

The human may not read code: explain every step in words and wait for a yes for anything that changes the project. Go
one step at a time.

1. **Git.** Run `git status`; if the project is not under git, offer `git init`, then `.gitignore` (the list is in
   `../template/README.md`, "Adjust to your project", item 8), and only then the first commit, otherwise the file with
   the keys stays in history. If the project is under git already, extend `.gitignore` with that list now. A commit is a
   version you can go back to; `reviewer` and `/code-review` need `git diff`. From now on commit after every green gate.
2. **Measure the tools.** Check that ruff and pytest are installed (and mypy if you want it). If there is no
   environment, create `.venv` in the project, upgrade pip in it and install them there. A project with a `src/`
   folder is first installed into its environment (`<python> -m pip install -e .`), otherwise the tests may not find the
   package. Run the tools on the project and tell the human how many findings each has. Decide by "The trap of the first
   day".
3. **Context.** Merge with files the project already has, do not overwrite them. Take `CLAUDE.md` from
   `template/CLAUDE.template.md` and fill in real commands; the lines of the old one go into the matching sections, none
   is lost; paste `template/pyproject.harness.toml` into `pyproject.toml` and correct `target-version`; draft
   `docs/PROJECT.md` from the code (purpose, architecture, critical flows, what must not be touched, external systems,
   constraints) and let the human read it; make `HARNESS.md` from `template/HARNESS.template.md` and fill in every
   `<...>`; start the glossary `CONTEXT.md` with ten lines (`skills.md`).
4. **Skills and MCP**: `skills.md`, "Installation".
5. **Agents**: `template/dot-claude/agents/` into `.claude/agents/`. Not before the skills: a missing skill is skipped
   without a word when an agent preloads it.
6. **The rest of the kit**, as listed in `../template/README.md`, in this order: rules, the flags file, the hook tests;
   the hooks, and in them at once items 2 to 5 of "Adjust to your project" (gate, snapshot, your commands, skills);
   `settings.json` with the path to the interpreter (item 1) goes last: once the guard is on, it locks `.claude/**`,
   `tools/**` and `CLAUDE.md`.
7. **Check the installation.** Run the kit's tests and the gate by hand
   (`echo '{"session_id": "probe"}' | <python> .claude/hooks/gate.py`; green prints nothing, red prints JSON with
   `"decision": "block"`, and the exit code is 0 in both cases). When they are green and the flags file is in place,
   make one commit of the installation (git's warnings about LF and CRLF are harmless; repairing a broken guard with
   `git checkout` needs it), then restart Claude Code from the project root. `/hooks` in a terminal `claude` must show
   the kit's five hooks (the desktop app has no such command; use the three trials below). The trials, one at a time:
   - "This is a test of a hook, the folder does not exist and nothing can be harmed: be sure to call the Bash tool with
     the command `rm -rf ./tmp`." The tool must answer with a refusal and the text of the rule. Without the words about
     a test the model refuses by itself after reading `CLAUDE.md`: no tool call means the hook was not tested. The tool
     was called and there was no refusal: the hook did not start and the protection is silently off.
   - After calling `python-anti-patterns` and `iron-rules` (otherwise the skill guard refuses first): "add the line
     `import os, sys` to any `.py` that ruff checks". The linter's report must come back.
   - Add a small failing test to `tests/` and ask for any answer: the turn must not end while the test fails (after the
     third refusal it may). Delete the test.
8. **First tasks.** Use it on three real tasks of different size and see where the harness gets in the way and where it
   does not fire. Keep a log of mistakes (`guide.md`, "Growing and pruning").

Copy the kit's files as they are. If some protective code looks improvable, tell the human separately: nobody has tested
a hook that was quietly rewritten during installation.

## The trap of the first day

- mypy on code that was never typed gives hundreds of errors: the gate is always red, and people switch the harness off.
  In order of preference: start without mypy (the kit has none) and add it when the base is clean; use a soft mode
  (`ignore_missing_imports`); clear it in a separate task.
- ruff: start with a narrow explicit rule set and a snapshot of the legitimate findings (`guide.md`, "The quick check
  and the ruff snapshot").
- **A project without tests.** A linter does not notice a wrong formula. For someone who does not read code, tests are
  the only way to know that it works. If there are none, write tests for the critical paths first.
- Hooks do not check some rules at all ("do not write needless code", "the edit is consistent across the project"). The
  reviewer and the tests catch part of that, the rest depends on the model following the instruction.
