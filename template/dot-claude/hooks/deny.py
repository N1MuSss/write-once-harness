#!/usr/bin/env python3
"""PreToolUse: blocks dangerous calls.

Denied:
- destructive shell commands: recursive forced deletion, `find ... -delete`, `git push --force` and `+branch`,
  `git reset --hard`, `git clean -fd`, `git stash drop/clear`, `shred`, `truncate`, SQL `drop table`, `drop database` and
  `truncate table` in the arguments of a database client, an encoded PowerShell command;
- anything that hits someone else's work nearby: rolling back the whole tree or a folder (`git checkout .`, `git switch -f`,
  `git restore src/`), `git stash` without file names, stopping programs by name;
- reading and editing secrets: `.env` and its variants (samples such as `.env.example` are fine), `*.pem`, `*.key`, the keys
  `id_rsa`, `id_ed25519`, `id_ecdsa`, `id_dsa`, the login files of Claude Code and Codex, the folders `secrets/`, `credentials/`, `.ssh/`, `.aws/`, `.gnupg/`; a content
  search from the project root that would read them too (`grep -r` without `--include`, `rg -uu`, `gci | sls`);
- writing to the harness (`.claude/**` and `tools/**` in the project root, except what is inside `.claude/agent-memory/`; any
  `CLAUDE.md`; `..` is resolved first; a download is a write too: `curl -o`, `wget -O`, `-OutFile`) until the human creates
  `.claude/harness-unlock` by hand; while the lock is closed, that file cannot be created either;
- writing to `.claude/live-approvals.toml`, and a command on the whole `.claude` folder that would touch it: always, even with the lock open.
If the input makes no sense or the hook itself crashes, it asks the human: a guard must not let things through silently.

Commands are judged inside wrappers too: `bash -c "..."`, `ssh server '...'`, parentheses, loops, conditions, PowerShell blocks,
`$(...)`, backticks, `find ... -exec`.

Limits: this stops accidents, it is not a sandbox. Reading the text of a command does not catch a deliberate bypass: a command name
or a path in a variable, escaping inside a word (`r\\m`, the PowerShell backtick), backticks and quotes inside double quotes, a command
in the body of a here-doc sent to a shell or a server (the body is cut out as data). A failure to start (no interpreter, timeout) is
covered by `"onFailure": "block"` in `.claude/settings.json`.
"""
import fnmatch
import itertools
import json
import pathlib
import posixpath
import re
import shlex
import sys
import tempfile
import traceback

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
# The terminal of the desktop app is the same shell under another name: without it `rm -rf` would bypass the hook.
SHELL_TOOLS = ("Bash", "PowerShell", "mcp__terminal__run_in_terminal")
WRITE_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
PATH_FIELDS = ("file_path", "notebook_path", "path")
MAX_DEPTH = 3            # how many levels of `bash -c "..."` are opened
SHORT_CLUSTER_MAX = 4    # `-rf` is a set of letters; `-Recurse` is longer, a PowerShell word
HINT = " If this is really needed, ask the human to do it by hand."

# Deleting one file is normal work; the combination is dangerous. Each set means "at least one of", the sets mean "all of them".
FLAG_RULES = {
    "rm": ({"r", "recursive", "recurse"}, {"f", "force", "recurse"}),      # `-Recurse` means Remove-Item under the name `rm`
    "remove-item": ({"recurse", "r"},),
    "rmdir": ({"s", "recurse", "r"},),
    "rd": ({"s", "recurse", "r"},),
    "del": ({"s", "recurse", "r"},),
}
GIT_FLAG_RULES = {
    "push": ({"f", "force"},),
    "reset": ({"hard"},),
    "clean": ({"f", "force"}, {"d"}),
    "checkout": ({"f", "force"},),
    "switch": ({"f", "force", "discard-changes"},),
}
GIT_OPTS_WITH_VALUE = {"-c", "--git-dir", "--work-tree", "--namespace"}
GIT_WRITE_SUBCOMMANDS = {"checkout", "restore", "apply", "rm", "mv", "clean", "stash", "revert", "reset",
                         "switch", "clone", "worktree"}
EVERYTHING = {".", "./", "*", ":/"}
ALIASES = {"ri": "remove-item", "erase": "del", "ni": "new-item", "cpi": "copy-item", "mi": "move-item",
           "sc": "set-content", "ac": "add-content", "gc": "get-content", "sls": "select-string", "gci": "get-childitem", "ren": "rename-item", "rni": "rename-item",
           "clc": "clear-content", "sl": "cd", "chdir": "cd", "pushd": "cd", "set-location": "cd"}
_MESSAGE_FLAG = re.compile(r"-[a-z]*m|--message")
PREFIX_WRAPPERS = {"sudo", "env", "nice", "nohup", "timeout", "time", "command", "xargs", "exec"}
SHELL_WRAPPERS = {"bash", "sh", "zsh", "dash", "ksh", "cmd", "powershell", "pwsh", "eval"}
REMOTE_SHELLS = {"ssh", "$ssh"}      # `$ssh`: the program path is in a variable
# an option whose value is the next word, alone or in a cluster (`-tp 22`); case matters: `-C` is a flag, `-c` takes a value
_SSH_VALUE_OPTION = re.compile(r"-[46AaCfGgKkMNnqsTtVvXxYy]*[BbcDEeFIiJLlmOoPpQRSWw]")
INTERPRETERS = {"python", "python3", "py", "node", "perl", "ruby"}
MUTATING = {"tee", "rm", "mv", "cp", "touch", "install", "truncate", "dd", "ln", "chmod", "mkdir", "md",
            "set-content", "out-file", "add-content", "new-item", "copy-item", "move-item", "remove-item",
            "del", "rmdir", "rd", "copy", "move", "xcopy", "robocopy", "unlink", "rename", "rename-item",
            "clear-content", "tee-object", "export-csv", "expand-archive", "compress-archive", "fsutil"}
# these write too, but read just as often (`scp tools/x server:`): only their destination, the last word, is judged; for `patch` every word
OTHER_WRITERS = {"patch", "rsync", "scp", "sftp"}
COPIERS = {"cp", "copy", "copy-item", "xcopy", "robocopy"}      # they only read their first place
READ_LIKE = {"cat", "type", "more", "less", "head", "tail", "get-content", "grep", "rg", "egrep", "fgrep",
             "findstr", "select-string", "awk", "sed", "cp", "copy", "xcopy", "tar", "zip", "base64", "xxd",
             "od", "strings", "scp", "curl"}
