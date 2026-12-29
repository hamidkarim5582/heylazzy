// Root renderer component: agent connection status and the perception debug view.
import { CaptureDebug } from './components/CaptureDebug';
import { StatusBadge } from './components/StatusBadge';
import { useAgentStatus } from './hooks/useAgentStatus';
import { APP_NAME } from './shared/appInfo';
import type { HeyLazzyApi } from './shared/ipc';

export function App({ api }: { api: HeyLazzyApi }) {
  const status = useAgentStatus(api);
  return (
    <main className="app">
      <h1>{APP_NAME}</h1>
      <StatusBadge status={status} />
      <CaptureDebug api={api} enabled={status === 'connected'} />
    </main>
  );
}
