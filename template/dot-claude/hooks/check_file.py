#!/usr/bin/env python3
"""PostToolUse: the quick loop after an edit. Runs ruff on the touched file and reports what is beyond the snapshot.

After Edit/Write/MultiEdit/NotebookEdit the file itself is checked (`.py`, `.ipynb`). After Bash/PowerShell: the files from
`git status` touched within the last `FRESH_SECONDS`, because a file written by the shell would not be checked at all otherwise. There
are also two messages about the harness: the alarm "harness edited without permission" (the guard reads the text of a command and may
miss a write) and the reminder "the lock is open", once per session, again for a new lock file or after `LOCK_NOTE_TTL_HOURS` (after
a compaction the model forgets that the lock is open); subagents do not get the reminder.

The message to the model is stderr with exit code 2: the edit is already applied, there is nothing to roll back, but the model sees
the findings at once. There is no mypy here: it pulls in imports and takes seconds per edit; if you need type checking, add it as a
step of `gate.py` (the kit has none).
"""
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
FRESH_SECONDS = 180
# The sum of the limits is below the hook's `timeout` in settings.json (90 s): a killed hook is silent. One ruff run for all files.
GIT_TIMEOUT_S = 20
LINT_TIMEOUT_S = 45
SHOWN_ROWS = 40
LINT_SUFFIXES = (".py", ".ipynb")
SHELL_TOOLS = ("Bash", "PowerShell")
# What counts as the harness for the alarm: the same as deny.py locks (folders from the root, files anywhere), plus
# `pyproject.toml`: it is not locked (adding a dependency is ordinary work), but an edit of the linter settings is worth
# saying out loud. A test of the kit keeps this in step with the list in deny.py.
HARNESS_TAILS = (".claude/", "tools/", "claude.md", "pyproject.toml")
HARNESS_EXEMPT = ".claude/agent-memory/"
UNLOCK = ROOT / ".claude" / "harness-unlock"
LOCK_NOTE_TTL_HOURS = 3
HOUR_SEC = 3600
LOCK_NOTE = ("The harness lock is OPEN: `.claude/harness-unlock` exists. An open lock is not a permission: edit "
             "`.claude/**`, `tools/**` and `CLAUDE.md` only after the human says yes. If you did not create this "
             "file, ask the human and leave the harness alone until they answer.")


def _snapshot():
    """The snapshot module lives next door; it is imported inside a function so that its failure reaches the handler in main()."""
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import _ruff_snapshot
    return _ruff_snapshot


def lint(paths: list[str]) -> list[str]:
    """Findings beyond the snapshot for the project's files, in one ruff run; files outside the project are not checked."""
    rels = []
    for path in paths:
        target = pathlib.Path(path)
        target = target if target.is_absolute() else ROOT / target
        try:
            rels.append(target.resolve().relative_to(ROOT.resolve()).as_posix())
        except ValueError:
            continue
    if not rels:
        return []
    snap = _snapshot()
    try:
        found = snap.run_ruff(ROOT, ".", LINT_TIMEOUT_S)       # the whole tree: hundreds of paths would not fit a Windows command line
        known = snap.read_snapshot(ROOT)
    except snap.RuffMissing:
        return [f"{', '.join(rels)}: not checked, ruff is not installed"]
    except snap.SnapshotError as exc:
        return [f"{', '.join(rels)}: the check did not run: {exc}"]
    new_rows, _gone = snap.compare(found, known, only_paths=set(rels))
    return new_rows


