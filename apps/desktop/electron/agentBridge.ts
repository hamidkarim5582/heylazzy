// Connects the main process to the local Python agent over ws://127.0.0.1, authenticates
// with the per-session token, keeps the connection alive (reconnects with backoff) and
// sends requests such as screen captures. Reports status changes to the window.
import type { AgentStatus } from '../src/shared/agentStatus';
import { AGENT_HOST, DEFAULT_AGENT_PORT } from '../src/shared/appInfo';
import type { CaptureErrorCode, CaptureOutcome, RunErrorCode, RunOutcome } from '../src/shared/ipc';
import {
  MAX_CAPTURE_DELAY_MS,
  PROTOCOL_VERSION,
  parseMessage,
  serializeMessage,
} from '../src/shared/protocol';
import type {
  Action,
  CaptureResult,
  ConfirmRequest,
  Message,
  RunStateChanged,
} from '../src/shared/protocol';

export interface SocketHandlers {
  onOpen(): void;
  onMessage(data: string): void;
  onClose(): void;
}

export interface SocketHandle {
  send(data: string): void;
  close(): void;
}

export type OpenSocket = (url: string, handlers: SocketHandlers) => SocketHandle;

export interface AgentBridgeOptions {
  url: string;
  token: string;
  appPid: number;
  onStatus(status: AgentStatus): void;
  onRunState?(state: RunStateChanged): void;
  onConfirmRequest?(request: ConfirmRequest): void;
  openSocket?: OpenSocket;
  minRetryMs?: number;
  maxRetryMs?: number;
  captureTimeoutMs?: number;
}

interface PendingCapture {
  resolve(outcome: CaptureOutcome): void;
  timer: ReturnType<typeof setTimeout>;
}

const CLIENT_NAME = 'desktop';

/** Port from a setting string; the default for anything invalid. */
export function agentPort(portSetting: string | undefined): number {
  const port = Number(portSetting);
  return Number.isInteger(port) && port >= 1024 && port <= 65535 ? port : DEFAULT_AGENT_PORT;
}

/** Build the agent URL. The host is always loopback; only the port can change. */
export function agentUrl(portSetting: string | undefined): string {
  return `ws://${AGENT_HOST}:${String(agentPort(portSetting))}`;
}

export function clampDelay(delayMs: unknown): number {
  if (typeof delayMs !== 'number' || !Number.isFinite(delayMs)) return 0;
  return Math.min(MAX_CAPTURE_DELAY_MS, Math.max(0, Math.round(delayMs)));
}

export const openWebSocket: OpenSocket = (url, handlers) => {
  const ws = new WebSocket(url);
  ws.addEventListener('open', () => {
    handlers.onOpen();
  });
  ws.addEventListener('message', (event) => {
    const data: unknown = event.data;
    if (typeof data === 'string') handlers.onMessage(data);
  });
  ws.addEventListener('close', () => {
    handlers.onClose();
  });
  return {
    send: (data) => {
      ws.send(data);
    },
    close: () => {
      ws.close();
    },
  };
};

export class AgentBridge {
  private status: AgentStatus = 'connecting';
  private socket: SocketHandle | null = null;
  private retryTimer: ReturnType<typeof setTimeout> | null = null;
  private retryMs: number;
  private stopped = false;
  private nextRequestId = 1;
  private readonly pending = new Map<number, PendingCapture>();
  private readonly runs = new Map<number, (outcome: RunOutcome) => void>();
  private readonly stops = new Map<number, (wasRunning: boolean | null) => void>();
  private readonly openSocket: OpenSocket;
  private readonly minRetryMs: number;
  private readonly maxRetryMs: number;
  private readonly captureTimeoutMs: number;

  constructor(private readonly options: AgentBridgeOptions) {
    this.openSocket = options.openSocket ?? openWebSocket;
    this.minRetryMs = options.minRetryMs ?? 500;
    this.maxRetryMs = options.maxRetryMs ?? 5000;
    this.captureTimeoutMs = options.captureTimeoutMs ?? 15_000;
    this.retryMs = this.minRetryMs;
  }

  getStatus(): AgentStatus {
    return this.status;
  }

  start(): void {
    this.stopped = false;
    this.connect();
  }

  stop(): void {
    this.stopped = true;
    if (this.retryTimer) clearTimeout(this.retryTimer);
    this.retryTimer = null;
    this.socket?.close();
    this.socket = null;
    this.failAllPending('disconnected');
  }

