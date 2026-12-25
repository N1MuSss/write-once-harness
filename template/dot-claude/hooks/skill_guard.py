#!/usr/bin/env python3
"""PreToolUse: the skill guard. The needed skill must be called before a file is edited.

Why: a skill's description says when to call it, but the model does not load it by itself before writing code; a request in
`CLAUDE.md` is a request, a hook is a guarantee. The guard reads the session log (`transcript_path`): was the skill called after the
human's last message and after the last compaction (a compaction drops older skills from the context). If not, the edit is refused
with a hint; if so, it goes through. "Called" does not mean "loaded": a call that ended in an error counts too.

Which files need which skill is the `RULES` table, a new skill is one more row. Edits by subagents go through: `scout`, `skeptic` and
`reviewer` have no Skill tool, and an agent that writes code is told the skills in its task. The log is written with a delay: a skill
call and an edit in one message are refused, repeating the edit in the next message works. The guard does not see edits made through
the shell (`sed -i`, heredoc). A failure of the guard is a question to the human (ask), not a silent pass.
"""
import json
import mmap
import re
import sys

# (path endings, skill): editing a file with such an ending requires a call of the skill. `iron-rules` holds the four rules of
# the human, a project skill in `.claude/skills/iron-rules/`: the guard requires it together with `python-anti-patterns`.
RULES = (
    ((".py",), "python-anti-patterns"),
    ((".py",), "iron-rules"),
)
EDIT_TOOLS = ("Edit", "Write", "MultiEdit")
# A compaction boundary is the log line `{"type":"system","subtype":"compact_boundary",...}`.
_COMPACT_MARK = b'"subtype":"compact_boundary"'
# A message from the human. In tool output the quotes are escaped, so the mark does not match.
_HUMAN_MARK = b'"origin":{"kind":"human"}'
# A service entry with copies of earlier messages: an old skill call sits in it word for word and does not count as a call.
_COPY_LINE = b'{"type":"api-request-blob"'


def needed_skills(path: str) -> list[str]:
    low = str(path or "").lower()
    return [skill for tails, skill in RULES if low.endswith(tails)]


def _call_re(skill: str) -> re.Pattern:
    """The trace of a call in a log line (JSON without spaces): the Skill tool (a plugin name comes with a colon) or the human's
    command `/name`. The same text quoted in a message is escaped and does not match."""
    name = re.escape(skill.encode())
    return re.compile(rb'"name":"Skill","input":\{"skill":"(?:[\w.-]+:)?' + name + rb'"'
                      rb'|"content":"<command-(?:name|message)>/?' + name + rb'</command-(?:name|message)>')


def skill_in_transcript(transcript: str, skill: str) -> bool:
    """Was there a call after the human's last message and the last compaction. An unreadable log raises `OSError`."""
    with open(transcript, "rb") as fh:
        if not fh.seek(0, 2):
            return False  # an empty file cannot be mapped into memory
        with mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as mm:
            human = mm.rfind(_HUMAN_MARK)
            # Search from the start of the message line: a typed command stands in it before the mark.
            line = mm.rfind(b"\n", 0, human) + 1 if human >= 0 else 0
            start = max(line, mm.rfind(_COMPACT_MARK, max(human, 0)) + 1)
            for call in _call_re(skill).finditer(mm, start):
                line = mm.rfind(b"\n", 0, call.start()) + 1
                if mm[line:line + len(_COPY_LINE)] != _COPY_LINE:
                    return True
            return False


def _decide(decision: str, reason: str) -> None:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision,
                                             "permissionDecisionReason": reason}}, ensure_ascii=False))


def check(data: dict) -> tuple[str, str] | None:
    """The decision for a call: `None` lets it through, otherwise (`deny`/`ask`, reason)."""
    if data.get("tool_name") not in EDIT_TOOLS or data.get("agent_id"):
        return None
    ti = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else {}
    path = str(ti.get("file_path") or "")
    skills = needed_skills(path)
    if not skills:
        return None
    transcript = str(data.get("transcript_path") or "")
    wanted = ", ".join(skills)
    if not transcript:
        return ("ask", f"Skill guard: there is no session log, so it is unknown whether {wanted} was called; decide yourself.")
    try:
        missing = [s for s in skills if not skill_in_transcript(transcript, s)]
    except OSError as exc:
        reason = (f"Skill guard: the session log could not be read ({type(exc).__name__}), so it is unknown "
                  f"whether {wanted} was called; decide yourself.")
        return ("ask", reason)
    if not missing:
        return None
    names = ", ".join(f"`{s}`" for s in missing)
    reason = (f"Skill guard: the skill was not called after the human's last message or the last compaction. "
              f"Before editing `{path}` load {names} with the Skill tool, go through its list against your code for real, "
              "then repeat the edit in the next message.")
    return ("deny", reason)


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        data = json.load(sys.stdin)
    except ValueError as exc:
        _decide("ask", f"The skill guard could not read its input ({type(exc).__name__}): decide yourself.")
        return
    if not isinstance(data, dict):
        _decide("ask", "The skill guard got something that is not a dictionary: decide yourself.")
        return
    try:
        verdict = check(data)
    except Exception as exc:  # noqa: BLE001 - a guard failure is a question to the human, not a silent pass
        verdict = ("ask", f"The skill guard crashed ({type(exc).__name__}): decide yourself.")
    if verdict is not None:
        _decide(*verdict)


if __name__ == "__main__":
    main()
