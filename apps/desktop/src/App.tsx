// Root renderer component: the menu, its pages and the moving background. The Developer page
// (capture and action debugging) exists in development builds only.
import { useEffect, useState } from 'react';
import { ActionDebug } from './components/ActionDebug';
import { Backdrop } from './components/Backdrop';
import { CaptureDebug } from './components/CaptureDebug';
import { History } from './components/History';
import { Settings } from './components/Settings';
import { Sidebar } from './components/Sidebar';
import type { Page } from './components/Sidebar';
import { TaskPanel } from './components/TaskPanel';
import { useAgentStatus } from './hooks/useAgentStatus';
import { useTask } from './hooks/useTask';
import { useWindowActive } from './hooks/useWindowActive';
import type { AgentStatus } from './shared/agentStatus';
import type { AppInfo, HeyLazzyApi } from './shared/ipc';
import type { CaptureResult, Target } from './shared/protocol';
import { strings } from './shared/strings';

const HINTS: Partial<Record<AgentStatus, string>> = strings.agentHint;

function Developer({ api, enabled }: { api: HeyLazzyApi; enabled: boolean }) {
  const [capture, setCapture] = useState<CaptureResult | null>(null);
  const [target, setTarget] = useState<Target | null>(null);
  return (
    <div className="glass developer">
      <ActionDebug
        api={api}
        enabled={enabled}
        capture={capture}
        target={target}
        onTarget={setTarget}
      />
      <CaptureDebug
        api={api}
        enabled={enabled}
        onCapture={(result) => {
          setCapture(result);
          setTarget(null); // element ids belong to one capture
        }}
        onPoint={setTarget}
      />
    </div>
  );
}

export function App({ api }: { api: HeyLazzyApi }) {
  const status = useAgentStatus(api);
  const state = useTask(api);
  const active = useWindowActive();
  const [info, setInfo] = useState<AppInfo | null>(null);
  const [animations, setAnimations] = useState(false);
  const [page, setPage] = useState<Page>('home');
  const [seenQuestion, setSeenQuestion] = useState<number | null>(null);

  useEffect(() => {
    void api.getAppInfo().then((next) => {
      setInfo(next);
      setAnimations(next.animations);
    });
  }, [api]);

  const questionId = state.question?.id ?? null;
  if (questionId !== seenQuestion) {
    setSeenQuestion(questionId);
    if (questionId !== null) setPage('home'); // the question is there, and the task waits
  }

  const connected = status === 'connected';
  const hint = HINTS[status];
  return (
    <div
      className="app"
      data-animations={animations ? 'on' : 'off'}
      data-moving={animations && active}
      data-solid={info?.solidPanels ?? false}
    >
      <Backdrop />
      <Sidebar page={page} onPage={setPage} status={status} developer={info?.debugPanel ?? false} />
      <main>
        {hint && <p className="notice">{hint}</p>}
        {info && !info.stopHotkeyReady && (
          <p className="notice" role="alert">
            {strings.stopHotkeyTaken}
          </p>
        )}
        {/* Home and Developer stay in place, so a half-written task or a capture is kept. */}
        <div hidden={page !== 'home'}>
          <TaskPanel api={api} state={state} enabled={connected} />
        </div>
        {page === 'history' && (
          <History
            state={state}
            enabled={connected}
            onStarted={() => {
              setPage('home');
            }}
          />
        )}
        {page === 'settings' && (
          <Settings
            api={api}
            model={state.model}
            enabled={connected && !state.running}
            animations={animations}
            onAnimations={setAnimations}
          />
        )}
        {info?.debugPanel && (
          <div hidden={page !== 'developer'}>
            <Developer api={api} enabled={connected} />
          </div>
        )}
      </main>
    </div>
  );
}
