---
name: full-check
description: Full project check and an independent review before a task is handed over.
disable-model-invocation: true
---

Do these steps in order with the project's interpreter (the command is in the "Commands" section of `CLAUDE.md`) and
skip none:

1. `python .claude/hooks/_ruff_snapshot.py`: ruff findings match the snapshot (exit code 0).
2. Import of the main module: `python -c "<IMPORT_CODE>"` with the same code as `IMPORT_CODE` in `.claude/hooks/gate.py`;
   if it is empty, there is no such step.
3. Every `tools/audit_*.py`, if there are any: find them by the mask, not from a list.
4. `python -m pytest -q`: green. "No tests collected" (exit code 5) when tests exist is a failure.
5. Call the subagent `reviewer` on the current diff.

Report: what actually ran, what failed, what the reviewer found, what is still unknown.
Name every step that was not done as not done.
