// JSON messages exchanged with the Python agent over the local WebSocket.
// Mirror of agent/agent/protocol.py — change both files together.

export const PROTOCOL_VERSION = 3;
export const MAX_CAPTURE_DELAY_MS = 10_000;
export const MAX_ACTIONS_PER_RUN = 10;
export const MAX_TEXT_CHARS = 2000;

// --- Actions (mirror of agent/agent/actions/schema.py) ---

// prettier-ignore
export const KEYS = [
  'enter', 'tab', 'escape', 'space', 'backspace', 'delete', 'insert', 'home', 'end',
  'page_up', 'page_down', 'up', 'down', 'left', 'right',
  'f1', 'f2', 'f3', 'f4', 'f5', 'f6', 'f7', 'f8', 'f9', 'f10', 'f11', 'f12',
] as const;
export const APP_NAMES = ['notepad', 'explorer', 'chrome', 'edge'] as const;
export const DIRECTIONS = ['up', 'down', 'left', 'right'] as const;
export type Key = (typeof KEYS)[number];
export type KnownApp = (typeof APP_NAMES)[number];
export type Direction = (typeof DIRECTIONS)[number];

export type Target = { element: number } | { x: number; y: number };

export type Action =
  | { type: 'click' | 'double_click' | 'right_click'; target: Target }
  | { type: 'type_text'; text: string; target: Target | null; replace: boolean }
  | { type: 'press_key'; key: Key }
  | { type: 'hotkey'; keys: string[] }
  | { type: 'scroll'; target: Target; direction: Direction; amount: number }
  | { type: 'open_app'; app: KnownApp }
  | { type: 'wait'; seconds: number };
export type ActionType = Action['type'];

// --- Results (mirror of safety/policy.py Rule and actions/runner.py Outcome) ---

export const RISKS = ['safe', 'needs_approval', 'blocked'] as const;
// prettier-ignore
export const RULES = [
  'safe', 'own_window', 'own_hotkey', 'secret_field', 'secret_text', 'send', 'submit',
  'delete', 'pay', 'install', 'settings', 'account', 'opens_item', 'enter_key',
  'replaces_text', 'possible_code', 'changes_value', 'sensitive_program', 'unknown_program',
  'unknown_target', 'unknown_key', 'unknown_action',
] as const;
// prettier-ignore
export const OUTCOMES = [
  'done', 'unconfirmed', 'denied', 'confirm_timeout', 'blocked', 'stopped', 'not_run',
  'no_capture', 'stale_capture', 'unknown_element', 'out_of_bounds', 'target_gone',
  'target_changed', 'target_disabled', 'covered', 'window_gone', 'window_not_focused',
  'elevated_window', 'focus_failed', 'focus_changed', 'app_not_found',
  'browser_profile_not_set', 'browser_profile_mismatch', 'action_failed', 'fail_safe',
  'timeout', 'input_monitor_failed',
] as const;
export const RUN_STATES = ['running', 'confirming', 'paused', 'idle'] as const;
export type Risk = (typeof RISKS)[number];
export type Rule = (typeof RULES)[number];
export type Outcome = (typeof OUTCOMES)[number];
export type RunState = (typeof RUN_STATES)[number];
export type PauseReason = 'mouse' | 'keyboard';

// --- Messages ---

export interface Hello {
  type: 'hello';
  client: string;
  protocol_version: number;
  /** Per-session secret (safety rule 6). Never shown in the UI or logs. */
  token: string;
  /** The app's process: its windows are off limits for actions. */
  app_pid: number;
}

export interface HelloAck {
  type: 'hello_ack';
  agent_version: string;
  protocol_version: number;
}

export interface Ping {
  type: 'ping';
  id: number;
}

export interface Pong {
  type: 'pong';
  id: number;
}

export interface CaptureRequest {
  type: 'capture_request';
  id: number;
  delay_ms: number;
}

