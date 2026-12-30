// User-facing text, kept out of components so it can be translated later.
import type { AgentStatus } from './agentStatus';
import type {
  AppSettings,
  CaptureErrorCode,
  RunErrorCode,
  SaveSettingsResult,
  StopOutcome,
} from './ipc';
import type {
  Action,
  ActionType,
  ConfirmRequest,
  KnownApp,
  ModelAction,
  Outcome,
  PauseReason,
  Phase,
  Problem,
  Risk,
  Rule,
  StepOutcome,
  TaskEnd,
  TaskStep,
  TreeStatus,
} from './protocol';

export const strings = {
  agentStatus: {
    connecting: 'Connecting to agent…',
    connected: 'Ready',
    disconnected: 'Agent not connected',
    rejected: 'Agent refused the connection',
  } satisfies Record<AgentStatus, string>,
  agentHint: {
    disconnected: 'The app starts the agent itself. If it does not connect, check the terminal.',
    rejected:
      'Session token or version mismatch. Restart the app (and the agent, if started by hand).',
  } satisfies Partial<Record<AgentStatus, string>>,
  nav: {
    label: 'Main',
    home: 'Home',
    history: 'History',
    settings: 'Settings',
    developer: 'Developer',
  },
  history: {
    title: 'History',
    clear: 'Clear history',
    kept: 'Kept until you close HeyLazzy. Pictures of your screen are never saved here.',
    empty: 'No tasks yet. Start one from Home.',
    again: 'Do it again',
    practice: 'practice, no cost',
  },
  settings: {
    title: 'Settings',
    model: 'Who does the thinking',
    modelHint: 'Practice replays example scripts. It is free and uses no AI.',
    models: {
      scripted: 'Practice (no AI)',
      claude: 'Claude',
    } satisfies Record<NonNullable<AppSettings['model']>, string>,
    budget: 'Most a task may cost',
    budgetHint: 'I stop before a step that could go over this.',
    less: 'Lower the limit',
    more: 'Raise the limit',
    animations: 'Animations',
    animationsHint: 'The moving background. It always rests while you use another program.',
    on: 'On',
    off: 'Off',
    talk: 'Hold to talk',
    talkHint: 'Arrives with voice. It will work from any program.',
    talkKeys: 'Ctrl + Space',
    stop: 'Stop everything',
    stopHint: 'Always on. It cannot be turned off.',
    stopKeys: 'Ctrl + Alt + S',
    problems: {
      busy: 'Not changed: a task is running. Stop it first.',
      manual: 'Not changed: the agent was started by hand, so change this in its terminal.',
      failed: 'Not changed: the settings could not be saved.',
    } satisfies Record<Exclude<SaveSettingsResult, 'ok'>, string>,
  },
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
    asking: 'HeyLazzy has a question',
    askingHint: 'Please answer in the HeyLazzy window.',
    pausedBy: {
      mouse: 'You moved the mouse.',
      keyboard: 'You used the keyboard.',
      button: 'You pressed Pause.',
    } satisfies Record<PauseReason, string>,
    stop: 'Stop',
    stopHint: 'Ctrl+Alt+S',
    pause: 'Pause',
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
    suspicious_screen:
      'The screen shows text that tries to give HeyLazzy orders. Allow only what you asked for.',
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
  task: {
    title: 'What should I do for you?',
    placeholder: 'Type a task in English or Urdu',
    practicePlaceholder: 'Pick an example below',
    task: 'Your task',
    ideasTitle: 'Try one of these',
    ideas: [
      { task: 'Open Notepad and write a greeting', where: 'Notepad' },
      { task: 'Downloads folder kholo', where: 'File Explorer' },
      { task: 'Notepad mein kal ki list likho', where: 'Notepad' },
    ],
    promise: 'I ask before I send, delete, buy or replace anything. Move your mouse to pause me.',
    talk: 'Talk',
    talkLater: 'Voice arrives in the next milestone. For now, please type or pick an example.',
    noScripts: 'No usable scripts were found in agent/scripts. The terminal says why.',
    start: 'Start',
    working: 'Working…',
    liveModel: (name: string, budget: string, steps: number): string =>
      `Press Enter to start. Model: ${name} · stops at ${budget} or ${String(steps)} steps`,
    scriptedModel: 'Practice mode: steps come from an example script. No AI and no cost.',
    simulated: 'simulated',
    stepCount: (steps: number): string => `${String(steps)} ${steps === 1 ? 'step' : 'steps'}`,
    tokenCount: (tokens: number): string => `${String(tokens)} tokens`,
    accountTitle: 'Is this the separate test account?',
    accountText: (account: string): string =>
      `An AI will use the mouse and keyboard of the Windows account “${account}”. During development this must be a separate test account without your own files and sign-ins (docs/live-test-account.md).`,
    accountCheck: (account: string): string => `“${account}” is my separate test account`,
    accountConfirm: 'Confirm',
    accountFailed: 'The confirmation could not be saved. Restart the app and try again.',
    questionTitle: 'HeyLazzy asks',
    answer: 'Answer',
    endTask: 'End task',
    secretHint:
      'Do not type it here. Enter it yourself in the other program, then come back and press the button.',
    secretDone: 'I have entered it',
    refusedHint:
      'Your answer looked like a password, card number or code, so it was thrown away. Never give these to HeyLazzy.',
    step: 'Step',
    saw: 'Saw',
    decided: 'Decided',
    did: 'Did',
    elements: 'elements',
    suspicious: 'This screen contains text that tries to give HeyLazzy orders. It is ignored.',
    actions: {
      ask_user: 'Ask you',
      done: 'Finish',
    },
    phases: {
      looking: 'Looking at the screen…',
      thinking: 'Thinking…',
      acting: 'Acting…',
      finished: 'Finished',
    } satisfies Record<Phase, string>,
    outcomes: {
      invalid_action: 'The model asked for something that cannot be done',
      answered: 'You answered',
      user_took_over: 'Not done: you used the mouse or keyboard, so it looks again',
    } satisfies Record<Exclude<StepOutcome, Outcome>, string>,
    ends: {
      done: 'Task finished',
      stopped: 'Stopped by you',
      step_limit: 'Stopped: the task needed too many steps',
      too_many_failures: 'Stopped: three steps in a row did not work',
      budget: 'Stopped: the next step could have gone over the budget for one task',
      no_answer: 'Ended: the question was not answered',
      model_error: 'Stopped: the model could not go on',
      capture_failed: 'Stopped: the screen could not be read',
      input_monitor_failed:
        'Not started: the input hook was refused (see "Antivirus and the input hook" in the README)',
      internal_error: 'Stopped: something went wrong in the agent',
      not_started: 'Not started',
    } satisfies Record<TaskEnd, string>,
    problems: {
      missing_api_key:
        'There is no API key. Add ANTHROPIC_API_KEY to the .env file in the project folder and restart the app, or choose Practice in Settings to try it without an AI.',
      model_not_available: 'This model is not built yet. Choose Practice or Claude in Settings.',
      account_not_confirmed: 'Please confirm first that this is the separate test account.',
      unknown_script: 'Pick one of the examples.',
      invalid_script: 'The script has a mistake. The terminal says where.',
      busy: 'Something else is still running.',
      empty_task: 'Please write what HeyLazzy should do.',
      bad_api_key: 'Anthropic did not accept the API key. Check ANTHROPIC_API_KEY in .env.',
      no_credit: 'The Anthropic account has no credit left.',
      rate_limited: 'The AI service is busy or your limit is reached. Try again in a minute.',
      offline: 'The AI service could not be reached. Check the internet connection.',
      refused: 'The AI declined to continue with this task.',
      model_failed: 'The AI service answered with an error.',
      script_wrong_window:
        'The window this script needs was not in front. Open it, go back to HeyLazzy and start again.',
      script_target_missing: 'The script did not find what it wanted to use in the window.',
    } satisfies Record<Problem, string>,
  },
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

export function formatBudget(usd: number): string {
  return `$${usd.toFixed(2)}`;
}

export function formatCost(usd: number): string {
  return `$${usd.toFixed(4)}`;
}

function describeTarget(action: ModelAction): string {
  if (!('target' in action) || !action.target) return '';
  const { target } = action;
  return 'element' in target
    ? ` [${String(target.element)}]`
    : ` (${String(Math.round(target.x))}, ${String(Math.round(target.y))})`;
}

/** What a step decided to do, in a few words. */
export function describeDecision(action: ModelAction): string {
  switch (action.type) {
    case 'ask_user':
      return `${strings.task.actions.ask_user}: ${quoted(action.question)}`;
    case 'done':
      return strings.task.actions.done;
    case 'type_text':
      return `${strings.actions.types.type_text} ${quoted(action.text)}${describeTarget(action)}`;
    case 'press_key':
      return `${strings.actions.types.press_key} ${action.key}`;
    case 'hotkey':
      return `${strings.actions.types.hotkey} ${action.keys.join('+')}`;
    case 'open_app':
      return `${strings.actions.types.open_app}: ${strings.actions.apps[action.app]}`;
    case 'wait':
      return `${strings.actions.types.wait} ${String(action.seconds)} s`;
    default:
      return `${strings.actions.types[action.type]}${describeTarget(action)}`;
  }
}

/** What became of a step's action. */
export function describeStepResult(step: TaskStep): string {
  if (!step.outcome) return strings.task.phases[step.phase];
  const outcomes: Record<StepOutcome, string> = { ...strings.outcomes, ...strings.task.outcomes };
  const parts = [outcomes[step.outcome]];
  if (step.risk && step.risk !== 'safe') parts.push(strings.risks[step.risk]);
  if (step.rule && step.rule !== 'safe') parts.push(strings.rules[step.rule]);
  if (step.verified !== null) {
    parts.push(step.verified ? strings.actions.verified : strings.actions.notVerified);
  }
  return parts.join(' · ');
}

/** The window a step saw. */
export function describeScreen(step: TaskStep): string {
  if (!step.program) return strings.task.phases[step.phase];
  const size = `${String(step.elements)} ${strings.task.elements}`;
  return `${quoted(step.window)} (${step.program}, ${size})`;
}