  captureScreen(delayMs: number): Promise<CaptureOutcome> {
    if (this.status !== 'connected' || !this.socket) {
      return Promise.resolve({ ok: false, error: 'not_connected' });
    }
    const id = this.nextRequestId++;
    const delay = clampDelay(delayMs);
    return new Promise((resolve) => {
      const timer = setTimeout(() => {
        this.settle(id, { ok: false, error: 'timeout' });
      }, delay + this.captureTimeoutMs);
      this.pending.set(id, { resolve, timer });
      this.send({ type: 'capture_request', id, delay_ms: delay });
    });
  }

  /** Runs actions. No time limit here: the user may pause or take time to confirm. */
  runActions(captureId: number | null, actions: Action[]): Promise<RunOutcome> {
    if (this.status !== 'connected' || !this.socket) {
      return Promise.resolve({ ok: false, error: 'not_connected' });
    }
    const id = this.nextRequestId++;
    return new Promise((resolve) => {
      this.runs.set(id, resolve);
      this.send({ type: 'run_request', id, capture_id: captureId, actions });
    });
  }

  /** Resolves with whether a run was active, or null if the agent cannot be reached. */
  stopRun(): Promise<boolean | null> {
    if (this.status !== 'connected' || !this.socket) return Promise.resolve(null);
    const id = this.nextRequestId++;
    return new Promise((resolve) => {
      this.stops.set(id, resolve);
      this.send({ type: 'stop', id });
    });
  }

  resumeRun(): void {
    if (this.status === 'connected') this.send({ type: 'resume' });
  }

  answerConfirm(id: number, allow: boolean): void {
    if (this.status === 'connected') this.send({ type: 'confirm_response', id, allow });
  }

  private connect(): void {
    this.socket = this.openSocket(this.options.url, {
      onOpen: () => {
        this.send({
          type: 'hello',
          client: CLIENT_NAME,
          protocol_version: PROTOCOL_VERSION,
          token: this.options.token,
          app_pid: this.options.appPid,
        });
      },
      onMessage: (data) => {
        this.handleMessage(data);
      },
      onClose: () => {
        this.handleClose();
      },
    });
  }

  private send(message: Message): void {
    this.socket?.send(serializeMessage(message));
  }

  private handleMessage(data: string): void {
    const message = parseMessage(data);
    if (!message) return;
    switch (message.type) {
      case 'hello_ack':
        if (message.protocol_version === PROTOCOL_VERSION) {
          this.retryMs = this.minRetryMs;
          this.setStatus('connected');
        }
        break;
      case 'ping':
        this.send({ type: 'pong', id: message.id });
        break;
      case 'capture_result':
        this.settle(message.id, { ok: true, result: message satisfies CaptureResult });
        break;
      case 'run_result':
        this.settleRun(message.id, { ok: true, reports: message.reports });
        break;
      case 'run_state':
        this.options.onRunState?.(message);
        break;
      case 'confirm_request':
        this.options.onConfirmRequest?.(message);
        break;
      case 'stopped':
        this.stops.get(message.id)?.(message.was_running);
        this.stops.delete(message.id);
        break;
      case 'error':
        this.handleError(message.code, message.id);
        break;
      default:
        break;
    }
  }

  private handleError(code: string, id: number | null): void {
    if (code === 'unauthorized' || code === 'protocol_mismatch') {
      console.error(`agent refused the connection: ${code}`);
      this.setStatus('rejected');
    } else if (id !== null) {
      const busy = code === 'busy';
      this.settle(id, { ok: false, error: busy ? 'busy' : 'capture_failed' });
      this.settleRun(id, { ok: false, error: busy ? 'busy' : 'failed' });
    }
  }

  private settleRun(id: number, outcome: RunOutcome): void {
    this.runs.get(id)?.(outcome);
    this.runs.delete(id);
  }

  private settle(id: number, outcome: CaptureOutcome): void {
    const pending = this.pending.get(id);
    if (!pending) return;
    clearTimeout(pending.timer);
    this.pending.delete(id);
    pending.resolve(outcome);
  }

  private failAllPending(error: CaptureErrorCode & RunErrorCode): void {
    for (const id of [...this.pending.keys()]) this.settle(id, { ok: false, error });
    for (const id of [...this.runs.keys()]) this.settleRun(id, { ok: false, error });
    for (const resolve of this.stops.values()) resolve(null);
    this.stops.clear();
  }

  private handleClose(): void {
    this.socket = null;
    this.failAllPending('disconnected');
    if (this.status !== 'rejected') this.setStatus('disconnected');
    if (!this.stopped) this.scheduleRetry();
  }

  private scheduleRetry(): void {
    this.retryTimer = setTimeout(() => {
      this.retryTimer = null;
      this.connect();
    }, this.retryMs);
    this.retryMs = Math.min(this.retryMs * 2, this.maxRetryMs);
  }

  private setStatus(status: AgentStatus): void {
    if (status === this.status) return;
    this.status = status;
    this.options.onStatus(status);
  }
}