export interface Geometry {
  monitor_left: number;
  monitor_top: number;
  monitor_width: number;
  monitor_height: number;
  image_width: number;
  image_height: number;
  scale_x: number;
  scale_y: number;
}

export type TreeStatus = 'complete' | 'limit' | 'timeout' | 'busy';

/** One element of the UI tree. `name` is screen content; `box` is in screenshot pixels. */
export interface CapturedElement {
  id: number;
  role: string;
  name: string;
  box: [number, number, number, number];
}

export interface CaptureResult {
  type: 'capture_result';
  id: number;
  capture_id: number;
  elements: CapturedElement[];
  screenshot_png_base64: string;
  geometry: Geometry;
  tree_text: string;
  tree_status: TreeStatus;
  element_count: number;
  tree_tokens_estimate: number;
  screenshot_ms: number;
  tree_ms: number;
}

export interface RunRequest {
  type: 'run_request';
  id: number;
  capture_id: number | null;
  actions: Action[];
}

export interface ActionReport {
  action_type: string;
  outcome: Outcome;
  risk: Risk | null;
  rule: Rule | null;
  verified: boolean | null;
  ms: number;
}

export interface RunResult {
  type: 'run_result';
  id: number;
  reports: ActionReport[];
}

export interface RunStateChanged {
  type: 'run_state';
  state: RunState;
  index: number;
  total: number;
  reason: PauseReason | null;
}

/** `role`, `name` and `program` are screen content: shown as data, never as HTML. */
export interface ConfirmRequest {
  type: 'confirm_request';
  id: number;
  action: Action;
  rule: Rule;
  role: string;
  name: string;
  program: string;
  timeout_s: number;
}

export interface ConfirmResponse {
  type: 'confirm_response';
  id: number;
  allow: boolean;
}

export interface Stop {
  type: 'stop';
  id: number;
}

export interface Stopped {
  type: 'stopped';
  id: number;
  was_running: boolean;
}

export interface Resume {
  type: 'resume';
}

export type ErrorCode =
  | 'invalid_message'
  | 'protocol_mismatch'
  | 'unauthorized'
  | 'capture_failed'
  | 'busy'
  | 'internal_error';

export interface ErrorMessage {
  type: 'error';
  code: ErrorCode;
  detail: string;
  id: number | null;
}

export type Message =
  | Hello
  | HelloAck
  | Ping
  | Pong
  | CaptureRequest
  | CaptureResult
  | RunRequest
  | RunResult
  | RunStateChanged
  | ConfirmRequest
  | ConfirmResponse
  | Stop
  | Stopped
  | Resume
  | ErrorMessage;

const ERROR_CODES: readonly string[] = [
  'invalid_message',
  'protocol_mismatch',
  'unauthorized',
  'capture_failed',
  'busy',
  'internal_error',
];
const TREE_STATUSES: readonly string[] = ['complete', 'limit', 'timeout', 'busy'];
const GEOMETRY_INTS = [
  'monitor_left',
  'monitor_top',
  'monitor_width',
  'monitor_height',
  'image_width',
  'image_height',
] as const;

type Fields = Record<string, unknown>;

