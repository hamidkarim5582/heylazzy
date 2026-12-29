import { describe, expect, it } from 'vitest';
import { parseMessage, serializeMessage } from './protocol';
import type { Action, ActionReport, CaptureResult, ConfirmRequest, Message } from './protocol';
import { describeConfirmation } from './strings';

const RESULT: CaptureResult = {
  type: 'capture_result',
  id: 4,
  capture_id: 2,
  elements: [{ id: 1, role: 'Button', name: 'Go', box: [0, 0, 10, 20] }],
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

const ACTIONS: Action[] = [
  { type: 'click', target: { element: 3 } },
  { type: 'right_click', target: { x: 1.5, y: 2 } },
  { type: 'type_text', text: 'سلام', target: null, replace: false },
  { type: 'press_key', key: 'enter' },
  { type: 'hotkey', keys: ['ctrl', 'c'] },
  { type: 'scroll', target: { element: 3 }, direction: 'down', amount: 3 },
  { type: 'open_app', app: 'notepad' },
  { type: 'wait', seconds: 1 },
];

const REPORT: ActionReport = {
  action_type: 'click',
  outcome: 'denied',
  risk: 'needs_approval',
  rule: 'send',
  verified: null,
  ms: 12.5,
};

const CONFIRM: ConfirmRequest = {
  type: 'confirm_request',
  id: 6,
  action: { type: 'click', target: { element: 3 } },
  rule: 'send',
  role: 'Button',
  name: 'Send',
  program: 'chrome.exe',
  timeout_s: 60,
};

// Characters around screen text that keep its writing direction to itself.
const OPEN = String.fromCharCode(0x2068);
const CLOSE = String.fromCharCode(0x2069);

describe('describeConfirmation', () => {
  const plain = (request: ConfirmRequest): string =>
    describeConfirmation(request).replaceAll(OPEN, '').replaceAll(CLOSE, '');

  it('says in one line what will happen, and where', () => {
    expect(plain(CONFIRM)).toBe('Click “Send” (Button) in chrome.exe');
    expect(plain({ ...CONFIRM, name: '', role: '' })).toBe('Click an unknown target in chrome.exe');
    const typing: Action = { type: 'type_text', text: 'a b', target: null, replace: false };
    expect(plain({ ...CONFIRM, action: typing })).toBe(
      'Type “a b” in “Send” (Button) in chrome.exe',
    );
  });

  it('isolates the direction of screen text', () => {
    const urdu = describeConfirmation({ ...CONFIRM, name: 'بھیجیں' });
    expect(urdu).toContain(`“${OPEN}بھیجیں${CLOSE}”`);
  });
});

describe('protocol', () => {
  it('round-trips every message type', () => {
    const messages: Message[] = [
      {
        type: 'hello',
        client: 'desktop',
        protocol_version: 3,
        token: 't'.repeat(64),
        app_pid: 12,
      },
      { type: 'hello_ack', agent_version: '0.1.0', protocol_version: 2 },
      { type: 'ping', id: 1 },
      { type: 'pong', id: 1 },
      { type: 'capture_request', id: 4, delay_ms: 3000 },
      RESULT,
      { type: 'error', code: 'invalid_message', detail: 'bad', id: null },
      { type: 'error', code: 'capture_failed', detail: '', id: 4 },
      { type: 'run_request', id: 5, capture_id: null, actions: ACTIONS },
      { type: 'run_result', id: 5, reports: [REPORT] },
      { type: 'run_state', state: 'paused', index: 1, total: 2, reason: 'keyboard' },
      CONFIRM,
      { type: 'confirm_response', id: 6, allow: false },
      { type: 'stop', id: 7 },
      { type: 'stopped', id: 7, was_running: true },
      { type: 'resume' },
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
    '{"type":"confirm_response","id":1,"allow":"yes"}',
    '{"type":"run_request","id":1,"actions":[{"type":"format_disk"}]}',
    '{"type":"run_request","id":1,"actions":[{"type":"click"}]}',
    '{"type":"run_result","id":1,"reports":[{"action_type":"click","outcome":"?","ms":1}]}',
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
