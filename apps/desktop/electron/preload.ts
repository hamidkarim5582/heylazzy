// Preload script: exposes a small, typed API to the renderer as `window.heylazzy`.
// The renderer gets no Node.js or Electron access beyond this.
import { contextBridge, ipcRenderer } from 'electron';
import type { IpcRendererEvent } from 'electron';
import { isAgentStatus } from '../src/shared/agentStatus';
import type { AgentStatus } from '../src/shared/agentStatus';
import { IPC } from '../src/shared/ipc';
import type { HeyLazzyApi } from '../src/shared/ipc';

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
};

contextBridge.exposeInMainWorld('heylazzy', api);