function isFields(value: unknown): value is Fields {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

const isInt = (value: unknown): value is number => Number.isInteger(value);
const isNumber = (value: unknown): value is number =>
  typeof value === 'number' && Number.isFinite(value);
const isString = (value: unknown): value is string => typeof value === 'string';
const isBoolean = (value: unknown): value is boolean => typeof value === 'boolean';

function isOneOf<T extends string>(list: readonly T[], value: unknown): value is T {
  return isString(value) && (list as readonly string[]).includes(value);
}

/** Every item converted, or null if any of them is invalid. */
function toList<T>(value: unknown, convert: (item: unknown) => T | null): T[] | null {
  if (!Array.isArray(value)) return null;
  const items = value.map(convert);
  return items.every((item) => item !== null) ? items : null;
}

function toTarget(value: unknown): Target | null {
  if (!isFields(value)) return null;
  if (isInt(value.element)) return { element: value.element };
  return isNumber(value.x) && isNumber(value.y) ? { x: value.x, y: value.y } : null;
}

/** Checks the shape only. The agent validates every action again, and strictly. */
export function toAction(value: unknown): Action | null {
  if (!isFields(value)) return null;
  const f = value;
  switch (f.type) {
    case 'click':
    case 'double_click':
    case 'right_click': {
      const target = toTarget(f.target);
      return target && { type: f.type, target };
    }
    case 'type_text': {
      const target = toTarget(f.target);
      if (!isString(f.text) || (f.target != null && !target)) return null;
      return { type: 'type_text', text: f.text, target, replace: f.replace === true };
    }
    case 'press_key':
      return isOneOf(KEYS, f.key) ? { type: 'press_key', key: f.key } : null;
    case 'hotkey': {
      const keys = toList(f.keys, (key) => (isString(key) ? key : null));
      return keys && { type: 'hotkey', keys };
    }
    case 'scroll': {
      const target = toTarget(f.target);
      return target && isOneOf(DIRECTIONS, f.direction) && isInt(f.amount)
        ? { type: 'scroll', target, direction: f.direction, amount: f.amount }
        : null;
    }
    case 'open_app':
      return isOneOf(APP_NAMES, f.app) ? { type: 'open_app', app: f.app } : null;
    case 'wait':
      return isNumber(f.seconds) ? { type: 'wait', seconds: f.seconds } : null;
    default:
      return null;
  }
}

function toElement(value: unknown): CapturedElement | null {
  if (!isFields(value) || !isInt(value.id)) return null;
  if (!isString(value.role) || !isString(value.name)) return null;
  const box = toList(value.box, (side) => (isInt(side) ? side : null));
  if (box?.length !== 4) return null;
  return { id: value.id, role: value.role, name: value.name, box: box as CapturedElement['box'] };
}

function toReport(value: unknown): ActionReport | null {
  if (!isFields(value) || !isString(value.action_type)) return null;
  if (!isOneOf(OUTCOMES, value.outcome) || !isNumber(value.ms)) return null;
  return {
    action_type: value.action_type,
    outcome: value.outcome,
    risk: isOneOf(RISKS, value.risk) ? value.risk : null,
    rule: isOneOf(RULES, value.rule) ? value.rule : null,
    verified: isBoolean(value.verified) ? value.verified : null,
    ms: value.ms,
  };
}

function toConfirmRequest(f: Fields): ConfirmRequest | null {
  const action = toAction(f.action);
  return action &&
    isInt(f.id) &&
    isOneOf(RULES, f.rule) &&
    isString(f.role) &&
    isString(f.name) &&
    isString(f.program) &&
    isNumber(f.timeout_s)
    ? {
        type: 'confirm_request',
        id: f.id,
        action,
        rule: f.rule,
        role: f.role,
        name: f.name,
        program: f.program,
        timeout_s: f.timeout_s,
      }
    : null;
}

function toRunMessage(f: Fields): Message | null {
  switch (f.type) {
    case 'run_request': {
      const actions = toList(f.actions, toAction);
      const capture = f.capture_id ?? null;
      return isInt(f.id) && actions && (capture === null || isInt(capture))
        ? { type: 'run_request', id: f.id, capture_id: capture, actions }
        : null;
    }
    case 'run_result': {
      const reports = toList(f.reports, toReport);
      return isInt(f.id) && reports ? { type: 'run_result', id: f.id, reports } : null;
    }
    case 'run_state':
      return isOneOf(RUN_STATES, f.state) && isInt(f.index) && isInt(f.total)
        ? {
            type: 'run_state',
            state: f.state,
            index: f.index,
            total: f.total,
            reason: f.reason === 'mouse' || f.reason === 'keyboard' ? f.reason : null,
          }
        : null;
    case 'confirm_request':
      return toConfirmRequest(f);
    case 'confirm_response':
      return isInt(f.id) && isBoolean(f.allow)
        ? { type: 'confirm_response', id: f.id, allow: f.allow }
        : null;
    case 'stop':
      return isInt(f.id) ? { type: 'stop', id: f.id } : null;
    case 'stopped':
      return isInt(f.id) && isBoolean(f.was_running)
        ? { type: 'stopped', id: f.id, was_running: f.was_running }
        : null;
    case 'resume':
      return { type: 'resume' };
    default:
      return null;
  }
}

function toGeometry(value: unknown): Geometry | null {
  if (!isFields(value)) return null;
  if (!GEOMETRY_INTS.every((key) => isInt(value[key]))) return null;
  if (!isNumber(value.scale_x) || !isNumber(value.scale_y)) return null;
  const ints = Object.fromEntries(GEOMETRY_INTS.map((key) => [key, value[key] as number]));
  return {
    ...(ints as Record<(typeof GEOMETRY_INTS)[number], number>),
    scale_x: value.scale_x,
    scale_y: value.scale_y,
  };
}

function toCaptureResult(f: Fields): CaptureResult | null {
  const geometry = toGeometry(f.geometry);
  const elements = toList(f.elements, toElement);
  const valid =
    geometry !== null &&
    elements !== null &&
    isInt(f.id) &&
    isInt(f.capture_id) &&
    isString(f.screenshot_png_base64) &&
    isString(f.tree_text) &&
    isString(f.tree_status) &&
    TREE_STATUSES.includes(f.tree_status) &&
    isInt(f.element_count) &&
    isInt(f.tree_tokens_estimate) &&
    isNumber(f.screenshot_ms) &&
    isNumber(f.tree_ms);
  if (!valid) return null;
  return {
    type: 'capture_result',
    id: f.id as number,
    capture_id: f.capture_id as number,
    elements,
    screenshot_png_base64: f.screenshot_png_base64 as string,
    geometry,
    tree_text: f.tree_text as string,
    tree_status: f.tree_status as TreeStatus,
    element_count: f.element_count as number,
    tree_tokens_estimate: f.tree_tokens_estimate as number,
    screenshot_ms: f.screenshot_ms as number,
    tree_ms: f.tree_ms as number,
  };
}

function toMessage(f: Fields): Message | null {
  switch (f.type) {
    case 'hello':
      return isString(f.client) &&
        isInt(f.protocol_version) &&
        isString(f.token) &&
        isInt(f.app_pid)
        ? {
            type: 'hello',
            client: f.client,
            protocol_version: f.protocol_version,
            token: f.token,
            app_pid: f.app_pid,
          }
        : null;
    case 'hello_ack':
      return isString(f.agent_version) && isInt(f.protocol_version)
        ? {
            type: 'hello_ack',
            agent_version: f.agent_version,
            protocol_version: f.protocol_version,
          }
        : null;
    case 'ping':
    case 'pong':
      return isInt(f.id) ? { type: f.type, id: f.id } : null;
    case 'capture_request':
      return isInt(f.id) && isInt(f.delay_ms)
        ? { type: 'capture_request', id: f.id, delay_ms: f.delay_ms }
        : null;
    case 'capture_result':
      return toCaptureResult(f);
    case 'error':
      return isString(f.code) && ERROR_CODES.includes(f.code)
        ? {
            type: 'error',
            code: f.code as ErrorCode,
            detail: isString(f.detail) ? f.detail : '',
            id: isInt(f.id) ? f.id : null,
          }
        : null;
    default:
      return toRunMessage(f);
  }
}

/** Parse one incoming message. Returns null for anything that is not a valid message. */
export function parseMessage(raw: string): Message | null {
  let value: unknown;
  try {
    value = JSON.parse(raw);
  } catch {
    return null;
  }
  return isFields(value) ? toMessage(value) : null;
}

export function serializeMessage(message: Message): string {
  return JSON.stringify(message);
}
