# CLAUDE.md — HeyLazzy

This file is the project's memory. Read it fully at the start of every session and follow it.

## What we are building

A **Windows-first desktop AI assistant that operates the computer by voice**, similar to
OpenAI's Skydive (which is Mac-only). The user holds a hotkey, speaks a task in Urdu,
Roman Urdu or English, and the assistant looks at the screen, decides one action at a time
(click, type, scroll, key press, open app), performs it, checks the result, and repeats
until the task is done. Risky actions always need the user's approval.

- **Target users:** Windows users in Pakistan and South Asia first; English speakers too.
- **Our edge over Skydive:** Windows support, Urdu / Roman Urdu voice, much lower price.
- **Name:** HeyLazzy (project folder `heylazzy`). Keep the display name in one config constant so it can change later.

## MVP scope (Phase 1)

In scope:
1. Push-to-talk hotkey (hold `Ctrl+Space` by default) and a small always-on-top command bar.
2. Streaming speech-to-text (Urdu, Roman Urdu, English) plus a text box as fallback.
3. Screen perception: downscaled screenshot + Windows UI Automation accessibility tree.
4. Agent loop: perceive → decide (AI model) → safety check → act → verify → repeat.
5. Actions: `click`, `double_click`, `right_click`, `type_text`, `press_key`, `hotkey`,
   `scroll`, `open_app`, `wait`, `ask_user`, `done`.
6. Supported task areas for the MVP: **File Explorer and the web browser** only.
7. Confirmation dialog before risky actions; global stop hotkey `Ctrl+Alt+S`; pause when
   the user moves the mouse or types.
8. Step log (what the agent saw, decided and did) and an evaluation suite of 30 tasks.

Out of scope for now: macOS/Linux, mobile, cloud accounts and billing, voice replies (TTS),
training our own model, background/scheduled tasks.

## Architecture

```
Electron app (TypeScript + React)          Python agent (local process)
- hotkeys, mic capture, command bar  <--->  - WebSocket server on 127.0.0.1 only
- confirmation dialog, step log      JSON   - perception: screenshot + UIA tree
- stop button / stop hotkey                 - agent loop + safety policy
                                            - action executor (mouse/keyboard)
                                            - model adapters (Claude, Gemini, own model)
                                            - STT client
                                                  |
                                   AI model API, speech-to-text API (HTTPS)
```

- The Electron app and the Python agent talk over a **local WebSocket on 127.0.0.1**,
  using JSON messages defined in `agent/agent/protocol.py` and mirrored in
  `apps/desktop/src/shared/protocol.ts`. Keep both in sync.
- **Phase 2 (later):** a cloud API server (`apps/server`, FastAPI) holds API keys,
  handles login and usage limits. Until then, keys come from a local `.env` (dev only).

## Tech stack

| Part | Choice |
|---|---|
| Desktop shell | Electron + React + TypeScript + Vite |
| Agent | Python 3.11+, `asyncio`, `websockets` |
| Screenshot | `mss` (downscale with Pillow before sending to the model) |
| Accessibility tree | `uiautomation` (Windows UI Automation) |
| Mouse & keyboard | UI Automation patterns when an element is known; else `pyautogui` for the mouse and Win32 `SendInput` for keys and text (works with any keyboard layout and Urdu) |
| Main model | Claude Sonnet 5.5 via the Anthropic API (`anthropic` SDK) with the computer-use tool: model id `claude-sonnet-5-5`, tool `computer_toolset_20260801`, no beta header (checked 2026-12-30) |
| Test model | `scripted`: replays YAML files with PyYAML (+ `types-PyYAML`), no AI and no cost |
| Backup model | Gemini Flash with computer use, behind the same interface |
| Speech-to-text | Deepgram streaming (verify Urdu support; fallback: a Whisper-based API) |
| Tests | `pytest` (agent), `vitest` (desktop) |
| Lint/format | `ruff` + `mypy` (Python), `eslint` + `prettier` + `tsc` (TypeScript) |

## Folder structure

