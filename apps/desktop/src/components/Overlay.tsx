// The always-on-top overlay: run state with Stop / Resume, or the confirmation dialog.
// Allow must be clicked on purpose: it is off for a moment after the dialog appears, there
// is no keyboard shortcut for it, and when the time runs out the answer is no.
import { useEffect, useState } from 'react';
import type { HeyLazzyApi, OverlayView } from '../shared/ipc';
import type { ConfirmRequest } from '../shared/protocol';
import { describeConfirmation, strings } from '../shared/strings';

export const ALLOW_DELAY_MS = 600;
const TICK_MS = 200;

type OverlayApi = Pick<
  HeyLazzyApi,
  'getOverlay' | 'onOverlay' | 'answerConfirm' | 'stopRun' | 'resumeRun'
>;

function StopButton({ api }: { api: OverlayApi }) {
  return (
    <button type="button" className="overlay-stop" onClick={() => void api.stopRun()}>
      {strings.overlay.stop} <small>{strings.overlay.stopHint}</small>
    </button>
  );
}

function ConfirmDialog({ api, request }: { api: OverlayApi; request: ConfirmRequest }) {
  const [elapsedMs, setElapsedMs] = useState(0);
  const [answered, setAnswered] = useState(false);

  useEffect(() => {
    const started = Date.now();
    const timer = setInterval(() => {
      setElapsedMs(Date.now() - started);
    }, TICK_MS);
    return () => {
      clearInterval(timer);
    };
  }, []);

  const secondsLeft = Math.max(0, Math.ceil(request.timeout_s - elapsedMs / 1000));
  const answer = (allow: boolean): void => {
    setAnswered(true);
    api.answerConfirm(request.id, allow);
  };
  const closed = answered || secondsLeft === 0;
  const description = describeConfirmation(request);

  return (
    <section className="overlay overlay-confirm" role="alertdialog" aria-labelledby="confirm-title">
      <h1 id="confirm-title">{strings.overlay.confirmTitle}</h1>
      <p className="overlay-line" dir="auto" title={description}>
        {description}
      </p>
      <p className="overlay-reason">{strings.rules[request.rule]}</p>
      <div className="overlay-buttons">
        <button
          type="button"
          disabled={closed || elapsedMs < ALLOW_DELAY_MS}
          onClick={() => {
            answer(true);
          }}
        >
          {strings.overlay.allow}
        </button>
        <button
          type="button"
          className="overlay-deny"
          disabled={closed}
          onClick={() => {
            answer(false);
          }}
        >
          {strings.overlay.deny} ({secondsLeft})
        </button>
        <StopButton api={api} />
      </div>
    </section>
  );
}

export function Overlay({ api }: { api: OverlayApi }) {
  const [view, setView] = useState<OverlayView>(null);

  useEffect(() => {
    let gotEvent = false;
    const unsubscribe = api.onOverlay((next) => {
      gotEvent = true;
      setView(next);
    });
    void api.getOverlay().then((current) => {
      if (!gotEvent) setView(current);
    });
    return unsubscribe;
  }, [api]);

  if (!view) return null;
  if (view.kind === 'confirming') {
    return <ConfirmDialog key={view.request.id} api={api} request={view.request} />;
  }
  const paused = view.kind === 'paused';
  return (
    <section className={`overlay overlay-${view.kind}`} role="status">
      <h1>
        {strings.overlay[view.kind]} ({view.index + 1}/{view.total})
      </h1>
      {paused && view.reason && <p>{strings.overlay.pausedBy[view.reason]}</p>}
      <div className="overlay-buttons">
        {paused && (
          <button
            type="button"
            onClick={() => {
              api.resumeRun();
            }}
          >
            {strings.overlay.resume}
          </button>
        )}
        <StopButton api={api} />
      </div>
    </section>
  );
}
