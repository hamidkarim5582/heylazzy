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
  sandboxed renderer, navigation and new windows blocked), starts the agent and owns the
  agent connection.
- `electron/agentProcess.ts` — generates the session token (256 bits, `crypto.randomBytes`)
  and launches `agent\.venv\Scripts\python.exe -m agent.main --token-stdin`, writing the
  token as the first stdin line. The pipe stays open; closing it stops the agent. Dev-only
  manual mode: `HEYLAZZY_DEV_TOKEN` set → connect to a hand-started agent instead.
- `electron/agentBridge.ts` — WebSocket client to `ws://127.0.0.1:<AGENT_PORT>`. Sends
  `hello` with the token, waits for `hello_ack`, reconnects with backoff (0.5 s doubling to
  5 s), and matches requests (`capture_request`) to replies by `id`, with a timeout.
- `electron/runControls.ts` — task, run, stop, pause, confirmation and question state. If the agent does not
  confirm a stop within 400 ms, its process is ended and restarted.
- `electron/settings.ts` — the saved settings (model, cost limit, animations). They reach the
  agent as environment variables when it starts; never the API key.
- `electron/overlayWindow.ts` — the floating bar (state, Pause, Stop) and Allow / Deny; sizes and
  shape in `overlayLayout.ts`. Solid on Windows 10, acrylic on Windows 11 22H2 or newer. It
  never takes keyboard focus and is left out of screen captures. Chromium discards clicks on
  such a window, so `electron/overlayClicks.ts` passes left clicks on to the page.
- `electron/preload.ts` — exposes a small typed API (`window.heylazzy`) to the renderer:
  status, status events, `captureScreen(delayMs)`. The token never reaches the renderer.
- `src/` — React UI: Home, History, Settings and, in development, Developer. It never talks to the agent directly; everything goes through IPC to
  the main process.

**Agent** (`agent/`, Python 3.11+, asyncio)

- `main.py` — enables per-monitor DPI awareness, reads the token (`session.py`), starts the
  WebSocket server bound to 127.0.0.1 only (a constant, not a setting), authenticates each
  connection, and serves capture requests.
