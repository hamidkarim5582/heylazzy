// IPC between the Electron main process and the renderer (exposed through preload.ts).
import type { AgentStatus } from './agentStatus';

export const IPC = {
  getAgentStatus: 'agent:get-status',
  agentStatus: 'agent:status',
} as const;

/** The API the preload script exposes to the renderer as `window.heylazzy`. */
export interface HeyLazzyApi {
  getAgentStatus(): Promise<AgentStatus>;
  /** Subscribe to status changes. Returns a function that unsubscribes. */
  onAgentStatus(listener: (status: AgentStatus) => void): () => void;
}
