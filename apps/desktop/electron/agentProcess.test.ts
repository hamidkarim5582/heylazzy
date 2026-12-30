import { describe, expect, it } from 'vitest';
import {
  DEV_TOKEN_ENV,
  agentEnv,
  chooseAgentMode,
  isValidToken,
  newSessionToken,
} from './agentProcess';

const DEV_TOKEN = 'd'.repeat(64);

describe('session token', () => {
  it('is fresh, long and well-formed', () => {
    const a = newSessionToken();
    const b = newSessionToken();
    expect(a).not.toBe(b);
    expect(a).toMatch(/^[0-9a-f]{64}$/);
    expect(isValidToken(a)).toBe(true);
  });

  it('rejects short or malformed tokens', () => {
    expect(isValidToken('short')).toBe(false);
    expect(isValidToken('x'.repeat(31))).toBe(false);
    expect(isValidToken('has spaces '.repeat(4))).toBe(false);
  });
});

describe('chooseAgentMode', () => {
  it('launches the agent with a new token by default', () => {
    const mode = chooseAgentMode(false, {});
    expect(mode.kind).toBe('launch');
    expect(mode.kind === 'launch' && isValidToken(mode.token)).toBe(true);
  });

  it('uses manual mode with the dev token in development', () => {
    expect(chooseAgentMode(false, { [DEV_TOKEN_ENV]: DEV_TOKEN })).toEqual({
      kind: 'manual',
      token: DEV_TOKEN,
    });
  });

  it('ignores the dev token in a packaged app', () => {
    expect(chooseAgentMode(true, { [DEV_TOKEN_ENV]: DEV_TOKEN }).kind).toBe('launch');
  });

  it('refuses a weak dev token', () => {
    expect(chooseAgentMode(false, { [DEV_TOKEN_ENV]: 'abc' })).toEqual({
      kind: 'invalid-dev-token',
    });
  });
});

describe('agentEnv', () => {
  it('passes the port and never the dev token', () => {
    const env = agentEnv({ PATH: 'x', [DEV_TOKEN_ENV]: DEV_TOKEN }, 9001);
    expect(env).toEqual({ PATH: 'x', AGENT_PORT: '9001' });
  });

  it('lets the app settings win', () => {
    const env = agentEnv({ AGENT_MODEL: 'claude' }, 9001, { AGENT_MODEL: 'scripted' });
    expect(env).toEqual({ AGENT_MODEL: 'scripted', AGENT_PORT: '9001' });
  });
});
