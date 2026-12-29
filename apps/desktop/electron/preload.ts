// Preload script: exposes a small, typed API to the renderer as `window.heylazzy`.
// The renderer gets no Node.js or Electron access beyond this, and never sees the token.
import { contextBridge, ipcRenderer } from 'electron';
import type { IpcRendererEvent } from 'electron';
import { isAgentStatus } from '../src/shared/agentStatus';
import type { AgentStatus } from '../src/shared/agentStatus';
import { IPC } from '../src/shared/ipc';
import type { CaptureOutcome, HeyLazzyApi } from '../src/shared/ipc';

function isCaptureOutcome(value: unknown): value is CaptureOutcome {
  return typeof value === 'object' && value !== null && 'ok' in value;
}

const api: HeyLazzyApi = {
  async getAgentStatus(): Promise<AgentStatus> {
    const status: unknown = await ipcRenderer.invoke(IPC.getAgentStatus);
    return isAgentStatus(status) ? status : 'disconnected';
  },
  onAgentStatus(listener) {
    const handler = (_event: IpcRendererEvent, status: unknown): void => {
      if (isAgentStatus(status)) listener(status);
    };
    ipcRenderer.on(IPC.agentStatus, handler);
    return () => {
      ipcRenderer.removeListener(IPC.agentStatus, handler);
    };
  },
  async captureScreen(delayMs) {
    const outcome: unknown = await ipcRenderer.invoke(IPC.captureScreen, delayMs);
    return isCaptureOutcome(outcome) ? outcome : { ok: false, error: 'capture_failed' };
  },
};

contextBridge.exposeInMainWorld('heylazzy', api);
