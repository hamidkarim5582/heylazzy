import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { OverlayView, RunOutcome, TaskOutcome } from '../src/shared/ipc';
import type { Action, ConfirmRequest, TaskStep, UserQuestion } from '../src/shared/protocol';
import { registerStopHotkey } from './hotkeys';
import { RunControls, STOP_CONFIRM_MS } from './runControls';

const WAIT: Action = { type: 'wait', seconds: 1 };
const REQUEST: ConfirmRequest = {
  type: 'confirm_request',
  id: 3,
  action: { type: 'press_key', key: 'enter' },
  rule: 'enter_key',
  role: 'Edit',
  name: 'Search',
  program: 'chrome.exe',
  timeout_s: 60,
};

function setup(stopAnswer: Promise<boolean | null> = Promise.resolve(true), canKill = true) {
  const resolvers: ((outcome: RunOutcome) => void)[] = [];
  const taskResolvers: ((outcome: TaskOutcome) => void)[] = [];
  const agent = {
    runActions: vi.fn(
      () =>
        new Promise<RunOutcome>((resolve) => {
          resolvers.push(resolve);
        }),
    ),
    runTask: vi.fn(
      () =>
        new Promise<TaskOutcome>((resolve) => {
          taskResolvers.push(resolve);
        }),
    ),
    answerQuestion: vi.fn(),
    stopRun: vi.fn(() => stopAnswer),
    pauseRun: vi.fn(),
    resumeRun: vi.fn(),
    answerConfirm: vi.fn(),
  };
  const views: OverlayView[] = [];
  const running: boolean[] = [];
  const questions: (UserQuestion | null)[] = [];
  const killAgent = vi.fn(() => canKill);
  const controls = new RunControls({
    agent,
    killAgent,
    onOverlay: (view) => views.push(view),
    onRunning: (value) => running.push(value),
    onQuestion: (question) => questions.push(question),
    now: () => Date.now(),
  });
  const finish = (outcome: RunOutcome): void => {
    for (const resolve of resolvers) resolve(outcome);
  };
  const finishTask = (outcome: TaskOutcome): void => {
    for (const resolve of taskResolvers) resolve(outcome);
  };
  return { agent, views, running, questions, killAgent, controls, finish, finishTask };
}

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
});

describe('RunControls.run', () => {
  it('shows the overlay during the run and hides it afterwards', async () => {
    const { controls, views, running, finish, agent } = setup();
    const pending = controls.run(4, [WAIT]);
    expect(agent.runActions).toHaveBeenCalledWith(4, [WAIT]);
    expect(views).toEqual([{ kind: 'running', index: 0, total: 1, reason: null, step: null }]);
    await expect(controls.run(4, [WAIT])).resolves.toEqual({ ok: false, error: 'busy' });
    finish({ ok: false, error: 'disconnected' });
    await expect(pending).resolves.toEqual({ ok: false, error: 'disconnected' });
    expect(views.at(-1)).toBeNull();
    expect(running).toEqual([true, false]);
  });

  it.each([
    [4, []],
    [4, 'click'],
    [4, [{ type: 'format_disk' }]],
    ['4', [WAIT]],
    [4, Array.from({ length: 11 }, () => WAIT)],
  ])('refuses invalid input %#', async (capture, actions) => {
    const { controls, agent } = setup();
    await expect(controls.run(capture, actions)).resolves.toEqual({ ok: false, error: 'invalid' });
    expect(agent.runActions).not.toHaveBeenCalled();
  });
});

describe('RunControls.stop', () => {
  it('reports a confirmed stop', async () => {
    const { controls, killAgent } = setup(Promise.resolve(true));
    await expect(controls.stop()).resolves.toMatchObject({ how: 'stopped' });
    expect(killAgent).not.toHaveBeenCalled();
  });

  it('ends the agent when it does not confirm, still within 500 ms', async () => {
    const { controls, killAgent } = setup(new Promise(() => undefined));
    const pending = controls.stop();
    await vi.advanceTimersByTimeAsync(STOP_CONFIRM_MS);
    const outcome = await pending;
    expect(killAgent).toHaveBeenCalledOnce();
    expect(outcome.how).toBe('killed');
    expect(outcome.ms).toBeLessThan(500);
  });

  it('reports the stop, with its time, as part of the stopped run', async () => {
    const { controls, finish } = setup(Promise.resolve(true));
    const pending = controls.run(4, [WAIT]);
    await controls.stop();
    finish({ ok: true, reports: [] });
    await expect(pending).resolves.toMatchObject({ ok: true, stop: { how: 'stopped' } });
  });

  it('ends the agent when a run is active but the connection is gone', async () => {
    const { controls, killAgent } = setup(Promise.resolve(null));
    void controls.run(4, [WAIT]);
    await expect(controls.stop()).resolves.toMatchObject({ how: 'killed' });
    expect(killAgent).toHaveBeenCalledOnce();
  });

  it('says so when the agent cannot be ended', async () => {
    const { controls } = setup(new Promise(() => undefined), false);
    const pending = controls.stop();
    await vi.advanceTimersByTimeAsync(STOP_CONFIRM_MS);
    await expect(pending).resolves.toMatchObject({ how: 'failed' });
  });

  it.each([false, null])('is harmless when nothing runs (%s)', async (answer) => {
    const { controls } = setup(Promise.resolve(answer));
    await expect(controls.stop()).resolves.toMatchObject({ how: 'idle' });
  });
});

