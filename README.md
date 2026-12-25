<p align="center">
  <img src="docs/images/cover.jpg" alt="write-once-harness: a green climbing rope tied to a carabiner on a rock face" width="100%">
</p>

# write-once-harness

[![License: MIT](https://img.shields.io/badge/license-MIT-2b3137)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776ab)
![Claude Code 2.1.295+](https://img.shields.io/badge/claude%20code-2.1.295%2B-d97757)

Hooks, agents and templates for [Claude Code](https://code.claude.com/docs/en/overview) on Python projects. Claude is
told to look for code you already have before it writes more. If it tries to finish while your tests are failing, it is
sent back with the error.

Hooks are small scripts that Claude Code starts by itself: before it runs a command or edits a file, after an edit, and
when it wants to end its turn.

I made this for a project where one person gives the tasks, reads very little code and often has several Claude Code
sessions open at once. I added each part after a problem in that project.

## What it looks like

I broke one line in a small shop project so that a discount was added to the price, then started the end-of-turn check.
This is what Claude gets (I cut off the last line with the path to the full log):

```
The project does not pass its checks. The task does not count as done.
Fix this, then finish:

[pytest]
$ pytest -q
FAILED tests/test_cart.py::test_total - assert 17.05 == 13.95
1 failed, 526 passed in 26.58s
```

The beginning of some other answers:

| Claude tries to | The harness answers |
|---|---|
| run `rm -rf ./build` | Blocked by a harness rule: `rm` with recursive deletion |
| run `git reset --hard` | Blocked by a harness rule: `git reset` with hard cannot be undone |
| read `.env` | A secrets file: reading and editing are not allowed |
| edit `cart.py` before loading the rules | Skill guard: the skill was not called after the human's last message or the last compaction |

## How a turn goes

<p align="center">
  <img src="docs/images/turn.jpg" alt="A rope runs through three carabiners marked before an edit, after an edit and end of the turn, up to a flag marked done" width="100%">
</p>

At the end of a turn the harness runs ruff, an import of your main module if you name one, your own scripts
`tools/audit_*.py` and pytest. It stops at the first failure and gives it to Claude.

After the third failure in one turn Claude is told to stop fixing and to write in the first line of its answer what is
broken. The turn may then end without another run, because otherwise a problem it can't solve would use up your limits.

## What is in the kit

| Part | When it runs | What it does |
|---|---|---|
| `deny.py` | before a command, an edit, a read or a search | refuses the destructive commands it knows, files with secrets, and edits of the harness while its lock is closed |
| `skill_guard.py` | before an edit of a `.py` file | asks Claude to load the coding rules first |
| `settings_guard.py` | before an edit of Claude Code's settings | refuses an edit that would switch the hooks off without a word |
| `check_file.py` | after an edit or a command | shows new linter findings |
| `gate.py` | at the end of a turn | runs the full check |
| `scout`, `skeptic`, `reviewer` | when you or Claude call them | `scout` explores the code before the plan, `skeptic` looks for holes in the plan, `reviewer` reads the diff. They report and leave your code alone |
| `iron-rules`, `full-check` | when called | the four rules for writing code, and the full check by hand |
| `CLAUDE.template.md`, `HARNESS.template.md` | copied once | project rules for Claude and a map of the harness for you |

The hooks use only the standard library. Ruff and pytest have to be installed in the Python that runs the hooks.

The four rules in `iron-rules` say: look for something ready-made before you write your own, load the checklist of
common Python mistakes before you touch code, reuse what already works in the project, and keep the change small.

## Quick start

You need a Python 3.10+ project under git, ruff and pytest, and Claude Code 2.1.295 or later.

1. Clone this repository next to your project, so that you have two folders side by side.
2. Start Claude Code in the root of your project (the project, not the clone) and send this with the path to the clone:

   > Install the harness from `<path to the clone>`. Follow its `docs/install.md` together with `template/README.md`
   > and `docs/skills.md`. Go one step at a time, explain each step in plain words and wait for my OK. Merge with the
   > files I already have instead of overwriting them.

3. Go through step 7 of `docs/install.md` to the end, including the restart and the three trials. If the hooks did not
   start, Claude Code may say nothing about it, and the trials are how you find out.

If you would rather do it by hand, copy the files as the table in `template/README.md` says (`dot-claude/` becomes
`.claude/`) and copy `settings.json` last.

Either way, type `python --version` in a terminal before you restart Claude Code. If it isn't found (Ubuntu often has
only `python3`), change `"command": "python"` in all five hooks in `settings.json` to the command you have. Otherwise the
guard blocks every call until you fix it outside Claude Code.

## Limits

- The guard reads the text of a command. It is there for accidents, and a deliberate bypass gets through. The known ways
  are listed in the [guide](docs/guide.md), section "The command guard", "Limits". Keep real secrets where the account
  that runs Claude Code can't read them.
- If your project has no tests, a green check tells you very little. A linter does not notice a wrong formula.
- It knows only Python.
- I have run it only on Windows. A reader ran the kit's tests on Ubuntu 24.04 (WSL, Python 3.12) and all 527 passed.
  Nobody has tried it in a live session on Linux yet, and macOS is unchecked.

## Documentation

- [Installation](docs/install.md), step by step
- [Guide](docs/guide.md): how each part works, why it is there and what to do when it gets in your way
- [Agents](docs/agents.md)
- [Skills](docs/skills.md): which ones to add, MCP servers, writing a skill for your own domain
- [Project documents](docs/documents.md) and how to keep them from going stale
- [What goes where](template/README.md) when you install

## Suggestions

I would really like to hear better ideas. The most useful ones are a command the guard should refuse and doesn't, a
normal command it refuses for no reason, a run on Linux or macOS, and a part that could be thrown out.

If you write about the guard, send the command itself with made-up names. Please don't send real keys, paths or logs. If
you suggest a new part, say which real failure it would have prevented.

A change to a hook needs a test that fails without it. The tests run like this:

```
python -m pytest -q template/tests
python -m ruff check --isolated template
```

## License

[MIT](LICENSE). You can use it for anything, including commercial work. Keep the license text with copies.

## Thanks

The checklist of Python mistakes is a skill from [wshobson/agents](https://github.com/wshobson/agents), and most of the
other skills I recommend are from [mattpocock/skills](https://github.com/mattpocock/skills). Both are MIT. They are not
included here; download them from their authors. Three ideas in `skeptic` come from
[google/elephant-goldfish-model](https://github.com/google/elephant-goldfish-model) (Apache-2.0).
