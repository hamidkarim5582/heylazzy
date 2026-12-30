---
name: project-rules
description: HeyLazzy project layout, naming and step-by-step recipes for adding a new action type or a new model adapter. Use when creating files, adding an action (click, type_text, ...), adding or changing a model adapter, or changing the desktop<->agent protocol.
---

# HeyLazzy project rules

Read `CLAUDE.md` first; this skill adds the how-to detail. Safety rules are in the
`action-safety` skill and must never be weakened.

## Layout

| Path | Job |
|---|---|
| `agent/agent/main.py` | Starts the WebSocket server on 127.0.0.1 |
| `agent/agent/config.py` | Settings from env / `.env`; `APP_NAME`, `BIND_HOST` constants |
| `agent/agent/protocol.py` | Desktop<->agent messages (pydantic) |
| `agent/agent/loop.py` | Perceive -> decide -> safety -> act -> verify loop |
| `agent/agent/session.py` | Session token: from stdin (`--token-stdin`) or dev env var; `tokens_match` |
| `agent/agent/perception/` | `geometry.py` (coordinate maths), `screenshot.py` (mss + Pillow), `ui_tree.py` (uiautomation, fakeable `ElementSource`), `uia_cache.py` (batched reads), `tree_select.py` (noise filtering, browser UI trimming), `browser.py` (Chrome/Edge page accessibility), `capture.py` (`Perceiver`), `dpi.py`, `measure.py` |
| `agent/agent/actions/` | `schema.py` (action types + JSON schemas), `executor.py` (finds the target again, acts), `runner.py` (confirm, stop, pause), `control.py` (the gate all input passes), `targets.py`, `screen.py`, `input.py`, `user_input.py`, `apps.py` |
| `agent/agent/models/` | `base.py` (`AgentModel`, `ModelSession`), `pricing.py`, one file per model (`claude.py`, `scripted.py`). Nothing about Windows in here |
| `agent/agent/tasks.py` | Picks the model from `AGENT_MODEL`; missing key, test account |
| `agent/agent/screen_text.py` | Capture -> what the model gets, suspicious text withheld |
| `agent/agent/platform_windows.py` | `ENVIRONMENT` for the model, `SCRIPT_RULES` for scripts |
| `agent/scripts/` | YAML scripts for `AGENT_MODEL=scripted` |
| `agent/agent/safety/` | `policy.py` (risk rules), `secrets_guard.py` (passwords, cards, codes), `injection.py` (on-screen instructions, M4) |
| `agent/agent/logging/` | `step_log.py` — import as `agent.logging.step_log`, never bare `logging` |
| `agent/tests/` | pytest; `test_policy.py` holds one test per safety rule |
| `apps/desktop/electron/` | Electron main process: `main.ts`, `preload.ts`, `agentBridge.ts` (connection + requests), `agentProcess.ts` (launches the agent, token), `hotkeys.ts` |
| `apps/desktop/src/` | React renderer: `App.tsx`, `components/`, `hooks/` |
| `apps/desktop/src/shared/` | Code used by both main and renderer: `protocol.ts`, `ipc.ts`, `strings.ts`, `appInfo.ts` |
| `evals/tasks/` | One YAML file per eval task |

## Naming

- Python: modules and functions `snake_case`, classes `PascalCase`, constants `UPPER_SNAKE`.
- TypeScript: files `camelCase.ts`, React components `PascalCase.tsx`, one component per file.
- Action types and protocol `type` values: `snake_case` strings, identical in Python and TS.
- Tests: `test_<module>.py` (Python), `<module>.test.ts(x)` next to the file (TypeScript).

## Conventions

- Python: type hints everywhere, `ruff check .` and `mypy agent` (strict) clean, async I/O.
- TypeScript: strict mode, no `any` (use `unknown` and narrow), function components + hooks.
- User-facing text lives in `apps/desktop/src/shared/strings.ts` (and an equivalent table on
  the agent side), never inline in logic. Errors sent to the app carry a stable `code`.
- The product name comes from `APP_NAME` (`config.py` / `appInfo.ts`) — never hard-code it.
- Ask the user before adding any dependency not listed in `CLAUDE.md`.

## Changing the protocol

1. Edit `agent/agent/protocol.py` and `apps/desktop/src/shared/protocol.ts` together.
2. Add the new model to the `Message` union (Python) and the type + parser case (TS).
3. Bump `PROTOCOL_VERSION` in both files if old clients would break.
4. Add round-trip tests in `agent/tests/test_protocol.py` and `src/shared/protocol.test.ts`.

## Adding a new action type

All four steps are required; a PR that skips one is incomplete.

1. **Schema** — add a pydantic model and its JSON schema in `agent/agent/actions/schema.py`
   and include it in the `Action` union.
2. **Executor** — handle it in `agent/agent/actions/executor.py`. Keep the handler small; it
   must check the stop flag and must not run unless the policy allowed it or the user approved.
3. **Safety classification** — classify it in `agent/agent/safety/policy.py`. Unclassified
   types default to `NEEDS_APPROVAL`; never add a type to the safe list without a reason.
4. **Tests** — a schema test (valid + invalid input), an executor test (with mouse/keyboard
   mocked, never real input), and a policy test in `agent/tests/test_policy.py`.

Also: mention the action in `agent/agent/prompts/system_prompt.md` and in the model adapters'
tool definitions, and add the type to the desktop confirmation dialog text in `strings.ts`.

## Adding a model adapter

1. Create `agent/agent/models/<provider>.py` with a class implementing `AgentModel`: `start(task,
   environment)` returns a `ModelSession` whose `next(observation)` gives one `ModelTurn`. The
   session keeps the conversation itself and only ever adds to it.
2. Only this file may import the provider SDK. It converts provider output into our `Action`
   types and rejects anything it cannot map (never pass raw provider actions through).
3. Use prompt caching for the system prompt and history where the provider supports it.
4. Return tokens and cost in `ModelTurn.usage` (prices in `pricing.py`). `max_cost` must be the
   worst case: the budget check relies on it. Raise `ModelError` with a stable code.
5. Register it in `agent/agent/tasks.py`, set `live = True`, and add the key name (never the
   value) to `.env.example`. Read the key from `.env` only (`config.py`), never `os.environ`.
6. Tests: map recorded provider responses (fixtures) to `Action`s; no network in unit tests.

## After every milestone

Run `pytest`, `ruff check .`, `mypy agent` in `agent/`, and `npm test`, `npm run lint`,
`npm run typecheck` in `apps/desktop/`; update `README.md`; list what to test by hand.
