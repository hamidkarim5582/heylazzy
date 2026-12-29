// Root renderer component: agent connection status, the perception debug view and, in
// development builds, the action debug panel.
import { useEffect, useState } from 'react';
import { ActionDebug } from './components/ActionDebug';
import { CaptureDebug } from './components/CaptureDebug';
import { StatusBadge } from './components/StatusBadge';
import { useAgentStatus } from './hooks/useAgentStatus';
import { APP_NAME } from './shared/appInfo';
import type { AppInfo, HeyLazzyApi } from './shared/ipc';
import type { CaptureResult, Target } from './shared/protocol';
import { strings } from './shared/strings';

export function App({ api }: { api: HeyLazzyApi }) {
  const status = useAgentStatus(api);
  const [info, setInfo] = useState<AppInfo | null>(null);
  const [capture, setCapture] = useState<CaptureResult | null>(null);
  const [target, setTarget] = useState<Target | null>(null);

  useEffect(() => {
    void api.getAppInfo().then(setInfo);
  }, [api]);

  const connected = status === 'connected';
  return (
    <main className="app">
      <h1>{APP_NAME}</h1>
      <StatusBadge status={status} />
      {info && !info.stopHotkeyReady && (
        <p className="capture-error" role="alert">
          {strings.stopHotkeyTaken}
        </p>
      )}
      {info?.debugPanel && (
        <ActionDebug
          api={api}
          enabled={connected}
          capture={capture}
          target={target}
          onTarget={setTarget}
        />
      )}
      <CaptureDebug
        api={api}
        enabled={connected}
        onCapture={(result) => {
          setCapture(result);
          setTarget(null); // element ids belong to one capture
        }}
        onPoint={setTarget}
      />
    </main>
  );
}
