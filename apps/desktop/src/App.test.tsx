// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { Mock } from 'vitest';
import { App } from './App';
import type { AgentStatus } from './shared/agentStatus';
import type { CaptureOutcome, HeyLazzyApi } from './shared/ipc';
import type { CaptureResult } from './shared/protocol';

const RESULT: CaptureResult = {
  type: 'capture_result',
  id: 1,
  screenshot_png_base64: 'iVBORw0KGgo=',
  geometry: {
    monitor_left: 0,
    monitor_top: 0,
    monitor_width: 1920,
    monitor_height: 1080,
    image_width: 1280,
    image_height: 720,
    scale_x: 2 / 3,
    scale_y: 2 / 3,
  },
  tree_text: '# 1 elements\n[1] Window "Untitled - Notepad" @(0,0,1280,720)',
  tree_status: 'complete',
  element_count: 1,
  tree_tokens_estimate: 17,
  screenshot_ms: 48.4,
  tree_ms: 312.6,
};

function fakeApi(
  initial: AgentStatus,
  outcome: CaptureOutcome = { ok: true, result: RESULT },
): {
  api: HeyLazzyApi;
  emit: (status: AgentStatus) => void;
  captureScreen: Mock<HeyLazzyApi['captureScreen']>;
} {
  let listener: ((status: AgentStatus) => void) | null = null;
  const captureScreen = vi.fn<HeyLazzyApi['captureScreen']>(() => Promise.resolve(outcome));
  const api: HeyLazzyApi = {
    getAgentStatus: () => Promise.resolve(initial),
    onAgentStatus: (next) => {
      listener = next;
      return () => {
        listener = null;
      };
    },
    captureScreen,
  };
  return { api, emit: (status) => listener?.(status), captureScreen };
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
  });

  it('shows the rejected state', async () => {
    render(<App api={fakeApi('rejected').api} />);
    expect(await screen.findByText('Agent refused the connection')).toBeTruthy();
  });
});

describe('Capture screen', () => {
  it('is disabled until the agent is connected', async () => {
    render(<App api={fakeApi('disconnected').api} />);
    await screen.findByText('Agent not connected');
    const button = screen.getByRole('button', { name: 'Capture screen' });
    expect((button as HTMLButtonElement).disabled).toBe(true);
  });

  it('shows the screenshot, the tree and the timings side by side', async () => {
    const { api, captureScreen } = fakeApi('connected');
    render(<App api={api} />);
    await screen.findByText('Agent connected');
    fireEvent.click(screen.getByRole('button', { name: 'Capture screen' }));
    const image = await screen.findByAltText('Captured screenshot');
    expect(image.getAttribute('src')).toBe(`data:image/png;base64,${RESULT.screenshot_png_base64}`);
    expect(screen.getByText(/Window "Untitled - Notepad"/)).toBeTruthy();
    expect(
      screen.getByText(/Screenshot 48 ms · Tree 313 ms · 1 elements \(complete\) · ~17 tokens/),
    ).toBeTruthy();
    expect(captureScreen).toHaveBeenCalledWith(0);
  });

  it('asks for a 3 s delay from the delayed button', async () => {
    const { api, captureScreen } = fakeApi('connected');
    render(<App api={api} />);
    await screen.findByText('Agent connected');
    fireEvent.click(screen.getByRole('button', { name: 'Capture in 3 s' }));
    await screen.findByAltText('Captured screenshot');
    expect(captureScreen).toHaveBeenCalledWith(3000);
  });

  it('shows a readable error', async () => {
    const { api } = fakeApi('connected', { ok: false, error: 'timeout' });
    render(<App api={api} />);
    await screen.findByText('Agent connected');
    fireEvent.click(screen.getByRole('button', { name: 'Capture screen' }));
    expect((await screen.findByRole('alert')).textContent).toBe('The capture took too long.');
  });
});