DB_CLIENTS = {"psql", "mysql", "mariadb", "sqlite3", "sqlcmd", "mongo", "mongosh", "duckdb", "clickhouse-client"}
# grep-like: the first positional word is the pattern, not a file (`grep -rn .env docs/` searches for text).
GREP_LIKE = {"grep", "egrep", "fgrep", "rg", "findstr", "select-string"}
# The option model of grep and rg. Case matters (grep: `-C 3` is context, `-c` is a count; rg: `-E` is the encoding, `-e` is the
# pattern), so words are read in their original case. An option value is neither a pattern nor a file; file options read a
# file; grep's long options may be cut to an unambiguous prefix (`--reg=` is `--regexp=`), rg's may not.
GREP_SHORT_VALUE = {"grep": set("ABCmdD"), "rg": set("ABCmgtTEjMdr")}
GREP_LONG = {
    "grep": {
        "value": {"after-context", "before-context", "context", "max-count", "label", "include", "exclude",
                  "exclude-dir", "color", "colour", "binary-files", "devices", "directories", "group-separator"},
        "pattern": {"regexp"},
        "file": {"file", "exclude-from"},
        "flag": {"extended-regexp", "fixed-strings", "basic-regexp", "perl-regexp", "ignore-case", "no-ignore-case",
                 "word-regexp", "line-regexp", "null-data", "no-messages", "invert-match", "version", "help",
                 "byte-offset", "line-number", "line-buffered", "with-filename", "no-filename", "only-matching",
                 "quiet", "silent", "binary", "text", "recursive", "dereference-recursive", "files-without-match",
                 "files-with-matches", "count", "initial-tab", "null", "no-group-separator"},
    },
    "rg": {
        "value": {"after-context", "before-context", "context", "max-count", "glob", "iglob", "type", "type-not",
                  "type-add", "type-clear", "encoding", "threads", "max-columns", "max-depth", "max-filesize",
                  "color", "colors", "context-separator", "field-context-separator", "field-match-separator",
                  "path-separator", "sort", "sortr", "pre", "pre-glob", "replace", "dfa-size-limit",
                  "regex-size-limit", "engine", "hostname-bin", "hyperlink-format"},
        "pattern": {"regexp"},
        "file": {"file", "ignore-file"},
        "flag": set(),
    },
}
BLOCKED_NAMES = {"shred", "truncate"}
# Writing through .NET (`[IO.File]::WriteAllText(...)`): it has no command word.
_DOTNET_WRITE = re.compile(r"(?:(?:file|directory)\]::(?!read|exists|get|enumerate|openread|opentext)\w+|streamwriter\]::new)\(([^)]*)")
_SQL = re.compile(r"\b(?:drop\s+(?:table|database)|truncate\s+table)\b")

# Downloaders write files: the target is the value of the output flag, the last position (certutil, bitsadmin) or the name from
# the URL (`curl -O`, plain `wget`). The URL itself is not a target: `curl -O https://x/tools/y` writes `./y`.
# The command arrives in lower case, so `curl -O` and `curl -o file` are told apart by the neighbour: a URL after the flag
# means it was `-O`. Limits: a target inside a config file (`curl -K`, `wget -i`) and a name sent by the server (`curl -J`).
DOWNLOAD_VALUE_FLAGS = {
    "curl": {"outfile", "o", "output", "output-dir", "c", "cookie-jar", "dump-header", "trace", "trace-ascii", "stderr"},
    "wget": {"outfile", "o", "output-document", "p", "directory-prefix", "output-file", "a", "append-output",
             "save-cookies"},
    "invoke-webrequest": {"outfile"},
    "iwr": {"outfile"},
    "invoke-restmethod": {"outfile"},
    "irm": {"outfile"},
    "start-bitstransfer": {"destination"},
}
DOWNLOAD_DIR_FLAGS = {"output-dir", "p", "directory-prefix"}
DOWNLOAD_REMOTE_FLAGS = {"remote-name", "remote-name-all"}
LAST_POSITIONAL_WRITERS = {"certutil", "bitsadmin"}
_URL = re.compile(r"^[a-z][a-z0-9+.-]*://")

# entries in these lists are in lower case: a path is lowercased before the comparison
SECRET_SUFFIXES = (".pem", ".key")
SECRET_NAMES = {"id_rsa", "id_ed25519", "id_ecdsa", "id_dsa", ".credentials.json"}      # the last one is the Claude Code login
SECRET_PATHS = (".codex/auth.json",)      # the name alone is ordinary, the folder makes it a secret
SECRET_DIRS = {"secrets", "credentials", ".ssh", ".aws", ".gnupg"}
_DOTENV = re.compile(r"(?:^|/)\.env(?:rc|(?:\.[a-z0-9_-]+)*)(?:/.*)?$")
_DOTENV_SAMPLE = re.compile(r"\.env\.(?:example|sample|template|dist)$")
SECRET_PROBES = (".env", ".env.local", ".env.production", ".envrc", "id_rsa", "id_ed25519")

# The harness. Inside the project: `.claude/` and `tools/` in the root (a new file is protected at once, with no list) and any
# `CLAUDE.md`. Outside (the home `~/.claude` is the working state of Claude Code): only the rule files.
HARNESS_TAILS_REPO = (".claude/", "tools/", "claude.md")
HARNESS_TAILS_ANYWHERE = (".claude/hooks/", ".claude/settings.json", ".claude/settings.local.json",
                          ".claude/agents/", ".claude/skills/", ".claude/rules/", "claude.md", ".claude/harness-unlock")
HARNESS_EXEMPT = ".claude/agent-memory/"      # subagents write their memory here as part of their job
UNLOCK_TAIL = ".claude/harness-unlock"         # created only by the human, by hand
PROTECTED_NAME = "live-approvals.toml"         # nobody ever edits `.claude/live-approvals.toml`

_BACKSLASH = re.compile(r"\\(?![\"'\\])")      # a backslash that is not before a quote is a Windows path separator
_QUOTED = re.compile(r"\"[^\"]*\"|'[^']*'")
_HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
_REDIRECT = re.compile(r"(?:\d|&|\*)?>>?&?\s*([^\s;&|<>]+)")
# `2>&1` names no file, but its `&` used to split the command: `git push 2>&1 --force` got through.
_FD_REDIRECT = re.compile(r"\d?>&\d(?!\S)")
# `\;` of find ends `-exec`, not the command.
_FIND_DELETE = re.compile(r"\bfind\b(?:/;|[^;&|\n])*\s-delete\b")
# Boundaries of commands that `shlex` does not know: brackets, blocks, backticks and `find ... -exec`. Quotes, `${x}`,
# `{a,b}` and `{}` stay words; the last kind is the end of a command.
_SPANS = re.compile(r"""\\.|'[^']*'|"(?:\\.|[^"\\])*"|\{[^{}\s]*\}|(?<=\s)-(?:exec|ok)(?:dir)?(?=\s)|[(){}`]|\x01\d+\x01|;|\n|&&|\|\|""", re.DOTALL)
_TAKEN_OUT = re.compile(r"\x01(\d+)\x01")
_SIGNS = re.compile(r"\\.|[\"']|\$?\(|\)", re.DOTALL)
_QUOTED_SPAN = re.compile(r"""\\.|'[^']*'|"(?:\\.|[^"\\])*\"""", re.DOTALL)
_SHELL_KEYWORDS = {"if", "then", "else", "elif", "while", "until", "do", "!"}      # the command itself comes next
_NULL_TARGETS = {"&1", "&2", "/dev/null", "nul", "$null"}
_ROOT_LOW = str(ROOT).lower().replace("\\", "/").rstrip("/")
_ROOT_FORMS = tuple({_ROOT_LOW, "/" + _ROOT_LOW[0] + _ROOT_LOW[2:], "/mnt/" + _ROOT_LOW[0] + _ROOT_LOW[2:]}
                    if _ROOT_LOW[1:2] == ":" else {_ROOT_LOW})
