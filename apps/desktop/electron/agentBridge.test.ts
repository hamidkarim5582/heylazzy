import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { AgentStatus } from '../src/shared/agentStatus';
import { PROTOCOL_VERSION } from '../src/shared/protocol';
import { AgentBridge, agentUrl } from './agentBridge';
import type { OpenSocket, SocketHandlers } from './agentBridge';

interface FakeSocket {
  url: string;
  handlers: SocketHandlers;
  sent: string[];
  closed: boolean;
}

function setup(): { bridge: AgentBridge; sockets: FakeSocket[]; statuses: AgentStatus[] } {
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
    onStatus: (status) => statuses.push(status),
    openSocket,
    minRetryMs: 100,
    maxRetryMs: 400,
  });
  return { bridge, sockets, statuses };
}

const ack = JSON.stringify({ type: 'hello_ack', agent_version: '0.1.0', protocol_version: 1 });

function socketAt(sockets: FakeSocket[], index: number): FakeSocket {
  const socket = sockets[index];
  if (!socket) throw new Error(`no socket at ${String(index)}`);
  return socket;
}

describe('agentUrl', () => {
  it('always uses loopback', () => {
    expect(agentUrl('9000')).toBe('ws://127.0.0.1:9000');
  });
  it('falls back to the default port for bad values', () => {
    expect(agentUrl(undefined)).toBe('ws://127.0.0.1:8765');
    expect(agentUrl('80')).toBe('ws://127.0.0.1:8765');
    expect(agentUrl('abc')).toBe('ws://127.0.0.1:8765');
  });
});

describe('AgentBridge', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it('sends hello on open and reports connected after hello_ack', () => {
    const { bridge, sockets, statuses } = setup();
    bridge.start();
    const socket = socketAt(sockets, 0);
    socket.handlers.onOpen();
    expect(JSON.parse(socket.sent[0] ?? '')).toEqual({
      type: 'hello',
      client: 'desktop',
      protocol_version: PROTOCOL_VERSION,
    });
    socket.handlers.onMessage(ack);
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

  it('answers ping with pong', () => {
    const { bridge, sockets } = setup();
    bridge.start();
    const socket = socketAt(sockets, 0);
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
});
