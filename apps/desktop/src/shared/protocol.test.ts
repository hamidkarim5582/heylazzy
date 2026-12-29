import { describe, expect, it } from 'vitest';
import { parseMessage, serializeMessage } from './protocol';
import type { CaptureResult, Message } from './protocol';

const RESULT: CaptureResult = {
  type: 'capture_result',
  id: 4,
  screenshot_png_base64: 'iVBORw0KGgo=',
  geometry: {
    monitor_left: -1920,
    monitor_top: 0,
    monitor_width: 1920,
    monitor_height: 1080,
    image_width: 1280,
    image_height: 720,
    scale_x: 2 / 3,
    scale_y: 2 / 3,
  },
  tree_text: '# 1 elements\n[1] Window "W" @(0,0,1280,720)',
  tree_status: 'limit',
  element_count: 1,
  tree_tokens_estimate: 14,
  screenshot_ms: 45.2,
  tree_ms: 310.7,
};

describe('protocol', () => {
  it('round-trips every message type', () => {
    const messages: Message[] = [
      { type: 'hello', client: 'desktop', protocol_version: 2, token: 't'.repeat(64) },
      { type: 'hello_ack', agent_version: '0.1.0', protocol_version: 2 },
      { type: 'ping', id: 1 },
      { type: 'pong', id: 1 },
      { type: 'capture_request', id: 4, delay_ms: 3000 },
      RESULT,
      { type: 'error', code: 'invalid_message', detail: 'bad', id: null },
      { type: 'error', code: 'capture_failed', detail: '', id: 4 },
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
    '{"type":"hello","client":"x","protocol_version":2}',
    '{"type":"capture_result","id":1}',
  ])('rejects %s', (raw) => {
    expect(parseMessage(raw)).toBeNull();
  });

  it('rejects a capture result with a broken geometry or status', () => {
    const badGeometry = { ...RESULT, geometry: { ...RESULT.geometry, scale_x: 'big' } };
    const badStatus = { ...RESULT, tree_status: 'unknown' };
    expect(parseMessage(JSON.stringify(badGeometry))).toBeNull();
    expect(parseMessage(JSON.stringify(badStatus))).toBeNull();
  });

  it('fills a missing error detail and id', () => {
    expect(parseMessage('{"type":"error","code":"unauthorized"}')).toEqual({
      type: 'error',
      code: 'unauthorized',
      detail: '',
      id: null,
    });
  });
});
