// Home, the command box: give HeyLazzy a task, then follow what it saw, decided and did.
// Screen text and the model's words are shown as plain text only.
import { useState } from 'react';
import type { SyntheticEvent } from 'react';
import { canStart } from '../hooks/useTask';
import type { TaskApi, TaskState } from '../hooks/useTask';
import type { TaskOutcome } from '../shared/ipc';
import { MAX_ANSWER_CHARS, MAX_TASK_CHARS } from '../shared/protocol';
import type { ModelInfo, TaskStep, UserQuestion } from '../shared/protocol';
import {
  describeDecision,
  describeScreen,
  describeStepResult,
  formatBudget,
  formatCost,
  strings,
} from '../shared/strings';
import { StopButton } from './StopButton';

const text = strings.task;

function AccountCheck({ api, model }: { api: TaskApi; model: ModelInfo }) {
  const [checked, setChecked] = useState(false);
  const [failed, setFailed] = useState(false);
  return (
    <section className="glass panel">
      <h2>{text.accountTitle}</h2>
      <p>{text.accountText(model.account)}</p>
      <label>
        <input
          type="checkbox"
          checked={checked}
          onChange={(event) => {
            setChecked(event.target.checked);
          }}
        />{' '}
        {text.accountCheck(model.account)}
      </label>
      <div className="buttons">
        <button
          type="button"
          className="btn main"
          disabled={!checked}
          onClick={() => {
            void api.confirmAccount(model.account).then((ok) => {
              setFailed(!ok);
            });
          }}
        >
          {text.accountConfirm}
        </button>
      </div>
      {failed && (
        <p className="notice" role="alert">
          {text.accountFailed}
        </p>
      )}
    </section>
  );
}

function Question({ api, question }: { api: TaskApi; question: UserQuestion }) {
  const [answer, setAnswer] = useState('');
  const submit = (event: SyntheticEvent): void => {
    event.preventDefault();
    api.answerQuestion(question.id, question.secret ? '' : answer);
  };
  return (
    <form className="glass panel" onSubmit={submit} aria-label={text.questionTitle}>
      <h2>{text.questionTitle}</h2>
      <p dir="auto">{question.question}</p>
      {question.refused && (
        <p className="notice" role="alert">
          {text.refusedHint}
        </p>
      )}
      {question.secret ? (
        <p>{text.secretHint}</p>
      ) : (
        <input
          type="text"
          className="field"
          dir="auto"
          aria-label={text.answer}
          autoComplete="off"
          autoFocus
          maxLength={MAX_ANSWER_CHARS}
          value={answer}
          onChange={(event) => {
            setAnswer(event.target.value);
          }}
        />
      )}
      <div className="buttons">
        <button type="submit" className="btn main" disabled={!question.secret && !answer.trim()}>
          {question.secret ? text.secretDone : text.answer}
        </button>
        <button
          type="button"
          className="btn soft"
          onClick={() => {
            api.answerQuestion(question.id, null);
          }}
        >
          {text.endTask}
        </button>
      </div>
    </form>
  );
}

function Step({ step }: { step: TaskStep }) {
  return (
    <li className={step.suspicious ? 'task-suspicious' : undefined}>
      <strong>
        {text.step} {step.step}
      </strong>{' '}
      <small>{formatCost(step.step_cost_usd)}</small>
      {step.suspicious && <p className="notice">{text.suspicious}</p>}
      <p>
        <span>{text.saw}</span> {describeScreen(step)}
      </p>
      {(step.action ?? step.note) && (
        <p>
          <span>{text.decided}</span> {step.action && describeDecision(step.action)}
          {step.note && <bdi> — {step.note}</bdi>}
        </p>
      )}
      <p>
        <span>{text.did}</span> {describeStepResult(step)}
      </p>
    </li>
  );
}

function Result({ outcome, simulated }: { outcome: TaskOutcome; simulated: boolean }) {
  const stop =
    outcome.stop && `${strings.actions.stopped[outcome.stop.how]} (${String(outcome.stop.ms)} ms)`;
  if (!outcome.ok) {
    return (
      <p className="notice" role="alert">
        {stop ?? strings.actions.errors[outcome.error]}
      </p>
    );
  }
  const { end, problem, message, steps, tokens, cost_usd: cost } = outcome.result;
  return (
    <section role="status">
      <h2>{text.ends[end]}</h2>
      {problem && <p className="notice">{text.problems[problem]}</p>}
      {message && <p dir="auto">{message}</p>}
      <p className="note">
        {[
          text.stepCount(steps),
          text.tokenCount(tokens),
          `${formatCost(cost)}${simulated ? ` (${text.simulated})` : ''}`,
          ...(stop ? [stop] : []),
        ].join(' · ')}
      </p>
    </section>
  );
}