_HOME = re.compile(r"^(?:~|\$home|\$\{home\}|\$env:userprofile|%userprofile%)(?:/|$)")
_ABSOLUTE = re.compile(r"^(?:[a-z]:/|/)")


def _norm(path: str) -> str:
    """Lower case, forward slashes, `.` and `..` resolved: `.claude/agent-memory/../settings.json` is the settings file."""
    low = path.strip().strip("\"'").lower().replace("\\", "/")
    return posixpath.normpath(low) if low else ""


def _unlocked() -> bool:
    return (ROOT / UNLOCK_TAIL).exists()


def _repo_rel(path: str) -> str | None:
    """The path relative to the project root; `None` means outside the project. A relative path starts at the root (the hook
    runs from there); going up with `../`, the home folder and a foreign absolute path are outside."""
    low = _norm(path)
    if _HOME.match(low) or low == ".." or low.startswith("../"):
        return None
    if not _ABSOLUTE.match(low):
        return low
    for form in _ROOT_FORMS:
        if low.startswith(form + "/"):
            return low[len(form) + 1:]
    return None


def _secret(path: str) -> bool:
    low = _norm(path).rstrip("/")
    if not low:
        return False
    if _DOTENV.search(low) and not _DOTENV_SAMPLE.search(low):
        return True
    base = low.rsplit("/", 1)[-1]
    return (base.endswith(SECRET_SUFFIXES) or low.endswith(SECRET_PATHS) or base in SECRET_NAMES
            or any(s in SECRET_DIRS for s in low.split("/")))


def _glob_hits_secret(pattern: str) -> bool:
    """The mask reaches a secret file; one rule for commands and for search (Grep, Glob). Hidden files count: both the app's
    search and PowerShell find them. Fewer than two letters in the mask (`*`, `*.*`, `i*`, `.*`) is ordinary work: there the
    secrets are hidden from search by `permissions.deny` in settings.json."""
    base = _norm(pattern).rsplit("/", 1)[-1].rstrip(")`").replace("[^", "[!")
    head = re.split(r"[*?\[]", base, maxsplit=1)[0]
    if head == base:
        return False
    if head.startswith(".env.") and not _DOTENV_SAMPLE.search(head) or len(head) > 2 and any(p.startswith(head) for p in SECRET_PROBES):
        return True
    letters = re.sub(r"\[[^\]]*\]|[*?]", "", base)
    if len(letters) < 2:
        return False
    # `*.p?m`, `*.k*` mean a key by its extension; `config.*` has no letters after the dot.
    kinds = () if letters.endswith(".") else tuple(suffix.lstrip(".") for suffix in SECRET_SUFFIXES)
    return (any(fnmatch.fnmatchcase(probe, base) for probe in SECRET_PROBES)
            or any(fnmatch.fnmatchcase(kind, base.rpartition(".")[2]) for kind in kinds))


def _expand_braces(text: str) -> list[str]:
    """`*.{pem,key}` becomes `*.pem`, `*.key`; inner braces first, as ripgrep does."""
    found = re.search(r"\{([^{}]*)\}", text)
    if not found:
        return [text]
    return [whole for part in found[1].split(",")
            for whole in _expand_braces(text[:found.start()] + part + text[found.end():])]


def _search_mask_hits_secret(raw: str) -> bool:
    """A Grep or Glob mask reaches a secret. The app splits it at spaces and commas outside braces, and `!mask` excludes
    files."""
    return any(not mask.startswith("!") and (_secret(mask) or _glob_hits_secret(mask))
               for text in _expand_braces(raw) for mask in re.split(r"[\s,]+", text))


def _harness(path: str) -> bool:
    """The path belongs to the harness. Folders count from the project root (`src/tools/` is not `tools/`), files by a segment
    border (`docs/myclaude.md` is not `CLAUDE.md`). Only what is inside `.claude/agent-memory/` is exempt."""
    rel = _repo_rel(path)
    if rel is not None:
        if (rel + "/").startswith(HARNESS_EXEMPT) and rel != HARNESS_EXEMPT.rstrip("/"):
            return False
        for tail in HARNESS_TAILS_REPO:
            if (rel + "/").startswith(tail) if tail.endswith("/") else (rel == tail or rel.endswith("/" + tail)):
                return True
        return False
    low = "/" + _norm(path).lstrip("/")
    for tail in HARNESS_TAILS_ANYWHERE:
        if ("/" + tail) in low + "/" if tail.endswith("/") else low.endswith("/" + tail):
            return True
    return False


def _protected(path: str) -> bool:
    """By name, not by full path: after `cd .claude` only the name is left in the command."""
    return _norm(path).rsplit("/", 1)[-1] == PROTECTED_NAME


def _holds_protected(path: str) -> bool:
    """The project's whole `.claude` folder or a mask over its files: the command would touch the flags file without naming it."""
    folder, _, mask = (_repo_rel(path) or "").partition("/")
    return folder == ".claude" and (not mask or fnmatch.fnmatchcase(PROTECTED_NAME, mask))


def _tokens(text: str, keep_case: bool = False) -> list[str]:
    """The words of a command (lower case unless `keep_case`); the separators `;`, `&`, `|` and a line break are words of
    their own. An unclosed quote raises `ValueError` (the human decides)."""
    # `grep "|" file`: an operator in quotes is a pattern, not a pipe
    text = _QUOTED_SPAN.sub(lambda m: "'_'" if not m[0].strip("'\";&|") else m[0], text)
    lex = shlex.shlex(_BACKSLASH.sub("/", text.replace("\n", " ; ")), posix=True, punctuation_chars=";&|")
    lex.whitespace_split = True
    lex.commenters = ""
    return [tok if keep_case else tok.lower() for tok in lex]


def _segments(tokens: list[str]) -> list[list[str]]:
    out, cur = [], []
    for tok in tokens:
        if tok and set(tok) <= set(";&|"):
            if cur:
                out.append(cur)
            cur = []
        else:
            if cur and cur[0] in _SHELL_KEYWORDS:
                cur = []
            cur.append(tok)
    if cur:
        out.append(cur)
    return out


def _substitutions(text: str) -> list[tuple[int, int]]:
    """Start and end of every outer `$(...)`. It has quotes and brackets of its own: `"$(sed 's/(x)//' "$f")"`; inside
    single quotes there is none."""
    spans: list[tuple[int, int]] = []
    unclosed: list[str] = []
    level = start = 0
    for found in _SIGNS.finditer(text):
        sign, last = found[0], unclosed[-1] if unclosed else ""
        if last == "'":
            if sign[-1] == "'":
                unclosed.pop()
        elif sign == last == '"':
            unclosed.pop()
        elif sign == ")":
            if last in ("(", "$("):
                level -= unclosed.pop() == "$("
                if last == "$(" and not level:
                    spans.append((start, found.end()))
        elif sign in ("$(", '"') or sign in ("(", "'") and last != '"':
            start = found.start() if sign == "$(" and not level else start
            level += sign == "$("
            unclosed.append(sign)
    return spans


