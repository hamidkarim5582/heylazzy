// User-facing text, kept out of components so it can be translated later.
import type { AgentStatus } from './agentStatus';
import type { CaptureErrorCode, RunErrorCode, StopOutcome } from './ipc';
import type {
  Action,
  ActionType,
  ConfirmRequest,
  KnownApp,
  Outcome,
  PauseReason,
  Risk,
  Rule,
  TreeStatus,
} from './protocol';

export const strings = {
  agentStatus: {
    connecting: 'Connecting to agent…',
    connected: 'Agent connected',
    disconnected: 'Agent not connected',
    rejected: 'Agent refused the connection',
  } satisfies Record<AgentStatus, string>,
  agentHint: {
    disconnected: 'The app starts the agent itself. If it does not connect, check the terminal.',
    rejected:
      'Session token or version mismatch. Restart the app (and the agent, if started by hand).',
  } satisfies Partial<Record<AgentStatus, string>>,
  capture: {
    title: 'Perception debug',
    captureNow: 'Capture screen',
    captureDelayed: 'Capture in 3 s',
    capturing: 'Capturing…',
    delayedHint: 'Switch to the window you want to capture.',
    screenshotAlt: 'Captured screenshot',
    treeTitle: 'UI tree (as the model will see it)',
    errors: {
      not_connected: 'The agent is not connected.',
      timeout: 'The capture took too long.',
      disconnected: 'The agent disconnected during the capture.',
      capture_failed: 'The agent could not capture the screen.',
      busy: 'Actions are running. Stop them first.',
    } satisfies Record<CaptureErrorCode, string>,
    treeStatus: {
      complete: 'complete',
      limit: 'element limit reached',
      timeout: 'time limit reached',
      busy: 'previous read still running',
    } satisfies Record<TreeStatus, string>,
  },
  stopHotkeyTaken:
    'Another program is using Ctrl+Alt+S, so the stop hotkey does not work. Use the Stop button, or close the other program and restart this app.',
  overlay: {
    running: 'Working',
    paused: 'Paused',
    pausedBy: {
      mouse: 'You moved the mouse.',
      keyboard: 'You used the keyboard.',
    } satisfies Record<PauseReason, string>,
    stop: 'Stop',
    stopHint: 'Ctrl+Alt+S',
    resume: 'Resume',
    confirmTitle: 'Allow this action?',
    allow: 'Allow',
    deny: 'Deny',
  },
  actions: {
    title: 'Action debug',
    hint: 'Capture a window first, then pick an element from the list or click the screenshot.',
    action: 'Action',
    target: 'Target',
    noTarget: 'Focused field',
    pickTarget: 'Pick a target…',
    point: 'Point',
    text: 'Text',
    replace: 'Replace existing text',
    key: 'Key',
    hotkey: 'Hotkey (e.g. ctrl+c)',
    direction: 'Direction',
    amount: 'Notches',
    app: 'App',
    seconds: 'Seconds',
    run: 'Run',
    add: 'Add to list',
    runList: 'Run list',
    clear: 'Clear list',
    running: 'Running…',
    stop: 'Stop',
    verified: 'text checked',
    notVerified: 'text not found afterwards',
    errors: {
      not_connected: 'The agent is not connected.',
      disconnected: 'The agent disconnected. Nothing more was done.',
      busy: 'Other actions are still running.',
      invalid: 'These actions are not valid.',
      failed: 'The agent could not run the actions.',
    } satisfies Record<RunErrorCode, string>,
    types: {
      click: 'Click',
      double_click: 'Double-click',
      right_click: 'Right-click',
      type_text: 'Type text',
      press_key: 'Press key',
      hotkey: 'Hotkey',
      scroll: 'Scroll',
      open_app: 'Open app',
      wait: 'Wait',
    } satisfies Record<ActionType, string>,
    apps: {
      notepad: 'Notepad',
      explorer: 'File Explorer',
      chrome: 'Chrome (HeyLazzy Test profile)',
      edge: 'Edge (HeyLazzy Test profile)',
    } satisfies Record<KnownApp, string>,
    stopped: {
      stopped: 'Stopped',
      idle: 'Nothing was running',
      killed: 'The agent did not answer, so it was ended and restarted',
      failed: 'The agent did not confirm the stop',
    } satisfies Record<StopOutcome['how'], string>,
  },
  risks: {
    safe: 'safe',
    needs_approval: 'needs approval',
    blocked: 'blocked',
  } satisfies Record<Risk, string>,
  rules: {
    safe: 'Known safe action.',
    own_window: 'HeyLazzy never operates its own windows.',
    own_hotkey: 'This is one of the HeyLazzy hotkeys.',
    secret_field: 'This field is for a password, card number or code. Please type it yourself.',
    secret_text: 'The text looks like a password, card number or code. Please type it yourself.',
    send: 'This may send or publish something.',
    submit: 'This may submit or confirm something.',
    delete: 'This may delete, move or overwrite something.',
    pay: 'This may buy, order or pay for something.',
    install: 'This may install, download or run software.',
    settings: 'This may change settings.',
    account: 'This may change a password, account or permission.',
    opens_item: 'This opens the item, which could be a program.',
    enter_key: 'Enter or Tab may submit a form or leave the field.',
    replaces_text: 'This replaces the text that is there now.',
    possible_code: 'This number could be a one-time code or PIN.',
    changes_value: 'This may change a value or selection.',
    sensitive_program: 'This program can change the computer.',
    unknown_program: 'HeyLazzy does not know this program yet.',
    unknown_target: 'HeyLazzy does not know what this does.',
    unknown_key: 'HeyLazzy does not know what this key does here.',
    unknown_action: 'HeyLazzy does not know this kind of action.',
  } satisfies Record<Rule, string>,
  outcomes: {
    done: 'Done',
    unconfirmed: 'Sent, but the app did not answer in time',
    denied: 'Denied',
    confirm_timeout: 'Denied: no answer in time',
    blocked: 'Blocked',
    stopped: 'Stopped',
    not_run: 'Not run',
    no_capture: 'Capture a window first',
    stale_capture: 'There is a newer capture: pick the target again',
    unknown_element: 'No such element in the last capture',
    out_of_bounds: 'The point is outside the screenshot',
    target_gone: 'The target is no longer there',
    target_changed: 'The target changed: capture again',
    target_disabled: 'The target is disabled',
    covered: 'Something else is on top of the target',
    window_gone: 'The window was closed',
    window_not_focused: 'Windows did not allow bringing the window to the front',
    elevated_window: 'The window runs as administrator',
    focus_failed: 'The field did not take the keyboard',
    focus_changed: 'The keyboard moved to another place while typing',
    app_not_found: 'The app was not found',
    browser_profile_not_set: 'BROWSER_PROFILE_DIRECTORY is not set, so no browser was started',
    browser_profile_mismatch: 'That profile folder is not the "HeyLazzy Test" profile',
    action_failed: 'The action failed',
    fail_safe: 'The mouse was in a screen corner (emergency stop)',
    timeout: 'It took too long',
    input_monitor_failed:
      'The input hook was refused, so nothing was run (see "Antivirus and the input hook" in the README)',
  } satisfies Record<Outcome, string>,
} as const;

