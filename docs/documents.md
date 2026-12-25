# Project documents and memory

The assistant is the main reader of a project's documents, and it finds things by searching. Write entries that a search
can find, and let a program check that the documents still agree with each other.

## One job per document

| Document | What is in it | What is not |
|---|---|---|
| `CLAUDE.md` | rules, commands, critical zones, pointers to documents | history, retold decisions, numbers about the state of the code |
| `docs/PROJECT.md` | the map of the project | plans |
| `docs/PLAN.md` | work: done, waiting, ideas, questions to the human | decisions and descriptions of mechanisms |
| `docs/DECISIONS.md` | decisions in force, in the human's words with a date, and hard-won knowledge | work to do |
| `CONTEXT.md` | glossary: what a thing is and what not to confuse it with | statuses, numbers, addresses |
| `HARNESS.md` | the map of the harness: what lies where, hooks, the lock, how to change it, accepted limits | a changelog |
| the header of a code file | how this file works; the first line says what it does | |

Do not create all of them at once. Start a document only if somebody will keep it up: people believe an outdated one.

## Writing so that search finds it

- A **permanent number** for every entry (`D-105`), never reused. A removed or merged entry leaves a line "number, new
  number or reason".
- **One fact, one place.** Others refer to its number instead of retelling it.
- **One line, one entry.** Grep hides very long lines in its output, which is a frequent reason for "not found"; search
  with a window around the word (`.{0,150}word.{0,150}` with `-o`).
- A human's decision is recorded with their words and the date. The assistant's recommendation is not a decision until
  the human has answered.
- An address in code is `path/file.py:N` with a name next to it; a reference to a document uses the entry number or the
  title of the section.
- A number in a document is generated or was measured in the same session.
- Do not write "read X first" about a file that grows.

## Splitting an overgrown document

1. Freeze a copy: the whole old text goes to an archive without edits.
2. Go through it piece by piece; decide about every line: history, already written elsewhere, alive only here, wrong.
3. Give everything that is still true one place: an entry or the header of a file.
4. Make a table of these decisions before deleting anything: "old piece, new place" or "removed because".
5. Let someone else check for losses, and separately for accuracy. Most mistakes are in the freshly written text.

## Claude Code memory

- `MEMORY.md` is an index: one line per note, one file per note. Only its first 200 lines or 25 KB are loaded into a
  session; stay well below that. Letters outside ASCII take two bytes or more.
- Four parts work well: "always in force" with the rule in the line itself, so that it works even if the note is not
  opened; sections with a condition "open when"; fresh notes; how to keep the memory.
- Before a new note search for an old one and extend it. Move closed and outdated ones into an archive with a reason.
- What is mandatory for certain files belongs in `.claude/rules/` with `paths:`; what has no exceptions belongs in a
  hook.
- A note that rests on a fact about the code can name it ("Check: `file` | literal line"), and a small program can warn
  when that line is gone.
