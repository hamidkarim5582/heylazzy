// IPC between the Electron main process and the renderer (exposed through preload.ts).
// The session token never crosses this boundary: only the main process knows it.
import type { AgentStatus } from './agentStatus';
import type { CaptureResult } from './protocol';

export const IPC = {
  getAgentStatus: 'agent:get-status',
  agentStatus: 'agent:status',
  captureScreen: 'agent:capture-screen',
} as const;

export type CaptureErrorCode = 'not_connected' | 'timeout' | 'disconnected' | 'capture_failed';

export type CaptureOutcome =
  { ok: true; result: CaptureResult } | { ok: false; error: CaptureErrorCode };

/** The API the preload script exposes to the renderer as `window.heylazzy`. */
export interface HeyLazzyApi {
  getAgentStatus(): Promise<AgentStatus>;
  /** Subscribe to status changes. Returns a function that unsubscribes. */
  onAgentStatus(listener: (status: AgentStatus) => void): () => void;
  /** Ask the agent for a screenshot + UI tree (debug view). */
  captureScreen(delayMs: number): Promise<CaptureOutcome>;
}
