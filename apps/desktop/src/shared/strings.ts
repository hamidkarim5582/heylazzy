// User-facing text, kept out of components so it can be translated later.
import type { AgentStatus } from './agentStatus';

export const strings = {
  agentStatus: {
    connecting: 'Connecting to agent…',
    connected: 'Agent connected',
    disconnected: 'Agent not connected',
  } satisfies Record<AgentStatus, string>,
  agentStartHint: 'Start the agent with: python -m agent.main',
} as const;
