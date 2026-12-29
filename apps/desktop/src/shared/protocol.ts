// JSON messages exchanged with the Python agent over the local WebSocket.
// Mirror of agent/agent/protocol.py — change both files together.

export const PROTOCOL_VERSION = 2;
export const MAX_CAPTURE_DELAY_MS = 10_000;

export interface Hello {
  type: 'hello';
  client: string;
  protocol_version: number;
  /** Per-session secret (safety rule 6). Never shown in the UI or logs. */
  token: string;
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

export interface CaptureResult {
  type: 'capture_result';
  id: number;
  screenshot_png_base64: string;
  geometry: Geometry;
  tree_text: string;
  tree_status: TreeStatus;
  element_count: number;
  tree_tokens_estimate: number;
  screenshot_ms: number;
  tree_ms: number;
}

export type ErrorCode =
  'invalid_message' | 'protocol_mismatch' | 'unauthorized' | 'capture_failed' | 'internal_error';

export interface ErrorMessage {
  type: 'error';
  code: ErrorCode;
  detail: string;
  id: number | null;
}

export type Message =
  Hello | HelloAck | Ping | Pong | CaptureRequest | CaptureResult | ErrorMessage;

const ERROR_CODES: readonly string[] = [
  'invalid_message',
  'protocol_mismatch',
  'unauthorized',
  'capture_failed',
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
  const valid =
    geometry !== null &&
    isInt(f.id) &&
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
      return isString(f.client) && isInt(f.protocol_version) && isString(f.token)
        ? { type: 'hello', client: f.client, protocol_version: f.protocol_version, token: f.token }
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
      return null;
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
