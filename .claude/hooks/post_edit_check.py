"""Claude Code PostToolUse hook for Edit and Write.

After a file changes, runs the project's checks for that file type and reports problems
back to Claude (exit code 2, errors on stderr):
- `.py` files: `ruff check <file>`, plus `mypy` (strict, whole package) for files in agent/agent/;
- `.ts` / `.tsx` files in apps/desktop: `eslint <file>` and `tsc --noEmit` on both tsconfigs.

Checks are skipped (with a note) when the tools are not installed yet. Standard library only.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

TIMEOUT_SECONDS = 240


def _run(args: list[str], cwd: Path) -> str | None:
    """Run a check. Returns its output if it failed, else None."""
    try:
        result = subprocess.run(
            args, check=False, cwd=cwd, capture_output=True, text=True, timeout=TIMEOUT_SECONDS
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"{' '.join(args)}: could not run ({exc})"
    if result.returncode == 0:
        return None
    return (result.stdout + result.stderr).strip()


def _python_checks(file: Path, root: Path) -> list[str]:
    agent_dir = root / "agent"
    scripts = agent_dir / ".venv" / "Scripts"
    ruff, python = scripts / "ruff.exe", scripts / "python.exe"
    if not ruff.exists():
        return []
    problems = [_run([str(ruff), "check", str(file)], agent_dir)]
    if (agent_dir / "agent") in file.parents:
        problems.append(_run([str(python), "-m", "mypy"], agent_dir))
    return [p for p in problems if p]


def _typescript_checks(file: Path, root: Path) -> list[str]:
    desktop = root / "apps" / "desktop"
    eslint = desktop / "node_modules" / "eslint" / "bin" / "eslint.js"
    tsc = desktop / "node_modules" / "typescript" / "bin" / "tsc"
    if desktop not in file.parents or not eslint.exists():
        return []
    problems = [_run(["node", str(eslint), str(file)], desktop)]
    for project in ("tsconfig.node.json", "tsconfig.web.json"):
        problems.append(_run(["node", str(tsc), "--noEmit", "-p", project], desktop))
    return [p for p in problems if p]


def main() -> int:
    payload = json.load(sys.stdin)
    file_path = payload.get("tool_input", {}).get("file_path")
    if not file_path:
        return 0
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or ".").resolve()
    file = Path(file_path).resolve()
    if file.suffix == ".py":
        problems = _python_checks(file, root)
    elif file.suffix in {".ts", ".tsx"}:
        problems = _typescript_checks(file, root)
    else:
        return 0
    if problems:
        print(
            f"Checks failed after editing {file.name}:\n\n" + "\n\n".join(problems), file=sys.stderr
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
