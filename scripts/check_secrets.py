"""Git pre-commit check: blocks committing `.env` files and strings that look like secrets.

Run by `.githooks/pre-commit` (enable once with `git config core.hooksPath .githooks`).
Scans only the lines being added in this commit. Standard library only.
"""

from __future__ import annotations

import re
import subprocess
import sys
from collections.abc import Iterable

ALLOWED_ENV_FILES = {".env.example"}
ENV_FILE = re.compile(r"(?:^|/)\.env(?:\.[^/]+)?$")

SECRET_PATTERNS: dict[str, re.Pattern[str]] = {
    "Anthropic API key": re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}"),
    "Google API key": re.compile(r"AIza[0-9A-Za-z_\-]{35}"),
    "OpenAI-style key": re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{32,}"),
    "AWS access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "GitHub token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b"),
    "Slack token": re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "secret assignment": re.compile(
        r"(?i)\b[\w-]*(?:api[_-]?key|secret|token|password|passwd)[\w-]*\b\s*[:=]\s*"
        r"(?P<quote>['\"]?)(?P<value>[A-Za-z0-9_\-+/=.]{16,})"
    ),
}
ASSIGNMENT = "secret assignment"

# A "secret assignment" whose value is clearly code, not a secret, is not reported:
# - an unquoted attribute path whose parts are plain words: `capture.tree_tokens_estimate`,
#   `this.options.token` (no digits, so JWT-style `xxx.yyy.zzz` values still match);
# - an environment variable *name*: `"HEYLAZZY_DEV_TOKEN"` (capitals and underscores only).
CODE_PATH = re.compile(r"[A-Za-z_]+(?:\.[A-Za-z_]+)+")
ENV_VAR_NAME = re.compile(r"[A-Z]+(?:_[A-Z]+)+")


def _is_code(match: re.Match[str]) -> bool:
    value = match.group("value")
    if ENV_VAR_NAME.fullmatch(value):
        return True
    return not match.group("quote") and bool(CODE_PATH.fullmatch(value))


def _matches(kind: str, pattern: re.Pattern[str], line: str) -> bool:
    if kind != ASSIGNMENT:
        return bool(pattern.search(line))
    return any(not _is_code(m) for m in pattern.finditer(line))


def is_blocked_filename(path: str) -> bool:
    name = path.replace("\\", "/")
    return bool(ENV_FILE.search(name)) and name.rsplit("/", 1)[-1] not in ALLOWED_ENV_FILES


def find_secrets(lines: Iterable[str]) -> list[tuple[int, str]]:
    """Return (line number, kind) for every line that looks like it holds a secret."""
    hits: list[tuple[int, str]] = []
    for number, line in enumerate(lines, start=1):
        for kind, pattern in SECRET_PATTERNS.items():
            if _matches(kind, pattern, line):
                hits.append((number, kind))
                break
    return hits


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], capture_output=True, text=True, encoding="utf-8", check=True
    ).stdout


def _added_lines_by_file() -> dict[str, list[str]]:
    diff = _git("diff", "--cached", "--unified=0", "--no-color", "--diff-filter=ACMR")
    files: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in diff.splitlines():
        if line.startswith("+++ "):
            name = line[4:].removeprefix("b/")
            current = files.setdefault(name, [])
        elif line.startswith("+") and current is not None:
            current.append(line[1:])
    return files


def main() -> int:
    staged = _git("diff", "--cached", "--name-only", "--diff-filter=ACMR").splitlines()
    problems = [
        f"{path}: .env files must never be committed"
        for path in staged
        if is_blocked_filename(path)
    ]
    for path, lines in _added_lines_by_file().items():
        problems += [
            f"{path}: added line {n} looks like a {kind}" for n, kind in find_secrets(lines)
        ]
    if not problems:
        return 0
    print("Commit blocked by scripts/check_secrets.py:", file=sys.stderr)
    for problem in problems:
        print(f"  - {problem}", file=sys.stderr)
    print("Move secrets to .env (git-ignored) and unstage them.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
