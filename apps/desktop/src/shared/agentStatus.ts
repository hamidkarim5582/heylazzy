// Connection state between the desktop app and the local agent.

export type AgentStatus = 'connecting' | 'connected' | 'disconnected';

const STATUSES: readonly string[] = ['connecting', 'connected', 'disconnected'];

export function isAgentStatus(value: unknown): value is AgentStatus {
  return typeof value === 'string' && STATUSES.includes(value);
}