def _opened(text: str, depth: int = 0) -> str:
    """The same command where brackets, blocks, substitutions and `-exec` became boundaries: `(rm ...)`, `if (...) { Remove-Item ... }`.
    Text in quotes is data, except `$(...)`: the shell will run it, so it is written right after its own command, before
    the next `cd`."""
    spans = _substitutions(text)
    taken = [text[start + 2:end - 1] for start, end in spans]
    for n, (start, end) in reversed(list(enumerate(spans))):
        text = f"{text[:start]}\x01{n}\x01{text[end:]}"
    waiting: list[str] = []

    def swap(found: re.Match[str]) -> str:
        span = found[0]
        waiting.extend(taken[int(n)] for n in _TAKEN_OUT.findall(span) if int(n) < len(taken))
        if span in (";", "\n", "&&", "||"):
            return flush() + span
        if span[0] == "-":
            return f"{span} ; "
        return " $ ; " if span == "`" else " ; " if span in "(){}" else _TAKEN_OUT.sub("$(" if span[0] == '"' else "$", span)      # `$` is a place to search: `grep -r X `ls``

    def flush() -> str:
        inner = [_opened(part, depth + 1) if depth < MAX_DEPTH else part for part in waiting]
        waiting.clear()
        return "".join(f" ; {part}" for part in inner)

    return _SPANS.sub(swap, text) + flush()


def _after_pipe(tokens: list[str]) -> list[bool]:
    """For each part from `_segments`: did it come through `|` from the previous one."""
    out, piped, fresh = [], False, True
    for tok in tokens:
        if tok and set(tok) <= set(";&|"):
            piped, fresh = tok in ("|", "|&"), True
        elif fresh:
            out.append(piped)
            fresh = False
    return out


def _name(token: str) -> str:
    base = token.rsplit("/", 1)[-1].removesuffix(".exe")
    return ALIASES.get(base, base)


def _flags(args: list[str]) -> set[str]:
    out: set[str] = set()
    for tok in args:
        if tok == "--":
            break
        if tok.startswith("--") and len(tok) > 2:
            out.add(tok[2:].split("=", 1)[0])
        elif tok.startswith("-") and len(tok) > 1:
            word = tok[1:].split(":", 1)[0]
            out.add("recurse" if len(word) > 1 and "recurse".startswith(word) else word)      # PowerShell: the name of a switch may be shortened
            if len(word) <= SHORT_CLUSTER_MAX and word.isalpha():
                out.update(word)
        elif tok.startswith("/") and len(tok) == 2:
            out.add(tok[1])
    return out


def _git_sub(args: list[str]) -> tuple[str, list[str]]:
    j = 0
    while j < len(args):
        tok = args[j]
        if tok in GIT_OPTS_WITH_VALUE:
            j += 2
        elif tok.startswith("-"):
            j += 1
        else:
            return tok, args[j + 1:]
    return "", []


def _prefix_starts(segment: list[str]) -> list[int]:
    """`sudo rm -rf x`, `env A=1 rm ...`, `timeout 5 rm ...`, `xargs rm -rf`: where a command may start behind the wrapper. The word
    after an option may be its value (`sudo -u bob rm ...`), so both readings are judged."""
    starts = []
    for j in range(1, len(segment)):
        if not (segment[j].startswith("-") or re.match(r"\w+=", segment[j]) or re.fullmatch(r"\d+[smhd]?", segment[j])):
            starts.append(j)
            if not segment[j - 1].startswith("-") or _name(segment[j]) in PREFIX_WRAPPERS:      # a nested wrapper is opened by the next pass
                break
    return starts


def _inner(name: str, args: list[str]) -> list[str]:
    """Texts of the commands inside `bash -lc "..."`, `cmd /c ...`, `powershell -Command ...` (that word is optional), `eval ...`."""
    if name == "eval":
        return [" ".join(args)]
    whole_line = name in ("cmd", "powershell", "pwsh")
    for j, tok in enumerate(args):
        if tok in ("-c", "/c", "//c", "/k", "-command", "-commandwithargs") or not whole_line and re.fullmatch(r"-[a-z]*c", tok):
            return [" ".join(args[j + 1:])] if whole_line else args[j + 1:j + 2]
    if name in ("powershell", "pwsh") and not {"-file", "-f"} & set(args):
        return [" ".join(args[j - 1:]) for j in _prefix_starts([name, *args])]
    return []


def _remote_command(args: list[str]) -> str:
    """The command that `ssh` runs on another computer: everything after the address and the options (they may come before or
    after the address). `args` are in their original case."""
    def after_options(j: int) -> int:
        while j < len(args) and args[j].startswith("-"):
            j += 2 if _SSH_VALUE_OPTION.fullmatch(args[j]) else 1
        return j
    return " ".join(args[after_options(after_options(0) + 1):])


def _resolve_long(option: str, family: str) -> str:
    """The name of a long option: exact, or an unambiguous prefix (grep only); unknown or ambiguous stays as it is (then the
    option counts as a flag without a value: the mistake becomes a false refusal, not a miss)."""
    spec = GREP_LONG[family]
    names = spec["value"] | spec["pattern"] | spec["file"] | spec["flag"]
    if option in names or family != "grep":
        return option
    matches = [n for n in names if n.startswith(option)]
    return matches[0] if len(matches) == 1 else option


def _grep_short(token: str, args: list[str], j: int, short_value: set[str], files: list[str]) -> tuple[int, bool]:
    """A cluster of short options in its original case (`-neKEY`, `-A3`, `-f.env`, `-e=KEY`): (index of the option's last
    word, is the pattern given). The value is the rest of the word or the next word."""
    for k in range(1, len(token)):
        letter, rest = token[k], token[k + 1:]
        if letter in ("e", "f"):
            value = rest.removeprefix("=")
            if not rest:
                j += 1
                value = args[j] if j < len(args) else ""
            if letter == "f":
                files.append(value.lower())
            return j, True
        if letter in short_value:
            if not rest:
                j += 1
            files.append((rest or (args[j] if j < len(args) else "")).lower())   # `-g .env`: the value may be a path
            return j, False
    return j, False


def _simple_grep_files(args: list[str]) -> list[str]:
    """findstr and Select-String: the pattern is the first positional word unless `-Pattern` is given; `-Path` is a file."""
    files, positional, pattern_given, take = [], [], any(re.match(r"-patt\w*:|[-/][a-z]{0,6}[cg]:", tok) for tok in args), ""
    for tok in args:
        if take:
            if take == "file":
                files.append(tok)
            take = ""
        elif tok in ("-pattern", "-patter", "-patte", "-patt"):
            pattern_given, take = True, "pattern"
        elif re.fullmatch(r"-path|-lit\w*|-lp|-pspath", tok):
            take = "file"
        elif not tok.startswith("-") and not re.match(r"/[a-z]{0,6}[cg]:", tok) and not (tok.startswith("/") and len(tok) <= 3):
            positional.append(tok)
    return files + (positional if pattern_given else positional[1:])