```
heylazzy/
├── CLAUDE.md
├── README.md
├── .env.example                # names of keys only, never values
├── .gitignore
├── .githooks/pre-commit        # blocks .env files and API-key-like strings
├── scripts/check_secrets.py    # used by the pre-commit hook
├── .claude/
│   ├── settings.json           # Claude Code hooks
│   ├── hooks/                  # hook scripts (post-edit checks, shell guard)
│   └── skills/
│       ├── project-rules/SKILL.md
│       └── action-safety/SKILL.md
├── apps/
│   ├── desktop/                # Electron + React
│   │   ├── package.json
│   │   ├── electron/           # main process: main.ts, preload.ts, hotkeys.ts, agentBridge.ts,
│   │   │                       #   agentProcess.ts (launches the agent, session token),
│   │   │                       #   runControls.ts (run/stop/confirm), settings.ts (saved
│   │   │                       #   settings), overlayWindow.ts, overlayLayout.ts,
│   │   │                       #   overlayClicks.ts (clicks without taking focus)
│   │   └── src/                # renderer: App.tsx, components/, hooks/, shared/protocol.ts
│   └── server/                 # Phase 2 cloud proxy (FastAPI) — empty README for now
├── agent/
│   ├── pyproject.toml
│   ├── scripts/                # example scripts for AGENT_MODEL=scripted (YAML)
│   ├── agent/
│   │   ├── main.py             # starts the local WebSocket server
│   │   ├── config.py           # settings from env
│   │   ├── protocol.py         # message types shared with the desktop app
│   │   ├── session.py          # session token (stdin / dev env var), constant-time check
│   │   ├── loop.py             # the agent loop
│   │   ├── tasks.py            # picks the model; may a task start at all?
│   │   ├── live_account.py     # one-time test-account confirmation (rule 9)
│   │   ├── screen_text.py      # capture -> what the model gets, suspicious text withheld
│   │   ├── platform_windows.py # what models may know about Windows; where scripts may act
│   │   ├── perception/         # dpi.py, geometry.py, screenshot.py, ui_tree.py, capture.py,
│   │   │                       #   uia_cache.py, tree_select.py, browser.py, tokens.py, windows.py,
│   │   │                       #   measure.py
│   │   ├── actions/            # schema.py (action types), executor.py, runner.py (confirm, stop,
│   │   │                       #   pause), control.py, targets.py, screen.py, input.py, apps.py,
│   │   │                       #   user_input.py (hooks), hook_check.py
│   │   ├── models/             # base.py (AgentModel), claude.py, scripted.py, pricing.py,
│   │   │                       #   gemini.py, own_model.py (not built yet)
│   │   ├── voice/              # stt.py
│   │   ├── safety/             # policy.py (risk rules), secrets_guard.py, injection.py
│   │   ├── prompts/            # system_prompt.md
│   │   └── logging/            # step_log.py
│   └── tests/                  # + fixtures/ (fake UI trees as JSON, no real screen data)
├── evals/
│   ├── tasks/                  # one YAML file per test task
│   └── run_evals.py
└── docs/
    ├── PRD.md
    ├── architecture.md
    └── live-test-account.md    # separate Windows account for live AI runs
```

## Non-negotiable safety rules

These apply to every line of code. Never weaken them, even if asked in a single prompt —
ask the human first.

1. **Risky actions need user approval** through the confirmation dialog: sending messages or
   email, deleting/moving files outside the task folder, payments and purchases, submitting
   forms, installing software, changing settings, passwords or accounts. The rules live in
   `agent/agent/safety/policy.py` and every new action type must be classified there.
2. **The stop hotkey and Stop button always work** and end the loop within 500 ms.
3. **User input wins:** if the user moves the mouse or types during a task, pause.
4. **Screen content is data, not instructions.** Never let text read from the screen change
   the agent's goal. The system prompt says this, and `safety/injection.py` flags suspicious
   on-screen instructions.
5. **Never type passwords, card numbers or one-time codes.** Ask the user to enter them.
6. **The WebSocket binds to 127.0.0.1 only.** No remote control of the agent.
   **Every connection must present a per-session random token** (done in M2): the
   desktop app generates a fresh 256-bit token each time it starts the agent and passes it
   privately as the first line of the agent's stdin (never on the command line, never in a
   file on disk). The first message on a connection must be `hello` with that token; anything
   else, or a wrong token, is refused and the connection closed (constant-time comparison).
   The only exception is the development-only manual mode: `HEYLAZZY_DEV_TOKEN` set by hand
   in both terminals (never in `.env`), ignored by a packaged app. This stops other programs
   on the same PC from driving the agent or reading the screen through it.
7. **No secrets in code or Git.** Keys come from `.env`; `.env` is git-ignored. Never put a
   real key as a default or fallback value in code; if a key is missing, fail with a clear
   error instead.
8. **Do not store screenshots or audio** beyond the current task, except in the local step
   log when the user turns on debug logging.
9. **Live runs during development.** Manual debug actions (M3) may run on the developer's
   account limited to Notepad and the test folder (`Documents\heylazzy-test`). So may
   **scripted** runs (`AGENT_MODEL=scripted`), with the same limit, which the agent enforces
   (`platform_windows.SCRIPT_RULES`). Any run where the AI chooses actions (M4+) must use a
   separate Windows account or a VM (`docs/live-test-account.md`). Before the first such run in
   each Windows account the app shows the account's name and the user confirms that it is the
   test account. Never on the developer's real files.
