// The few settings the user can change in the app, kept in a small local JSON file.
// Never an API key: keys stay in `.env`, and only the agent reads them (safety rule 7).
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname } from 'node:path';
import { MAX_BUDGET_USD, MIN_BUDGET_USD, SETTABLE_MODELS } from '../src/shared/ipc';
import type { AppSettings, SettingsPatch } from '../src/shared/ipc';

/** Null: not set in the app, so `.env` or the agent's default decides. */
export const DEFAULT_SETTINGS: AppSettings = { model: null, budgetUsd: null, animations: true };

const isBudget = (value: unknown): value is number =>
  typeof value === 'number' && value >= MIN_BUDGET_USD && value <= MAX_BUDGET_USD;

const isModel = (value: unknown): value is NonNullable<AppSettings['model']> =>
  SETTABLE_MODELS.some((model) => model === value);

function fields(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

/** A change from the window, or null if any part of it is not valid. */
export function toPatch(value: unknown): SettingsPatch | null {
  const f = fields(value);
  if (!f) return null;
  const patch: SettingsPatch = {};
  for (const [key, item] of Object.entries(f)) {
    if (key === 'model' && isModel(item)) patch.model = item;
    else if (key === 'budgetUsd' && isBudget(item)) patch.budgetUsd = Math.round(item * 100) / 100;
    else if (key === 'animations' && typeof item === 'boolean') patch.animations = item;
    else return null;
  }
  return patch;
}

/** Anything missing or damaged falls back to its default. */
export function readSettings(file: string): AppSettings {
  let f: Record<string, unknown> | null = null;
  try {
    f = fields(JSON.parse(readFileSync(file, 'utf8')));
  } catch {
    // no file yet, or it is damaged
  }
  return {
    model: isModel(f?.model) ? f.model : DEFAULT_SETTINGS.model,
    budgetUsd: isBudget(f?.budgetUsd) ? f.budgetUsd : DEFAULT_SETTINGS.budgetUsd,
    animations: typeof f?.animations === 'boolean' ? f.animations : DEFAULT_SETTINGS.animations,
  };
}

export function writeSettings(file: string, settings: AppSettings): boolean {
  try {
    mkdirSync(dirname(file), { recursive: true });
    writeFileSync(file, `${JSON.stringify(settings, null, 2)}\n`, 'utf8');
    return true;
  } catch {
    return false;
  }
}

/** What the agent gets on top of its environment. These win over the values in `.env`. */
export function settingsEnv(settings: AppSettings): Record<string, string> {
  return {
    ...(settings.model && { AGENT_MODEL: settings.model }),
    ...(settings.budgetUsd !== null && { TASK_BUDGET_USD: settings.budgetUsd.toFixed(2) }),
  };
}
