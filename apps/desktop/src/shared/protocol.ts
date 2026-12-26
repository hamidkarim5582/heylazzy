// JSON messages exchanged with the Python agent over the local WebSocket.
// Mirror of agent/agent/protocol.py — change both files together.

export const PROTOCOL_VERSION = 1;

export interface Hello {
  type: 'hello';
  client: string;
  protocol_version: number;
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

export type ErrorCode = 'invalid_message' | 'protocol_mismatch' | 'internal_error';

export interface ErrorMessage {
  type: 'error';
  code: ErrorCode;
  detail: string;
}

export type Message = Hello | HelloAck | Ping | Pong | ErrorMessage;

const ERROR_CODES: readonly string[] = ['invalid_message', 'protocol_mismatch', 'internal_error'];

type Fields = Record<string, unknown>;

function isFields(value: unknown): value is Fields {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

const isInt = (value: unknown): value is number => Number.isInteger(value);
const isString = (value: unknown): value is string => typeof value === 'string';

function toMessage(fields: Fields): Message | null {
  switch (fields.type) {
    case 'hello':
      return isString(fields.client) && isInt(fields.protocol_version)
        ? { type: 'hello', client: fields.client, protocol_version: fields.protocol_version }
        : null;
    case 'hello_ack':
      return isString(fields.agent_version) && isInt(fields.protocol_version)
        ? {
            type: 'hello_ack',
            agent_version: fields.agent_version,
            protocol_version: fields.protocol_version,
          }
        : null;
    case 'ping':
    case 'pong':
      return isInt(fields.id) ? { type: fields.type, id: fields.id } : null;
    case 'error':
      return isString(fields.code) && ERROR_CODES.includes(fields.code)
        ? {
            type: 'error',
            code: fields.code as ErrorCode,
            detail: isString(fields.detail) ? fields.detail : '',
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
