#!/usr/bin/env python3
"""PreToolUse: the settings guard. It refuses an edit of `.claude/settings.json` or `.claude/settings.local.json` after which the
app would reject the file and drop ALL hooks. Dropped hooks are silent: neither the gate nor the command guard will say they are
gone, so the only protection is before the write.

Tried on 2026-11-13 (Claude Code 2.1.312). At session start the hooks did not load with a `//` comment, a trailing comma,
`permissions.deny` as a string, a hook `timeout` as a string and `disableAllHooks: true`; they loaded with a BOM, an unknown key and
an event given as an object instead of a list (that entry was skipped). In the middle of a session a file that is valid JSON but
rejected by the schema drops all hooks at once; a syntactically broken file is tolerated and the old hooks stay.

The app checks the schema itself when the Edit tool is used, but allows what the schema allows: `disableAllHooks`, a removed hook
entry, a wrong script path, a matcher without the needed tools. This guard builds the text that would result and checks it with
`settings_problems`; any remarks mean a refusal that lists them.

Limits: a write from the shell (`sed -i`, `>`) is not checked beforehand, the lock in `deny.py` holds it. Written for hooks of the
form `command` with `args`. If the guard fails to start, the write goes through (`onFailure` is not set: a broken guard would stop
every edit, including its own repair); a failure inside is a question to the human.
"""
import json
import os
import pathlib
import posixpath
import re
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
PROJECT_DIR_VAR = "${CLAUDE_PROJECT_DIR}"
EDIT_TOOLS = ("Edit", "Write", "MultiEdit")
SETTINGS_NAMES = ("settings.json", "settings.local.json")
# The entries the harness cannot work without: script -> (event, tool names the matcher must list, the smallest
# `timeout`). A limit shorter than the script's work removes it silently: a hook killed by its timeout holds nothing (except with
# `onFailure`). The guard itself is in the list: its entry cannot be removed or weakened. Removed a hook from the kit? Remove its row.
REQUIRED_HOOKS = {
    "deny.py": ("PreToolUse", ("Bash", "PowerShell", "Edit", "Write", "MultiEdit", "NotebookEdit",
                               "Read", "Grep", "Glob", "mcp__terminal__run_in_terminal"), 5),
    "skill_guard.py": ("PreToolUse", ("Edit", "Write", "MultiEdit"), 5),
    "settings_guard.py": ("PreToolUse", ("Edit", "Write", "MultiEdit"), 5),
    "check_file.py": ("PostToolUse", ("Edit", "Write", "MultiEdit", "Bash", "PowerShell"), 70),
    "gate.py": ("Stop", (), 610),
}
DEFAULT_TIMEOUT_SEC = 600    # without a `timeout` field the app gives this much (hooks documentation)
# Fields that stop a required hook from firing on every call although its entry is still there.
HOOK_KEYS_THAT_MUTE = ("async", "asyncRewake", "if")
# A matcher made of names joined by `|` is an exact list (hooks documentation, "Matcher patterns"); empty, `*` or absent means all tools.
_EXACT_MATCHER = re.compile(r"[A-Za-z0-9_|-]+")
_MATCH_ALL = (None, "", "*")


def _reject_constant(name: str) -> None:
    raise ValueError(f"{name} is not JSON")


def parse_settings(text: str) -> object:
    """Strict JSON: a comment or a trailing comma is an error (tried on 2026-11-13), a BOM is allowed (tried), NaN and Infinity
    are rejected by the JSON standard, not checked against the app."""
    return json.loads(text.removeprefix("\ufeff"), parse_constant=_reject_constant)


