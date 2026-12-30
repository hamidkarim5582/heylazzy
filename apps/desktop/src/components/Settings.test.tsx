// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { HeyLazzyApi, SaveSettingsResult } from '../shared/ipc';
import type { ModelInfo } from '../shared/protocol';
import { SAVE_DELAY_MS, Settings } from './Settings';

const MODEL: ModelInfo = {
  name: 'scripted',
  live: false,
  problem: null,
  account: 'lazzytest',
  account_confirmed: false,
  budget_usd: 0.5,
  max_steps: 25,
  scripts: [],
};

function show(result: SaveSettingsResult = 'ok', enabled = true, model = MODEL) {
  const saveSettings = vi.fn<HeyLazzyApi['saveSettings']>(() => Promise.resolve(result));
  const onAnimations = vi.fn();
  const { unmount } = render(
    <Settings
      api={{ saveSettings }}
      model={model}
      enabled={enabled}
      animations
      onAnimations={onAnimations}
    />,
  );
  return { saveSettings, onAnimations, unmount };
}

const button = (name: string): HTMLButtonElement => screen.getByRole('button', { name });
const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe('Settings', () => {
  it('saves the model', async () => {
    const { saveSettings } = show();
    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'claude' } });
    await wait(0);
    expect(saveSettings).toHaveBeenCalledWith({ model: 'claude' });
  });

  it('saves the cost limit once after several clicks', async () => {
    const { saveSettings } = show();
    fireEvent.click(button('Raise the limit'));
    fireEvent.click(button('Raise the limit'));
    fireEvent.click(button('Lower the limit'));
    fireEvent.click(button('Raise the limit'));
    expect(screen.getByText('$0.70')).toBeTruthy();
    expect(saveSettings).not.toHaveBeenCalled();
    await wait(SAVE_DELAY_MS);
    expect(saveSettings.mock.calls).toEqual([[{ budgetUsd: 0.7 }]]);
  });

  it('does not lose the new limit when the page is left', () => {
    const { saveSettings, unmount } = show();
    fireEvent.click(button('Lower the limit'));
    unmount();
    expect(saveSettings.mock.calls).toEqual([[{ budgetUsd: 0.4 }]]);
  });

  it('stays within the limits', () => {
    show('ok', true, { ...MODEL, budget_usd: 0.1 });
    expect(button('Lower the limit').disabled).toBe(true);
    cleanup();
    show('ok', true, { ...MODEL, budget_usd: 2 });
    expect(button('Raise the limit').disabled).toBe(true);
  });

  it('goes back to the real limit and says why when it could not be changed', async () => {
    show('busy');
    fireEvent.click(button('Raise the limit'));
    await wait(SAVE_DELAY_MS);
    expect(screen.getByText('$0.50')).toBeTruthy();
    expect(screen.getByRole('alert').textContent).toContain('a task is running');
  });

  it('switches the animations, also while a task runs', async () => {
    const { saveSettings, onAnimations } = show('ok', false);
    expect(button('Raise the limit').disabled).toBe(true);
    fireEvent.click(screen.getByRole('switch', { name: 'Animations' }));
    await wait(0);
    expect(saveSettings).toHaveBeenCalledWith({ animations: false });
    expect(onAnimations).toHaveBeenCalledWith(false);
  });
});
