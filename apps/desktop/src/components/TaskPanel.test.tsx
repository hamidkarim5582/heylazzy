// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useTask } from '../hooks/useTask';
import type { TaskApi } from '../hooks/useTask';
import type { TaskOutcome } from '../shared/ipc';
import type { ModelInfo, TaskResult, TaskStep, UserQuestion } from '../shared/protocol';
import { TaskPanel } from './TaskPanel';

const LIVE: ModelInfo = {
  name: 'claude',
  live: true,
  problem: null,
  account: 'lazzytest',
  account_confirmed: true,
  budget_usd: 0.5,
  max_steps: 25,
  scripts: [],
};
const SCRIPTED: ModelInfo = {
  ...LIVE,
  name: 'scripted',
  live: false,
  scripts: [{ id: 'hello', title: 'Notepad hello', task: 'Write a greeting.' }],
};
const STEP: TaskStep = {
  type: 'task_step',
  step: 1,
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
  total_cost_usd: 0,
};
const RESULT: TaskResult = {
  type: 'task_result',
  id: 1,
  end: 'done',
  problem: null,
  message: 'The note is written.',
  steps: 2,
  tokens: 1234,
  cost_usd: 0.0123,
};
const QUESTION: UserQuestion = {
  type: 'user_question',
  id: 5,
  question: 'Which one?',
  secret: false,
  refused: false,
};

function Home({ api }: { api: TaskApi }) {
  return <TaskPanel api={api} state={useTask(api)} enabled />;
}

async function show(model: ModelInfo | null) {
  let finish: (outcome: TaskOutcome) => void = () => undefined;
  let onStep: (step: TaskStep) => void = () => undefined;
  let onQuestion: (question: UserQuestion | null) => void = () => undefined;
  const api = {
    getModel: () => Promise.resolve(model),
    onModel: () => () => undefined,
    runTask: vi.fn<TaskApi['runTask']>(
      () =>
        new Promise((resolve) => {
          finish = resolve;
        }),
    ),
    onTaskStep: (listener: typeof onStep) => {
      onStep = listener;
      return () => undefined;
    },
    onQuestion: (listener: typeof onQuestion) => {
      onQuestion = listener;
      return () => undefined;
    },
    answerQuestion: vi.fn<TaskApi['answerQuestion']>(),
    confirmAccount: vi.fn<TaskApi['confirmAccount']>(() => Promise.resolve(false)),
    stopRun: vi.fn<TaskApi['stopRun']>(() => Promise.resolve({ how: 'stopped', ms: 40 })),
  };
  const { container } = render(<Home api={api} />);
  await act(() => Promise.resolve());
  return {
    api,
    container,
    step: (step: Partial<TaskStep>) => {
      act(() => {
        onStep({ ...STEP, ...step });
      });
    },
    ask: (question: UserQuestion | null) => {
      act(() => {
        onQuestion(question);
      });
    },
    finish: (outcome: TaskOutcome) =>
      act(() => {
        finish(outcome);
        return Promise.resolve();
      }),
  };
}

const button = (name: string): HTMLButtonElement => screen.getByRole('button', { name });
const press = (name: string): void => {
  fireEvent.click(button(name));
};
const write = (label: string, value: string): void => {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
};

afterEach(() => {
  cleanup();
});

