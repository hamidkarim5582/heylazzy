import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { AgentStatus } from '../src/shared/agentStatus';
import type {
  Action,
  CaptureResult,
  ConfirmRequest,
  ModelInfo,
  RunStateChanged,
} from '../src/shared/protocol';
import { PROTOCOL_VERSION } from '../src/shared/protocol';
import { AgentBridge, agentUrl, clampDelay } from './agentBridge';
import type { OpenSocket, SocketHandlers } from './agentBridge';

const TOKEN = 'a'.repeat(64);
const MODEL: ModelInfo = {
  name: 'claude',
  live: true,
  problem: null,
  account: 'lazzytest',
  account_confirmed: false,
  budget_usd: 0.5,
  max_steps: 25,
  scripts: [],
};

interface FakeSocket {
  url: string;
  handlers: SocketHandlers;
  sent: string[];
  closed: boolean;
}

interface Setup {
  bridge: AgentBridge;
  sockets: FakeSocket[];
  statuses: AgentStatus[];
  states: RunStateChanged[];
  confirms: ConfirmRequest[];
}

function setup(): Setup {
  const states: RunStateChanged[] = [];
  const confirms: ConfirmRequest[] = [];
  const sockets: FakeSocket[] = [];
  const statuses: AgentStatus[] = [];
  const openSocket: OpenSocket = (url, handlers) => {
    const socket: FakeSocket = { url, handlers, sent: [], closed: false };
    sockets.push(socket);
    return {
      send: (data) => socket.sent.push(data),
      close: () => {
        socket.closed = true;
      },
    };
  };
  const bridge = new AgentBridge({
    url: 'ws://127.0.0.1:8765',
    token: TOKEN,
    appPid: 4321,
    onRunState: (state) => states.push(state),
    onConfirmRequest: (request) => confirms.push(request),
    onStatus: (status) => statuses.push(status),
    openSocket,
    minRetryMs: 100,
    maxRetryMs: 400,
    captureTimeoutMs: 1000,
  });
  return { bridge, sockets, statuses, states, confirms };
}

const ack = JSON.stringify({
  type: 'hello_ack',
  agent_version: '0.1.0',
  protocol_version: PROTOCOL_VERSION,
  model: MODEL,
});

function socketAt(sockets: FakeSocket[], index: number): FakeSocket {
  const socket = sockets[index];
  if (!socket) throw new Error(`no socket at ${String(index)}`);
  return socket;
}

function connected(): ReturnType<typeof setup> & { socket: FakeSocket } {
  const ctx = setup();
  ctx.bridge.start();
  const socket = socketAt(ctx.sockets, 0);
  socket.handlers.onOpen();
  socket.handlers.onMessage(ack);
  return { ...ctx, socket };
}

function lastSent(socket: FakeSocket): Record<string, unknown> {
  return JSON.parse(socket.sent.at(-1) ?? '{}') as Record<string, unknown>;
}

function captureResult(id: number): CaptureResult {
  return {
    type: 'capture_result',
    id,
    capture_id: 1,
    elements: [],
    screenshot_png_base64: 'iVBORw0KGgo=',
    geometry: {
      monitor_left: 0,
      monitor_top: 0,
      monitor_width: 1920,
      monitor_height: 1080,
      image_width: 1280,
      image_height: 720,
      scale_x: 2 / 3,
      scale_y: 2 / 3,
    },
    tree_text: '# 0 elements',
    tree_status: 'complete',
    element_count: 0,
    tree_tokens_estimate: 4,
    screenshot_ms: 10,
    tree_ms: 20,
  };
}

describe('agentUrl and clampDelay', () => {
  it('always uses loopback', () => {
    expect(agentUrl('9000')).toBe('ws://127.0.0.1:9000');
  });
  it('falls back to the default port for bad values', () => {
    expect(agentUrl(undefined)).toBe('ws://127.0.0.1:8765');
    expect(agentUrl('80')).toBe('ws://127.0.0.1:8765');
    expect(agentUrl('abc')).toBe('ws://127.0.0.1:8765');
  });
  it('clamps capture delays', () => {
    expect(clampDelay(-5)).toBe(0);
    expect(clampDelay(3000)).toBe(3000);
    expect(clampDelay(999_999)).toBe(10_000);
    expect(clampDelay('3000')).toBe(0);
    expect(clampDelay(Number.NaN)).toBe(0);
  });
});

