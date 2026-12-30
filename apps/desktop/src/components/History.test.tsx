// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { HistoryEntry, TaskState } from '../hooks/useTask';
import type { ModelInfo } from '../shared/protocol';
import { History } from './History';

const PRACTICE: ModelInfo = {
  name: 'scripted',
  live: false,
  problem: null,
  account: 'lazzytest',
  account_confirmed: false,
  budget_usd: 0.5,
  max_steps: 25,
  scripts: [{ id: 'hello', title: 'Notepad hello', task: 'Write a greeting.' }],
};
const LIVE: ModelInfo = { ...PRACTICE, name: 'claude', live: true, scripts: [] };
const ENTRY: HistoryEntry = {
  key: 1,
  title: 'Notepad hello',
  task: '',
  script: 'hello',
  outcome: {
    ok: true,
    result: {
      type: 'task_result',
      id: 1,
      end: 'done',
      problem: null,
      message: '',
      steps: 1,
      tokens: 10,
      cost_usd: 0.01,
    },
  },
};

function show(model: ModelInfo, history: HistoryEntry[], running = false) {
  const state: TaskState = {
    model,
    history,
    running,
    steps: [],
    question: null,
    outcome: null,
    start: vi.fn(),
    clearHistory: vi.fn(),
  };
  const onStarted = vi.fn();
  render(<History state={state} enabled onStarted={onStarted} />);
  return { state, onStarted };
}

const again = (): HTMLButtonElement => screen.getByRole('button', { name: 'Do it again' });

afterEach(cleanup);

describe('History', () => {
  it('runs an example again and goes back to Home', () => {
    const { state, onStarted } = show(PRACTICE, [ENTRY]);
    expect(screen.getByText('Task finished · 1 step · practice, no cost')).toBeTruthy();
    fireEvent.click(again());
    expect(state.start).toHaveBeenCalledWith('', 'hello');
    expect(onStarted).toHaveBeenCalledOnce();
  });

  it.each([
    ['an example with an AI', LIVE, ENTRY, false],
    ['a task before the test account is confirmed', LIVE, { ...ENTRY, script: null }, false],
    ['a written task in Practice mode', PRACTICE, { ...ENTRY, script: null }, false],
    ['anything while a task runs', PRACTICE, ENTRY, true],
  ])('does not repeat %s', (_, model, entry, running) => {
    show(model, [entry], running);
    expect(again().disabled).toBe(true);
  });

  it('can be cleared, and says when it is empty', () => {
    const { state } = show(PRACTICE, [ENTRY]);
    fireEvent.click(screen.getByRole('button', { name: 'Clear history' }));
    expect(state.clearHistory).toHaveBeenCalledOnce();
    cleanup();
    show(PRACTICE, []);
    expect(screen.getByText('No tasks yet. Start one from Home.')).toBeTruthy();
  });
});