export interface CaptureStatsText {
  screenshotMs: number;
  treeMs: number;
  elements: number;
  tokens: number;
  treeStatus: TreeStatus;
  monitor: string;
  image: string;
  scale: number;
}

export function formatCaptureStats(s: CaptureStatsText): string {
  return [
    `Screenshot ${s.screenshotMs.toFixed(0)} ms`,
    `Tree ${s.treeMs.toFixed(0)} ms`,
    `${String(s.elements)} elements (${strings.capture.treeStatus[s.treeStatus]})`,
    `~${String(s.tokens)} tokens`,
    `Monitor ${s.monitor} → ${s.image} (scale ${s.scale.toFixed(3)})`,
  ].join(' · ');
}

const PREVIEW_CHARS = 80;

/** Quote screen or typed text so its writing direction cannot reorder the sentence. */
function quoted(text: string): string {
  const flat = text.replace(/\s+/g, ' ').trim();
  const short = flat.length > PREVIEW_CHARS ? `${flat.slice(0, PREVIEW_CHARS - 1)}…` : flat;
  return `“\u2068${short}\u2069”`;
}

function subject(request: ConfirmRequest): string {
  if (request.name) return `${quoted(request.name)} (${request.role})`;
  return request.role ? `an unnamed ${request.role}` : 'an unknown target';
}

function describeAction(action: Action, request: ConfirmRequest): string {
  const type = strings.actions.types[action.type];
  switch (action.type) {
    case 'type_text':
      return `${action.replace ? 'Replace the text with' : 'Type'} ${quoted(action.text)} in ${subject(request)}`;
    case 'press_key':
      return `Press ${action.key} on ${subject(request)}`;
    case 'hotkey':
      return `Press ${action.keys.join('+')} on ${subject(request)}`;
    case 'open_app':
      return `Open ${strings.actions.apps[action.app]}`;
    case 'wait':
      return `Wait ${String(action.seconds)} s`;
    default:
      return `${type} ${subject(request)}`;
  }
}

/** The confirmation dialog's one-line description. */
export function describeConfirmation(request: ConfirmRequest): string {
  const where = request.program ? ` in ${request.program}` : '';
  return `${describeAction(request.action, request)}${where}`;
}
