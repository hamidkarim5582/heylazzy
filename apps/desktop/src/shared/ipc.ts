// IPC between the Electron main process and the renderer (exposed through preload.ts).
// The session token never crosses this boundary: only the main process knows it.
import type { AgentStatus } from './agentStatus';
import type { Action, ActionReport, CaptureResult, ConfirmRequest, PauseReason } from './protocol';

export const IPC = {
  getAgentStatus: 'agent:get-status',
  agentStatus: 'agent:status',
  captureScreen: 'agent:capture-screen',
  getAppInfo: 'app:get-info',
  runActions: 'run:start',
  stopRun: 'run:stop',
  resumeRun: 'run:resume',
  getOverlay: 'overlay:get',
  overlay: 'overlay:changed',
  answerConfirm: 'overlay:answer',
} as const;

export type CaptureErrorCode =
  'not_connected' | 'timeout' | 'disconnected' | 'capture_failed' | 'busy';

export type CaptureOutcome =
  { ok: true; result: CaptureResult } | { ok: false; error: CaptureErrorCode };

export type RunErrorCode = 'not_connected' | 'disconnected' | 'busy' | 'invalid' | 'failed';

/** `stop` is set when the user stopped the run: how, and how long it took. */
export type RunOutcome = (
  { ok: true; reports: ActionReport[] } | { ok: false; error: RunErrorCode }
) & { stop?: StopOutcome };

/** `killed`: the agent did not answer in time, so its process was ended and restarted. */
export interface StopOutcome {
  how: 'stopped' | 'idle' | 'killed' | 'failed';
  ms: number;
}

/** What the always-on-top overlay shows; null hides it. */
export type OverlayView =
  | { kind: 'running' | 'paused'; index: number; total: number; reason: PauseReason | null }
  | { kind: 'confirming'; request: ConfirmRequest }
  | null;

export interface AppInfo {
  /** The action debug panel exists in development builds only. */
  debugPanel: boolean;
  /** False when another program already uses the stop hotkey. */
  stopHotkeyReady: boolean;
}

/** The API the preload script exposes to the renderer as `window.heylazzy`. */
export interface HeyLazzyApi {
  getAgentStatus(): Promise<AgentStatus>;
  /** Subscribe to status changes. Returns a function that unsubscribes. */
  onAgentStatus(listener: (status: AgentStatus) => void): () => void;
  /** Ask the agent for a screenshot + UI tree (debug view). */
  captureScreen(delayMs: number): Promise<CaptureOutcome>;
  getAppInfo(): Promise<AppInfo>;
  /** Run actions from the debug panel. Resolves when the run is over. */
  runActions(captureId: number | null, actions: Action[]): Promise<RunOutcome>;
  stopRun(): Promise<StopOutcome>;
  resumeRun(): void;
  getOverlay(): Promise<OverlayView>;
  onOverlay(listener: (view: OverlayView) => void): () => void;
  /** Only accepted from the overlay window. */
  answerConfirm(id: number, allow: boolean): void;
}
