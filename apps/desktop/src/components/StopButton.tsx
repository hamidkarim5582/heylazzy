// The Stop button: the only red thing in the app.
import type { HeyLazzyApi } from '../shared/ipc';
import { strings } from '../shared/strings';

export function StopButton({ api }: { api: Pick<HeyLazzyApi, 'stopRun'> }) {
  return (
    <button
      type="button"
      className="btn stop"
      title={strings.overlay.stopHint}
      onClick={() => void api.stopRun()}
    >
      <span className="stop-square" aria-hidden="true" />
      {strings.overlay.stop}
    </button>
  );
}
