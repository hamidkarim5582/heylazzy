# HeyLazzy

A Windows-first desktop AI assistant that operates the computer by voice — in Urdu, Roman Urdu
or English. Hold a hotkey, say the task, and the assistant looks at the screen and does it one
step at a time, asking before anything risky.

> Status: **Phase 1, Milestone 1 (scaffolding).** The desktop app connects to the local agent
> and shows "Agent connected". Nothing operates the computer yet.

See [CLAUDE.md](CLAUDE.md) for the plan and safety rules, [docs/PRD.md](docs/PRD.md) for the
product scope and [docs/architecture.md](docs/architecture.md) for how the pieces fit.

## Requirements

- Windows 10/11
- Python 3.11 (`py -3.11 --version`)
- Node.js 22 or newer (`node --version`)
- Git

## Setup (PowerShell)

From the repo root:

```powershell
# 1. Secrets: copy the template and fill in keys (the file is git-ignored)
Copy-Item .env.example .env

# 2. Enable the Git pre-commit hook (blocks .env files and API-key-like strings)
git config core.hooksPath .githooks

# 3. Agent (Python)
cd agent
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
cd ..

# 4. Desktop app (Electron)
cd apps\desktop
npm install
cd ..\..
```

If PowerShell refuses to run `Activate.ps1`, run once:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

## Run

Two terminals:

```powershell
# Terminal 1 — agent
cd agent
.venv\Scripts\Activate.ps1
python -m agent.main
```

```powershell
# Terminal 2 — desktop app
cd apps\desktop
npm run dev
```

The window shows **Agent connected** (green). Stop the agent with `Ctrl+C` and it changes to
**Agent not connected** (red); start it again and it reconnects within a few seconds.

The port comes from `AGENT_PORT` (default 8765). The agent reads it from `.env`; the desktop
app reads it from the environment (`$env:AGENT_PORT = "9000"; npm run dev`). The agent always
listens on 127.0.0.1 only.

## Checks

```powershell
# agent (venv active)
cd agent
pytest
ruff check .
mypy agent

# desktop
cd apps\desktop
npm test
npm run lint
npm run typecheck
npm run format:check
```

## Repo guards

- **Pre-commit hook** (`.githooks/pre-commit` -> `scripts/check_secrets.py`): blocks commits
  that add `.env` files (except `.env.example`) or lines that look like API keys, tokens or
  private keys. Enable it with `git config core.hooksPath .githooks`.
- **Claude Code hooks** (`.claude/settings.json`):
  - after Claude edits a file: `ruff` + `mypy` for Python, `eslint` + `tsc` for TypeScript;
    errors are shown to Claude so it fixes them;
  - before Claude runs a shell command: blocks recursive deletes and commands that name paths
    outside the project folder (the system temp folder is allowed). This is pattern matching —
    a safety net, not a sandbox.
- **Project skills**: `.claude/skills/project-rules` (layout, adding actions and model
  adapters) and `.claude/skills/action-safety` (risky actions, confirmation flow, tests).

## Layout

```
agent/          Python agent (WebSocket server, perception, loop, safety, actions, models)
apps/desktop/   Electron + React app
apps/server/    Phase 2 cloud proxy (empty)
evals/          Eval tasks and runner (M6)
docs/           PRD and architecture
scripts/        Repo tooling (secrets check)
```

## Safety during development

Run real tasks only inside a test VM or a test Windows user account — never on your real files.
