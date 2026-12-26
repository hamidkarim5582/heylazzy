// React hook: the current connection state to the local agent.
import { useEffect, useState } from 'react';
import type { AgentStatus } from '../shared/agentStatus';
import type { HeyLazzyApi } from '../shared/ipc';

export type AgentStatusApi = Pick<HeyLazzyApi, 'getAgentStatus' | 'onAgentStatus'>;

export function useAgentStatus(api: AgentStatusApi): AgentStatus {
  const [status, setStatus] = useState<AgentStatus>('connecting');

  useEffect(() => {
    let gotEvent = false;
    let active = true;
    const unsubscribe = api.onAgentStatus((next) => {
      gotEvent = true;
      setStatus(next);
    });
    api
      .getAgentStatus()
      .then((current) => {
        if (active && !gotEvent) setStatus(current);
      })
      .catch(() => {
        if (active && !gotEvent) setStatus('disconnected');
      });
    return () => {
      active = false;
      unsubscribe();
    };
  }, [api]);

  return status;
}
