// Debug panel (development builds only): pick a target from the last capture, choose an
// action and run it, or queue a few actions. Everything still goes through the agent's
// safety policy and confirmation.
import { useState } from 'react';
import type { HeyLazzyApi, RunErrorCode, StopOutcome } from '../shared/ipc';
import {
  APP_NAMES,
  DIRECTIONS,
  KEYS,
  MAX_ACTIONS_PER_RUN,
  MAX_TEXT_CHARS,
} from '../shared/protocol';
import type {
  Action,
  ActionReport,
  ActionType,
  CapturedElement,
  CaptureResult,
  Direction,
  Key,
  KnownApp,
  Target,
} from '../shared/protocol';
import { strings } from '../shared/strings';

const text = strings.actions;
const TYPES = Object.keys(text.types) as ActionType[];
const TARGETED: readonly ActionType[] = [
  'click',
  'double_click',
  'right_click',
  'scroll',
  'type_text',
];

interface Draft {
  type: ActionType;
  text: string;
  replace: boolean;
  key: Key;
  hotkey: string;
  direction: Direction;
  amount: number;
  app: KnownApp;
  seconds: number;
}

const EMPTY: Draft = {
  type: 'click',
  text: '',
  replace: false,
  key: 'enter',
  hotkey: 'ctrl+c',
  direction: 'down',
  amount: 3,
  app: 'notepad',
  seconds: 2,
};

/** The action for the form's values, or null while something is missing. */
function buildAction(draft: Draft, target: Target | null): Action | null {
  switch (draft.type) {
    case 'click':
    case 'double_click':
    case 'right_click':
      return target && { type: draft.type, target };
    case 'scroll': {
      const amount = Math.min(20, Math.max(1, Math.round(draft.amount)));
      return target && { type: 'scroll', target, direction: draft.direction, amount };
    }
    case 'type_text':
      return draft.text
        ? { type: 'type_text', text: draft.text, target, replace: draft.replace }
        : null;
    case 'press_key':
      return { type: 'press_key', key: draft.key };
    case 'hotkey': {
      const keys = draft.hotkey
        .split('+')
        .map((key) => key.trim().toLowerCase())
        .filter(Boolean);
      return keys.length >= 2 ? { type: 'hotkey', keys } : null;
    }
    case 'open_app':
      return { type: 'open_app', app: draft.app };
    case 'wait':
      return { type: 'wait', seconds: Math.min(10, Math.max(0.1, draft.seconds)) };
  }
}

function elementLabel(element: CapturedElement): string {
  return `[${String(element.id)}] ${element.role} ${element.name.slice(0, 60)}`.trim();
}

function targetLabel(target: Target | null, elements: CapturedElement[]): string {
  if (!target) return '';
  if (!('element' in target)) {
    return `${text.point} (${target.x.toFixed(0)}, ${target.y.toFixed(0)})`;
  }
  const element = elements.find((e) => e.id === target.element);
  return element ? elementLabel(element) : `[${String(target.element)}]`;
}

function reportLine(report: ActionReport): string {
  const parts: string[] = [strings.outcomes[report.outcome]];
  if (report.risk) parts.push(strings.risks[report.risk]);
  if (report.rule && report.rule !== 'safe') parts.push(strings.rules[report.rule]);
  if (report.verified !== null) parts.push(report.verified ? text.verified : text.notVerified);
  if (report.ms > 0) parts.push(`${report.ms.toFixed(0)} ms`);
  return parts.join(' · ');
}

interface Queued {
  action: Action;
  label: string;
}

interface ActionDebugProps {
  api: Pick<HeyLazzyApi, 'runActions' | 'stopRun'>;
  enabled: boolean;
  capture: CaptureResult | null;
  target: Target | null;
  onTarget: (target: Target | null) => void;
}