describe('RunControls confirmation and pause', () => {
  it('passes on Pause only while running, never during a question', () => {
    const { controls, agent } = setup();
    controls.pause();
    expect(controls.busy).toBe(false);
    void controls.run(4, [WAIT]);
    expect(controls.busy).toBe(true);
    controls.onConfirmRequest(REQUEST);
    controls.pause();
    expect(agent.pauseRun).not.toHaveBeenCalled();
    controls.onRunState({ type: 'run_state', state: 'running', index: 0, total: 1, reason: null });
    controls.pause();
    expect(agent.pauseRun).toHaveBeenCalledOnce();
  });

  it('passes on only a clear yes to the question on screen', () => {
    const { controls, agent } = setup();
    void controls.run(4, [WAIT]);
    controls.answer(3, true); // nothing asked yet
    controls.onConfirmRequest(REQUEST);
    expect(controls.getView()).toEqual({ kind: 'confirming', request: REQUEST });
    controls.answer(2, true); // an old question
    expect(agent.answerConfirm).not.toHaveBeenCalled();
    controls.answer(3, 'true');
    expect(agent.answerConfirm).toHaveBeenLastCalledWith(3, false);
    controls.answer(3, true);
    expect(agent.answerConfirm).toHaveBeenLastCalledWith(3, true);
  });

  it('denies a question that arrives without a run', () => {
    const { controls, agent, views } = setup();
    controls.onConfirmRequest(REQUEST);
    expect(agent.answerConfirm).toHaveBeenCalledWith(3, false);
    expect(views).toEqual([]);
  });

  it('resumes only from a pause', () => {
    const { controls, agent } = setup();
    void controls.run(4, [WAIT]);
    controls.resume();
    expect(agent.resumeRun).not.toHaveBeenCalled();
    controls.onRunState({
      type: 'run_state',
      state: 'paused',
      index: 0,
      total: 1,
      reason: 'mouse',
    });
    controls.resume();
    expect(agent.resumeRun).toHaveBeenCalledOnce();
  });
});

const STEP: TaskStep = {
  type: 'task_step',
  step: 2,
  phase: 'thinking',
  program: 'notepad.exe',
  window: 'Untitled - Notepad',
  elements: 12,
  suspicious: false,
  action: null,
  note: '',
  outcome: null,
  risk: null,
  rule: null,
  verified: null,
  step_cost_usd: 0,
  total_cost_usd: 0.01,
};
const QUESTION: UserQuestion = {
  type: 'user_question',
  id: 5,
  question: 'Which one?',
  secret: false,
  refused: false,
};

describe('RunControls.runTask', () => {
  it('runs one task at a time and shows its steps in the overlay', async () => {
    const { controls, agent, views, running, finishTask } = setup();
    const pending = controls.runTask('write a note', null, 25);
    expect(agent.runTask).toHaveBeenCalledWith('write a note', null);
    await expect(controls.runTask('x', null, 25)).resolves.toEqual({ ok: false, error: 'busy' });
    await expect(controls.run(4, [WAIT])).resolves.toEqual({ ok: false, error: 'busy' });
    controls.onTaskStep(STEP);
    expect(views.at(-1)).toEqual({
      kind: 'running',
      index: 0,
      total: 25,
      reason: null,
      step: STEP,
    });
    await controls.stop();
    finishTask({ ok: false, error: 'disconnected' });
    await expect(pending).resolves.toMatchObject({ ok: false, stop: { how: 'stopped' } });
    expect(views.at(-1)).toBeNull();
    expect(running).toEqual([true, false]);
  });

  it.each([
    [5, null],
    ['x', 7],
    ['x'.repeat(2001), null],
  ])('refuses invalid input %#', async (task, script) => {
    const { controls, agent } = setup();
    const outcome = await controls.runTask(task, script, 25);
    expect(outcome).toEqual({ ok: false, error: 'invalid' });
    expect(agent.runTask).not.toHaveBeenCalled();
  });

  it('never covers an open confirmation with a step', () => {
    const { controls } = setup();
    void controls.runTask('x', null, 25);
    controls.onConfirmRequest(REQUEST);
    controls.onTaskStep(STEP);
    expect(controls.getView()?.kind).toBe('confirming');
  });

  it('hides the main window again before the answer goes out', () => {
    const { controls, agent, running, questions } = setup();
    void controls.runTask('x', null, 25);
    controls.onQuestion(QUESTION);
    expect(questions).toEqual([QUESTION]);
    controls.answerQuestion(4, 'old');
    expect(agent.answerQuestion).not.toHaveBeenCalled();
    agent.answerQuestion.mockImplementation(() => {
      expect(running).toEqual([true, true]);
      expect(questions.at(-1)).toBeNull();
    });
    controls.answerQuestion(5, 'blue');
    controls.answerQuestion(5, 'again');
    expect(agent.answerQuestion.mock.calls).toEqual([[5, 'blue']]);
  });

  it('closes an open question when the task ends', async () => {
    const { controls, questions, finishTask } = setup();
    const pending = controls.runTask('x', null, 25);
    controls.onQuestion(QUESTION);
    finishTask({ ok: false, error: 'disconnected' });
    await pending;
    expect(questions).toEqual([QUESTION, null]);
  });

  it('declines a question that arrives without a task', () => {
    const { controls, agent, questions } = setup();
    controls.onQuestion(QUESTION);
    expect(agent.answerQuestion).toHaveBeenCalledWith(5, null);
    expect(questions).toEqual([]);
  });
});

describe('registerStopHotkey', () => {
  it('registers Ctrl+Alt+S and reports a refusal', () => {
    const register = vi.fn(() => true);
    const onStop = vi.fn();
    expect(registerStopHotkey({ register }, onStop)).toBe(true);
    expect(register).toHaveBeenCalledWith('Control+Alt+S', onStop);
    expect(registerStopHotkey({ register: () => false }, onStop)).toBe(false);
    const broken = (): boolean => {
      throw new Error('no');
    };
    expect(registerStopHotkey({ register: broken }, onStop)).toBe(false);
  });
});
