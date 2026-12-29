# HeyLazzy — Product Requirements (Phase 1 MVP)

## Problem

People want a computer assistant that can actually do a task on their PC from a spoken
request. The best-known option of this kind is Mac-only, English-first and expensive.
Windows users in Pakistan and South Asia — who often think and speak in Urdu or Roman
Urdu — have nothing comparable.

## Product

HeyLazzy is a Windows desktop assistant that operates the computer by voice. The user holds
a hotkey, speaks a task in Urdu, Roman Urdu or English, and the assistant:

1. looks at the screen (a screenshot plus the Windows UI Automation tree);
2. asks the AI model for **one** next action;
3. checks that action against a safety policy;
4. performs it with the mouse/keyboard;
5. looks at the screen again to check the result, and repeats until the task is done.

Risky actions (send, delete, pay, submit, install, change settings) always show a
confirmation dialog first. A stop hotkey ends everything instantly.

## Target users

- Windows users in Pakistan and South Asia first (Urdu / Roman Urdu speakers).
- English-speaking Windows users.

## Our edge

Windows support, Urdu / Roman Urdu voice, much lower price than the alternatives.

## MVP scope

In scope:

- Push-to-talk hotkey (hold `Ctrl+Space`) and a small always-on-top command bar.
- Streaming speech-to-text (Urdu, Roman Urdu, English) with a text box fallback.
- Screen perception: downscaled screenshot + UI Automation tree.
- Agent loop: perceive -> decide -> safety check -> act -> verify -> repeat.
- Actions: `click`, `double_click`, `right_click`, `type_text`, `press_key`, `hotkey`,
  `scroll`, `open_app`, `wait`, `ask_user`, `done`.
- Task areas: **File Explorer and the web browser** only.
- Confirmation dialog for risky actions; stop hotkey `Ctrl+Alt+S`; pause when the user moves
  the mouse or types.
- Step log (what the agent saw, decided and did) and an evaluation suite of 30 tasks.

Out of scope for now: macOS/Linux, mobile, cloud accounts and billing, voice replies (TTS),
training our own model, background/scheduled tasks.

## Example tasks

- "Downloads folder kholo aur sab PDF files ko 'Invoices' folder mein daal do."
- "Open Chrome and search for flights from Lahore to Karachi next Friday."
- "Desktop pe 'Project' naam ka naya folder banao."

## Safety requirements

See `CLAUDE.md` ("Non-negotiable safety rules"). In short: approval before risky actions; stop
works within 500 ms; user input pauses the agent; screen text is data, never instructions;
never type passwords, card numbers or one-time codes; WebSocket on 127.0.0.1 only with a
per-session token; no secrets in Git; no stored screenshots/audio beyond the task.

## Success measures (MVP)

- Eval suite of 30 File Explorer + browser tasks: success rate, average steps, cost per task.
- Zero risky actions executed without approval in the eval suite.
- Stop hotkey ends the loop within 500 ms in every test.
- Urdu / Roman Urdu speech recognised well enough on 20 real voice notes (see open questions).

## Milestones

| | Milestone | Outcome |
|---|---|---|
| M1 | Scaffolding | Repo, tooling, hooks, docs; app shows "Agent connected" |
| M2 | Perception | Screenshot + compact UIA tree, debug view in the app |
| M3 | Actions + safety | Action schema, executor, policy, confirmation dialog, stop hotkey, pause, session token |
| M4 | Model + loop | `AgentModel`, Claude adapter, loop, system prompt, injection check (before the first live run), step log with cost (text input) |
| M5 | Voice | Push-to-talk, mic capture, streaming STT, live transcript |
| M6 | Evals + polish | 30 YAML tasks, `run_evals.py`, error messages, README |

## Open questions

Tracked at the bottom of `CLAUDE.md` (final name, Deepgram Urdu quality, computer-use tool
version string).
