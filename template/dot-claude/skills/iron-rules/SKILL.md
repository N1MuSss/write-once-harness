---
name: iron-rules
description: Four rules for writing code in this project - ready-made first, the skill, no duplicates, small pieces. Load before writing or editing code, before planning or reviewing code, and in the task and report of a re-check; the skill_guard hook requires it before any .py edit.
---

# Four iron rules

They hold everywhere: in code, in `tools/`, in tests, in scripts, in a plan, in a task for a subagent and in a re-check.
A broken rule is a defect, like a red test.

## 1. Ready-made before home-made

Before writing your own code go through this list and stop at the first thing that fits:
1. The project: search by name and by meaning for a function, module or tool that already does it.
2. The standard library.
3. Something proven: Context7 for library documentation; `mcp__grep__searchGitHub` and web search for a general pattern,
   without project names or pieces of your own code.
4. Give what you found a real trial here. A ready-made solution is rejected only by the result of the trial or by the
   human's word; if a trial is impossible, ask the human.

Done when the plan and the report have the line "Ready-made: where I looked -> take / adapt / combine / write my own
(why)".

## 2. Code only with the skill `python-anti-patterns`

The skill was called after the human's last message and after a compaction, and the new code was really checked against
its list, item by item, for every item that concerns the edit and was not lifted by the project rules. Then answer three
questions:
1. Who else judges the same thing? Use `git grep` to find every place where this number, field or decision is written or
   read, and compare each one.
2. Where will "unknown" become zero, empty or "all good"? No data means saying so: "unknown".
3. What will arrive instead of a good value: `None`, `NaN`, a string, an empty list? One test for each.

## 3. No duplicate processes

Use what already works: a second reader of the same file, a second schedule, a second path for a critical action, a copy
of existing logic "by example" are duplicates. Before new code find out who in the project already does this: reads this
file, goes to this network, computes this number, runs this thread. If there is one, call it or move the common part to
one place. An old duplicate found on the way goes into the end of the report as one line with the question "fix it?".

Done when for every new process there is an answer to "who already does this?", with an address or "nobody, I searched
like this".

## 4. Small pieces

The smallest diff that closes the task: nothing "while I'm here", no conveniences nobody asked for. Cleanup and safe
small things outside the task go into a separate commit, not into this diff. A large task goes in steps, each checked
separately. If a function keeps growing or fixes pile up on fixes, stop and tell the human instead of adding more.

Done when the report names the size of the diff (lines of code and of tests) and, for a large piece, why it could not be
smaller.

## In the report

One line for each rule and for the three questions. Reviewers and re-checkers get the same requirement in their task.