def _grep_files(name: str, args: list[str], cased: list[str]) -> list[str]:
    """The words a grep-like command may read as files. The pattern (`-e X`, the first positional word) is not a path; files
    with patterns and exclusions (`-f X`, `--exclude-from X`, `--ignore-file X`) are paths; an option value (`-A 3`,
    `-g '*.md'`) is not a pattern but may be a path (`rg KEY -g .env` reads secrets); after `--` every word is
    positional."""
    if name in ("findstr", "select-string"):
        return _simple_grep_files(args)
    family = "rg" if name == "rg" else "grep"
    spec, short_value = GREP_LONG[family], GREP_SHORT_VALUE[family]
    files, positional, pattern_given, operands = [], [], False, False
    j = 0
    while j < len(args):
        token, low = cased[j], args[j]
        if operands or not token.startswith("-") or token == "-":
            positional.append(low)
        elif token == "--":
            operands = True
        elif token.startswith("--"):
            raw, eq, value = low[2:].partition("=")
            option = _resolve_long(raw, family)
            if option in spec["value"] | spec["pattern"] | spec["file"] and not eq:
                j += 1
                value = args[j] if j < len(args) else ""
            if option in spec["pattern"]:
                pattern_given = True
            elif option in spec["file"]:
                files.append(value)
                pattern_given = pattern_given or option == "file"
            elif option in spec["value"]:
                files.append(value)            # `--glob .env`: the option value may be a path
        else:
            j, given = _grep_short(token, args, j, short_value, files)
            pattern_given = pattern_given or given
        j += 1
    return files + (positional if pattern_given else positional[1:])


def _strip_heredocs(text: str) -> str:
    """The body of a here-doc is data, not a command: it is cut out first (otherwise `.env` or an apostrophe in the text of a
    file gives a false refusal). The line with `<<` and the write target stays."""
    out, delim = [], None
    for line in text.split("\n"):
        if delim is not None:
            if line.strip() == delim:
                delim = None
            continue
        out.append(line)
        m = _HEREDOC.search(line)
        if m:
            delim = m.group(2)
    return "\n".join(out)


def _path_words(args: list[str]) -> list[str]:
    """Words that may be paths: the words themselves and the values after `=` (`--file=.env`, `F=.env`)."""
    out = []
    for tok in args:
        if tok.startswith("-") and "=" not in tok:
            continue
        out.extend(part for part in tok.split("=") if part)
    return out


def _download_flag(token: str, flags: set[str], curl: bool) -> tuple[str, str]:
    """(flag, value in the same word) for a downloader's output flag; ("", "") if it is not one.
    curl allows clusters: `-sSLo file`, `-OJ` (same as `-O -J`, the name from the URL), `-ofile`. wget has no clusters
    (`-np` is not `-p`), only a joined value: `-P.claude`, `-Ofile`."""
    if token.startswith("--"):
        flag, _, value = token[2:].partition("=")
        return (flag, value) if flag in flags | DOWNLOAD_REMOTE_FLAGS else ("", "")
    body = token[1:]
    if body in flags:                          # -o, -p, PowerShell -outfile
        return body, ""
    at = body.find("o")
    if curl and at >= 0 and (at == 0 or body[:at].isalpha()):
        rest = body[at + 1:]
        if not rest:
            return "o", ""                     # -o file, -sslo file
        if len(rest) == 1 and rest.isalpha():
            return "remote-name", ""           # -oj: it was -OJ
        return "o", rest                       # -ofile
    if not curl and len(body) > 1 and body[0] in flags and not body.isalpha():
        return body[0], body[1:]
    return "", ""


def _download_targets(name: str, args: list[str]) -> list[str]:
    """Where the downloader in this command writes: targets only, not URLs."""
    if name in LAST_POSITIONAL_WRITERS:
        positional = [a for a in args if not a.startswith(("-", "/"))]
        return positional[-1:] if len(positional) >= 2 else []
    flags = DOWNLOAD_VALUE_FLAGS.get(name)
    if flags is None:
        return []
    targets, url, out_dir = [], "", ""
    remote = name == "wget"                    # wget without -O writes a file named after the URL
    j = 0
    while j < len(args):
        token = args[j]
        is_flag = token.startswith("-") and len(token) > 1
        flag, value = _download_flag(token, flags, name == "curl") if is_flag else ("", "")
        if flag in DOWNLOAD_REMOTE_FLAGS:
            remote = True
        elif flag:
            from_next = not value
            if from_next and j + 1 < len(args):
                j += 1
                value = args[j]
            if name == "curl" and flag == "o" and (_URL.match(value) or (from_next and value.startswith("-"))):
                remote = True                  # it was -O: a URL or another flag follows
                if _URL.match(value):
                    url = url or value
                else:
                    j -= 1                     # the neighbour flag will be read on its own (step back only over a word we took)
            elif flag in DOWNLOAD_DIR_FLAGS:
                out_dir = value
            elif value and value != "-":
                targets.append(value)
                if name == "wget" and flag in ("o", "output-document"):
                    remote = False             # an explicit name: nothing is written under the URL's name
        elif not url and _URL.match(token):
            url = token
        j += 1
    if remote and url:
        path = url.split("://", 1)[1].split("?", 1)[0].split("#", 1)[0]
        base = path.rsplit("/", 1)[-1] if "/" in path else ""
        if not base and name == "wget":
            base = "index.html"                # wget writes index.html when the URL has no path
        if base:
            targets.append((out_dir.rstrip("/") + "/" if out_dir else "") + base)
    return targets


def _writes(name: str, sub: str, args: list[str]) -> bool:
    in_place = name == "sed" and any(re.match(r"-[a-z]*i|--in", tok) for tok in args)
    return name in MUTATING | OTHER_WRITERS or in_place or (name == "git" and sub in GIT_WRITE_SUBCOMMANDS)