export function ActionDebug({ api, enabled, capture, target, onTarget }: ActionDebugProps) {
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [queue, setQueue] = useState<Queued[]>([]);
  const [running, setRunning] = useState(false);
  const [reports, setReports] = useState<ActionReport[]>([]);
  const [error, setError] = useState<RunErrorCode | null>(null);
  const [stopped, setStopped] = useState<StopOutcome | null>(null);

  const elements = capture?.elements ?? [];
  const action = buildAction(draft, target);
  const change = (values: Partial<Draft>): void => {
    setDraft((current) => ({ ...current, ...values }));
  };
  const enqueue = (item: Action): void => {
    const where = 'target' in item ? targetLabel(item.target, elements) : '';
    setQueue([...queue, { action: item, label: `${text.types[item.type]} ${where}`.trim() }]);
  };

  const run = async (actions: Action[]): Promise<void> => {
    setRunning(true);
    setReports([]);
    setError(null);
    setStopped(null);
    const outcome = await api.runActions(capture?.capture_id ?? null, actions);
    if (outcome.ok) setReports(outcome.reports);
    else setError(outcome.error);
    setStopped(outcome.stop ?? null);
    setRunning(false);
  };

  return (
    <section className="actions">
      <h2>{text.title}</h2>
      <p className="capture-note">{text.hint}</p>
      <div className="actions-form">
        <Choice
          label={text.action}
          value={draft.type}
          options={TYPES}
          names={text.types}
          onPick={(type) => {
            change({ type });
          }}
        />
        {TARGETED.includes(draft.type) && (
          <TargetField
            target={target}
            elements={elements}
            empty={draft.type === 'type_text' ? text.noTarget : text.pickTarget}
            onTarget={onTarget}
          />
        )}
        <DraftFields draft={draft} change={change} />
        <button
          type="button"
          disabled={!enabled || running || !action}
          onClick={() => action && void run([action])}
        >
          {text.run}
        </button>
        <button
          type="button"
          disabled={!action || queue.length >= MAX_ACTIONS_PER_RUN}
          onClick={() => {
            if (action) enqueue(action);
          }}
        >
          {text.add}
        </button>
        <button
          type="button"
          disabled={!enabled}
          onClick={() => void api.stopRun().then(setStopped)}
        >
          {text.stop}
        </button>
      </div>
      {queue.length > 0 && (
        <div className="actions-queue">
          <ol>
            {queue.map((item, index) => (
              <li key={index}>{item.label}</li>
            ))}
          </ol>
          <button
            type="button"
            disabled={!enabled || running}
            onClick={() => void run(queue.map((item) => item.action))}
          >
            {text.runList}
          </button>
          <button
            type="button"
            onClick={() => {
              setQueue([]);
            }}
          >
            {text.clear}
          </button>
        </div>
      )}
      {running && <p className="capture-note">{text.running}</p>}
      {error && (
        <p className="capture-error" role="alert">
          {text.errors[error]}
        </p>
      )}
      {stopped && <p>{`${text.stopped[stopped.how]} (${String(stopped.ms)} ms)`}</p>}
      {reports.length > 0 && (
        <ol className="actions-reports">
          {reports.map((report, index) => (
            <li key={index}>{reportLine(report)}</li>
          ))}
        </ol>
      )}
    </section>
  );
}

function TargetField(props: {
  target: Target | null;
  elements: CapturedElement[];
  empty: string;
  onTarget: (target: Target | null) => void;
}) {
  const { target, elements } = props;
  const byId = target !== null && 'element' in target;
  return (
    <label>
      {text.target}
      <select
        value={byId ? String(target.element) : ''}
        onChange={(event) => {
          props.onTarget(event.target.value ? { element: Number(event.target.value) } : null);
        }}
      >
        <option value="">{target && !byId ? targetLabel(target, elements) : props.empty}</option>
        {elements.map((element) => (
          <option key={element.id} value={element.id}>
            {elementLabel(element)}
          </option>
        ))}
      </select>
    </label>
  );
}

function DraftFields({
  draft,
  change,
}: {
  draft: Draft;
  change: (values: Partial<Draft>) => void;
}) {
  switch (draft.type) {
    case 'type_text':
      return (
        <>
          <label>
            {text.text}
            <textarea
              dir="auto"
              rows={2}
              maxLength={MAX_TEXT_CHARS}
              value={draft.text}
              onChange={(event) => {
                change({ text: event.target.value });
              }}
            />
          </label>
          <label>
            {text.replace}
            <input
              type="checkbox"
              checked={draft.replace}
              onChange={(event) => {
                change({ replace: event.target.checked });
              }}
            />
          </label>
        </>
      );
    case 'press_key':
      return (
        <Choice
          label={text.key}
          value={draft.key}
          options={KEYS}
          onPick={(key) => {
            change({ key });
          }}
        />
      );
    case 'hotkey':
      return (
        <label>
          {text.hotkey}
          <input
            value={draft.hotkey}
            onChange={(event) => {
              change({ hotkey: event.target.value });
            }}
          />
        </label>
      );
    case 'scroll':
      return (
        <>
          <Choice
            label={text.direction}
            value={draft.direction}
            options={DIRECTIONS}
            onPick={(direction) => {
              change({ direction });
            }}
          />
          <NumberField
            label={text.amount}
            value={draft.amount}
            onChange={(amount) => {
              change({ amount });
            }}
          />
        </>
      );
    case 'open_app':
      return (
        <Choice
          label={text.app}
          value={draft.app}
          options={APP_NAMES}
          names={text.apps}
          onPick={(app) => {
            change({ app });
          }}
        />
      );
    case 'wait':
      return (
        <NumberField
          label={text.seconds}
          value={draft.seconds}
          onChange={(seconds) => {
            change({ seconds });
          }}
        />
      );
    default:
      return null;
  }
}

function NumberField(props: { label: string; value: number; onChange(value: number): void }) {
  return (
    <label>
      {props.label}
      <input
        type="number"
        value={props.value}
        onChange={(event) => {
          const value = event.target.valueAsNumber;
          if (Number.isFinite(value)) props.onChange(value);
        }}
      />
    </label>
  );
}

function Choice<T extends string>(props: {
  label: string;
  value: T;
  options: readonly T[];
  names?: Record<T, string>;
  onPick(value: T): void;
}) {
  return (
    <label>
      {props.label}
      <select
        value={props.value}
        onChange={(event) => {
          props.onPick(event.target.value as T);
        }}
      >
        {props.options.map((option) => (
          <option key={option} value={option}>
            {props.names?.[option] ?? option}
          </option>
        ))}
      </select>
    </label>
  );
}
