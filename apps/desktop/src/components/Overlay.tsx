// The always-on-top overlay: run state with Stop / Resume, or the confirmation dialog.
// Allow must be clicked on purpose: it is off for a moment after the dialog appears, there
// is no keyboard shortcut for it, and when the time runs out the answer is no.
import { useEffect, useState } from 'react';
import type { HeyLazzyApi, OverlayView } from '../shared/ipc';
import type { ConfirmRequest } from '../shared/protocol';
import { describeConfirmation, describeDecision, formatCost, strings } from '../shared/strings';
import { StopButton } from './StopButton';

export const ALLOW_DELAY_MS = 600;
const TICK_MS = 200;

type OverlayApi = Pick<
  HeyLazzyApi,
  'getOverlay' | 'onOverlay' | 'answerConfirm' | 'stopRun' | 'pauseRun' | 'resumeRun'
>;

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
    <section className="float dialog" role="alertdialog" aria-labelledby="confirm-title">
      <div className="panel-head">
        <h1 id="confirm-title">{strings.overlay.confirmTitle}</h1>
        <StopButton api={api} />
      </div>
      <p className="dialog-action one-line" dir="auto" title={description}>
        {description}
      </p>
      <p>{strings.rules[request.rule]}</p>
      <div className="dialog-buttons">
        <button
          type="button"
          className="btn deny"
          disabled={closed}
          onClick={() => {
            answer(false);
          }}
        >
          {strings.overlay.deny} ({secondsLeft})
        </button>
        <button
          type="button"
          className="btn main"
          disabled={closed || elapsedMs < ALLOW_DELAY_MS}
          onClick={() => {
            answer(true);
          }}
        >
          {strings.overlay.allow}
        </button>
      </div>
    </section>
  );
}

type RunView = Exclude<NonNullable<OverlayView>, { kind: 'confirming' }>;

/** What the bar says below the status: the note first, then the real action. */
function barLines(view: RunView): string[] {
  const { kind, reason, step } = view;
  if (kind === 'asking') return [strings.overlay.askingHint];
  const now = step ? strings.task.phases[step.phase] : '';
  const lines = step ? [step.note || now, step.action ? describeDecision(step.action) : ''] : [];
  const paused = kind === 'paused' && reason ? strings.overlay.pausedBy[reason] : '';
  return (paused ? [paused, lines[1] ?? ''] : lines).filter(Boolean);
}

function Bar({ api, view }: { api: OverlayApi; view: RunView }) {
  const { step } = view;
  const paused = view.kind === 'paused';
  const [first, second] = barLines(view);
  return (
    <section className="float bar" role="status">
      <div className="bar-text">
        <p className="one-line">
          {strings.overlay[view.kind]} ({step?.step ?? view.index + 1}/{view.total})
          {step && ` · ${formatCost(step.total_cost_usd)}`}
        </p>
        {first && (
          <p className="one-line bar-now" dir="auto" title={first}>
            {first}
          </p>
        )}
        {second && (
          <p className="one-line" dir="auto" title={second}>
            {second}
          </p>
        )}
      </div>
      {paused && (
        <button
          type="button"
          className="btn main"
          onClick={() => {
            api.resumeRun();
          }}
        >
          {strings.overlay.resume}
        </button>
      )}
      {/* Moving the mouse here already pauses. So Resume never takes this button's place:
          a click meant for Pause must not resume. */}
      {view.kind !== 'asking' && (
        <button
          type="button"
          className="btn soft"
          disabled={paused}
          onClick={() => {
            api.pauseRun();
          }}
        >
          {paused ? strings.overlay.paused : strings.overlay.pause}
        </button>
      )}
      <StopButton api={api} />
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
  return <Bar api={api} view={view} />;
}
