#!/usr/bin/env python3
"""Stop: the full run of the project. While it is red, Claude cannot end the turn.

The steps in order, stopping at the first red one:
1. ruff: findings beyond the snapshot `.claude/ruff-baseline.txt`; fewer findings than the snapshot is red too: the snapshot is
   rewritten on purpose (`python .claude/hooks/_ruff_snapshot.py --write`, with the lock open).
2. Importing the main module, if `IMPORT_CODE` is set.
3. Every `tools/audit_*.py` found by the mask: no list is hard-coded, a new audit joins the gate by itself.
4. pytest with its own time limit: it grows with the project, the other steps do not.

The refusal is JSON `{"decision": "block", "reason": ...}` on stdout with exit code 0. Refusing with exit code 2 and stderr is not
reliable: if the text contains "No such file" or "can't open" (a tool's error line, a failed test), Claude Code takes it for a
non-blocking error and the turn ends on red. A failure of the hook itself is the same refusal: exit code 1 of a Stop hook does not
block the turn. The full output of the run goes to a file in the temp folder, the path is in the refusal.
Safety valve: on the third red in a row the model is ordered to tell the human about it, and the next end of the turn is let go
without a run, so that an error it cannot fix does not burn the limits. Letting go silently is not an option: `systemMessage` is seen
only by the human. The count lives inside one turn: without `stop_hook_active` the turn is new and earlier refusals do not carry over.
Missing ruff, or missing pytest when there are tests, is red: that is a broken environment, not "nothing to check".
"""
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time
from typing import NoReturn

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
HOOKS = pathlib.Path(__file__).resolve().parent

# Adjust to the project:
IMPORT_CODE = ""           # for example "import myapp": an import without side effects; empty means no such step
PYTEST_PARTS = ()          # a big suite in parts: ("-n", "8", "--dist", "worksteal") and pytest-xdist in the project's dependencies
AUDITS_REQUIRED = False    # True once the first tools/audit_*.py exists: from then on missing audits are a refusal

# The budget: the sum of the step limits is at most HOOK_BUDGET_S, and the `timeout` of the Stop hook in settings.json is larger:
# a hook killed by its timeout gives no decision, and the gate silently lets the turn go.
HOOK_BUDGET_S = 600
PYTEST_TIMEOUT_S = 300
STEP_TIMEOUT_S = 120
MIN_STEP_TIMEOUT_S = 30
MAX_ATTEMPTS = 3
SHOWN_ROWS = 40
TAIL_CHARS = 3000
RUN_LOG: list[str] = []


def _session_hash(session_id: str) -> str:
    return hashlib.sha1(session_id.encode("utf-8", "replace")).hexdigest()[:16]


def counter_path(session_id: str) -> str:
    return os.path.join(tempfile.gettempdir(), f"claude_gate_{_session_hash(session_id)}")


def log_path(session_id: str) -> str:
    return os.path.join(tempfile.gettempdir(), f"claude_gate_last_{_session_hash(session_id)}.log")


def read_attempts(path: str) -> int:
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read().strip()
    except OSError:
        return 0
    return int(text) if text.isdigit() else 0


def drop(path: str) -> None:
    try:
        os.remove(path)
    except FileNotFoundError:
        return
    except OSError as exc:
        RUN_LOG.append(f"the refusal counter was not deleted: {type(exc).__name__}: {exc}\n")


def run(args: list[str], timeout: int) -> tuple[int, str]:
    """Output goes to a file, not a pipe: a child program of a check keeps the pipe open even after the check itself is stopped,
    and `subprocess.run` would wait for it instead of the limit."""
    started = time.monotonic()
    with (tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as said,
          tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as erred):
        try:
            code = subprocess.run([sys.executable, *args], cwd=ROOT, stdout=said, stderr=erred, timeout=timeout, check=False).returncode
            said.seek(0)
            erred.seek(0)
            out = (said.read() + erred.read()).strip()
        except subprocess.TimeoutExpired:
            code, out = 124, f"timed out after {timeout} s"
    RUN_LOG.append(f"$ python {' '.join(args)}\nexit code {code}, {time.monotonic() - started:.1f} s\n{out}\n")
    return code, out


def check_ruff(timeout: int) -> str:
    sys.path.insert(0, str(HOOKS))
    import _ruff_snapshot as snap
    try:
        found = snap.run_ruff(ROOT, ".", timeout)
        known = snap.read_snapshot(ROOT)
    except snap.RuffMissing:
        return "ruff is not installed in the interpreter of the hooks: install it (`python -m pip install ruff`)."
    except snap.SnapshotError as exc:
        return str(exc)
    new_rows, gone_rows = snap.compare(found, known)
    RUN_LOG.append("ruff, beyond the snapshot and missing from it:\n" + "\n".join(new_rows + gone_rows) + "\n")      # the refusal shows the first lines
    if new_rows:
        return "New ruff findings (the snapshot does not count):\n" + "\n".join(new_rows[:SHOWN_ROWS])
    if gone_rows:
        return ("Fewer ruff findings than in the snapshot: something was fixed but the snapshot was not updated. Rewrite it with the "
                "lock open: python .claude/hooks/_ruff_snapshot.py --write\n" + "\n".join(gone_rows[:SHOWN_ROWS]))
    return ""


def check_import(timeout: int) -> str:
    code, out = run(["-c", IMPORT_CODE], timeout)
    return f"$ python -c {IMPORT_CODE!r}\n{out[:TAIL_CHARS]}" if code != 0 else ""


def check_script(rel: str, timeout: int) -> str:
    if not (ROOT / rel).is_file():
        return f"$ python {rel}\nno such script: the check did not run"
    code, out = run([rel], timeout)
    return f"$ python {rel}\n{out[-TAIL_CHARS:]}" if code != 0 else ""


