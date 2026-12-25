#!/usr/bin/env python3
"""The snapshot of ruff findings, `.claude/ruff-baseline.txt`. This module alone owns its format.

Used by `gate.py` (the whole project) and `check_file.py` (touched files). Findings from the snapshot do not count: in a project
with a history ruff reports legitimate findings nobody has looked at yet from day one, and without a snapshot the hooks would be
red after every edit. No snapshot means zero findings are allowed (a new project).

A snapshot line: `<path with />\t<rule code>\t<message>\t<how many times>`. The key has no line number: it shifts with any
edit above.

By hand:
    python .claude/hooks/_ruff_snapshot.py           # compare with the snapshot, write nothing
    python .claude/hooks/_ruff_snapshot.py --write   # rewrite the snapshot; only while the lock is open

Rewrite it when there are fewer findings (the gate tells you) or when installing into a project with a history. New findings are
fixed in the code: `--write` would record them too.
Exit codes: 0 matched or written; 1 differs; 2 failure (no ruff, unreadable output);
3 `--write` while the lock is closed, nothing written.
"""
import pathlib
import re
import subprocess
import sys
import tempfile
from collections import Counter

SNAPSHOT_REL = ".claude/ruff-baseline.txt"
UNLOCK_REL = ".claude/harness-unlock"
RUFF_TIMEOUT_S = 120
SHOWN_ROWS = 40
# `path:line:column: CODE message`; a notebook has `cell N:` before the line, it is not part of the key.
LINE = re.compile(r"^(?P<path>.+?):(?:cell \d+:)?(?P<line>\d+):(?P<col>\d+):\s+(?P<code>\S+)\s+(?P<msg>.*)$")

EXIT_OK, EXIT_DRIFT, EXIT_BROKEN, EXIT_LOCKED = 0, 1, 2, 3


class RuffMissing(Exception):
    """ruff is not installed in this interpreter: the environment is broken, the check cannot run."""


class SnapshotError(Exception):
    """ruff crashed, its output could not be read, or the snapshot is damaged."""


def norm_path(raw: str, root: pathlib.Path) -> str:
    path = raw.strip().replace("\\", "/")
    prefix = str(root).replace("\\", "/").rstrip("/") + "/"
    if path.lower().startswith(prefix.lower()):
        path = path[len(prefix):]
    return path.removeprefix("./")


def parse(out: str, root: pathlib.Path) -> Counter:
    found: Counter = Counter()
    for raw in out.splitlines():
        m = LINE.match(raw.strip())
        if m:
            found[(norm_path(m["path"], root), m["code"], m["msg"].strip())] += 1
    return found


def run_ruff(root: pathlib.Path, targets: str | list[str] = ".", timeout: int = RUFF_TIMEOUT_S) -> Counter:
    """ruff findings for the targets (one run). No ruff: `RuffMissing`; a failure or unreadable output:
    `SnapshotError`."""
    paths = [targets] if isinstance(targets, str) else list(targets)
    # output goes to a file, not a pipe: the reason is in `run` of gate.py
    with tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace") as said:
        try:
            code = subprocess.run([sys.executable, "-m", "ruff", "check", *paths, "--output-format", "concise"],
                                  cwd=root, stdout=said, stderr=subprocess.STDOUT, timeout=timeout, check=False).returncode
        except subprocess.TimeoutExpired:
            raise SnapshotError(f"ruff did not finish within {timeout} s") from None
        said.seek(0)
        out = said.read().strip()
    if re.search(r"No module named ['\"]?ruff", out):
        raise RuffMissing("ruff is not installed in the interpreter of the hooks")
    if code not in (0, 1):
        raise SnapshotError(f"ruff exited with code {code}:\n{out[:1500]}")
    found = parse(out, root)
    if code == 1 and not found:
        raise SnapshotError(f"ruff reported findings, but its output could not be read:\n{out[:1500]}")
    return found


def read_snapshot(root: pathlib.Path) -> Counter:
    """The snapshot as a counter; no file means empty. A broken line raises `SnapshotError`: losing it silently would turn all
    its findings into "new" ones or drop them from the count."""
    known: Counter = Counter()
    snap = root / SNAPSHOT_REL
    if not snap.is_file():
        return known
    for lineno, row in enumerate(snap.read_text(encoding="utf-8").splitlines(), 1):
        if not row.strip():
            continue
        parts = row.split("\t")
        if len(parts) != 4 or not parts[3].isdigit():
            raise SnapshotError(f"the snapshot {SNAPSHOT_REL} is damaged: line {lineno}")
        known[(parts[0], parts[1], parts[2])] += int(parts[3])
    return known


def compare(found: Counter, known: Counter, only_paths: set[str] | None = None) -> tuple[list[str], list[str]]:
    """(new, gone): rows for the kinds of findings that became more or fewer than in the snapshot.
    `only_paths`: compare only the findings of these files (the quick check after an edit)."""
    new_rows, gone_rows = [], []
    for key in sorted(set(found) | set(known)):
        if only_paths is not None and key[0] not in only_paths:
            continue
        now, was = found.get(key, 0), known.get(key, 0)
        path, code, msg = key
        if now > was:
            extra = f" ({now - was} more than in the snapshot)" if was else ""
            new_rows.append(f"{path}: {code} {msg}{extra}")
        elif now < was:
            gone_rows.append(f"{path}: {code} was {was}, now {now}")
    return new_rows, gone_rows


def write_snapshot(root: pathlib.Path, found: Counter) -> pathlib.Path:
    snap = root / SNAPSHOT_REL
    rows = [f"{p}\t{code}\t{msg}\t{n}" for (p, code, msg), n in sorted(found.items())]
    snap.parent.mkdir(parents=True, exist_ok=True)
    with open(snap, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(rows) + ("\n" if rows else ""))
    return snap


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    root = pathlib.Path(__file__).resolve().parent.parent.parent
    try:
        found = run_ruff(root)
        if "--write" in argv:
            if not (root / UNLOCK_REL).exists():
                print(f"snapshot not written: the harness lock is closed (no {UNLOCK_REL}; the human creates it)",
                      file=sys.stderr)
                return EXIT_LOCKED
            snap = write_snapshot(root, found)
            print(f"snapshot written: {snap} ({sum(found.values())} findings, {len(found)} kinds)")
            return EXIT_OK
        new_rows, gone_rows = compare(found, read_snapshot(root))
    except (RuffMissing, SnapshotError) as exc:
        print(str(exc), file=sys.stderr)
        return EXIT_BROKEN
    for row in (new_rows + gone_rows)[:SHOWN_ROWS]:
        print(row)
    return EXIT_DRIFT if new_rows or gone_rows else EXIT_OK


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
