# Skills and MCP

## The set

| Skill | From | Who calls it | What for |
|---|---|---|---|
| `grilling` | [mattpocock/skills](https://github.com/mattpocock/skills), MIT | the model | questions your idea in rounds, each question with a recommended answer |
| `grill-me` | mattpocock/skills | you, `/grill-me` | starts `grilling` by hand |
| `tdd` | mattpocock/skills | the model | red, green, refactor; tests through the public interface |
| `codebase-design` | mattpocock/skills | the model | the vocabulary of deep modules |
| `diagnosing-bugs` | mattpocock/skills | the model | reproduce, narrow down, hypothesis, measurement, fix, regression test |
| `writing-for-agents` | mattpocock/skills | the model | how to write documents that an agent reads; optional |
| `python-anti-patterns` | [wshobson/agents](https://github.com/wshobson/agents), MIT | the model; `skill_guard` insists | a checklist of bad and good Python; preloaded into `reviewer` |
| `iron-rules` | this kit | the model; `skill_guard` insists | ready-made before home-made, code only with the skill, no duplicate processes, small pieces; preloaded into `reviewer` and `skeptic` |
| your domain skill | you | the model | the rules of your domain |
| `full-check` | this kit | you, `/full-check` | the steps of the gate by hand, then `reviewer`, before handing over |

The third-party skills are not part of this repository: you download them from their authors. Personal skills live in
`~/.claude/skills` and are carried to a new machine by hand, project skills in `.claude/skills/`. `iron-rules` is a
project skill because the guard asks for it and the rules belong to the project: it arrives on a new machine with the
repository. The guard counts the call, not the loading, so a missing personal skill does not block the work, it is
simply not there.

**Why these.** For someone who does not read code the main risk is well-written code for the wrong thing: everything is
green and it is not what you wanted. `grilling` asks before the work starts. Tests are the only way to see that it
works, hence `tdd`. `python-anti-patterns` presses on the typical mistakes of AI-written code while it is being written.

## MCP

The file is `template/mcp.json` (`.mcp.json` in a project). Claude Code asks for your approval when it first sees a
project's `.mcp.json`; until then the status is `Pending approval`.

- **Context7**: documentation of the library version you use, instead of recalling an API from memory. On Windows the
  wrapper `cmd /c npx` is needed: `"command": "npx"` gives ENOENT and `"npx.cmd"` gives EINVAL (tried on 2026-12-25 with
  Node 24). On Linux and macOS use `"command": "npx", "args": ["-y", "@upstash/context7-mcp"]`.
- **Grep** (`mcp.grep.app`): one tool, `searchGitHub`, finds a literal piece of code in public repositories
  (`def retry_with_backoff(`, not "how do I retry"). An "Unknown" license means you may not copy it. Your request goes
  to a third party: send only general patterns, no project names, no pieces of your code, no keys. Search your own
  repository first.

## Your domain skill

Nobody else can write this one. The other skills are about working habits, and this one is about the place where your
project loses money or data. For code that talks to an external service it would say, for example:
1. An answer from the API is untrusted data: check its structure and types before use; a missing field is a normal case.
2. Every request has an explicit timeout.
3. Retry with a pause only what is safe to repeat; never repeat a payment or an order without checking the previous one.
4. Respect rate limits on your side.
5. Keys and signatures never appear in code, logs or error messages.
6. Do not recall endpoints from memory: read the documentation of the current version.
7. Each integration has a test with a recorded real answer, including a malformed one.

## `CONTEXT.md`

`tdd`, `diagnosing-bugs` and `codebase-design` read the project's glossary if there is one, so that names in tests and
interfaces match your language. The authors now call it `GLOSSARY.md`, the kit says `CONTEXT.md`, so the name is changed
in the three files that read it (step 3 of the prompt below). An entry says what a thing is and what not to confuse it
with, without statuses, numbers or addresses. Ten lines are enough to start.

## Installation

Copy the skills as files, not as a plugin: a package brings along two dozen skills, some of which need an issue tracker.
Send this to Claude Code in the project root:

```
Install the skills and MCP by docs/skills.md from the harness folder <path>; template/ below is inside that folder.
1. Create .mcp.json from template/mcp.json (for Linux and macOS see "MCP").
2. Download into ~/.claude/skills/, each into its own folder as SKILL.md:
   https://raw.githubusercontent.com/mattpocock/skills/main/skills/productivity/grilling/SKILL.md
   https://raw.githubusercontent.com/mattpocock/skills/main/skills/productivity/grill-me/SKILL.md
   https://raw.githubusercontent.com/mattpocock/skills/main/skills/engineering/tdd/SKILL.md
   https://raw.githubusercontent.com/mattpocock/skills/main/skills/engineering/codebase-design/SKILL.md
   https://raw.githubusercontent.com/mattpocock/skills/main/skills/engineering/diagnosing-bugs/SKILL.md
   https://raw.githubusercontent.com/wshobson/agents/main/plugins/python-development/skills/python-anti-patterns/SKILL.md
   Files that a SKILL.md refers to (same address, another name): tdd: tests.md, mocking.md; codebase-design: DEEPENING.md,
   DESIGN-IT-TWICE.md; diagnosing-bugs: scripts/hitl-loop.template.sh.
   Only if I ask for it: https://raw.githubusercontent.com/mattpocock/skills/main/skills/productivity/writing-for-agents/SKILL.md
   (it needs SKILL-MECHANICS.md from the same address)
3. Make one change: GLOSSARY.md becomes CONTEXT.md in tdd/SKILL.md, diagnosing-bugs/SKILL.md and
   codebase-design/DESIGN-IT-TWICE.md. Do not edit anything else, above all not the description.
4. full-check and iron-rules come from template/.
5. Show me the list: skill name and description. Install nothing else.
```

After a restart `/skills` lists them all and `/mcp` shows Context7 and Grep connected once you have approved them. If
something is not in the list, it is not installed, whatever the answer says.

## Living with skills

- At the start the model sees only names and descriptions; the body is loaded when the task matches. Skills with
  `disable-model-invocation: true` run only when you call them and cost nothing in the context. `/skill-doctor` shows
  the price of each and the unused ones.
- Test the automatic choice with a real task, not with the question "which skills do you have".
- Do not give your skill the name of a built-in one: it would replace it.
- Compare your copies with the source from time to time and update them from there instead of editing by hand.
- If a skill did not help once in two weeks, remove it or rewrite its description.

## Safety

A skill is a set of instructions that an agent carries out with access to your code and terminal. Read every third-party
file before you install it and after every update.