def _has_tests() -> bool:
    tests = ROOT / "tests"
    return tests.is_dir() and any(tests.rglob("test_*.py"))


def _pytest_digest(out: str) -> str:
    lines = out.splitlines()
    failed = [ln for ln in lines if ln.startswith(("FAILED ", "ERROR "))]
    total = next((ln for ln in reversed(lines) if re.search(r"\d+ (?:passed|failed|errors?)\b", ln)), "")
    if not failed and not total:
        return out[-TAIL_CHARS:]
    return "\n".join(failed[:SHOWN_ROWS] + ([total] if total else []))


def check_pytest(timeout: int) -> str:
    has_tests = _has_tests()
    code, out = run(["-m", "pytest", "-q", *PYTEST_PARTS], timeout)
    if re.search(r"No module named ['\"]?pytest", out):
        return "pytest is not installed but there are tests: install it (`python -m pip install pytest`)." \
            if has_tests else ""
    if code == 5:
        # No tests collected: normal in a new project, but if `tests/` has some it is an alarm (the path settings are
        # broken), and keeping silent about it is wrong.
        return "$ pytest -q\nno tests collected (exit code 5), although tests/ has some" if has_tests else ""
    if code == 0 and "node down:" in out:       # a suite process died after the last test: xdist returns code 0
        return f"$ pytest -q\na suite process crashed although the tests are green\n{out[-TAIL_CHARS:]}"
    if code != 0:
        return f"$ pytest -q\n{_pytest_digest(out)}"
    return ""


def _steps() -> list[tuple[str, object, int]]:
    steps: list[tuple[str, object, int]] = [("ruff", check_ruff, 0)]
    if IMPORT_CODE:
        steps.append(("import", check_import, 0))
    audits = sorted((ROOT / "tools").glob("audit_*.py"))
    if not audits and AUDITS_REQUIRED:
        steps.append(("audits", lambda _t: "found no tools/audit_*.py: the check did not run", 0))
    for audit in audits:
        rel = f"tools/{audit.name}"
        steps.append((audit.stem, lambda t, rel=rel: check_script(rel, t), 0))
    others = max(1, len(steps))
    step_limit = min(STEP_TIMEOUT_S, (HOOK_BUDGET_S - PYTEST_TIMEOUT_S) // others)
    if step_limit < MIN_STEP_TIMEOUT_S:
        # The limits must not be stretched beyond the budget: a hook killed by its timeout silently lets the turn go. Red with a hint.
        why = (f"{others} steps before the tests do not fit the budget: they have {HOOK_BUDGET_S - PYTEST_TIMEOUT_S} s, "
               f"less than {MIN_STEP_TIMEOUT_S} s per step. Raise HOOK_BUDGET_S in gate.py, the gate.py limit "
               "in REQUIRED_HOOKS (settings_guard.py) and the Stop hook's timeout in settings.json: budget < limit <= timeout.")
        return [("budget", lambda _t: why, 0)]
    steps = [(name, fn, step_limit) for name, fn, _ in steps]
    steps.append(("pytest", check_pytest, PYTEST_TIMEOUT_S))
    return steps


def _block(reason: str) -> NoReturn:
    print(json.dumps({"decision": "block", "reason": reason}, ensure_ascii=True))
    sys.exit(0)


def _write_log(target: str, failures: list[str]) -> str:
    verdict = "red: " + failures[0].splitlines()[0] if failures else "green"
    try:
        with open(target, "w", encoding="utf-8", errors="replace") as fh:
            fh.write(f"Stop hook, {time.strftime('%Y-%m-%d %H:%M:%S')}, result: {verdict}\n\n" + "\n".join(RUN_LOG))
    except OSError as exc:
        return f"The full output of the run was not written ({target}): {type(exc).__name__}"
    return f"Full output of the run: {target}"


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        data = json.load(sys.stdin)
    except ValueError:
        data = {}
    data = data if isinstance(data, dict) else {}
    session = str(data.get("session_id") or "unknown")
    counter = counter_path(session)
    if not data.get("stop_hook_active"):
        drop(counter)       # a new turn starts the count again; otherwise the old file would let the turn go after a crash of the gate itself
    refused = read_attempts(counter)
    if refused >= MAX_ATTEMPTS:
        # The model already got the last refusal and the order to report: the turn is let go without a new run.
        drop(counter)
        print(json.dumps({"systemMessage": f"The gate refused {MAX_ATTEMPTS} times in a row: the turn was let go to save "
                                           "your limits; edits made after that refusal are not checked. The next turn "
                                           "will be checked again."}, ensure_ascii=False))
        sys.exit(0)
    failures = []
    for name, fn, limit in _steps():
        text = fn(limit)
        if text:
            failures.append(f"[{name}]\n{text}")
            break
    log_note = _write_log(log_path(session), failures)
    if not failures:
        drop(counter)
        sys.exit(0)
    with open(counter, "w", encoding="utf-8") as fh:
        fh.write(str(refused + 1))
    if refused + 1 >= MAX_ATTEMPTS:
        order = (f"The check is red, refusal {MAX_ATTEMPTS} in a row: stop fixing in this turn. In the first line of your answer "
                 "tell the human that the check is red, which one and why, and end the turn; it will end without a new run:")
    else:
        order = "The project does not pass its checks. The task does not count as done.\nFix this, then finish:"
    _block(order + "\n\n" + "\n\n".join(failures) + "\n\n" + log_note)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 - a crash of the gate blocks the turn instead of silently removing the protection
        _block(f"The gate itself crashed: {type(exc).__name__}: {exc}. Check by hand.")