def _check_segment(segment: list[str], depth: int, unlocked: bool, cased: list[str] | None = None,
                   cwd: str = "") -> str:
    """The reason to refuse, or an empty string. `cased` holds the same words in their original case (for the options of grep
    and rg), `cwd` is where the command went with `cd`."""
    cased = segment if cased is None else cased
    while segment and re.match(r"^[a-z_][a-z0-9_]*=", segment[0]):
        if _secret(segment[0].split("=", 1)[1]):
            return "assigning a path to secrets"
        segment, cased = segment[1:], cased[1:]
    if not segment:
        return ""
    name, args = _name(segment[0]), segment[1:]
    if name in PREFIX_WRAPPERS:
        reasons = (_check_segment(segment[j:], depth, unlocked, cased[j:], cwd) for j in _prefix_starts(segment))
        return next(filter(None, reasons), "")
    if name in SHELL_WRAPPERS:
        own = itertools.takewhile(lambda word: word not in ("-file", "-f", "-command", "-c") and not word.endswith(".ps1"), args)      # after that come the arguments of the script
        if name in ("powershell", "pwsh") and any(a[:1] in ("-", "/") and a[1:] and ("encodedcommand".startswith(a[1:]) or a[1:] == "ec")
                                                  for a in own):
            return "an encoded PowerShell command: it cannot be read"
        for inner in _inner(name, args) if depth < MAX_DEPTH else ():
            reason = _check_text(inner, depth + 1, unlocked, cwd)
            if reason:
                return reason
    if name in REMOTE_SHELLS and depth < MAX_DEPTH:
        # the lock and the project root belong to this computer, so a server command gets its own, unknown folder
        reason = _check_text(_remote_command(cased[1:]), depth + 1, unlocked=True, cwd="$remote")
        if reason:
            return reason
    flags = _flags(args)
    rule = FLAG_RULES.get(name)
    if rule and all(flags & group for group in rule):
        return f"`{name}` with recursive deletion ({' + '.join('/'.join(sorted(g)) for g in rule)})"
    if name in BLOCKED_NAMES:
        return f"`{name}` destroys data for good"
    if name in DB_CLIENTS and _SQL.search(" ".join(args)):
        return "dropping a table or a database through a database client"
    sub, sub_args = _git_sub(args) if name == "git" else ("", [])
    if name == "git":
        options = args[:len(args) - len(sub_args) - 1]
        reason = _check_git(sub, sub_args) or _takes_a_folder(options, sub, sub_args, cwd)
        if reason:
            return reason
    words = _grep_files(name, args, cased[1:]) if name in GREP_LIKE else _path_words(args)
    for word in words:
        if _secret(word) or (name in READ_LIKE and _glob_hits_secret(word)):
            return "a path to secrets (`.env`, keys, `secrets/`); samples such as `.env.example` are fine"
    downloads = _download_targets(name, args)
    for target in downloads + [_after_cd(cwd, target) for target in downloads]:
        if _secret(target):
            return "a download into a secrets file"
        if _protected(target):
            return "`.claude/live-approvals.toml` is never edited"
        if not unlocked and _harness(target):
            return _lock_reason(target)
    if _writes(name, sub, args):
        source = next((word for word in args if not word.startswith("-")), "") if name in COPIERS else ""
        words = words[-1:] if name in OTHER_WRITERS - {"patch"} else words
        for word in words + [_after_cd(cwd, word) for word in words]:
            if _protected(word):
                return "`.claude/live-approvals.toml` is never edited"
            if not unlocked and _harness(word):
                return _lock_reason(word)
            if _holds_protected(word) and word not in (source, _after_cd(cwd, source)):
                return "a command on the whole `.claude` folder would touch `live-approvals.toml` too, and that is never edited: name the files"
    return ""


def _check_git(sub: str, args: list[str]) -> str:
    flags = _flags(args)
    rule = GIT_FLAG_RULES.get(sub)
    if rule and all(flags & group for group in rule):
        return f"`git {sub}` with {'/'.join(sorted(set().union(*rule) & flags))} cannot be undone"
    if sub == "push" and any(a.startswith("+") for a in args):
        return "`git push` with `+branch` is a forced overwrite"
    restores_index_only = sub == "restore" and "staged" in flags and not ({"worktree", "w"} & flags)
    if sub in ("checkout", "restore") and any(a in EVERYTHING for a in args) and not restores_index_only:
        return f"`git {sub}` over the whole tree: uncommitted work would be lost"
    if sub == "stash" and args and args[0] in ("drop", "clear"):
        return "`git stash drop/clear`: the stashed work would be lost"
    return ""


def _takes_a_folder(options: list[str], sub: str, words: list[str], cwd: str) -> str:
    """Rolling back a folder and `git stash` without file names: parallel sessions share the tree; the first erases a
    neighbour's uncommitted work, the second hides it. Named files and your own copy (`cd <copy>`, `git -C <copy>`) are fine."""
    for flag, value in itertools.pairwise(options):
        if flag == "-c" and "=" not in value:       # `-C <folder>`: the case is already lost here
            cwd = _norm(_after_cd(cwd, value))
    if cwd.startswith("$") or _repo_rel((cwd or ".") + "/x") is None:
        return ""

    def folder(word: str) -> bool:
        rel = _repo_rel(_after_cd(cwd, word))
        return word.endswith("/") or "*" in word or rel is not None and (ROOT / rel).is_dir()

    words = words[:next((i for i, word in enumerate(words) if ">" in word), len(words))]    # what follows is a redirect
    if sub == "stash" and (not words or words[0].startswith("-") or words[0] in ("push", "save")):
        named = [w for before, w in itertools.pairwise(words) if not w.startswith("-") and not _MESSAGE_FLAG.fullmatch(before)]
        named = words[words.index("--") + 1:] if "--" in words else named if words[:1] == ["push"] else []
        if not named or any(map(folder, named)):
            return ("`git stash` without file names would hide other people's work too; `git stash push -- <files>` is fine, and for the "
                    "whole previous code use `git worktree add <folder> HEAD`")
    unstages = "--staged" in words and "--worktree" not in words
    if sub in ("checkout", "restore") and not unstages and "-b" not in words and any(folder(w) for w in words if not w.startswith("-")):
        return f"`git {sub}` of a folder would also erase someone else's uncommitted work: name the files"
    return ""


def _kills_by_name(segments: list[list[str]]) -> str:
    """Stopping by name also kills what is not yours: a neighbour session, its tests, the human's browser. By number is fine;
    `$_.ProcessId` comes from a filter on the command line (`Get-CimInstance`), so it is your own process."""
    segments = [[word.strip("(){}") for word in segment if word.strip("(){}")] or [""] for segment in segments]
    segments += [segment[j:] for segment in segments if _name(segment[0]) in PREFIX_WRAPPERS for j in _prefix_starts(segment)]
    listed = any(_name(word) in ("get-process", "gps") and "-id" not in segment[i:] for segment in segments for i, word in enumerate(segment))
    for segment in segments:
        start = int(_name(segment[0]) in ("foreach-object", "%"))
        lead, words = (_name(segment[start]), segment[start + 1:]) if start < len(segment) else ("", [])
        flags = {word.lstrip("/-").split(":")[0] for word in words if word.startswith(("/", "-"))}
        numbered = any(word.isdigit() or word.endswith(".processid") for word in words)
        if (lead in ("pkill", "killall") or lead == "taskkill" and flags & {"im", "fi"}
                or lead in ("stop-process", "spps", "kill") and (flags & {"name", "processname"} or listed and not numbered)):
            return f"`{lead}` by program name would also stop what is not yours: stop it by process id"
    return ""


def _lock_reason(path: str) -> str:
    if ("/" + _norm(path).lstrip("/")).endswith("/" + UNLOCK_TAIL):
        return "only the human creates the unlock file `.claude/harness-unlock`"
    return (f"a harness edit (`{path}`) while the lock is closed: `.claude/**`, `tools/**` and `CLAUDE.md` change "
            "only after the human says yes, and the human opens the lock with the file `.claude/harness-unlock`")


