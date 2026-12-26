// @vitest-environment jsdom
import { act, cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { App } from './App';
import type { AgentStatusApi } from './hooks/useAgentStatus';
import type { AgentStatus } from './shared/agentStatus';

function fakeApi(initial: AgentStatus): {
  api: AgentStatusApi;
  emit: (status: AgentStatus) => void;
} {
  let listener: ((status: AgentStatus) => void) | null = null;
  const api: AgentStatusApi = {
    getAgentStatus: () => Promise.resolve(initial),
    onAgentStatus: (next) => {
      listener = next;
      return () => {
        listener = null;
      };
    },
  };
  return { api, emit: (status) => listener?.(status) };
}

afterEach(() => {
  cleanup();
});

describe('App', () => {
  it('shows "Agent connected" when the agent is connected', async () => {
    render(<App api={fakeApi('connected').api} />);
    expect(await screen.findByText('Agent connected')).toBeTruthy();
  });

  it('updates when the status changes', async () => {
    const { api, emit } = fakeApi('connected');
    render(<App api={api} />);
    await screen.findByText('Agent connected');
    act(() => {
      emit('disconnected');
    });
    expect(screen.getByText('Agent not connected')).toBeTruthy();
    expect(screen.getByText(/python -m agent\.main/)).toBeTruthy();
  });
});