def _one_hook_rows(event: str, hook: object, root: pathlib.Path, found: dict[str, tuple[object, dict]],
                   matcher: object) -> list[str]:
    if not isinstance(hook, dict):
        return [f"{event}: the hook is not an object"]
    if hook.get("type") != "command":
        return []           # other kinds of hooks (prompt, agent) are not examined here
    command = hook.get("command")
    if not isinstance(command, str) or not command:
        return [f"{event}: a command hook has no non-empty command string"]
    if "args" not in hook:
        return []           # the shell form: a command string cannot be taken apart
    rows = []
    args = hook["args"]
    if not (isinstance(args, list) and all(isinstance(arg, str) for arg in args)):
        rows.append(f"{event}: args is not a list of strings")
        args = []
    timeout = hook.get("timeout")
    if timeout is not None and (isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0):
        rows.append(f"{event}: timeout is not a positive number (tried: a string rejects the whole file)")
    interpreter = command.replace(PROJECT_DIR_VAR, str(root))
    if not (pathlib.Path(interpreter).is_file() or shutil.which(interpreter)):
        rows.append(f"{event}: interpreter {command} not found")
    for arg in args:
        if not arg.endswith(".py"):
            continue
        script = pathlib.Path(arg.replace(PROJECT_DIR_VAR, str(root)))
        if script.exists():
            found[script.name] = (matcher, hook)
        else:
            rows.append(f"{event}: script {arg} not found")
    return rows


def _required_rows(event: str, found: dict[str, tuple[object, dict]]) -> list[str]:
    rows = []
    for script, (required_event, tools, least_sec) in REQUIRED_HOOKS.items():
        if required_event != event:
            continue
        if script not in found:
            rows.append(f"{event}: hook {script} is missing")
            continue
        matcher, hook = found[script]
        if matcher in _MATCH_ALL:
            covered = True
        else:
            covered = isinstance(matcher, str) and bool(_EXACT_MATCHER.fullmatch(matcher)) and set(tools) <= set(matcher.split("|"))
        if not covered:
            rows.append(f"{event}: the matcher of hook {script} does not name {', '.join(tools)}")
        rows += [f"{event}: the required hook {script} has `{key}`" for key in HOOK_KEYS_THAT_MUTE if key in hook]
        if hook["args"] != [f"{PROJECT_DIR_VAR}/.claude/hooks/{script}"]:
            rows.append(f"{event}: args of hook {script} is not just its path `{PROJECT_DIR_VAR}/.claude/hooks/{script}`")
        timeout = hook.get("timeout") or DEFAULT_TIMEOUT_SEC
        if isinstance(timeout, (int, float)) and timeout < least_sec:
            rows.append(f"{event}: timeout of hook {script} is less than {least_sec} s: it will not finish and will stay silent")
        if script == "deny.py" and hook.get("onFailure") != "block":
            rows.append(f"{event}: deny.py has no `\"onFailure\": \"block\"`")
    return rows


def _event_rows(event: str, groups: object, root: pathlib.Path) -> list[str]:
    if not isinstance(groups, list):
        return [f"{event}: no list of entries, or it is not a list (the app would skip the entry silently)"]
    rows: list[str] = []
    found: dict[str, tuple[object, dict]] = {}
    for group in groups:
        hooks = group.get("hooks") if isinstance(group, dict) else None
        if not isinstance(hooks, list):
            rows.append(f"{event}: an entry without a hooks list")
            continue
        matcher = group.get("matcher")
        if matcher is not None and not isinstance(matcher, str):
            rows.append(f"{event}: matcher is not a string (tried in the app: \"The matcher is a string\")")
        for hook in hooks:
            rows += _one_hook_rows(event, hook, root, found, matcher)
    return rows + _required_rows(event, found)


def settings_problems(data: object, root: pathlib.Path = ROOT, is_project: bool = True) -> list[str]:
    """What in the parsed settings file would switch hooks off or reject the file; empty means no remarks. Hooks, their scripts and the
    required entries are checked only in the project file (`is_project`); the local and the user file get the common checks."""
    if not isinstance(data, dict):
        return ["the root of the file is not an object"]
    rows = []
    if data.get("disableAllHooks", False) is not False:
        rows.append("disableAllHooks is on: the app will not run a single hook")
    permissions = data.get("permissions", {})
    if not isinstance(permissions, dict):
        rows.append("permissions is not an object")
        permissions = {}
    for key in ("allow", "deny", "ask"):
        value = permissions.get(key, [])
        if not (isinstance(value, list) and all(isinstance(item, str) for item in value)):
            rows.append(f"permissions.{key}: not a list of strings (tried: `deny` as a string rejects the whole file; "
                        "`allow` and `ask` by the documentation)")
    if not is_project:
        return rows
    hooks = data.get("hooks")
    if not isinstance(hooks, dict):
        return rows + ["no hooks object"]
    events = {event for event, *_ in REQUIRED_HOOKS.values()} | set(hooks)
    for event in sorted(events):
        rows += _event_rows(event, hooks.get(event), root)
    return rows


