// IPC between the Electron main process and the renderer (exposed through preload.ts).
// The session token never crosses this boundary: only the main process knows it.
import type { AgentStatus } from './agentStatus';
import type {
  Action,
  ActionReport,
  CaptureResult,
  ConfirmRequest,
  ModelInfo,
  PauseReason,
  TaskResult,
  TaskStep,
  UserQuestion,
} from './protocol';

export const IPC = {
  getAgentStatus: 'agent:get-status',
  agentStatus: 'agent:status',
  captureScreen: 'agent:capture-screen',
  getAppInfo: 'app:get-info',
  runActions: 'run:start',
  stopRun: 'run:stop',
  pauseRun: 'run:pause',
  resumeRun: 'run:resume',
  getOverlay: 'overlay:get',
  overlay: 'overlay:changed',
  answerConfirm: 'overlay:answer',
  getModel: 'task:get-model',
  model: 'task:model',
  runTask: 'task:start',
  taskStep: 'task:step',
  question: 'task:question',
  answerQuestion: 'task:answer',
  confirmAccount: 'task:confirm-account',
  saveSettings: 'app:save-settings',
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

/** `ok` means the agent answered; `result.end` says how the task ended. */
export type TaskOutcome = (
  { ok: true; result: TaskResult } | { ok: false; error: RunErrorCode }
) & { stop?: StopOutcome };

/** `killed`: the agent did not answer in time, so its process was ended and restarted. */
export interface StopOutcome {
  how: 'stopped' | 'idle' | 'killed' | 'failed';
  ms: number;
}

/** What the always-on-top overlay shows; null hides it. */
export type OverlayView =
  | {
      kind: 'running' | 'paused' | 'asking';
      index: number;
      total: number;
      reason: PauseReason | null;
      /** The task's current step; null for runs from the debug panel. */
      step: TaskStep | null;
    }
  | { kind: 'confirming'; request: ConfirmRequest }
  | null;

/** Models that can be chosen in Settings. `scripted` is called Practice there. */
export const SETTABLE_MODELS = ['scripted', 'claude'] as const;
export const MIN_BUDGET_USD = 0.1;
export const MAX_BUDGET_USD = 2;

export interface AppSettings {
  model: (typeof SETTABLE_MODELS)[number] | null;
  budgetUsd: number | null;
  animations: boolean;
}

export type SettingsPatch = Partial<{
  [K in keyof AppSettings]: NonNullable<AppSettings[K]>;
}>;

/** `manual`: the agent was started by hand, so the app cannot restart it with new settings. */
export type SaveSettingsResult = 'ok' | 'busy' | 'manual' | 'failed';

export interface AppInfo {
  /** The action debug panel exists in development builds only. */
  debugPanel: boolean;
  /** False when another program already uses the stop hotkey. */
  stopHotkeyReady: boolean;
  animations: boolean;
  /** Without a working graphics chip, glass blur would be slow: use solid panels. */
  solidPanels: boolean;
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
  pauseRun(): void;
  resumeRun(): void;
  getOverlay(): Promise<OverlayView>;
  onOverlay(listener: (view: OverlayView) => void): () => void;
  /** Only accepted from the overlay window. */
  answerConfirm(id: number, allow: boolean): void;
  /** Null until the agent has connected. */
  getModel(): Promise<ModelInfo | null>;
  onModel(listener: (model: ModelInfo | null) => void): () => void;
  /** Carry out a task. Resolves when it is over. */
  runTask(task: string, script: string | null): Promise<TaskOutcome>;
  onTaskStep(listener: (step: TaskStep) => void): () => void;
  /** The model's question to the user; null when there is none any more. */
  onQuestion(listener: (question: UserQuestion | null) => void): () => void;
  /** `text` null: the user closed the question, which ends the task. */
  answerQuestion(id: number, text: string | null): void;
  /** The user says that `account` is the separate test account (safety rule 9). */
  confirmAccount(account: string): Promise<boolean>;
  /** A new model or cost limit restarts the agent, so it is refused while a task runs. */
  saveSettings(patch: SettingsPatch): Promise<SaveSettingsResult>;
}