function MicIcon() {
  return (
    <svg className="line-icon" width="22" height="22" viewBox="0 0 24 24" aria-hidden="true">
      <rect x="9" y="3" width="6" height="11" rx="3" />
      <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
    </svg>
  );
}

interface TaskPanelProps {
  api: TaskApi;
  state: TaskState;
  enabled: boolean;
}

export function TaskPanel({ api, state, enabled }: TaskPanelProps) {
  const { model, steps, question, outcome, running, start } = state;
  const [task, setTask] = useState('');
  const [script, setScript] = useState('');
  const [talkHint, setTalkHint] = useState(false);
  if (!model) return <h1 className="home-title">{text.title}</h1>;

  const chosen = model.scripts.find(({ id }) => id === script);
  const needsAccount = model.live && !model.problem && !model.account_confirmed;
  const ready = canStart(state, enabled) && (model.live ? task.trim() !== '' : !!chosen);
  const spent = steps.at(-1)?.total_cost_usd ?? 0;
  const modelHint = model.live
    ? text.liveModel(model.name, formatBudget(model.budget_usd), model.max_steps)
    : text.scriptedModel;
  const cards = model.live
    ? text.ideas.map((idea) => ({ key: idea.task, title: idea.task, note: idea.where }))
    : model.scripts.map(({ id, title, task: note }) => ({ key: id, title, note }));
  const submit = (event: SyntheticEvent): void => {
    event.preventDefault();
    if (!ready) return; // Enter in the text box also ends up here
    if (model.live) start(task, null);
    else start('', script);
  };

  return (
    <section className="home">
      <h1 className="home-title enter">{text.title}</h1>
      {model.problem && (
        <p className="notice" role="alert">
          {text.problems[model.problem]}
        </p>
      )}
      {needsAccount && <AccountCheck api={api} model={model} />}
      {question && <Question key={question.id} api={api} question={question} />}
      <form className="glass command enter" onSubmit={submit}>
        <input
          type="text"
          dir="auto"
          autoComplete="off"
          aria-label={text.task}
          placeholder={model.live ? text.placeholder : text.practicePlaceholder}
          maxLength={MAX_TASK_CHARS}
          readOnly={!model.live}
          value={model.live ? task : (chosen?.title ?? '')}
          onChange={(event) => {
            setTask(event.target.value);
          }}
        />
        <button
          type="button"
          className="btn soft talk"
          aria-label={text.talk}
          onClick={() => {
            setTalkHint(true);
          }}
        >
          <MicIcon />
        </button>
        <button type="submit" className="btn main" disabled={!ready}>
          {text.start}
        </button>
      </form>
      <p className="hint" role="status">
        {talkHint ? text.talkLater : modelHint}
      </p>
      {(running || outcome !== null || steps.length > 0) && (
        <section className="glass panel">
          {running && (
            <div className="panel-head">
              <strong>
                {text.working} {formatCost(spent)}
                {!model.live && ` (${text.simulated})`}
              </strong>
              <StopButton api={api} />
            </div>
          )}
          {outcome && <Result outcome={outcome} simulated={!model.live} />}
          <ol className="task-steps">
            {steps.map((step) => (
              <Step key={step.step} step={step} />
            ))}
          </ol>
        </section>
      )}
      <h2>{text.ideasTitle}</h2>
      {cards.length === 0 && <p>{text.noScripts}</p>}
      <div className="cards">
        {cards.map(({ key, title, note }) => (
          <button
            key={key}
            type="button"
            className="glass card enter"
            aria-pressed={model.live ? undefined : key === script}
            onClick={() => {
              if (model.live) setTask(title);
              else setScript(key);
            }}
          >
            <span dir="auto">{title}</span>
            <small>{note}</small>
          </button>
        ))}
      </div>
      <p className="hint">{text.promise}</p>
    </section>
  );
}