def _after_cd(cwd: str, word: str) -> str:
    """A word of the command with the `cd` before it: `cd tools; rm gate.sh` means `tools/gate.sh`. Both readings are checked:
    the hook does not know where `cd $PROJ` leads, so following `cd` can only add refusals."""
    low = _norm(word)
    return word if not cwd or _HOME.match(low) or _ABSOLUTE.match(low) else f"{cwd}/{low}"


# A search from the project root names no secret file but prints its lines. Tried on a dummy file on 2026-12-24: `grep -r` reads hidden
# and git-ignored files, ripgrep only with both switches off, PowerShell with `*` and in `gci | sls`; `git grep` does not (except the two flags below).
_GREP_DEEP = re.compile(r"-[^\WABCDdefm]*[rR]")      # `r` before the first option that takes a value: `-rn`, `-niR`, but not `-er`
_GIT_LOOSE = {"--no-index", "--no-exclude-standard"}
_MASK_OPTIONS = {"--include", "--glob", "--iglob", "-g", "-include", "-filter"}
_SKIP_OPTIONS = {"--exclude", "--exclude-dir", "--exclude-from", "-f", "-exclude", "-context"}      # the value is not a location
_NAMES_ONLY = re.compile(r"--files|--type(?:=.*)?|-t\w*")       # `rg --files` prints names only, `-t py` means a secret file is of another type
# Commands that take the search output as plain text; an unknown command may take it as file names (`ls -a | grep <name> | xargs cat`).
_GREP_FAMILY = {"grep", "egrep", "fgrep", "rg"}
_TAKES_TEXT = {"cat", "head", "tail", "wc", "sort", "uniq", "cut", "tr", "sed", "awk", "nl", "column", "less"} | _GREP_FAMILY
_PS_LISTERS = {"get-childitem", "ls", "dir"}
_PS_READERS = {"select-string", "get-content"}
_PS_SWITCHES = {"-path", "-literalpath", "-recurse", "-force", "-file", "-directory"}     # the word after them is a folder, after the others it is a value
_PS_EVERYTHING = re.compile(r"(?:^|/)\*(?:\.\*)?$")


def _reads_hidden_and_ignored(name: str, exact: list[str]) -> bool:
    if name in ("grep", "egrep", "fgrep"):
        return any(_GREP_DEEP.match(w) or w.startswith("--") and _resolve_long(w[2:], "grep").endswith("recursive") for w in exact)
    if name == "git":
        return "grep" in exact and bool(_GIT_LOOSE & set(exact))
    letters = "".join(w[1:] for w in exact if re.fullmatch(r"-[A-Za-z.]+", w))
    loose = letters.count("u") + exact.count("--unrestricted")
    hidden = loose > 1 or "." in letters or "--hidden" in exact
    return name == "rg" and not any(map(_NAMES_ONLY.fullmatch, exact)) and hidden and (loose > 0 or any(w.startswith("--no-ignore") for w in exact))


def _values_of(options: set[str], words: list[str]) -> list[str]:
    pairs = [(*word.partition("="), after) for word, after in zip(words, [*words[1:], ""])]
    return [(value if eq else after).lower() for option, eq, value, after in pairs if option in options]


def _output_feeds_names(tokens: list[str]) -> bool:
    """The search output may become file names: an unknown command, a substitution, a PowerShell parenthesis or a file takes it."""
    pairs = list(itertools.pairwise(["", *tokens]))
    argument = any(b.startswith("(") and a and not set(a) <= set(";&|") for a, b in pairs)
    takers = {_name(b) for a, b in pairs if a in ("|", "|&")}
    saved = any(target not in _NULL_TARGETS for target in _REDIRECT.findall(" ".join(tokens)))
    return bool(argument or takers - _TAKES_TEXT or saved or any(re.search(r"\$\(|`|^=$|\$\S*=|^--files", token) for token in tokens))


def _masked_away(given: list[str]) -> bool:
    """The search is limited by name masks (`--include=*.py`) and none of them reaches a secret file."""
    masks = [mask.rsplit("/", 1)[-1] for text in given for whole in _expand_braces(text)
             for mask in re.split(r"[\s,]+", whole) if mask and not mask.startswith("!")]
    return bool(masks) and not any(_secret(mask) or fnmatch.fnmatchcase(probe, mask) for mask in masks for probe in SECRET_PROBES)


def _over_root(path: str) -> bool:
    """The project root or a folder above it; a relative path starts at the root."""
    low = _norm(path) or "."
    if not _ABSOLUTE.match(low):
        return set(low) <= {".", "/"}
    return any(f"{form}/".startswith(low.rstrip("/") + "/") for form in _ROOT_FORMS)


def _reads_from_root(segment: list[str], cased: list[str], cwd: str, listed: bool, fed: bool = False) -> str:
    """The name of the command if this part reads (or, in PowerShell, lists) everything from the project root: the root is named, or no
    other place is named and the command runs there. `listed`: a list of files from the root came earlier in the command, `fed`: `xargs` supplies the places."""
    if _name(segment[0]) in PREFIX_WRAPPERS:
        fed = fed or _name(segment[0]) == "xargs"
        return next(filter(None, (_reads_from_root(segment[j:], cased[j:], cwd, listed, fed) for j in _prefix_starts(segment))), "")
    name, args, exact = _name(segment[0]), segment[1:], cased[1:]
    spelled = exact if name in _GREP_FAMILY else args      # `-F` is a flag, `-f` is a file; PowerShell ignores case
    given = _values_of(_MASK_OPTIONS, spelled)
    if name not in GREP_LIKE | _PS_LISTERS | _PS_READERS | {"git"} or _masked_away(given):
        return ""
    skipped = {after for word, after in itertools.pairwise(args) if re.fullmatch(r"[\d&*]?>>?&?", word)} | {*given, *_values_of(_SKIP_OPTIONS, spelled)}
    named = _grep_files(name, args, exact) if name in GREP_LIKE else _path_words(args)
    words = [word for word in named if word not in skipped and ">" not in word]
    # `xargs` supplies the place; for a PowerShell listing it is the folder name, even if that folder is already gone
    folder = any(word in words and re.match(r"[^\d.$]", word) and (before[:1] != "-" or before in _PS_SWITCHES)
                 for before, word in itertools.pairwise(["", *args]))
    words += ["$place"] * (fed or name in _PS_LISTERS and folder)
    words = [cwd or "." if word == "$pwd" else word for word in words]
    targets = [_norm(_after_cd(cwd, word)) for word in words]
    if name in _PS_READERS and any(_over_root(_PS_EVERYTHING.sub("", t) or ".") for t in targets if _PS_EVERYTHING.search(t)):
        return name
    options = exact[:exact.index("--")] if "--" in exact else exact
    if not (_reads_hidden_and_ignored(name, options) or name in _PS_LISTERS or listed and name in _PS_READERS):
        return ""

    def is_place(word: str, path: str) -> bool:     # the `3` of `-A 3` is not a place
        rel = _repo_rel(path)
        return bool(re.search(r"[/*$~,]|\w\.\w+$", word)) or rel is not None and (ROOT / rel).exists()

    return name if any(map(_over_root, targets)) or _over_root(cwd) and not any(map(is_place, words, targets)) else ""


