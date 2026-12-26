import { describe, expect, it } from 'vitest';
import { parseMessage, serializeMessage } from './protocol';
import type { Message } from './protocol';

describe('protocol', () => {
  it('round-trips every message type', () => {
    const messages: Message[] = [
      { type: 'hello', client: 'desktop', protocol_version: 1 },
      { type: 'hello_ack', agent_version: '0.1.0', protocol_version: 1 },
      { type: 'ping', id: 1 },
      { type: 'pong', id: 1 },
      { type: 'error', code: 'invalid_message', detail: 'bad' },
    ];
    for (const message of messages) {
      expect(parseMessage(serializeMessage(message))).toEqual(message);
    }
  });

  it.each([
    'not json',
    '[]',
    'null',
    '{}',
    '{"type":"launch_missiles"}',
    '{"type":"ping"}',
    '{"type":"ping","id":"1"}',
    '{"type":"error","code":"made_up"}',
  ])('rejects %s', (raw) => {
    expect(parseMessage(raw)).toBeNull();
  });

  it('fills a missing error detail with an empty string', () => {
    expect(parseMessage('{"type":"error","code":"internal_error"}')).toEqual({
      type: 'error',
      code: 'internal_error',
      detail: '',
    });
  });
});