describe('AgentBridge', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it('sends hello with the session token and reports connected after hello_ack', () => {
    const { bridge, socket, statuses } = connected();
    expect(JSON.parse(socket.sent[0] ?? '')).toEqual({
      type: 'hello',
      client: 'desktop',
      protocol_version: PROTOCOL_VERSION,
      token: TOKEN,
      app_pid: 4321,
    });
    expect(bridge.getStatus()).toBe('connected');
    expect(statuses).toEqual(['connected']);
  });

  it('ignores hello_ack with another protocol version', () => {
    const { bridge, sockets } = setup();
    bridge.start();
    socketAt(sockets, 0).handlers.onMessage(
      JSON.stringify({ type: 'hello_ack', agent_version: 'x', protocol_version: 99 }),
    );
    expect(bridge.getStatus()).toBe('connecting');
  });

  it('reports rejected when the agent refuses the token, and keeps that status on close', () => {
    const { bridge, sockets, statuses } = setup();
    bridge.start();
    const socket = socketAt(sockets, 0);
    socket.handlers.onMessage(JSON.stringify({ type: 'error', code: 'unauthorized' }));
    socket.handlers.onClose();
    expect(bridge.getStatus()).toBe('rejected');
    expect(statuses).toEqual(['rejected']);
  });

  it('answers ping with pong', () => {
    const { socket } = connected();
    socket.handlers.onMessage(JSON.stringify({ type: 'ping', id: 3 }));
    expect(socket.sent).toContain(JSON.stringify({ type: 'pong', id: 3 }));
  });

  it('reports disconnected and reconnects with backoff', () => {
    const { bridge, sockets, statuses } = setup();
    bridge.start();
    socketAt(sockets, 0).handlers.onClose();
    expect(statuses).toEqual(['disconnected']);
    vi.advanceTimersByTime(99);
    expect(sockets).toHaveLength(1);
    vi.advanceTimersByTime(1);
    expect(sockets).toHaveLength(2);
    socketAt(sockets, 1).handlers.onClose();
    vi.advanceTimersByTime(199);
    expect(sockets).toHaveLength(2);
    vi.advanceTimersByTime(1);
    expect(sockets).toHaveLength(3);
  });

  it('stops reconnecting after stop()', () => {
    const { bridge, sockets } = setup();
    bridge.start();
    const socket = socketAt(sockets, 0);
    bridge.stop();
    expect(socket.closed).toBe(true);
    socket.handlers.onClose();
    vi.advanceTimersByTime(10_000);
    expect(sockets).toHaveLength(1);
  });

  describe('captureScreen', () => {
    it('refuses when not connected', async () => {
      const { bridge } = setup();
      await expect(bridge.captureScreen(0)).resolves.toEqual({ ok: false, error: 'not_connected' });
    });

    it('sends a capture_request and resolves with the matching result', async () => {
      const { bridge, socket } = connected();
      const pending = bridge.captureScreen(3000);
      const request = lastSent(socket);
      expect(request).toMatchObject({ type: 'capture_request', delay_ms: 3000 });
      const id = request.id as number;
      socket.handlers.onMessage(JSON.stringify(captureResult(id + 100)));
      socket.handlers.onMessage(JSON.stringify(captureResult(id)));
      await expect(pending).resolves.toEqual({ ok: true, result: captureResult(id) });
    });

    it('maps an agent error with the request id to capture_failed', async () => {
      const { bridge, socket } = connected();
      const pending = bridge.captureScreen(0);
      const id = lastSent(socket).id as number;
      socket.handlers.onMessage(JSON.stringify({ type: 'error', code: 'capture_failed', id }));
      await expect(pending).resolves.toEqual({ ok: false, error: 'capture_failed' });
    });

    it('times out after the delay plus the capture timeout', async () => {
      const { bridge } = connected();
      const pending = bridge.captureScreen(2000);
      vi.advanceTimersByTime(2999);
      let settled = false;
      void pending.then(() => (settled = true));
      await Promise.resolve();
      expect(settled).toBe(false);
      vi.advanceTimersByTime(1);
      await expect(pending).resolves.toEqual({ ok: false, error: 'timeout' });
    });

    it('fails pending captures when the connection drops', async () => {
      const { bridge, socket } = connected();
      const pending = bridge.captureScreen(0);
      socket.handlers.onClose();
      await expect(pending).resolves.toEqual({ ok: false, error: 'disconnected' });
    });
  });

  describe('actions', () => {
    const WAIT: Action = { type: 'wait', seconds: 1 };

    it('sends a run and resolves with its reports, however long it takes', async () => {
      const { bridge, socket } = connected();
      const pending = bridge.runActions(7, [WAIT]);
      const request = lastSent(socket);
      expect(request).toMatchObject({ type: 'run_request', capture_id: 7, actions: [WAIT] });
      vi.advanceTimersByTime(10 * 60_000);
      const report = { action_type: 'wait', outcome: 'done', ms: 5 };
      socket.handlers.onMessage(
        JSON.stringify({ type: 'run_result', id: request.id, reports: [report] }),
      );
      await expect(pending).resolves.toEqual({
        ok: true,
        reports: [{ ...report, risk: null, rule: null, verified: null }],
      });
    });

    it('reports a busy agent and a lost connection', async () => {
      const { bridge, socket } = connected();
      const busy = bridge.runActions(null, [WAIT]);
      const id = lastSent(socket).id;
      socket.handlers.onMessage(JSON.stringify({ type: 'error', code: 'busy', id }));
      await expect(busy).resolves.toEqual({ ok: false, error: 'busy' });
      const lost = bridge.runActions(null, [WAIT]);
      const stop = bridge.stopRun();
      socket.handlers.onClose();
      await expect(lost).resolves.toEqual({ ok: false, error: 'disconnected' });
      await expect(stop).resolves.toBeNull();
      await expect(bridge.runActions(null, [WAIT])).resolves.toMatchObject({ ok: false });
    });

    it('sends stop and resolves when the agent confirms it', async () => {
      const { bridge, socket } = connected();
      const pending = bridge.stopRun();
      const id = lastSent(socket).id;
      socket.handlers.onMessage(JSON.stringify({ type: 'stopped', id, was_running: true }));
      await expect(pending).resolves.toBe(true);
    });

    it('passes on run states and confirmation requests, and sends answers', () => {
      const { bridge, socket, states, confirms } = connected();
      const state = { type: 'run_state', state: 'paused', index: 0, total: 1, reason: 'mouse' };
      const request = {
        type: 'confirm_request',
        id: 3,
        action: { type: 'press_key', key: 'enter' },
        rule: 'enter_key',
        role: 'Edit',
        name: 'Search',
        program: 'chrome.exe',
        timeout_s: 60,
      };
      socket.handlers.onMessage(JSON.stringify(state));
      socket.handlers.onMessage(JSON.stringify(request));
      expect(states).toEqual([state]);
      expect(confirms).toEqual([request]);
      bridge.answerConfirm(3, false);
      expect(lastSent(socket)).toEqual({ type: 'confirm_response', id: 3, allow: false });
      bridge.resumeRun();
      expect(lastSent(socket)).toEqual({ type: 'resume' });
    });
  });
});