describe('starting a task', () => {
  it('sends the typed task and shows each step once, with its cost', async () => {
    const { api, step, finish, container } = await show(LIVE);
    expect(button('Start').disabled).toBe(true);
    write('Your task', 'نوٹ لکھو');
    press('Start');
    expect(api.runTask).toHaveBeenCalledWith('نوٹ لکھو', null);
    expect(button('Start').disabled).toBe(true);
    step({});
    expect(container.textContent).toContain('Thinking…');
    step({
      phase: 'finished',
      action: { type: 'type_text', text: 'hello', target: { element: 4 }, replace: false },
      note: 'Writing the note.',
      outcome: 'denied',
      risk: 'needs_approval',
      rule: 'send',
      total_cost_usd: 0.0123,
    });
    expect(container.querySelectorAll('.task-steps li')).toHaveLength(1);
    expect(container.textContent).toContain('(notepad.exe, 12 elements)');
    expect(container.textContent).toContain('[4] — Writing the note.');
    expect(container.textContent).toContain('Denied · needs approval · This may send');
    expect(container.textContent).toContain('Working… $0.0123');
    await finish({ ok: true, result: RESULT });
    expect(screen.getByText('Task finished')).toBeTruthy();
    expect(screen.getByText('The note is written.')).toBeTruthy();
    expect(screen.getByText('2 steps · 1234 tokens · $0.0123')).toBeTruthy();
    expect(button('Start').disabled).toBe(false);
  });

  it('runs a script and marks its costs as simulated', async () => {
    const { api, container, finish } = await show(SCRIPTED);
    expect(screen.getByLabelText<HTMLInputElement>('Your task').readOnly).toBe(true);
    expect(button('Start').disabled).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: /Notepad hello/ }));
    expect(screen.getByLabelText<HTMLInputElement>('Your task').value).toBe('Notepad hello');
    expect(screen.getByText('Write a greeting.')).toBeTruthy();
    press('Start');
    expect(api.runTask).toHaveBeenCalledWith('', 'hello');
    press('Stop');
    expect(api.stopRun).toHaveBeenCalledOnce();
    const stop = { how: 'stopped' as const, ms: 40 };
    await finish({ ok: true, result: { ...RESULT, end: 'stopped', message: '' }, stop });
    expect(screen.getByText('Stopped by you')).toBeTruthy();
    expect(container.textContent).toContain('$0.0123 (simulated) · Stopped (40 ms)');
  });

  it('says clearly that the API key is missing', async () => {
    await show({ ...LIVE, problem: 'missing_api_key', account_confirmed: false });
    expect(screen.getByRole('alert').textContent).toContain('Add ANTHROPIC_API_KEY to the .env');
    write('Your task', 'x');
    expect(button('Start').disabled).toBe(true);
  });

  it('shows why the model could not go on', async () => {
    const { finish } = await show(LIVE);
    write('Your task', 'x');
    press('Start');
    await finish({ ok: true, result: { ...RESULT, end: 'model_error', problem: 'no_credit' } });
    expect(screen.getByText('The Anthropic account has no credit left.')).toBeTruthy();
  });
});

describe('Home', () => {
  it('fills in an example but does not start it', async () => {
    const { api } = await show(LIVE);
    fireEvent.click(screen.getByRole('button', { name: /Downloads folder kholo/ }));
    expect(api.runTask).not.toHaveBeenCalled();
    press('Start');
    expect(api.runTask).toHaveBeenCalledWith('Downloads folder kholo', null);
  });

  it('says that voice is not there yet', async () => {
    await show(LIVE);
    press('Talk');
    expect(screen.getByText(/Voice arrives in the next milestone/)).toBeTruthy();
  });
});

describe('the test account', () => {
  it('must be confirmed before the first task', async () => {
    const { api } = await show({ ...LIVE, account_confirmed: false });
    write('Your task', 'x');
    expect(button('Start').disabled).toBe(true);
    press('Confirm');
    expect(api.confirmAccount).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('checkbox'));
    press('Confirm');
    expect(api.confirmAccount).toHaveBeenCalledWith('lazzytest');
    expect(await screen.findByRole('alert')).toBeTruthy(); // could not be saved
  });
});

describe('questions and planted text', () => {
  it('sends the answer, or ends the task', async () => {
    const { api, ask } = await show(LIVE);
    ask(QUESTION);
    expect(button('Answer').disabled).toBe(true);
    fireEvent.change(screen.getByRole('textbox', { name: 'Answer' }), { target: { value: 'b' } });
    press('Answer');
    expect(api.answerQuestion).toHaveBeenLastCalledWith(5, 'b');
    press('End task');
    expect(api.answerQuestion).toHaveBeenLastCalledWith(5, null);
    ask(null);
    expect(screen.queryByText('HeyLazzy asks')).toBeNull();
  });

  it('has no text box when the user should enter a secret elsewhere', async () => {
    const { api, ask } = await show(LIVE);
    ask({ ...QUESTION, secret: true });
    expect(screen.queryByRole('textbox', { name: 'Answer' })).toBeNull();
    press('I have entered it');
    expect(api.answerQuestion).toHaveBeenCalledWith(5, '');
    ask({ ...QUESTION, id: 6, refused: true });
    expect(screen.getByRole('alert').textContent).toContain('thrown away');
  });

  it('warns about planted text and never renders it as HTML', async () => {
    const { step, container } = await show(LIVE);
    step({ suspicious: true, window: '<img src=x onerror=alert(1)>', note: '<b>hi</b>' });
    expect(container.textContent).toContain('tries to give HeyLazzy orders');
    expect(container.querySelector('img, b')).toBeNull();
  });
});
