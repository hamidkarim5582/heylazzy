// Preload script: exposes a small, typed API to the renderer as `window.heylazzy`.
// The renderer gets no Node.js or Electron access beyond this, and never sees the token.
import { contextBridge, ipcRenderer } from 'electron';
import type { IpcRendererEvent } from 'electron';
import { isAgentStatus } from '../src/shared/agentStatus';
import type { AgentStatus } from '../src/shared/agentStatus';
import { IPC } from '../src/shared/ipc';
import type {
  AppInfo,
  CaptureOutcome,
  HeyLazzyApi,
  OverlayView,
  RunOutcome,
  SaveSettingsResult,
  StopOutcome,
  TaskOutcome,
} from '../src/shared/ipc';
import type { ModelInfo, TaskStep, UserQuestion } from '../src/shared/protocol';

function isOutcome(value: unknown): value is { ok: boolean } {
  return typeof value === 'object' && value !== null && 'ok' in value;
}

function subscribe(channel: string, listener: (value: unknown) => void): () => void {
  const handler = (_event: IpcRendererEvent, value: unknown): void => {
    listener(value);
  };
  ipcRenderer.on(channel, handler);
  return () => {
    ipcRenderer.removeListener(channel, handler);
  };
}

const api: HeyLazzyApi = {
  async getAgentStatus(): Promise<AgentStatus> {
    const status: unknown = await ipcRenderer.invoke(IPC.getAgentStatus);
    return isAgentStatus(status) ? status : 'disconnected';
  },
  onAgentStatus: (listener) =>
    subscribe(IPC.agentStatus, (status) => {
      if (isAgentStatus(status)) listener(status);
    }),
  async captureScreen(delayMs) {
    const outcome: unknown = await ipcRenderer.invoke(IPC.captureScreen, delayMs);
    return isOutcome(outcome)
      ? (outcome as CaptureOutcome)
      : { ok: false, error: 'capture_failed' };
  },
  getAppInfo: async () => (await ipcRenderer.invoke(IPC.getAppInfo)) as AppInfo,
  async runActions(captureId, actions) {
    const outcome: unknown = await ipcRenderer.invoke(IPC.runActions, captureId, actions);
    return isOutcome(outcome) ? (outcome as RunOutcome) : { ok: false, error: 'failed' };
  },
  stopRun: async () => (await ipcRenderer.invoke(IPC.stopRun)) as StopOutcome,
  pauseRun: () => {
    ipcRenderer.send(IPC.pauseRun);
  },
  resumeRun: () => {
    ipcRenderer.send(IPC.resumeRun);
  },
  getOverlay: async () => (await ipcRenderer.invoke(IPC.getOverlay)) as OverlayView,
  onOverlay: (listener) =>
    subscribe(IPC.overlay, (view) => {
      listener(view as OverlayView);
    }),
  answerConfirm: (id, allow) => {
    ipcRenderer.send(IPC.answerConfirm, id, allow);
  },
  getModel: async () => (await ipcRenderer.invoke(IPC.getModel)) as ModelInfo | null,
  onModel: (listener) =>
    subscribe(IPC.model, (model) => {
      listener(model as ModelInfo | null);
    }),
  async runTask(task, script) {
    const outcome: unknown = await ipcRenderer.invoke(IPC.runTask, task, script);
    return isOutcome(outcome) ? (outcome as TaskOutcome) : { ok: false, error: 'failed' };
  },
  onTaskStep: (listener) =>
    subscribe(IPC.taskStep, (step) => {
      listener(step as TaskStep);
    }),
  onQuestion: (listener) =>
    subscribe(IPC.question, (question) => {
      listener(question as UserQuestion | null);
    }),
  answerQuestion: (id, text) => {
    ipcRenderer.send(IPC.answerQuestion, id, text);
  },
  confirmAccount: async (account) =>
    (await ipcRenderer.invoke(IPC.confirmAccount, account)) === true,
  saveSettings: async (patch) =>
    (await ipcRenderer.invoke(IPC.saveSettings, patch)) as SaveSettingsResult,
};

contextBridge.exposeInMainWorld('heylazzy', api);