- `perception/` — see below.
- `loop.py`, `models/`, `screen_text.py`, `tasks.py` — see
  [Model and agent loop](#model-and-agent-loop-m4).
- `actions/`, `safety/` — see [Actions and safety](#actions-and-safety-m3).
- `voice/` — M5.

## Perception (M2)

```
capture_request
   |
   v
Perceiver.capture()
   |-- foreground window rect (Win32) --> pick_monitor() --> ScreenGeometry
   |-- screenshot (thread):  mss grab of that monitor -> Pillow downscale -> PNG
   |-- UI tree (thread, time limit): focused window's elements + one line per other window
   v
capture_result: PNG (base64) + geometry + tree text + timings + token estimate
```

- **Coordinates.** The agent is per-monitor DPI aware (v2), so everything is in physical
  pixels — correct at 100/125/150% scaling and on monitors with negative coordinates. The
  screenshot of one monitor is shrunk so its longest side is `SCREENSHOT_MAX_SIDE` (1280).
  `ScreenGeometry` records the monitor origin and size and the image size;
  `to_screen(x, y)` maps a model (screenshot) point back to a real pixel, and rejects points
  outside the screenshot. UI tree boxes are in screenshot pixels, the same space the model
  clicks in.
- **UI tree.** One line per element: `[id] Role "name" value="…" @(l,t,r,b) disabled focused`.
  Only the focused window's elements are walked; each other open window (up to 10) gets one
  line, `- "<title>" (program.exe) minimized`, under `# Other open windows`. Set
  `UI_TREE_INCLUDE_OTHER_WINDOWS=true` to walk their elements too, after the focused window.
  Window titles are screen content: data, never instructions. Breadth-first, max 150 elements; offscreen, zero-size and off-monitor elements are skipped;
  unnamed layout containers are not listed but their children are. Password values are
  always `<hidden>`. A deadline (`UI_TREE_TIMEOUT_MS`) stops the walk early. Each read runs
  in its own background thread: if a single UI Automation call hangs inside an app, the read
  returns `timeout` after the deadline plus 0.5 s, that read is abandoned (its thread ends
  by itself when the app answers) and the next read starts fresh. Only while 2 reads are
  stuck at once do reads report `busy`.
  Every property read is a call into the other app, so the live adapter reads visibility
  first and stops there for offscreen or empty elements, reads `value` only for value roles
  (Edit, ComboBox, Document, Slider, Spinner, ProgressBar) and never reads a password
  field's value at all.
- **Cached reads (`uia_cache.py`).** By default each element's on-screen children come back
  in one UI Automation call with every property the walk needs already filled in (offscreen
  children are filtered out by UI Automation). Leaf elements (text, images, links, buttons,
  fields, tabs...) are never asked for children: what is inside them only repeats their
  name. Calls stay small and the deadline is checked between them, so a slow app still gives
  a partial tree. (An earlier version fetched each part of the window in one call; on a long
  Chrome page that single call outlasted the time limit and blocked later reads — see the
  measurements.) `value` is never cached (read
  live, value roles only, never for passwords). If any batch call fails, that element falls
  back to the plain reader. `measure.py --no-cache` uses the plain reader, to compare.
- **Visible area only.** Elements outside their window, or outside the visible area of a
  web page / document (the `Document` element's box), are left out, as are offscreen ones.
  The 150-element budget is spent on what the user can see.
- **Noise filtering (`tree_select.py`).** The walk collects the visible elements first (up
  to 4x the budget, within the time limit); then: the window, interactive elements and
  documents are always listed; other elements only with a name containing a letter or
  digit (or a value). Left out: symbol-only text, unnamed containers (an unnamed list item
  is not listed, its link is), and text that repeats its direct parent's name (a link's
  label as its own child). In Chrome/Edge, outside the page: one line per tab and nothing
  else from the tab strip; the address bar and the toolbar buttons around it, but not the
  icons inside the address bar; no bookmarks bar or other toolbars. The rules use roles and
  structure only, never names, so they work in every UI language. `measure.py --roles`
  prints role counts by region before and after filtering.
- **Partial trees.** A timed-out tree starts with `# Partial list (timed out) — rely on the
  screenshot for anything missing.`; an unavailable one (an earlier read still running)
  says the same about the whole list.
- **Web pages in Chrome and Edge (`browser.py`).** These browsers build the page's
  accessibility tree only after they detect assistive technology. Before a capture, if the
  **focused** window is Chrome or Edge, the agent sends its page windows
  (`Chrome_RenderWidgetHostHWND`) the `WM_GETOBJECT` message a screen reader would send
  (custom object id 1), then waits 300 ms the first time it sees a page in the task. If a
  browser capture still has no page content (e.g. a tab just shown), it signals again,
  waits 300 ms and captures again, at most twice. A browser tree that timed out with fewer
  than 40 page elements (a page still loading after a tab switch) is retried once the same
  way; the two retries together never add more than about 0.6 s of waiting.
  Nothing is sent to any other program. The agent cannot switch it off again: the browser
  keeps building page trees until it closes (some extra CPU). `BROWSER_PAGE_ACCESSIBILITY=false`
  turns this off. If the tree still has no page content, it says so and the model uses the
  screenshot (always sent). When HeyLazzy starts the browser itself (`open_app`, M3) it adds
  `--force-renderer-accessibility` (`browser.launch_arguments`); that flag only takes
  effect when it starts a new browser process.
- **Tokens.** Offline estimate (chars / 4 + 10%); exact counts come from API responses.
- **Privacy.** Screenshots and tree text are only in memory and only sent to the
  authenticated desktop app. `measure.py` prints numbers only. Scripts, diagnostics and
  tests never list or read other windows' titles or tabs (CLAUDE.md rule 10).

### Perception measurements

Measured on the development PC: 1366x768 monitor, screenshot 1280x720, 5 runs each, medians,
`UI_TREE_TIMEOUT_MS=1500`, max 150 elements. Tokens are the offline estimate.

**Before (M2 first build: other windows' elements walked too)** — 2026-12-27

| Window | Screenshot | Tree | Elements | ~Tokens | Tree status |
|---|---|---|---|---|---|
| File Explorer (`explorer.exe`) | 166 ms | 1276 ms | 150 | 2697 | limit, timeout |
| Chrome (`chrome.exe`) | 158 ms | 1466 ms | 150 | 2742 | limit, timeout |
| Notepad (`notepad.exe`) | 146 ms | 906 ms | 150 | 2563 | limit |

Every window hit the 150-element cap, even Notepad, because the rest was filled from other
windows; Explorer and Chrome also hit the time limit in some runs.

**After part A (focused window only + window summary lines)** — 2026-12-28. `Visited` is the
number of elements read from the app, listed or not.

| Window | Screenshot | Tree | Elements | Visited | ~Tokens | Tree status |
|---|---|---|---|---|---|---|
| File Explorer on `C:\Windows` (`explorer.exe`) | 157 ms | 1415 ms | 150 | 192 | 2794 | limit, timeout |
| Chrome, one tab on example.com (`chrome.exe`) | 175 ms | 145 ms | 11 | 13 | 277 | complete |
| Notepad (`notepad.exe`) | 122 ms | 192 ms | 21 | 23 | 407 | complete |

Notepad is fixed. Explorer has real content and is still slow, about 7 ms per element read
(one cross-process call per property). Chrome lists only its toolbar: the page content is
missing.

**Part B (cached reads)** — 2026-12-28, development diagnostic (tree walk only, the same
Explorer window as above, 3 runs each):

| Reader | Tree walk | Elements | Visited | Status |
|---|---|---|---|---|
| Plain (one call per property) | 1158–1326 ms | 150 | 192 | limit |
| Cached, first design (window parts + one call per part's subtree; later replaced, see below) | 481–554 ms | 150 | 191 | limit |

Both readers list the same elements. Where the cached time goes: 1 call for the window's
parts (17 ms), 4 subtree calls (463 ms in all), 50 live value reads (21 ms), everything else
from memory.

`measure.py` after part B (5 runs, medians):

| Window | Reader | Screenshot | Tree | Elements | Visited | ~Tokens | Tree status |
|---|---|---|---|---|---|---|---|
| File Explorer (`explorer.exe`) | plain (`--no-cache`) | 175 ms | 1308 ms | 150 | 192 | 2783 | limit |
| File Explorer (`explorer.exe`) | cached | 159 ms | 597 ms | 150 | 184 | 2660 | limit |
| Notepad (`notepad.exe`) | cached | 113 ms | 145 ms | 21 | — | 429 | complete |

**Browser page content** — 2026-12-28, "HeyLazzy Test" profiles, page accessibility signal
on, cached reader, 5 runs, medians. The user noted the example.com and long-page tabs may
have been swapped during the runs, so the rows are labelled by what the numbers show: about
30 page elements fits example.com, 115+ (hitting the 150 limit) fits the long article.

| Browser | Page (by size) | Screenshot | Tree | Elements | Visited | Page elements (first / median) | ~Tokens | Status |
|---|---|---|---|---|---|---|---|---|
| Chrome | long article | 213 ms | 262 ms | 150 | 408 | 123 / 123 | 2782 | limit |
| Chrome | small page | 137 ms | 263 ms | 124 | 353 | 29 / 29 | 2201 | complete |
| Edge | long article | 290 ms | 438 ms | 150 | 396 | 117 / 117 | 2748 | limit |
| Edge | right after a tab switch | — | 183 ms | 32 | 160 | 0 / 0 | 649 | complete |
| Edge | same tab, later run | — | 237 ms | 150 | 402 | 116 / 116 | 2765 | limit |

- The signal works in both browsers: page content appears from the first run.
- Long pages stay fast (visited ~400, tree < 450 ms): the on-screen filter keeps the batch to
  the visible part.
- After a tab switch Edge reused the page window, so the tab looked "already seen" and the
  first captures had no page content. Fixed: a browser capture with no page content is
  retried (signal again, wait 300 ms, capture again; at most 2 retries). `measure.py` now
  prints `page retries`.

**Tab switch in Edge** — 2026-12-29, test profile, `--runs 1` per line. Run 1: switching
tabs during the whole countdown; runs 2–4: one switch, then still.

| Run | Screenshot | Tree | Elements | Visited | Page elements | Page retries | Status |
|---|---|---|---|---|---|---|---|
| 1 | 398 ms | 363 ms | 150 | 384 | 112 | 2 | limit |
| 2 | 436 ms | 1524 ms | 63 | 252 | 25 | 0 | timeout |
| 3 | 395 ms | 632 ms | 150 | 386 | 110 | 0 | limit |
| 4 | 266 ms | 396 ms | 150 | 431 | 107 | 0 | limit |

- The empty-page retry works (run 1).
- Run 2: the page was still loading, the tree timed out with 25 page elements and was not
  retried (timeouts were excluded). Fixed: a timed-out browser tree with fewer than 40 page
  elements is retried once, and partial trees now say so. Re-measured: 4 of 4 tab switches
  had page content (see below).
- **Known cost of page accessibility:** with it on, Edge screenshots took 266–436 ms
  instead of about 150 ms (the browser does more work while it builds page trees). Tree
  reads stay fast; the screenshot is now the slower half of a browser capture.

**Noise filtering, before / after** — 2026-12-29, `measure.py --roles`, test profiles, one
capture without and one with filtering. The user noted the Chrome and Edge "example" runs
were probably *not* example.com (about 30 links, 20 list items and 14 images; example.com
has one link and no images); `--show-domain` now prints the page's domain to check.

| Browser, page | Before: listed (page / tab strip / toolbars / other) | After: listed (page / tab strip / toolbars / other) | Left out |
|---|---|---|---|
| Chrome, "example" (page unverified) | 150, limit (121 / 4 / 11 / 14) | 126, complete (104 / 2 / 6 / 14) | browser UI 7, duplicate text 23 |
| Edge, "example" (page unverified) | 150, limit (111 / 7 / 17 / 15) | 130, complete (101 / 3 / 11 / 15) | browser UI 10, duplicate text 22 |
| Edge, long article | 150, limit (117 / 7 / 17 / 9) | 150, limit (127 / 3 / 11 / 9) | browser UI 10, duplicate text 48, symbols-only text 27, unnamed containers 4 |

- With filtering the small pages fit in the budget (`complete` instead of `limit`), and on
  the long article 10 more page elements fit (127 instead of 117; links 30 → 46).
- Browser UI: the tab strip went down to one line per tab (plus Edge's tab list itself);
  toolbars from 11–17 to 6–11 elements.
- **Chrome, long article: failed.** Both runs: `elements 2 | visited 3 | page elements 0`,
  tree status `busy, complete, timeout`. The first read made one batched call for the whole
  part of the window that holds the page; on the long article that call took longer than
  the time limit inside Chrome, the read was given up, and the following reads reported
  `busy` while the stuck call was still running. Fixed: per-parent batched calls (no
  whole-part call), leaf elements not asked for children, and a stuck read no longer blocks
  later reads (fresh thread per read). Re-measured: fixed (final table below).
- Edge tab switch, 4 single runs: page content every time (101, 124, 101, 101 page
  elements, no retries needed); one run timed out with 124 page elements already listed.

**Final M2 measurements** — 2026-12-29, after the fixes above. Test profiles, page domain
checked with `--show-domain`, cached reader, noise filtering on, 5 runs, medians.
1366x768 monitor -> 1280x720 screenshot. The "example" runs turned out to be on
www.amazon.com (the wrong tab was open), so they are labelled amazon.com here; the earlier
"example (page unverified)" rows above were most likely the same page.

| Window | Page domain | Screenshot | Tree | Elements | Visited | Page elements | ~Tokens | Status |
|---|---|---|---|---|---|---|---|---|
| Chrome | www.amazon.com | 267 ms | 268 ms | 89 | 132 | 71 | 1625 | complete |
| Chrome (run 1) | en.wikipedia.org | 225 ms | 484 ms | 150 | 286 | 127 | 2501 | limit |
| Chrome (run 2) | en.wikipedia.org | 191 ms | 428 ms | 150 | 286 | 127 | 2501 | limit |
| Edge | www.amazon.com | 239 ms | 214 ms | 93 | 141 | 70 | 1655 | complete |
| Edge | en.wikipedia.org | 241 ms | 416 ms | 150 | 292 | 132 | 2518 | limit |
| File Explorer | — | 177 ms | 629 ms | 150 | 219 | — | 2475 | limit |

Before / after noise filtering in the same runs (listed elements: page / tab strip /
toolbars / other UI):

| Browser, page | Before | After | Left out |
|---|---|---|---|
| Chrome, amazon.com | 91, complete (71 / 2 / 8 / 10) | 89, complete (71 / 2 / 6 / 10) | browser UI 2 |
| Chrome, wikipedia.org | 150, limit (123 / 2 / 10 / 15) | 150, limit (127 / 2 / 6 / 15) | browser UI 4, duplicate text 2, symbols-only 5, unnamed containers 4 |
| Edge, amazon.com | 97, complete (70 / 5 / 11 / 11) | 93, complete (70 / 3 / 9 / 11) | browser UI 4 |
| Edge, wikipedia.org | 150, limit (127 / 5 / 12 / 6) | 150, limit (132 / 3 / 9 / 6) | browser UI 5, duplicate text 2, symbols-only 7, unnamed containers 4 |

- The Chrome long-page bug is fixed: both Wikipedia runs gave a full tree (127 page
  elements), no `busy`, tree under 0.5 s.
- Every tree read finished within the 1.5 s limit; browsers 0.2–0.5 s, Explorer 0.63 s.
- Fewer elements are now visited (about 130–290 instead of 400–1330) because leaf elements
  are no longer asked for children, which also means fewer duplicates are left to filter.
- Browser screenshots stay around 190–270 ms (the known cost of page accessibility).
- A full capture uses about 1,600–2,500 estimated tokens of tree text; exact counts come
  from the API.

## Actions and safety (M3)

```
run_request (1-10 actions)
   |
   v
ActionRunner, per action:
   inspect:  find the target on the live screen --> policy.classify()
               BLOCKED --> end        NEEDS_APPROVAL --> confirm_request (60 s, default no)
   perform:  find and classify AGAIN --> different target or decision? target_changed
             act (UI Automation, else mouse / keyboard) --> verify typed text
   anything but "done" ends the run
```

- **Finding the target.** UI Automation objects belong to one thread, so a capture is kept as
  plain data (runtime id, role, name, box, window). Right before acting the element is found
  again: first by point, then by walking the window for the runtime id. Chrome often
  answers a point lookup with only its window (5 of 25 elements found that way), hence the
  walk. An unrelated element at the point means `covered`. Points outside the screenshot
  are rejected.
- **Acting.** `Invoke` for buttons, links and menu items; the `Value` pattern only for an
  empty field or a replace, never in web pages. List and tree items are clicked, because
  `Invoke` opens files in Explorer. `pyautogui` moves, clicks and scrolls. **Keys and text go
  through `SendInput`**: `pyautogui` letters depend on the keyboard layout (Ctrl+C can fail
  on an Urdu layout) and it cannot type Urdu. Press and release are sent together, so no key
  can stay held down.
- **Policy (`safety/policy.py`).** Pure function of the action and live facts about the
  target. Anything not recognised needs approval. Named links without risky words are safe;
  unknown buttons ask. Blocked, even with approval: HeyLazzy's own windows and hotkeys,
  password / card / code fields, and text that looks like a card number, IBAN or labelled
  secret, also when split over several actions (`safety/secrets_guard.py`).
- **Confirmation.** The agent holds the 60 s limit. Timeout, Stop and disconnect mean no.
  Allow is off for the first 0.6 s, so a click meant for something else cannot approve.
- **Stop.** Ends every waiting state. All input passes one gate (`control.Phase`); once
  stopped, a thread stuck in another app can never send input later. A click already sent
  cannot be undone. Ending the agent also ends its real Python process: 5-8 ms in 5 tries.
- **Pause.** Low-level mouse and keyboard hooks, installed only during a run, ignore the
  agent's own input and never read which key was pressed. If they are refused, nothing runs.
  Input from remote-control software may not count as the user's.
- **open_app.** Notepad, File Explorer, Chrome and Edge only. Browsers start only when
  `BROWSER_PROFILE_DIRECTORY` names a profile whose display name is "HeyLazzy Test", with
  `--force-renderer-accessibility`.

## Model and agent loop (M4)

```
task_request
   |
   v
AgentLoop, per step (max 25):
   look:    capture --> screen_text.safe_screen(): suspicious text withheld
   budget:  spent + the most the next call can cost > TASK_BUDGET_USD?  --> end
   think:   ModelSession.next(observation) --> one action, its reason and its cost
   act:     ActionRunner.act(): policy --> confirm --> act --> verify (M3)
   ends on: done, stop, 25 steps, 3 failed steps in a row, budget, no answer, error
finally:    PageAccessibility.end_task()
```

- **One runner session per task.** Stop, pause and the input hooks also cover looking and
  thinking. Stop cancels a running model call. If the user takes over while the model
  thinks, its decision is dropped, because the screen may have changed, and it looks again
  after Resume.
- **Failed steps.** Deny, Blocked, an unusable action and a repeated action that changes
  nothing count as failures. A success or an answer from the user resets the count.
- **`AgentModel`** (`models/base.py`): `start(task, environment)` gives a session, `next()` one
  action. The session keeps the provider's conversation, because Claude Sonnet 5.5 requires
  earlier messages to come back unchanged. The loop cannot edit the history or the task.
- **Claude** (`models/claude.py`): `claude-sonnet-5-5` with `computer_toolset_20260801` and no
  beta header (docs checked 2026-12-30). `open_app`, `ask_user` and `done` are our own tools.
  Members without an action of ours are disabled. Whatever the model sends is converted to our
  action types or refused with an explanation. Caching: one breakpoint after the tools and
  system prompt, one automatic at the end of the conversation. Refusals end the task; there is
  no fallback to another model.
- **Scripted** (`models/scripted.py`): replays `agent/scripts/*.yaml` without an AI. Only the
  decisions come from the file; policy, approvals, stop and log are the real ones. Scripts can
  only open Notepad and only act in windows named in `platform_windows.SCRIPT_RULES`, which is
  checked against the live window at every step.
- **On-screen instructions** (`safety/injection.py`): names, values, page text, file names and
  window titles are checked in English, Urdu and Roman Urdu. A flagged line keeps its id and
  box, but its words are withheld. From then on every action that is otherwise safe needs
  approval for the rest of the task (`Rule.SUSPICIOUS_SCREEN`). Limits: it cannot read text
  inside images, so the model can still see such text in the screenshot, and it also flags
  articles *about* such attacks. The policy, not this check, is the real barrier.
- **Questions.** An answer that looks like a password, card number or code is thrown away and
  asked again. If the question itself is about a secret, nothing that is typed is passed on.
- **Cost.** Before each call the most it can cost is worked out: nothing cached, longest
  answer. So a task can end a few cents below its budget. A call that is stopped or times out
  may still be billed by Anthropic and is not in our total; the spend limit in the Claude
  Console is the last line of defence.
- **Step log.** `%LOCALAPPDATA%\HeyLazzy\logs`, one JSON line per step: codes, times, tokens,
  cost. Task text, screen text and screenshots only with `DEBUG_LOGGING=true`.
- **API key.** Read from `.env` only and never put into the process environment, because
  programs started by `open_app` would inherit it. The app only learns whether it is missing.
- **Test account.** Before the first task with an AI, the app shows the Windows account's name
  and the user confirms that it is the test account. Remembered per Windows account.

### How Windows-specific are the policy and the action schema?

`models/` and the system prompt contain nothing about Windows; the description of the computer
comes in through `Environment` (`platform_windows.py`), and a test checks this. The other two:

| Part | Portable | Windows-specific |
|---|---|---|
| `actions/schema.py` | Nearly all: targets, clicks, text, keys, scroll, wait, `ask_user`, `done` | The app names in `open_app`; the `win` modifier |
| `safety/policy.py` | Word lists, secret checks, the decision steps, all rule names | Program lists (`notepad.exe`...), the installer pattern, UI Automation role names (`Edit`, `ListItem`...), names of safe buttons, the Notepad exception for Enter, safe and own hotkeys, the import of `is_browser` |

The policy's logic is general; its Windows parts are mostly lists. Proposal, **not done**, to be
decided when the browser extension starts:

1. Move the lists into a `PolicyProfile` (supported and sensitive programs, role groups, safe
   names, hotkeys). `classify(action, context, profile)` then gets a Windows or a browser one.
2. Translate native roles into a few neutral ones (`text_field`, `item`, `button`, `link`,
   `value_control`, `tab`) where the element facts are read, not in the policy.
3. Replace the Notepad exception with a fact, `enter_adds_line`, set by the platform.
4. Let the platform supply the app names for `open_app`, as `Environment` already does for the
   model. The extension would leave `open_app` out.

The existing policy tests must pass unchanged with the Windows profile.

## Cost reduction (M6)

Options only; nothing here is built. A task costs about $0.20 per 10 steps by estimate, about
double the original goal. Most of it is new input on every step (a screenshot of about 1,230
tokens plus 1,600-2,500 tokens of element list) and output. Measure real tasks in M6 first.

The constraint: Claude Sonnet 5.5 checks that everything before its thinking blocks comes back
unchanged. Removing, shrinking or rewriting old messages ourselves breaks that.

**Official Anthropic features** (docs checked 2026-12-30; all beta)

| Option | Status | Notes |
|---|---|---|
| Clear old tool results on the server: `clear_tool_uses_20250919`, beta `context-management-2025-06-27` | Officially supported; never invalidates thinking blocks | The best fit: our screenshots and lists are inside tool results, except the first. Clearing breaks the cached prefix, so clear rarely and a lot at once (`clear_at_least`). To check: does it work with computer-toolset results? |
| Compaction on demand, beta `compact-2026-09-04` | Officially supported, and what the computer-use docs recommend | The summary costs money and needs `max_tokens` of at least 16,000. Cannot be combined with context editing in one request. To check: availability for Sonnet 5.5. |
| Compaction at a threshold, beta `compact-2026-01-12` | Officially supported | Starts at 150,000 tokens by default. Our tasks rarely get that far. |
| Message threads, beta `message-threads-2026-08-12` | Officially supported | Smaller uploads and faster, but the **same price**. |

**Our own choices.** These are not special features, but ordinary requests that never change
earlier messages, so they are allowed.

| Option | Notes |
|---|---|
| Smaller screenshots from the start (`SCREENSHOT_MAX_SIDE`) | Half the pixels, about half the image tokens. Measure click accuracy first. |
| Only the element list when it is enough | The API needs an image only in answer to `screenshot` and `zoom`. Send one on the first step, after a failure, or when the list is partial. Our code decides. |
| A shorter element list, or only what changed | Affects new messages only. Risk: the model misses an element. |
| A fresh session mid-task with a short summary | A new conversation, so there is nothing to keep unchanged; the old history is no longer paid for. The summary must contain the user's task word for word and nothing taken from suspicious screen text. |
| Lower effort, shorter reasons | Fewer output tokens, the dearest kind. Measure the success rate. |

**Not supported:** deleting, resizing or replacing old screenshots in the history ourselves.
The API can be told to accept it (`prefix_mismatch_behavior: "drop_block"`), but the model then
loses its earlier reasoning and the cache is lost.

Suggested order: measure, then lists without screenshots, then server-side clearing, then
smaller screenshots.

## Protocol (v5)

JSON text frames, one message per frame, each with a `type` field. Defined in
`agent/agent/protocol.py` and mirrored in `apps/desktop/src/shared/protocol.ts`. Incoming
frames to the agent are limited to 256 KiB.

| Type | Direction | Fields |
|---|---|---|
| `hello` | app -> agent | `client`, `protocol_version`, `token`, `app_pid` |
| `hello_ack` | agent -> app | `agent_version`, `protocol_version`, `model` (`name`, `live`, `problem`, `account`, `account_confirmed`, `budget_usd`, `max_steps`, `scripts`) |
| `task_request` | app -> agent | `id`, `task`, `script` (scripted model only) |
| `task_step` | agent -> app | `step`, `phase`, `program`, `window`, `elements`, `suspicious`, `action`, `note`, `outcome`, `risk`, `rule`, `verified`, `step_cost_usd`, `total_cost_usd` |
| `user_question` / `user_answer` | agent -> app / app -> agent | `id`, `question`, `secret`, `refused` / `id`, `text` (null ends the task) |
| `task_result` | agent -> app | `id`, `end`, `problem`, `message`, `steps`, `tokens`, `cost_usd` |
| `confirm_account` / `account_confirmed` | app -> agent / agent -> app | `id`, `account` / `id`, `ok` |
| `ping` / `pong` | either | `id` |
| `capture_request` | app -> agent | `id`, `delay_ms` (0–10000) |
| `capture_result` | agent -> app | `id`, `capture_id`, `elements`, `screenshot_png_base64`, `geometry`, `tree_text`, `tree_status`, `element_count`, `tree_tokens_estimate`, `screenshot_ms`, `tree_ms` |
| `run_request` | app -> agent | `id`, `capture_id` (or null), `actions` (1–10) |
| `run_state` | agent -> app | `state` (`running`, `confirming`, `asking`, `paused`, `idle`), `index`, `total`, `reason` |
| `confirm_request` | agent -> app | `id`, `action`, `rule`, `role`, `name`, `program`, `timeout_s` |
| `confirm_response` | app -> agent | `id`, `allow` |
| `pause` / `resume` | app -> agent | — (`pause` is ignored while a question is open) |
| `stop` / `stopped` | app -> agent / agent -> app | `id` / `id`, `was_running` |
| `run_result` | agent -> app | `id`, `reports` (`action_type`, `outcome`, `risk`, `rule`, `verified`, `ms`) |
| `error` | agent -> app | `code` (`invalid_message`, `protocol_mismatch`, `unauthorized`, `capture_failed`, `busy`, `internal_error`), `detail`, `id` (request it answers, or null) |

Handshake:

```
app                                  agent
 |-- connect ws://127.0.0.1 ----------->|
 |-- hello {v5, token} ---------------->|   must be the first message (5 s limit)
 |<---------------------- hello_ack {v5}|   app shows "Ready"
 |-- capture_request {id} ------------->|
 |<--------------- capture_result {id} -|
```

Anything other than a valid `hello` first, a wrong token (constant-time comparison) or a
wrong version gets `error` (`unauthorized` / `protocol_mismatch`) and the connection is
closed. After authentication, invalid messages get `invalid_message` and the connection
stays open.

## Planned (later milestones)

- **M5 — voice**, **M6 — evals** and [cost reduction](#cost-reduction-m6).
- **Gemini and own-model adapters**, behind the same `AgentModel` interface.
- **Phase 2 — cloud proxy** (`apps/server`, FastAPI) holds API keys, login and usage limits.
  Until then keys come from a local `.env` (development only).

## Security boundaries

- Network: the agent listens on loopback only and requires the per-session token; outbound
  HTTPS only to the model and STT APIs.
- Renderer: no Node.js access; only the preload API.
- Secrets: `.env` only (git-ignored); a pre-commit hook blocks `.env` files and key-like strings.
- Data: screenshots and audio live in memory for the current task only; screenshots go to disk
  only with `DEBUG_LOGGING=true`. With the Claude model they are sent to Anthropic.
