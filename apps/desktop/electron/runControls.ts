// Run, stop, pause and confirmation in the main process, and what the overlay shows.
// Stop has a second line of defence: if the agent does not confirm in time, its process is
// ended, so stopping always works within 500 ms (safety rule 2).
import type { OverlayView, RunOutcome, StopOutcome, TaskOutcome } from '../src/shared/ipc';
import {
  MAX_ACTIONS_PER_RUN,
  MAX_ANSWER_CHARS,
  MAX_TASK_CHARS,
  toAction,
} from '../src/shared/protocol';
import type {
  Action,
  ConfirmRequest,
  RunStateChanged,
  TaskStep,
  UserQuestion,
} from '../src/shared/protocol';

export const STOP_CONFIRM_MS = 400;

export interface RunAgent {
  runActions(captureId: number | null, actions: Action[]): Promise<RunOutcome>;
  runTask(task: string, script: string | null): Promise<TaskOutcome>;
  answerQuestion(id: number, text: string | null): void;
  stopRun(): Promise<boolean | null>;
  pauseRun(): void;
  resumeRun(): void;
  answerConfirm(id: number, allow: boolean): void;
}

export interface RunControlsOptions {
  agent: RunAgent;
  /** End the agent process. False if it is not ours to end (manual mode). */
  killAgent(): boolean;
  onOverlay(view: OverlayView): void;
  /** The app's main window steps aside while actions run. */
  onRunning(running: boolean): void;
  /** Null: answered, or the task is over. The main window comes back for the answer. */
  onQuestion(question: UserQuestion | null): void;
  now?: () => number;
}

export class RunControls {
  private view: OverlayView = null;
  private active = false;
  private step: TaskStep | null = null;
  private question: UserQuestion | null = null;
  private stopping: Promise<StopOutcome> | null = null;
  private readonly now: () => number;

  constructor(private readonly options: RunControlsOptions) {
    this.now = options.now ?? (() => performance.now());
  }

  get busy(): boolean {
    return this.active;
  }

  getView(): OverlayView {
    return this.view;
  }

  async run(captureId: unknown, rawActions: unknown): Promise<RunOutcome> {
    if (this.active) return { ok: false, error: 'busy' };
    const actions = toActions(rawActions);
    const capture = captureId === null || Number.isInteger(captureId);
    if (!actions || !capture) return { ok: false, error: 'invalid' };
    return this.during(actions.length, () =>
      this.options.agent.runActions(captureId as number | null, actions),
    );
  }

  /** `maxSteps` is only for the overlay's "step 3/25". */
  async runTask(task: unknown, script: unknown, maxSteps: number): Promise<TaskOutcome> {
    if (this.active) return { ok: false, error: 'busy' };
    const validTask = typeof task === 'string' && task.length <= MAX_TASK_CHARS;
    const validScript = script === null || typeof script === 'string';
    if (!validTask || !validScript) return { ok: false, error: 'invalid' };
    return this.during(maxSteps, () => this.options.agent.runTask(task, script));
  }

  private async during<T extends RunOutcome | TaskOutcome>(
    total: number,
    work: () => Promise<T>,
  ): Promise<T> {
    this.active = true;
    this.stopping = null;
    this.step = null;
    this.options.onRunning(true);
    this.show({ kind: 'running', index: 0, total, reason: null, step: null });
    try {
      const outcome = await work();
      // The Stop buttons and hotkey live outside the main window, so report the stop here.
      const stop = await this.lastStop();
      return stop ? { ...outcome, stop } : outcome;
    } finally {
      this.active = false;
      this.closeQuestion();
      this.show(null);
      this.options.onRunning(false);
    }
  }

  private lastStop(): Promise<StopOutcome> | null {
    return this.stopping;
  }

  stop(): Promise<StopOutcome> {
    const stopping = this.stopNow();
    if (this.active) this.stopping ??= stopping;
    return stopping;
  }

  private async stopNow(): Promise<StopOutcome> {
    const started = this.now();
    let timer: ReturnType<typeof setTimeout> | undefined;
    const late = new Promise<'late'>((resolve) => {
      timer = setTimeout(() => {
        resolve('late');
      }, STOP_CONFIRM_MS);
    });
    const answer = await Promise.race([this.options.agent.stopRun(), late]);
    clearTimeout(timer);
    const how = this.stopResult(answer);
    return { how, ms: Math.round(this.now() - started) };
  }

  private stopResult(answer: boolean | null | 'late'): StopOutcome['how'] {
    const unanswered = answer === 'late' || (answer === null && this.active);
    if (unanswered) return this.options.killAgent() ? 'killed' : 'failed';
    return answer ? 'stopped' : 'idle';
  }

  pause(): void {
    if (this.view?.kind === 'running') this.options.agent.pauseRun();
  }

  resume(): void {
    if (this.view?.kind === 'paused') this.options.agent.resumeRun();
  }

  /** Only the question on screen can be answered; anything but `true` means no. */
  answer(id: unknown, allow: unknown): void {
    if (this.view?.kind !== 'confirming' || this.view.request.id !== id) return;
    this.options.agent.answerConfirm(this.view.request.id, allow === true);
  }

  onRunState(message: RunStateChanged): void {
    const { state, index, total, reason } = message;
    if (!this.active || state === 'confirming') return; // the confirm_request brings the dialog
    this.show(state === 'idle' ? null : { kind: state, index, total, reason, step: this.step });
  }

  onTaskStep(step: TaskStep): void {
    if (!this.active) return;
    this.step = step;
    if (this.view && this.view.kind !== 'confirming') this.show({ ...this.view, step });
  }

  onQuestion(question: UserQuestion): void {
    if (!this.active) {
      this.options.agent.answerQuestion(question.id, null);
      return;
    }
    this.question = question;
    this.options.onQuestion(question);
  }

  /** The main window hides again before the agent goes on, so its next look is not at us. */
  answerQuestion(id: unknown, text: unknown): void {
    if (!this.question || this.question.id !== id) return;
    const questionId = this.question.id;
    this.closeQuestion();
    this.options.onRunning(true);
    const answer = typeof text === 'string' ? text.slice(0, MAX_ANSWER_CHARS) : null;
    this.options.agent.answerQuestion(questionId, answer);
  }

  private closeQuestion(): void {
    if (!this.question) return;
    this.question = null;
    this.options.onQuestion(null);
  }

  onConfirmRequest(request: ConfirmRequest): void {
    if (this.active) this.show({ kind: 'confirming', request });
    else this.options.agent.answerConfirm(request.id, false);
  }

  private show(view: OverlayView): void {
    this.view = view;
    this.options.onOverlay(view);
  }
}

function toActions(value: unknown): Action[] | null {
  if (!Array.isArray(value) || value.length < 1 || value.length > MAX_ACTIONS_PER_RUN) return null;
  const actions = value.map(toAction);
  return actions.every((action) => action !== null) ? actions : null;
}
