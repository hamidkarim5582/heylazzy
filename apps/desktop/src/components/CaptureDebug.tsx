// Debug view: asks the agent for a screenshot + UI tree and shows them side by side with
// the time each took. The image is kept in memory only (safety rule 8).
import { useState } from 'react';
import type { MouseEvent } from 'react';
import type { CaptureErrorCode, HeyLazzyApi } from '../shared/ipc';
import type { CaptureResult } from '../shared/protocol';
import { formatCaptureStats, strings } from '../shared/strings';

export const CAPTURE_DELAY_MS = 3000;

type CaptureState =
  | { kind: 'idle' }
  | { kind: 'capturing'; delayed: boolean }
  | { kind: 'done'; result: CaptureResult }
  | { kind: 'error'; error: CaptureErrorCode };

/** The screenshot pixel under a click on the (scaled) image. */
function pointIn(event: MouseEvent<HTMLImageElement>, result: CaptureResult) {
  const shown = event.currentTarget.getBoundingClientRect();
  const { image_width: width, image_height: height } = result.geometry;
  const x = Math.floor(((event.clientX - shown.left) / shown.width) * width);
  const y = Math.floor(((event.clientY - shown.top) / shown.height) * height);
  return { x: Math.min(width - 1, Math.max(0, x)), y: Math.min(height - 1, Math.max(0, y)) };
}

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
  onCapture,
  onPoint,
}: {
  api: Pick<HeyLazzyApi, 'captureScreen'>;
  enabled: boolean;
  onCapture?: (result: CaptureResult) => void;
  onPoint?: (point: { x: number; y: number }) => void;
}) {
  const [state, setState] = useState<CaptureState>({ kind: 'idle' });
  const busy = state.kind === 'capturing';

  const capture = async (delayMs: number): Promise<void> => {
    setState({ kind: 'capturing', delayed: delayMs > 0 });
    const outcome = await api.captureScreen(delayMs);
    if (outcome.ok) onCapture?.(outcome.result);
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
              onClick={(event) => {
                onPoint?.(pointIn(event, state.result));
              }}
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
