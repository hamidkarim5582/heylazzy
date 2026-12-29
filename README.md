# HeyLazzy

A Windows-first desktop AI assistant that operates the computer by voice — in Urdu, Roman Urdu
or English. Hold a hotkey, say the task, and the assistant looks at the screen and does it one
step at a time, asking before anything risky.

> Status: **Phase 1, Milestone 2 (perception) is complete; Milestone 3 (actions) is next.**
> The desktop app starts the local agent, connects with a per-session token, and has a
> **Capture screen** debug view that shows the screenshot and the UI Automation tree the
> model will see (the focused window, Chrome/Edge web pages included, noise filtered, within
> the 1.5 s time limit). Nothing operates the computer yet. Measurements:
> [docs/architecture.md](docs/architecture.md#perception-measurements).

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

One terminal — the app starts the agent itself:

```powershell
cd apps\desktop
npm run dev
```

The app generates a fresh random session token, starts `agent\.venv\Scripts\python.exe -m
agent.main --token-stdin`, and hands it the token on stdin (never on the command line or in a
file). The agent's log appears in the same terminal. The window shows **Agent connected**
(green). When you close the app, the agent stops too.

Any other program that connects to the agent without the token is refused. If you see
**Agent refused the connection** (purple), the token or protocol version did not match —
usually an old agent still running on the port. Close it and restart the app.

### Perception debug view

Click **Capture screen** (captures right away — that is the HeyLazzy window itself) or
**Capture in 3 s** (then click the window you want). The view shows the downscaled screenshot
next to the UI tree text exactly as the model will get it, with the time each took, the
element count, the estimated tokens and the scale factor. Nothing is saved to disk.

### Manual agent (debugging only)

To run the agent by hand (for example under a debugger), give both sides the same dev token
in their terminals. Never put it in `.env` or any file. It is ignored by a packaged app.

```powershell
# make a token once and copy it
agent\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
```

```powershell
# Terminal 1 — agent
cd agent
.venv\Scripts\Activate.ps1
$env:HEYLAZZY_DEV_TOKEN = "<the token>"
python -m agent.main
```

```powershell
# Terminal 2 — desktop app (connects instead of launching an agent)
cd apps\desktop
$env:HEYLAZZY_DEV_TOKEN = "<the same token>"
npm run dev
```

In manual mode, stopping the agent with `Ctrl+C` turns the window red; starting it again
reconnects within a few seconds. Without a token the agent refuses to start.

### Settings

| `.env` key | Default | Meaning |
|---|---|---|
| `AGENT_PORT` | 8765 | Local WebSocket port (always on 127.0.0.1). The app passes it to the agent it starts; for the app itself set it in the terminal (`$env:AGENT_PORT = "9000"`). |
| `SCREENSHOT_MAX_SIDE` | 1280 | Longest side of the screenshot after downscaling |
| `UI_TREE_TIMEOUT_MS` | 1500 | Time limit for reading the UI tree |
| `BROWSER_PAGE_ACCESSIBILITY` | true | When the focused window is Chrome or Edge, ask it to expose the web page to the UI tree (it keeps doing so until the browser closes). `false`: page content comes from the screenshot only |
| `UI_TREE_INCLUDE_OTHER_WINDOWS` | false | `false`: the tree lists only the focused window's elements plus one title line per other open window. `true`: other windows' elements are listed too |

### Measuring perception

```powershell
cd agent
.venv\Scripts\Activate.ps1
python -m agent.perception.measure --label notepad --delay 5 --runs 5
```

Run it from a PowerShell window outside VS Code, then click the window to measure during
the delay. It prints the measured program's file name (e.g. `notepad.exe`, never the window
title) and medians only: screenshot time, tree time, element count, elements visited,
characters, estimated tokens — never the screenshot or the tree text. If the program name
is not the window you meant, run it again. Add `--no-cache` to compare with the plain
(uncached) UI tree reader, and `--roles` to print role counts by region before and after
noise filtering (counts only), and, for test runs only, `--show-domain` to print the
browser page's domain (never its title or full address). Measurements never read other windows, not even their titles. Results are in `docs/architecture.md`.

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
    outside the project folder (the system temp folder and `/dev/null` are allowed; search
    patterns and fragments inside quoted text, like `"/out/"` in a grep, are not treated as
    paths). This is pattern matching — a safety net, not a sandbox.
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
