// Connection state between the desktop app and the local agent.
// 'rejected': the agent refused our session token or protocol version.

export type AgentStatus = 'connecting' | 'connected' | 'disconnected' | 'rejected';

const STATUSES: readonly string[] = ['connecting', 'connected', 'disconnected', 'rejected'];

export function isAgentStatus(value: unknown): value is AgentStatus {
  return typeof value === 'string' && STATUSES.includes(value);
}
