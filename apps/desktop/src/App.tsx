// Root renderer component. In M1 it only shows the agent connection status.
import { StatusBadge } from './components/StatusBadge';
import { useAgentStatus } from './hooks/useAgentStatus';
import type { AgentStatusApi } from './hooks/useAgentStatus';
import { APP_NAME } from './shared/appInfo';

export function App({ api }: { api: AgentStatusApi }) {
  const status = useAgentStatus(api);
  return (
    <main className="app">
      <h1>{APP_NAME}</h1>
      <StatusBadge status={status} />
    </main>
  );
}
