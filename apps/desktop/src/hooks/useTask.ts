// The state behind Home and History: which model runs, the task's steps, the open question,
// how the task ended, and the tasks since the app was opened (in memory only, no pictures).
import { useEffect, useState } from 'react';
import type { HeyLazzyApi, TaskOutcome } from '../shared/ipc';
import type { ModelInfo, TaskStep, UserQuestion } from '../shared/protocol';

export type TaskApi = Pick<
  HeyLazzyApi,
  | 'getModel'
  | 'onModel'
  | 'runTask'
  | 'onTaskStep'
  | 'onQuestion'
  | 'answerQuestion'
  | 'confirmAccount'
  | 'stopRun'
>;

export interface HistoryEntry {
  key: number;
  title: string;
  task: string;
  /** Set when an example script ran; null for a task the model worked out itself. */
  script: string | null;
  outcome: TaskOutcome;
}

export interface TaskState {
  model: ModelInfo | null;
  steps: TaskStep[];
  question: UserQuestion | null;
  outcome: TaskOutcome | null;
  running: boolean;
  history: HistoryEntry[];
  start: (task: string, script: string | null) => void;
  clearHistory: () => void;
}

/** Each step is sent several times while it progresses; the last version counts. */
function withStep(steps: TaskStep[], next: TaskStep): TaskStep[] {
  return [...steps.filter((step) => step.step !== next.step), next];
}

/** Could any task start now? The agent checks all of this again. */
export function canStart({ model, running }: TaskState, connected: boolean): boolean {
  if (!model || !connected || running || model.problem !== null) return false;
  return !model.live || model.account_confirmed;
}

export function useTask(api: TaskApi): TaskState {
  const [model, setModel] = useState<ModelInfo | null>(null);
  const [steps, setSteps] = useState<TaskStep[]>([]);
  const [question, setQuestion] = useState<UserQuestion | null>(null);
  const [outcome, setOutcome] = useState<TaskOutcome | null>(null);
  const [running, setRunning] = useState(false);
  const [history, setHistory] = useState<HistoryEntry[]>([]);

  useEffect(() => {
    let gotEvent = false;
    const unsubscribe = [
      api.onModel((next) => {
        gotEvent = true;
        setModel(next);
      }),
      api.onTaskStep((step) => {
        setSteps((before) => withStep(before, step));
      }),
      api.onQuestion(setQuestion),
    ];
    void api.getModel().then((current) => {
      if (!gotEvent) setModel(current);
    });
    return () => {
      for (const stop of unsubscribe) stop();
    };
  }, [api]);

  const start = (task: string, script: string | null): void => {
    const title = model?.scripts.find(({ id }) => id === script)?.title ?? task;
    setSteps([]);
    setOutcome(null);
    setRunning(true);
    void api.runTask(task, script).then((result) => {
      setOutcome(result);
      setRunning(false);
      setHistory((before) => [
        { key: (before[0]?.key ?? 0) + 1, title, task, script, outcome: result },
        ...before,
      ]);
    });
  };
  const clearHistory = (): void => {
    setHistory([]);
  };

  return { model, steps, question, outcome, running, history, start, clearHistory };
}
