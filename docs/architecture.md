# HeyLazzy — Architecture

## Overview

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

## Processes

**Desktop app** (`apps/desktop`, Electron + React + TypeScript, built with electron-vite)

- `electron/main.ts` — creates the window (context isolation on, Node integration off,
  sandboxed renderer, navigation and new windows blocked) and owns the agent connection.
- `electron/agentBridge.ts` — WebSocket client to `ws://127.0.0.1:<AGENT_PORT>`. Sends
  `hello`, waits for `hello_ack`, reconnects with backoff (0.5 s doubling to 5 s).
- `electron/preload.ts` — exposes a small typed API (`window.heylazzy`) to the renderer.
- `src/` — React UI. It never talks to the agent directly; everything goes through IPC to
  the main process.

**Agent** (`agent/`, Python 3.11+, asyncio)

- `main.py` — WebSocket server, bound to 127.0.0.1 only (a constant, not a setting).
- `loop.py` — perceive -> decide -> safety check -> act -> verify, one action at a time.
- `perception/`, `actions/`, `models/`, `safety/`, `voice/`, `logging/` — see `CLAUDE.md`.

## Protocol

JSON text frames, one message per frame, each with a `type` field. Defined in
`agent/agent/protocol.py` and mirrored in `apps/desktop/src/shared/protocol.ts`.

| Type | Direction | Fields |
|---|---|---|
| `hello` | app -> agent | `client`, `protocol_version` |
| `hello_ack` | agent -> app | `agent_version`, `protocol_version` |
| `ping` / `pong` | either | `id` |
| `error` | agent -> app | `code` (`invalid_message`, `protocol_mismatch`, `internal_error`), `detail` |

Handshake:

```
app                         agent
 |-- connect ws://127.0.0.1 -->|
 |-- hello {v1} -------------->|
 |<------------- hello_ack {v1}|   app shows "Agent connected"
 |        ... later: tasks, confirm_request / confirm_response, step events, stop ...
```

Invalid messages get an `error` reply and the connection stays open. A version mismatch
gets `protocol_mismatch`.

## Planned (later milestones)

- **M3 — session token.** The desktop app generates a random token each time it starts the
  agent and passes it privately (not on the command line, not on disk). Every connection must
  present it; the agent refuses connections without it. Messages for the confirmation dialog
  and stop are added to the protocol.
- **M4 — model layer.** All model calls go through `AgentModel` (`models/base.py`); provider
  SDKs are imported only inside `models/`. `AGENT_MODEL=claude|gemini|own`.
- **Phase 2 — cloud proxy** (`apps/server`, FastAPI) holds API keys, login and usage limits.
  Until then keys come from a local `.env` (development only).

## Security boundaries

- Network: the agent listens on loopback only; outbound HTTPS only to the model and STT APIs.
- Renderer: no Node.js access; only the preload API.
- Secrets: `.env` only (git-ignored); a pre-commit hook blocks `.env` files and key-like strings.
- Data: screenshots and audio live in memory for the current task only.
