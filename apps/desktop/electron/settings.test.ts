import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { DEFAULT_SETTINGS, readSettings, settingsEnv, toPatch, writeSettings } from './settings';

let folder = '';
beforeEach(() => {
  folder = mkdtempSync(join(tmpdir(), 'heylazzy-settings-'));
});
afterEach(() => {
  rmSync(folder, { recursive: true, force: true });
});

describe('the settings file', () => {
  it('comes back as it was saved', () => {
    const file = join(folder, 'new', 'settings.json');
    expect(readSettings(file)).toEqual(DEFAULT_SETTINGS);
    const settings = { model: 'scripted', budgetUsd: 0.6, animations: false } as const;
    expect(writeSettings(file, settings)).toBe(true);
    expect(readSettings(file)).toEqual(settings);
  });

  it.each([
    'not json',
    '[]',
    'null',
    '{"model": "evil", "budgetUsd": 500, "animations": 1}',
    '{"budgetUsd": "0.5"}',
  ])('falls back to the defaults for %s', (text) => {
    const file = join(folder, 'settings.json');
    writeFileSync(file, text);
    expect(readSettings(file)).toEqual(DEFAULT_SETTINGS);
  });
});

describe('toPatch', () => {
  it('accepts known settings only', () => {
    expect(toPatch({ model: 'claude', budgetUsd: 0.30000000000000004 })).toEqual({
      model: 'claude',
      budgetUsd: 0.3,
    });
    expect(toPatch({ animations: false })).toEqual({ animations: false });
  });

  it.each([
    null,
    'claude',
    { model: 'gemini' },
    { budgetUsd: 0 },
    { budgetUsd: 2.01 },
    { budgetUsd: NaN },
    { animations: 'yes' },
    { ANTHROPIC_API_KEY: 'x' },
    { AGENT_PORT: 1 },
  ])('refuses %j', (value) => {
    expect(toPatch(value)).toBeNull();
  });
});

describe('settingsEnv', () => {
  it('sets only what the user chose, so .env still decides the rest', () => {
    expect(settingsEnv(DEFAULT_SETTINGS)).toEqual({});
    expect(settingsEnv({ model: 'scripted', budgetUsd: 1, animations: true })).toEqual({
      AGENT_MODEL: 'scripted',
      TASK_BUDGET_USD: '1.00',
    });
  });
});
