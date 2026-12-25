# Agents: scout, skeptic, reviewer

A subagent with a fresh context is not anchored to the assumptions of whoever wrote the plan or the code. That helps
with reading and criticism. It hurts with writing, because two agents who write one piece of code understand the task in
two ways. So the main agent writes, and the subagents read and report.

| Agent | Angle | When | What it does |
|---|---|---|---|
| `scout` | map maker | before the plan | how the area works now, where the code lives, what can be reused, what the change affects, what is unknown |
| `skeptic` | opponent | after the plan, before the code | retells the plan, attacks assumptions and edge cases, asks for a simpler design and for the "Ready-made" line; labels: blocker, important, minor |
| `reviewer` | critic | after the code and a green gate | the diff and the whole files against `python-anti-patterns` and `iron-rules`, five questions about the change; remembers the project's recurring problems |

## Rules

1. **Only the main agent changes the project.** `reviewer` writes to its own memory and nowhere else. A subagent that
   offers "I'll fix it" has a defect in its prompt.
2. **One after another within a task**: `skeptic` needs a finished plan. In parallel only for independent things: two
   scouts in different areas, or several checkers on finished work.
3. **Not for everything**: the threshold is in `CLAUDE.md`, "Harness tools".
4. **Call them by name** until you see that the main agent calls them by itself: "first call scout for this area", "run
   the plan past skeptic", "the gate is green, call reviewer on the diff".
5. **Model.** The files say `model: opus`; choose what fits your plan and budget. The order in which Claude Code picks a
   model: the parameter of the call, the `model` field, `CLAUDE_CODE_SUBAGENT_MODEL`, the model of the main chat.

## The turn limit

All three have `maxTurns: 60` and the rule "report no later than turn 30". When the limit is hit, Claude Code returns
partial output with a note, but that is what the agent happened to have written, not a report that lists what it did not
check. In the project this kit comes from a limit of 15 turns cut the reviewer off before its conclusions, and that
looked like "no remarks". Measure the limit for each agent separately instead of copying the number.

Give an agent addresses (`file:line`) and concrete questions, not "review the last commits". If it was cut off, ask it
for "the report now".

## The files

- They live in `.claude/agents/`. **A YAML trap:** a multi-line `description` must not have a line that ends with a
  colon or contains `: `; the parser fails and Claude Code skips the file without a word. Unknown fields are ignored
  too; only `claude --debug` shows it.
- Check them with `claude plugin validate .claude/agents` or by asking "which subagents do you have".
- Check an edited agent in a new session.
- No history in a prompt: the rule and its reason are enough.

## Why they are the way they are

- `scout`: it has a fixed report format, and the most useful questions in it are about ready-made code and about the
  unknown. Its tools are `Read, Grep, Glob`, so it cannot run anything.
- `skeptic`: the retelling at the start of the report, the question "do I know exactly what to write, where and how" and
  the check of the "Ready-made" line come from Google's `google/elephant-goldfish-model` (Apache-2.0). Without a proper
  plan it is useless: there is nothing to attack in "I'll do it well".
- `reviewer` next to the built-in `/code-review`: the built-in one has no preloaded checklist, no project memory and no
  ban on politeness. It stays good for quick reviews of small changes. The five questions come from errors that were
  found only after a review; derive your own from what your reviews missed.
- `Bash` in `reviewer` is needed for `git diff` and for running tests again, and it can write as well as `Edit` can. The
  ban on editing rests on the prompt and on the promise to list every file it wrote to; compare that with
  `git status --porcelain`. If it keeps editing, take `Bash` away and give it the diff as text.

## Technical facts

- A custom subagent gets the `CLAUDE.md` files and a snapshot of `git status`; the built-in `Explore` and `Plan` do not.
  Skills come only through the `skills:` field or the Skill tool. A listed skill that is missing on the machine is
  skipped, with a warning only in the debug log.
- Hooks from the settings fire inside subagents too, with `agent_id` and `agent_type` in their input. A message meant
  for the main agent should therefore be skipped for calls with `agent_id`; the bans and checks stay in force, except
  the skill guard, which lets subagents through.
- `memory: project` keeps the notes in `.claude/agent-memory/<name>/` and gives the agent `Read`, `Write` and `Edit`.
  Only the first 200 lines or 25 KB of `MEMORY.md` are loaded, so the index has one line per review series.
- Your own subagents run in the background by default: wait for the notification instead of polling their output.