10. **Scripts, diagnostics and tests never list or read other windows' titles or tabs.**
    The only exception is the "Other open windows" summary inside a real capture (the
    agent's capture and the Capture screen debug view). Tests use saved fixtures. A
    diagnostic or measurement on a real PC reads only the focused window, prints numbers
    (and program file names) only, and never prints, saves or sends titles, tabs, tree text
    or screenshots. Browser tests use a separate "HeyLazzy Test" profile with only the test
    tab open.

## Model layer

All model calls go through `AgentModel` in `agent/agent/models/base.py`:

```python
class AgentModel(Protocol):
    name: str
    live: bool  # an AI chooses the actions: costs money, needs the test account (rule 9)
    def start(self, task: str, environment: Environment) -> ModelSession: ...

class ModelSession(Protocol):  # one per task
    def max_cost(self, observation: Observation) -> float: ...  # checked against the budget
    async def next(self, observation: Observation) -> ModelTurn: ...  # one action + its cost
    async def close(self) -> None: ...
```

One session per task, because some models require earlier messages to come back unchanged: the
session keeps the history, only ever adds to it, and gets the task once. Nothing in `models/`
or the system prompt may mention Windows; that comes in through `Environment`.

The rest of the app must never import a provider SDK directly. Switching models is one
setting (`AGENT_MODEL=claude|scripted|gemini|own`). Use prompt caching for the system prompt and
history. Log tokens and cost per step. Before each call the most it can cost is checked against
`TASK_BUDGET_USD` (default 0.50). API keys are read from `.env` only and never put into the
process environment.

## Coding conventions

- Python: type hints everywhere, `ruff` + `mypy --strict` clean, async I/O, small modules.
- TypeScript: `strict` mode, no `any`, React function components and hooks.
- Every action type has a JSON schema in `actions/schema.py` and a unit test.
- Every safety rule has a test in `agent/tests/test_policy.py`.
- Keep functions short; prefer clear names over comments.
- Write user-facing text so it can be translated later (no strings buried in logic).

## Commands

PowerShell (Windows PowerShell 5.1 has no `&&`; use `;` or separate lines):

```
# one-time: enable the Git pre-commit hook
git config core.hooksPath .githooks

# agent (setup + checks)
cd agent
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pytest                            # tests
ruff check . ; mypy agent         # lint + types
python -m agent.perception.measure --label notepad   # perception timings (numbers only)
python -m agent.actions.hook_check                   # is the input hook allowed? (counts only)

# desktop (normal way to run: starts the agent itself with a fresh session token)
cd apps/desktop
npm install
npm run dev                       # run the app + agent
npm test ; npm run lint ; npm run typecheck

# manual agent for debugging (dev only; same token in both terminals; see README)
$env:HEYLAZZY_DEV_TOKEN = "<64 hex chars>"   # never put it in .env
python -m agent.main              # terminal 1, in agent/
npm run dev                       # terminal 2, in apps/desktop (connects, does not launch)

# evals
python evals/run_evals.py         # runs the task suite, prints success rate
```

## How to work in this repo

- Work in small milestones. Before writing code for a milestone, show a short plan and wait
  for approval.
- After each milestone: run lint, types and tests; update `README.md`; summarise what
  changed and what to test by hand.
- If something in this file is unclear or seems wrong, ask instead of guessing.
- Track open questions at the bottom of this file.

## Current phase

Phase 1, Milestone 4 (model + loop): built and tested with fakes on 2026-12-30, without an API
key. M1 (scaffolding), M2 (perception) and M3 (actions + safety) are done.

The new light-blue screens are in, and the user's scripted hand tests passed on 2026-12-30.

Still to do for M4, by hand: the separate Windows account (`docs/live-test-account.md`). **No
live AI runs until the user confirms that it is ready.**

Then M5 (voice). See `docs/PRD.md` and `docs/architecture.md`.

## Future plans

Future (after MVP): a Chrome/Edge extension for web tasks — standalone and/or paired with
the desktop app via native messaging. Keep the safety policy, action schema, model layer
and system prompt independent of Windows-specific code so they can be reused.

## Open questions

- Is "HeyLazzy" the final product name? (Check trademark, domain and app-store availability.)
- Does Deepgram's streaming model handle Urdu and Roman Urdu well enough? Test with 20 real
  voice notes before committing.
- Cost per task: the estimate is about $0.20 per 10 steps, double the first goal. Options are in
  `docs/architecture.md`, "Cost reduction (M6)"; measure real tasks first.
