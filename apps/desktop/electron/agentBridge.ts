// Connects the main process to the local Python agent over ws://127.0.0.1 and keeps the
// connection alive (reconnects with backoff). Reports status changes to the window.
import type { AgentStatus } from '../src/shared/agentStatus';
import { AGENT_HOST, DEFAULT_AGENT_PORT } from '../src/shared/appInfo';
import { PROTOCOL_VERSION, parseMessage, serializeMessage } from '../src/shared/protocol';
import type { Message } from '../src/shared/protocol';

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
  onStatus(status: AgentStatus): void;
  openSocket?: OpenSocket;
  minRetryMs?: number;
  maxRetryMs?: number;
}

const CLIENT_NAME = 'desktop';

/** Build the agent URL. The host is always loopback; only the port can change. */
export function agentUrl(portSetting: string | undefined): string {
  const port = Number(portSetting);
  const valid = Number.isInteger(port) && port >= 1024 && port <= 65535;
  return `ws://${AGENT_HOST}:${String(valid ? port : DEFAULT_AGENT_PORT)}`;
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
  private readonly openSocket: OpenSocket;
  private readonly minRetryMs: number;
  private readonly maxRetryMs: number;

  constructor(private readonly options: AgentBridgeOptions) {
    this.openSocket = options.openSocket ?? openWebSocket;
    this.minRetryMs = options.minRetryMs ?? 500;
    this.maxRetryMs = options.maxRetryMs ?? 5000;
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
  }

  private connect(): void {
    this.socket = this.openSocket(this.options.url, {
      onOpen: () => {
        this.send({ type: 'hello', client: CLIENT_NAME, protocol_version: PROTOCOL_VERSION });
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
    if (message?.type === 'hello_ack' && message.protocol_version === PROTOCOL_VERSION) {
      this.retryMs = this.minRetryMs;
      this.setStatus('connected');
    } else if (message?.type === 'ping') {
      this.send({ type: 'pong', id: message.id });
    } else if (message?.type === 'error') {
      console.error(`agent error: ${message.code} ${message.detail}`);
    }
  }

  private handleClose(): void {
    this.socket = null;
    this.setStatus('disconnected');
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
