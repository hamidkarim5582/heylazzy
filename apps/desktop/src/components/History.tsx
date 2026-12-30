// The tasks since the app was opened. Nothing here is written to disk.
import { canStart } from '../hooks/useTask';
import type { HistoryEntry, TaskState } from '../hooks/useTask';
import type { ModelInfo } from '../shared/protocol';
import { formatCost, strings } from '../shared/strings';

const text = strings.history;

function describe({ outcome, script }: HistoryEntry): string {
  if (!outcome.ok) return strings.actions.errors[outcome.error];
  const { end, steps, cost_usd: cost } = outcome.result;
  return [
    strings.task.ends[end],
    strings.task.stepCount(steps),
    script === null ? formatCost(cost) : text.practice,
  ].join(' · ');
}

/** A script needs Practice mode, a written task needs an AI. */
function fits(entry: HistoryEntry, model: ModelInfo | null): boolean {
  if (!model) return false;
  if (entry.script === null) return model.live;
  return !model.live && model.scripts.some(({ id }) => id === entry.script);
}

interface HistoryProps {
  state: TaskState;
  enabled: boolean;
  onStarted: () => void;
}

export function History({ state, enabled, onStarted }: HistoryProps) {
  const { history, model } = state;
  return (
    <div className="page">
      <div className="page-head">
        <h1>{text.title}</h1>
        <button
          type="button"
          className="btn soft"
          disabled={history.length === 0}
          onClick={state.clearHistory}
        >
          {text.clear}
        </button>
      </div>
      <p>{text.kept}</p>
      <div className="glass rows enter">
        {history.length === 0 && <p className="row">{text.empty}</p>}
        {history.map((entry) => (
          <div className="row" key={entry.key}>
            <div className="row-text">
              <strong dir="auto">{entry.title}</strong>
              <small>{describe(entry)}</small>
            </div>
            <button
              type="button"
              className="btn soft"
              disabled={!canStart(state, enabled) || !fits(entry, model)}
              onClick={() => {
                state.start(entry.task, entry.script);
                onStarted();
              }}
            >
              {text.again}
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}
