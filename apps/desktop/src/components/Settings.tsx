// Settings: who does the thinking, the most a task may cost, and the animations. The first
// two restart the agent. The API key is not here: it stays in .env and is never shown.
import { useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { MAX_BUDGET_USD, MIN_BUDGET_USD, SETTABLE_MODELS } from '../shared/ipc';
import type { HeyLazzyApi, SaveSettingsResult, SettingsPatch } from '../shared/ipc';
import type { ModelInfo } from '../shared/protocol';
import { formatBudget, strings } from '../shared/strings';

const text = strings.settings;
/** Several clicks on + or − restart the agent once, not once per click. */
export const SAVE_DELAY_MS = 700;
const STEP_CENTS = 10;

interface SettingsProps {
  api: Pick<HeyLazzyApi, 'saveSettings'>;
  model: ModelInfo | null;
  /** Connected and no task running: the agent may be restarted. */
  enabled: boolean;
  animations: boolean;
  onAnimations: (on: boolean) => void;
}

function Row({ title, hint, children }: { title: string; hint: string; children: ReactNode }) {
  return (
    <div className="row">
      <div className="row-text">
        <strong>{title}</strong>
        <small>{hint}</small>
      </div>
      {children}
    </div>
  );
}

function CostLimit({
  budgetUsd,
  enabled,
  save,
}: {
  budgetUsd: number | undefined;
  enabled: boolean;
  save: (patch: SettingsPatch) => Promise<boolean>;
}) {
  const [draft, setDraft] = useState<number | null>(null); // cents, until the agent has it
  const pending = useRef<{ timer: ReturnType<typeof setTimeout>; send: () => void } | null>(null);
  const cents = draft ?? (budgetUsd === undefined ? null : Math.round(budgetUsd * 100));

  useEffect(
    () => () => {
      // Leaving the page must not lose the new limit.
      if (!pending.current) return;
      clearTimeout(pending.current.timer);
      pending.current.send();
    },
    [],
  );

  const change = (by: number): void => {
    if (cents === null) return;
    const next = Math.min(MAX_BUDGET_USD * 100, Math.max(MIN_BUDGET_USD * 100, cents + by));
    setDraft(next);
    if (pending.current) clearTimeout(pending.current.timer);
    const send = (): void => {
      pending.current = null;
      void save({ budgetUsd: next / 100 }).then((ok) => {
        if (!ok) setDraft(null);
      });
    };
    pending.current = { timer: setTimeout(send, SAVE_DELAY_MS), send };
  };

  return (
    <div className="stepper">
      <button
        type="button"
        className="btn soft"
        aria-label={text.less}
        disabled={!enabled || cents === null || cents <= MIN_BUDGET_USD * 100}
        onClick={() => {
          change(-STEP_CENTS);
        }}
      >
        −
      </button>
      <output>{cents === null ? '–' : formatBudget(cents / 100)}</output>
      <button
        type="button"
        className="btn soft"
        aria-label={text.more}
        disabled={!enabled || cents === null || cents >= MAX_BUDGET_USD * 100}
        onClick={() => {
          change(STEP_CENTS);
        }}
      >
        +
      </button>
    </div>
  );
}

export function Settings({ api, model, enabled, animations, onAnimations }: SettingsProps) {
  const [problem, setProblem] = useState<Exclude<SaveSettingsResult, 'ok'> | null>(null);
  const save = async (patch: SettingsPatch): Promise<boolean> => {
    const result = await api.saveSettings(patch);
    setProblem(result === 'ok' ? null : result);
    return result === 'ok';
  };
  const settable = SETTABLE_MODELS.find((name) => name === model?.name);

  return (
    <div className="page">
      <h1>{text.title}</h1>
      {problem && (
        <p className="notice" role="alert">
          {text.problems[problem]}
        </p>
      )}
      <div className="glass rows enter">
        <Row title={text.model} hint={text.modelHint}>
          <select
            className="btn soft"
            aria-label={text.model}
            disabled={!enabled}
            value={settable ?? ''}
            onChange={(event) => {
              const chosen = SETTABLE_MODELS.find((name) => name === event.target.value);
              if (chosen) void save({ model: chosen });
            }}
          >
            {!settable && <option value="">{model?.name ?? '–'}</option>}
            {SETTABLE_MODELS.map((name) => (
              <option key={name} value={name}>
                {text.models[name]}
              </option>
            ))}
          </select>
        </Row>
        <Row title={text.budget} hint={text.budgetHint}>
          <CostLimit budgetUsd={model?.budget_usd} enabled={enabled} save={save} />
        </Row>
        <Row title={text.animations} hint={text.animationsHint}>
          <button
            type="button"
            role="switch"
            className="btn soft"
            aria-label={text.animations}
            aria-checked={animations}
            onClick={() => {
              void save({ animations: !animations }).then((ok) => {
                if (ok) onAnimations(!animations);
              });
            }}
          >
            {animations ? text.on : text.off}
          </button>
        </Row>
        <Row title={text.talk} hint={text.talkHint}>
          <strong>{text.talkKeys}</strong>
        </Row>
        <Row title={text.stop} hint={text.stopHint}>
          <strong>{text.stopKeys}</strong>
        </Row>
      </div>
    </div>
  );
}
