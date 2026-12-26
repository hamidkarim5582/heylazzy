"""Claude Code PreToolUse hook for Bash and PowerShell commands.

Blocks (exit code 2, reason on stderr):
- recursive deletes (rm -r, Remove-Item -Recurse, rmdir /s, rd /s, del /s, git clean -d, ...);
- commands that name a path outside the project folder (absolute paths, ~, home-folder
  variables, or `..` paths that climb out of the project). The system temp folder is allowed.

This is pattern matching, so it is a safety net, not a sandbox. Standard library only.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

RECURSIVE_DELETE = [
    re.compile(r"\brm\s+(?:-\w*\s+)*-\w*[rR]\w*\b"),
    re.compile(r"\brm\s+.*--recursive\b"),
    re.compile(
        r"\b(?:Remove-Item|ri|rm|rmdir|rd|del|erase)\b[^|;&\n]*\s-r(?:e(?:c(?:u(?:r(?:s(?:e)?)?)?)?)?)?\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:rmdir|rd|del|erase)\b[^|;&\n]*\s/s\b", re.IGNORECASE),
    re.compile(r"\bgit\s+clean\b[^|;&\n]*\s-\w*d", re.IGNORECASE),
    re.compile(r"\b(?:shutil\.rmtree|rimraf|Remove-ItemProperty)\b", re.IGNORECASE),
    re.compile(r"\[System\.IO\.Directory\]::Delete", re.IGNORECASE),
]

HOME_REFERENCES = re.compile(
    r"(?:^|[\s\"'=(])~(?:[\\/]|\s|$)|\$HOME\b|\$env:(?:USERPROFILE|HOMEPATH|HOMEDRIVE|APPDATA|"
    r"LOCALAPPDATA|ProgramFiles|SystemRoot|windir)\b|%(?:USERPROFILE|HOMEPATH|APPDATA|"
    r"LOCALAPPDATA|ProgramFiles|SystemRoot|windir)%",
    re.IGNORECASE,
)

WINDOWS_ABSOLUTE = re.compile(r"(?<![\w/])[A-Za-z]:[\\/][^\s\"'|;&<>]*")
UNC_PATH = re.compile(r"(?<![\w])\\\\[^\s\"'|;&<>\\]+\\[^\s\"'|;&<>]*")
POSIX_ABSOLUTE = re.compile(
    r"(?<![\w.:/\\-])/"
    r"(?:[A-Za-z](?=/)|[A-Za-z_][\w.-]*/"
    r"|tmp\b|etc\b|home\b|usr\b|var\b|dev\b|proc\b|mnt\b|root\b|opt\b|bin\b)"
    r"[^\s\"'|;&<>]*"
)
DOTDOT_PATH = re.compile(r"[^\s\"'|;&<>]*\.\.(?:[\\/][^\s\"'|;&<>]*)?")


def _norm(path: str) -> str:
    # realpath expands 8.3 short names (C:\Users\NEWMOO~1) and follows links/junctions.
    return os.path.normcase(os.path.realpath(path))


def _git_bash_to_windows(path: str) -> str:
    match = re.match(r"^/([A-Za-z])(/.*)?$", path)
    if match:
        return f"{match.group(1)}:{match.group(2) or '/'}"
    return path


def _is_inside(path: str, roots: list[str]) -> bool:
    candidate = _norm(path)
    for root in roots:
        if candidate == root or candidate.startswith(root.rstrip("\\/") + os.sep):
            return True
    return False


def _allowed_roots(project_dir: str) -> list[str]:
    roots = [_norm(project_dir)]
    for name in ("TEMP", "TMP"):
        value = os.environ.get(name)
        if value:
            roots.append(_norm(value))
    return roots


def find_recursive_delete(command: str) -> str | None:
    for pattern in RECURSIVE_DELETE:
        match = pattern.search(command)
        if match:
            return match.group(0)
    return None


QUOTED = re.compile(r"\"([^\"]*)\"|'([^']*)'")


def _absolute_paths(text: str) -> list[str]:
    paths = [m.group(0) for p in (WINDOWS_ABSOLUTE, UNC_PATH) for m in p.finditer(text)]
    paths += [_git_bash_to_windows(m.group(0)) for m in POSIX_ABSOLUTE.finditer(text)]
    return paths


def _quoted_absolute_paths(command: str) -> list[str]:
    """Quoted strings that start with an absolute path are taken whole (paths may have spaces)."""
    paths: list[str] = []
    for match in QUOTED.finditer(command):
        text = match.group(1) if match.group(1) is not None else match.group(2)
        if re.match(r"^(?:[A-Za-z]:[\\/]|\\\\|/[A-Za-z]/)", text):
            paths.append(_git_bash_to_windows(text))
        else:
            paths += _absolute_paths(text)
    return paths


def find_outside_path(command: str, project_dir: str, cwd: str) -> str | None:
    roots = _allowed_roots(project_dir)
    home = HOME_REFERENCES.search(command)
    if home:
        return home.group(0).strip()
    unquoted = QUOTED.sub(" ", command)
    for path in _quoted_absolute_paths(command) + _absolute_paths(unquoted):
        if not _is_inside(path, roots):
            return path
    for match in DOTDOT_PATH.finditer(command):
        token = match.group(0)
        if re.search(r"(?:^|[\\/])\.\.(?:[\\/]|$)", token) and not _is_inside(
            str(Path(cwd) / token), roots
        ):
            return token
    return None


def check(command: str, project_dir: str, cwd: str) -> str | None:
    """Return a reason to block the command, or None if it may run."""
    deletion = find_recursive_delete(command)
    if deletion:
        return f"Blocked: recursive delete ({deletion!r}). Ask the user to do this by hand."
    outside = find_outside_path(command, project_dir, cwd)
    if outside:
        return (
            f"Blocked: the command touches a path outside the project ({outside!r}). "
            "Work inside the project folder, or ask the user."
        )
    return None


def main() -> int:
    payload = json.load(sys.stdin)
    command = str(payload.get("tool_input", {}).get("command", ""))
    project_dir = os.environ.get("CLAUDE_PROJECT_DIR") or str(payload.get("cwd", "."))
    cwd = str(payload.get("cwd") or project_dir)
    reason = check(command, project_dir, cwd)
    if reason:
        print(reason, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
