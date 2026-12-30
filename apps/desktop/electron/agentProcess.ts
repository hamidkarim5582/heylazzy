// Starts the Python agent as a child process (development layout) and hands it the
// per-session token privately: as the first line of its stdin, never on the command line
// or in a file. The stdin pipe stays open; when this app exits, the agent sees EOF and stops.
import { spawn } from 'node:child_process';
import type { ChildProcess } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { existsSync } from 'node:fs';
import { join } from 'node:path';

export const DEV_TOKEN_ENV = 'HEYLAZZY_DEV_TOKEN';
const MIN_TOKEN_LENGTH = 32;
const TOKEN_PATTERN = /^[A-Za-z0-9_-]+$/;

export type AgentMode =
  | { kind: 'launch'; token: string }
  | { kind: 'manual'; token: string }
  | { kind: 'invalid-dev-token' };

/** A fresh 256-bit random token for this app session. */
export function newSessionToken(): string {
  return randomBytes(32).toString('hex');
}

export function isValidToken(token: string): boolean {
  return token.length >= MIN_TOKEN_LENGTH && TOKEN_PATTERN.test(token);
}

/**
 * Launch mode by default. Manual mode (agent started by hand) only when the app is not
 * packaged and HEYLAZZY_DEV_TOKEN is set — a development-only escape hatch.
 */
export function chooseAgentMode(isPackaged: boolean, env: NodeJS.ProcessEnv): AgentMode {
  const devToken = isPackaged ? undefined : env[DEV_TOKEN_ENV]?.trim();
  if (!devToken) return { kind: 'launch', token: newSessionToken() };
  return isValidToken(devToken)
    ? { kind: 'manual', token: devToken }
    : { kind: 'invalid-dev-token' };
}

export function agentPythonPath(repoRoot: string): string {
  return join(repoRoot, 'agent', '.venv', 'Scripts', 'python.exe');
}

/** Environment for the agent: ours, the app settings and the port, minus any dev token. */
export function agentEnv(
  env: NodeJS.ProcessEnv,
  port: number,
  settings: Record<string, string> = {},
): NodeJS.ProcessEnv {
  const kept = Object.entries(env).filter(([key]) => key !== DEV_TOKEN_ENV);
  return { ...Object.fromEntries(kept), ...settings, AGENT_PORT: String(port) };
}

export interface LaunchOptions {
  repoRoot: string;
  port: number;
  token: string;
  /** From the Settings page, as environment variables. */
  settings: Record<string, string>;
  onExit(code: number | null): void;
}

export function launchAgent(options: LaunchOptions): ChildProcess | null {
  const python = agentPythonPath(options.repoRoot);
  if (!existsSync(python)) {
    console.error(`agent venv not found at ${python} — see README setup`);
    return null;
  }
  const child = spawn(python, ['-u', '-m', 'agent.main', '--token-stdin'], {
    cwd: join(options.repoRoot, 'agent'),
    env: agentEnv(process.env, options.port, options.settings),
    stdio: ['pipe', 'inherit', 'inherit'],
    windowsHide: true,
  });
  child.stdin.write(`${options.token}\n`);
  child.on('exit', (code) => {
    options.onExit(code);
  });
  return child;
}
