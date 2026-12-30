// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { OverlayView } from '../shared/ipc';
import type { ConfirmRequest, TaskStep } from '../shared/protocol';
import { ALLOW_DELAY_MS, Overlay } from './Overlay';

const REQUEST: ConfirmRequest = {
  type: 'confirm_request',
  id: 9,
  action: { type: 'click', target: { element: 3 } },
  rule: 'delete',
  role: 'Button',
  name: 'Delete',
  program: 'explorer.exe',
  timeout_s: 60,
};

async function show(view: OverlayView) {
  const listeners: ((view: OverlayView) => void)[] = [];
  const api = {
    getOverlay: () => Promise.resolve(view),
    onOverlay: (next: (view: OverlayView) => void) => {
      listeners.push(next);
      return () => undefined;
    },
    answerConfirm: vi.fn(),
    stopRun: vi.fn(() => Promise.resolve({ how: 'stopped' as const, ms: 1 })),
    pauseRun: vi.fn(),
    resumeRun: vi.fn(),
  };
  const { container } = render(<Overlay api={api} />);
  await act(() => Promise.resolve());
  const change = (next: OverlayView): void => {
    act(() => {
      for (const listener of listeners) listener(next);
    });
  };
  return { api, container, change };
}

const button = (name: RegExp): HTMLButtonElement => screen.getByRole('button', { name });
const advance = (ms: number): void => {
  act(() => {
    vi.advanceTimersByTime(ms);
  });
};

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe('confirmation', () => {
  it('shows one line, the reason and a countdown', async () => {
    await show({ kind: 'confirming', request: REQUEST });
    expect(screen.getByText(/^Click .*Delete.* in explorer.exe$/)).toBeTruthy();
    expect(screen.getByText('This may delete, move or overwrite something.')).toBeTruthy();
    expect(button(/Deny .60/)).toBeTruthy();
    advance(5000);
    expect(button(/Deny .55/)).toBeTruthy();
  });

  it('ignores a click on Allow that lands right when the dialog appears', async () => {
    const { api } = await show({ kind: 'confirming', request: REQUEST });
    fireEvent.click(button(/Allow/));
    expect(api.answerConfirm).not.toHaveBeenCalled();
    advance(ALLOW_DELAY_MS + 200);
    fireEvent.click(button(/Allow/));
    fireEvent.click(button(/Allow/));
    expect(api.answerConfirm.mock.calls).toEqual([[9, true]]);
  });

  it('can be denied at once', async () => {
    const { api } = await show({ kind: 'confirming', request: REQUEST });
    fireEvent.click(button(/Deny/));
    expect(api.answerConfirm.mock.calls).toEqual([[9, false]]);
  });

  it('cannot be allowed after the time is up', async () => {
    const { api } = await show({ kind: 'confirming', request: REQUEST });
    advance(60_000);
    fireEvent.click(button(/Allow/));
    expect(api.answerConfirm).not.toHaveBeenCalled();
  });

  it('starts over for the next question', async () => {
    const { change } = await show({ kind: 'confirming', request: REQUEST });
    advance(5000);
    change({ kind: 'confirming', request: { ...REQUEST, id: 10 } });
    expect(button(/Allow/).disabled).toBe(true);
    expect(button(/Deny .60/)).toBeTruthy();
  });

  it('shows screen text as text, never as HTML', async () => {
    const name = '<img src=x onerror=alert(1)>';
    const { container } = await show({ kind: 'confirming', request: { ...REQUEST, name } });
    expect(container.querySelector('img')).toBeNull();
    expect(container.textContent).toContain(name);
  });
});

describe('run state', () => {
  it('offers Stop while running and Resume only when paused', async () => {
    const running: OverlayView = { kind: 'running', index: 0, total: 2, reason: null, step: null };
    const { api, change, container } = await show(running);
    expect(screen.queryByRole('button', { name: 'Resume' })).toBeNull();
    fireEvent.click(button(/^Pause$/));
    expect(api.pauseRun).toHaveBeenCalledOnce();
    fireEvent.click(button(/Stop/));
    expect(api.stopRun).toHaveBeenCalledOnce();
    change({ kind: 'paused', index: 1, total: 2, reason: 'mouse', step: null });
    expect(screen.getByText('You moved the mouse.')).toBeTruthy();
    // Reaching for Pause already pauses: that click must find a dead button, never Resume.
    const names = screen.getAllByRole('button').map((element) => element.textContent);
    expect(names).toEqual(['Resume', 'Paused', 'Stop']);
    expect(button(/^Paused$/).disabled).toBe(true);
    fireEvent.click(button(/Resume/));
    expect(api.resumeRun).toHaveBeenCalledOnce();
    change(null);
    expect(container.textContent).toBe('');
  });

  it('shows the step, its reason and the cost of a task', async () => {
    const step: TaskStep = {
      type: 'task_step',
      step: 3,
      phase: 'acting',
      program: 'notepad.exe',
      window: 'Untitled - Notepad',
      elements: 12,
      suspicious: false,
      action: { type: 'press_key', key: 'enter' },
      note: 'Start a new line.',
      outcome: null,
      risk: null,
      rule: null,
      verified: null,
      step_cost_usd: 0.01,
      total_cost_usd: 0.0312,
    };
    const view = { index: 2, total: 25, reason: null, step };
    const { change, container } = await show({ kind: 'running', ...view });
    expect(container.textContent).toContain('Working (3/25) · $0.0312');
    expect(screen.getByText('Start a new line.')).toBeTruthy();
    expect(screen.getByText('Press key enter')).toBeTruthy();
    change({ kind: 'asking', ...view });
    expect(screen.getByText('Please answer in the HeyLazzy window.')).toBeTruthy();
    expect(button(/Stop/)).toBeTruthy();
    expect(screen.queryByRole('button', { name: /Pause/ })).toBeNull();
  });
});