def is_settings_file(path: str) -> bool:
    """`.claude/settings.json` or `.claude/settings.local.json` in any folder (the project, the user's home)."""
    parts = posixpath.normpath(path.replace("\\", "/")).lower().split("/")
    return len(parts) >= 2 and parts[-2] == ".claude" and parts[-1] in SETTINGS_NAMES


def _is_project_file(path: pathlib.Path) -> bool:
    project = ROOT / ".claude" / "settings.json"
    try:
        return path.exists() and project.exists() and os.path.samefile(path, project)
    except OSError:
        return False


def _apply(text: str, old: object, new: object, replace_all: bool) -> str | None:
    """One edit the way the Edit tool does it; `None`: it cannot be applied (the tool will refuse by itself). An empty `old_string`
    creates a file: allowed only while the file does not exist or is empty."""
    if not isinstance(old, str) or not isinstance(new, str):
        return None
    if not old:
        return new if not text else None
    if old not in text:
        return None
    if replace_all:
        return text.replace(old, new)
    return text.replace(old, new) if text.count(old) == 1 else None


def resulting_text(tool: str, ti: dict, current: str) -> str | None:
    """The text of the file after the tool call; `None`: it cannot be built, let it through."""
    if tool == "Write":
        content = ti.get("content")
        return content if isinstance(content, str) else None
    edits = ti.get("edits") if tool == "MultiEdit" else [ti]
    text: str | None = current
    for edit in edits if isinstance(edits, list) else []:
        if text is None or not isinstance(edit, dict):
            return None
        text = _apply(text, edit.get("old_string"), edit.get("new_string"), bool(edit.get("replace_all")))
    return text


def _decide(decision: str, reason: str) -> None:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision,
                                             "permissionDecisionReason": reason}}, ensure_ascii=False))


def _current_text(tool: str, target: pathlib.Path) -> str | None:
    """The old text of the file; Write does not read it. `None`: unreadable, the tool will refuse itself or the edit is not ours."""
    if tool == "Write" or not target.exists():
        return ""
    try:
        return target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def check(data: dict) -> tuple[str, str] | None:
    """The decision for a call: `None` lets it through, otherwise (`deny`, reason)."""
    tool = str(data.get("tool_name"))
    ti = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else {}
    path = str(ti.get("file_path") or "")
    if tool not in EDIT_TOOLS or not is_settings_file(path):
        return None
    target = pathlib.Path(path)
    current = _current_text(tool, target)
    text = None if current is None else resulting_text(tool, ti, current)
    if text is None:
        return None
    try:
        parsed = parse_settings(text)
    except ValueError as exc:
        rows = [f"after this edit the file cannot be read as JSON ({exc})"]
    else:
        rows = settings_problems(parsed, ROOT, is_project=_is_project_file(target))
    if not rows:
        return None
    return ("deny", f"Settings guard: after this edit of `{path}` the app would reject the file or switch hooks off (tried on "
                    "2026-11-13: a running session drops ALL hooks at once, and the protective ones say nothing): "
                    + "; ".join(rows) + ". Fix the content; if several edits are needed, rewrite the whole file (Write) as valid JSON.")


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        data = json.load(sys.stdin)
    except ValueError as exc:
        _decide("ask", f"The settings guard could not read its input ({type(exc).__name__}): decide yourself.")
        return
    if not isinstance(data, dict):
        _decide("ask", "The settings guard got something that is not a dictionary: decide yourself.")
        return
    try:
        verdict = check(data)
    except Exception as exc:  # noqa: BLE001 - a crash of the guard is a question to the human, not a silent pass (as in deny.py)
        verdict = ("ask", f"The settings guard crashed ({type(exc).__name__}: {exc}): decide yourself.")
    if verdict is not None:
        _decide(*verdict)


if __name__ == "__main__":
    main()