def _check_text(text: str, depth: int, unlocked: bool, cwd: str = "") -> str:
    """The reason to refuse this command text, or an empty string. An unclosed quote raises `ValueError`. `cwd` is the start folder
    (the app's terminal names it). The second look, with parentheses opened, can only add a refusal."""
    text = _FD_REDIRECT.sub(" ", _strip_heredocs(text))
    return _check_view(text, depth, unlocked, cwd) or _check_view(_opened(text), depth, unlocked, cwd)


def _check_view(text: str, depth: int, unlocked: bool, cwd: str) -> str:
    reason = _kills_by_name(_segments(_tokens(text)))
    if reason:
        return reason
    segments = _segments(_tokens(text))
    searched = [word.rstrip(")`}") for segment in segments if _name(segment[0]) in GREP_LIKE for word in segment[1:]]
    # PowerShell search and findstr are read roughly: the pattern is harmless only while this is the first and only command
    loose = [word for segment in segments[1:] if _name(segment[0]) in GREP_LIKE - _GREP_FAMILY for word in segment[1:]]
    if any(map(_secret, loose)) or (depth or _output_feeds_names(_tokens(text))) and any(map(_secret, searched)):
        return "the search names a secret file, and its output may be used as file names"
    listed = False
    after_pipe = iter(_after_pipe(_tokens(text)))
    for segment, cased in zip(_segments(_tokens(text)), _segments(_tokens(text, keep_case=True))):
        reason = _check_segment(segment, depth, unlocked, cased, cwd)
        if reason:
            return reason
        listed = next(after_pipe) and listed          # the list of files lives only inside its own pipeline
        if _name(segment[0]) == "out-string" or _name(segment[0]) in ("select", "select-object") and any(w[:1].isalpha() for w in segment[1:]):
            listed = False                            # names come next, not files
        if reader := _reads_from_root(segment, cased, cwd, listed):
            if reader not in _PS_LISTERS:
                return ("a search from the project root also reads the file with the keys: use `git grep WORD` (new files: `git grep --untracked`) "
                        "or name folders or a mask: `grep -rn WORD src docs`, `--include='*.py'`")
            listed = "-name" not in segment
        if _name(segment[0]) == "cd" and len(segment) > 1:
            cwd = _norm(_after_cd(cwd, segment[-1]))
    low = _BACKSLASH.sub("/", text.lower())
    bare = _QUOTED.sub('""', low)
    if _FIND_DELETE.search(bare):
        return "`find ... -delete` deletes everything the mask finds"
    targets = [t for t in _REDIRECT.findall(bare) if t not in _NULL_TARGETS]
    targets += [word.strip(" '\"") for words in _DOTNET_WRITE.findall(low) for word in words.split(",")]
    for target in targets + [_after_cd(cwd, t) for t in targets]:
        if _secret(target):
            return "a redirect into a secrets file"
        if _protected(target):
            return "`.claude/live-approvals.toml` is never edited"
        if not unlocked and _harness(target):
            return _lock_reason(target)
    # A path inside interpreter code (`python -c "open('...','w')"`) is not a word of the command: for the two special files a mention
    # next to a sign of writing is enough.
    writes_somehow = bool(targets) or any(
        _name(t) in MUTATING | INTERPRETERS | OTHER_WRITERS for t in _tokens(text))
    if writes_somehow and "live-approvals.toml" in low:
        return "`.claude/live-approvals.toml` is never edited"
    if writes_somehow and not unlocked and "harness-unlock" in low:
        return "only the human creates the unlock file `.claude/harness-unlock`"
    return ""


def check_call(data: dict) -> tuple[str, str] | None:
    """The decision for a call: `None` lets it through, otherwise (`deny`/`ask`, reason)."""
    tool = str(data.get("tool_name") or "")
    ti = data.get("tool_input")
    if not isinstance(ti, dict):
        return ("ask", "The guard could not read the call: `tool_input` is not an object. Decide yourself.")
    unlocked = _unlocked()
    if tool in SHELL_TOOLS:
        command = str(ti.get("command") or "")
        # A line break inside a command: `git push \` with `--force` on the next line. An extra look that can only refuse.
        joined = re.sub(r"(?<!\\)\\\r?\n" if tool == "Bash" else r"`\r?\n", "", command)
        try:
            cwd = _norm(str(ti.get("cwd") or ""))
            reason = _check_text(command, 0, unlocked, cwd) or _check_text(joined, 0, unlocked, cwd)
        except ValueError:
            return ("ask", "The guard could not read the command (an unclosed quote?): decide yourself.")
        return ("deny", f"Blocked by a harness rule: {reason}.{HINT}") if reason else None
    paths = [str(ti.get(field) or "") for field in PATH_FIELDS if ti.get(field)]
    patterns = [str(ti.get(field) or "") for field in ("pattern", "glob")
                if ti.get(field) and (tool == "Glob" or field == "glob")]
    if any(map(_secret, paths)) or any(map(_search_mask_hits_secret, patterns)):
        return ("deny", "A secrets file: reading and editing are not allowed (samples such as `.env.example` are fine)." + HINT)
    if tool in WRITE_TOOLS:
        for path in paths:
            if _protected(path):
                return ("deny", "`.claude/live-approvals.toml` is never edited." + HINT)
            if not unlocked and _harness(path):
                return ("deny", f"Blocked by a harness rule: {_lock_reason(path)}.")
    return None


def _decide(decision: str, reason: str) -> None:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision,
                                             "permissionDecisionReason": reason}}, ensure_ascii=False))


def _crash_reason(exc: Exception) -> str:
    """A reason without the command text or the exception: the traceback is in a file, its path is in the reason. The emergency
    branch does not crash itself: its failure would exit with code 1, and the question would not reach the human."""
    try:
        log = pathlib.Path(tempfile.gettempdir()) / "claude_deny_last_crash.log"
        log.write_text(traceback.format_exc(), encoding="utf-8")
        where = f" Traceback: {log}."
    except Exception as err:  # noqa: BLE001 - any trouble with writing is only a note in the reason
        where = f" The traceback could not be saved ({type(err).__name__})."
    return f"The guard crashed ({type(exc).__name__}): decide yourself.{where}"


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        data = json.load(sys.stdin)
    except ValueError as exc:
        _decide("ask", f"The guard could not read its input ({type(exc).__name__}): decide yourself.")
        return
    if not isinstance(data, dict):
        _decide("ask", "The guard got something that is not a dictionary: decide yourself.")
        return
    try:
        verdict = check_call(data)
    except Exception as exc:  # noqa: BLE001 - a guard failure is a question to the human, not a silent pass
        verdict = ("ask", _crash_reason(exc))
    if verdict is not None:
        _decide(*verdict)


if __name__ == "__main__":
    main()