describe('AgentBridge tasks', () => {
  const RESULT = {
    type: 'task_result',
    end: 'done',
    problem: null,
    message: 'ok',
    steps: 2,
    tokens: 100,
    cost_usd: 0.01,
  };

  it('sends a task and resolves with its result', async () => {
    const { bridge, socket } = connected();
    const pending = bridge.runTask('write a note', null);
    const { id, ...sent } = lastSent(socket);
    expect(sent).toEqual({ type: 'task_request', task: 'write a note', script: null });
    socket.handlers.onMessage(JSON.stringify({ ...RESULT, id }));
    await expect(pending).resolves.toMatchObject({ ok: true, result: { end: 'done' } });
  });

  it('ends a task when the agent is gone, and does not start one without it', async () => {
    const { bridge, socket } = connected();
    const pending = bridge.runTask('x', null);
    const confirming = bridge.confirmAccount('lazzytest');
    socket.handlers.onClose();
    bridge.stop();
    await expect(pending).resolves.toEqual({ ok: false, error: 'disconnected' });
    await expect(confirming).resolves.toBe(false);
    await expect(bridge.runTask('x', null)).resolves.toEqual({ ok: false, error: 'not_connected' });
  });

  it('knows the model, and remembers a confirmed account', async () => {
    const { bridge, socket } = connected();
    expect(bridge.getModel()).toEqual(MODEL);
    const pending = bridge.confirmAccount('lazzytest');
    const { id } = lastSent(socket);
    socket.handlers.onMessage(JSON.stringify({ type: 'account_confirmed', id, ok: true }));
    await expect(pending).resolves.toBe(true);
    expect(bridge.getModel()?.account_confirmed).toBe(true);
  });
});