def dirty_files() -> list[str] | None:
    """Files changed according to git; new folders file by file (`-uall`), otherwise `?? dir/` would hide their files. `None`:
    git did not answer."""
    try:
        proc = subprocess.run(["git", "status", "--porcelain", "-z", "--untracked-files=all"], cwd=ROOT,
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=GIT_TIMEOUT_S, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    return [chunk[3:] for chunk in (proc.stdout or "").split("\0") if len(chunk) > 3]


def fresh(rel: str) -> bool:
    try:
        return time.time() - (ROOT / rel).stat().st_mtime <= FRESH_SECONDS
    except OSError:
        return False


def harness_touched(rels: list[str]) -> list[str]:
    """Paths from `git status` (always from the root) that belong to the harness."""
    hits = []
    for rel in rels:
        low = rel.lower().replace("\\", "/")
        if (low + "/").startswith(HARNESS_EXEMPT) and low != HARNESS_EXEMPT.rstrip("/"):
            continue
        if any((low + "/").startswith(t) if t.endswith("/") else (low == t or low.endswith("/" + t))
               for t in HARNESS_TAILS):
            hits.append(rel)
    return hits


def _note_path(session_id: str) -> str:
    digest = hashlib.sha1(session_id.encode("utf-8", "replace")).hexdigest()[:16]
    return os.path.join(tempfile.gettempdir(), f"claude_lock_note_{digest}")


def lock_note_due(session_id: str, stamp: str) -> bool:
    """Is it time for the reminder: no mark, another fingerprint of the lock, or the mark is too old."""
    if not session_id:
        return True
    try:
        path = _note_path(session_id)
        age_sec = time.time() - os.stat(path).st_mtime
        with open(path, encoding="utf-8") as fh:
            seen = fh.read().strip()
    except OSError:
        return True
    return seen != stamp or age_sec > LOCK_NOTE_TTL_HOURS * HOUR_SEC


def lock_note_done(session_id: str, stamp: str) -> None:
    if not session_id:
        return
    try:
        with open(_note_path(session_id), "w", encoding="utf-8") as fh:
            fh.write(stamp)
    except OSError as err:
        print(f"the mark of the lock reminder was not written ({type(err).__name__}): I will remind again", file=sys.stderr)


def _shell_messages(data: dict) -> tuple[list[str], str]:
    """The messages after a shell command, and the fingerprint of the lock if the reminder is due."""
    dirty = dirty_files()
    rels = [r for r in dirty or [] if fresh(r)]
    rows = (["git status did not answer: the files after this command are not checked"] if dirty is None
            else lint([r for r in rels if r.endswith(LINT_SUFFIXES)]))
    is_open = UNLOCK.exists()
    stamp = str(UNLOCK.stat().st_mtime_ns) if is_open else ""
    session = str(data.get("session_id") or "")
    note = is_open and not data.get("agent_id") and lock_note_due(session, stamp)
    msg = [LOCK_NOTE] if note else []
    hits = harness_touched(rels)
    if hits and not is_open:
        msg.append("The harness was edited without the human's permission: " + ", ".join(sorted(hits)[:SHOWN_ROWS])
                   + ". If the human did not ask for it, roll it back.")
    if rows:
        msg.append("The linter found NEW problems (the snapshot does not count):\n" + "\n".join(rows[:SHOWN_ROWS]))
    return msg, (stamp if note else "")


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        data = json.load(sys.stdin)
    except ValueError:
        data = None
    if not isinstance(data, dict):
        print("The file check did not run: the hook input is not a JSON object.", file=sys.stderr)
        sys.exit(2)
    ti = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else {}
    if str(data.get("tool_name") or "") in SHELL_TOOLS:
        msg, stamp = _shell_messages(data)
        if not msg:
            sys.exit(0)
        if stamp:
            lock_note_done(str(data.get("session_id") or ""), stamp)
        print("\n\n".join(msg), file=sys.stderr)
        sys.exit(2)
    path = str(ti.get("file_path") or ti.get("notebook_path") or "")
    rows = lint([path]) if path.endswith(LINT_SUFFIXES) else []
    if rows:
        print("The linter found NEW problems in this file (the snapshot does not count):\n" + "\n".join(rows[:SHOWN_ROWS]),
              file=sys.stderr)
        sys.exit(2)
    sys.exit(0)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 - a failure of the check is said out loud, not lost
        print(f"The file check crashed: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(2)
