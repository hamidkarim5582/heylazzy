// Debug view: asks the agent for a screenshot + UI tree and shows them side by side with
// the time each took. The image is kept in memory only (safety rule 8).
import { useState } from 'react';
import type { CaptureErrorCode, HeyLazzyApi } from '../shared/ipc';
import type { CaptureResult } from '../shared/protocol';
import { formatCaptureStats, strings } from '../shared/strings';

export const CAPTURE_DELAY_MS = 3000;

type CaptureState =
  | { kind: 'idle' }
  | { kind: 'capturing'; delayed: boolean }
  | { kind: 'done'; result: CaptureResult }
  | { kind: 'error'; error: CaptureErrorCode };

function statsLine(result: CaptureResult): string {
  const g = result.geometry;
  return formatCaptureStats({
    screenshotMs: result.screenshot_ms,
    treeMs: result.tree_ms,
    elements: result.element_count,
    tokens: result.tree_tokens_estimate,
    treeStatus: result.tree_status,
    monitor: `${String(g.monitor_width)}×${String(g.monitor_height)} at (${String(g.monitor_left)},${String(g.monitor_top)})`,
    image: `${String(g.image_width)}×${String(g.image_height)}`,
    scale: g.scale_x,
  });
}

export function CaptureDebug({
  api,
  enabled,
}: {
  api: Pick<HeyLazzyApi, 'captureScreen'>;
  enabled: boolean;
}) {
  const [state, setState] = useState<CaptureState>({ kind: 'idle' });
  const busy = state.kind === 'capturing';

  const capture = async (delayMs: number): Promise<void> => {
    setState({ kind: 'capturing', delayed: delayMs > 0 });
    const outcome = await api.captureScreen(delayMs);
    setState(
      outcome.ok
        ? { kind: 'done', result: outcome.result }
        : { kind: 'error', error: outcome.error },
    );
  };

  return (
    <section className="capture">
      <h2>{strings.capture.title}</h2>
      <div className="capture-actions">
        <button type="button" disabled={!enabled || busy} onClick={() => void capture(0)}>
          {strings.capture.captureNow}
        </button>
        <button
          type="button"
          disabled={!enabled || busy}
          onClick={() => void capture(CAPTURE_DELAY_MS)}
        >
          {strings.capture.captureDelayed}
        </button>
        {busy && (
          <span className="capture-note">
            {strings.capture.capturing} {state.delayed && strings.capture.delayedHint}
          </span>
        )}
      </div>
      {state.kind === 'error' && (
        <p className="capture-error" role="alert">
          {strings.capture.errors[state.error]}
        </p>
      )}
      {state.kind === 'done' && (
        <>
          <p className="capture-stats">{statsLine(state.result)}</p>
          <div className="capture-panes">
            <img
              className="capture-image"
              alt={strings.capture.screenshotAlt}
              src={`data:image/png;base64,${state.result.screenshot_png_base64}`}
            />
            <div className="capture-tree">
              <h3>{strings.capture.treeTitle}</h3>
              <pre>{state.result.tree_text}</pre>
            </div>
          </div>
        </>
      )}
    </section>
  );
}
