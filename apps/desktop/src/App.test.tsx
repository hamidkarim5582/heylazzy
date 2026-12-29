// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { Mock } from 'vitest';
import { App } from './App';
import type { AgentStatus } from './shared/agentStatus';
import type { AppInfo, CaptureOutcome, HeyLazzyApi } from './shared/ipc';
import type { ActionReport, CaptureResult } from './shared/protocol';

const RESULT: CaptureResult = {
  type: 'capture_result',
  id: 1,
  capture_id: 5,
  elements: [
    { id: 1, role: 'Window', name: 'Untitled - Notepad', box: [0, 0, 1280, 720] },
    { id: 2, role: 'Document', name: 'Text Editor', box: [0, 40, 1280, 700] },
  ],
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

const REPORT: ActionReport = {
  action_type: 'click',
  outcome: 'denied',
  risk: 'needs_approval',
  rule: 'send',
  verified: null,
  ms: 80,
};

function fakeApi(
  initial: AgentStatus,
  outcome: CaptureOutcome = { ok: true, result: RESULT },
  info: AppInfo = { debugPanel: true, stopHotkeyReady: true },
): {
  api: HeyLazzyApi;
  emit: (status: AgentStatus) => void;
  captureScreen: Mock<HeyLazzyApi['captureScreen']>;
  runActions: Mock<HeyLazzyApi['runActions']>;
} {
  let listener: ((status: AgentStatus) => void) | null = null;
  const captureScreen = vi.fn<HeyLazzyApi['captureScreen']>(() => Promise.resolve(outcome));
  const runActions = vi.fn<HeyLazzyApi['runActions']>(() =>
    Promise.resolve({ ok: true, reports: [REPORT] }),
  );
  const api: HeyLazzyApi = {
    getAgentStatus: () => Promise.resolve(initial),
    onAgentStatus: (next) => {
      listener = next;
      return () => {
        listener = null;
      };
    },
    captureScreen,
    getAppInfo: () => Promise.resolve(info),
    runActions,
    stopRun: () => Promise.resolve({ how: 'stopped', ms: 42 }),
    resumeRun: vi.fn(),
    getOverlay: () => Promise.resolve(null),
    onOverlay: () => () => undefined,
    answerConfirm: vi.fn(),
  };
  return { api, emit: (status) => listener?.(status), captureScreen, runActions };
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

describe('Action debug panel', () => {
  async function captured(): Promise<ReturnType<typeof fakeApi>> {
    const fake = fakeApi('connected');
    render(<App api={fake.api} />);
    await screen.findByText('Action debug');
    fireEvent.click(screen.getByRole('button', { name: 'Capture screen' }));
    await screen.findByAltText('Captured screenshot');
    return fake;
  }

  const press = (name: string): void => {
    fireEvent.click(screen.getByRole('button', { name }));
  };
  const choose = (label: string, value: string): void => {
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  };

  it('is not shown outside development builds', async () => {
    const info = { debugPanel: false, stopHotkeyReady: true };
    render(<App api={fakeApi('connected', undefined, info).api} />);
    await screen.findByText('Agent connected');
    await act(() => Promise.resolve());
    expect(screen.queryByText('Action debug')).toBeNull();
  });

  it('warns when the stop hotkey is taken', async () => {
    const info = { debugPanel: true, stopHotkeyReady: false };
    render(<App api={fakeApi('connected', undefined, info).api} />);
    expect((await screen.findByRole('alert')).textContent).toContain('Ctrl+Alt+S');
  });

  it('runs an action on a picked element and shows the result', async () => {
    const { runActions } = await captured();
    choose('Target', '2');
    press('Run');
    expect(runActions).toHaveBeenCalledWith(5, [{ type: 'click', target: { element: 2 } }]);
    expect(await screen.findByText(/Denied · needs approval · This may send/)).toBeTruthy();
  });

  it('uses the clicked screenshot point, in screenshot pixels', async () => {
    const { runActions } = await captured();
    const image = screen.getByAltText('Captured screenshot');
    const shown = { left: 100, top: 50, width: 640, height: 360 } as DOMRect; // half size
    image.getBoundingClientRect = () => shown;
    fireEvent.click(image, { clientX: 110, clientY: 70 });
    press('Run');
    expect(runActions).toHaveBeenCalledWith(5, [{ type: 'click', target: { x: 20, y: 40 } }]);
    await screen.findByText(/Denied/);
  });

  it('forgets the target when there is a new capture', async () => {
    await captured();
    choose('Target', '2');
    const run = screen.getByRole<HTMLButtonElement>('button', { name: 'Run' });
    expect(run.disabled).toBe(false);
    press('Capture screen');
    await screen.findByAltText('Captured screenshot');
    expect(run.disabled).toBe(true);
  });

  it('runs a list of actions in order', async () => {
    const { runActions } = await captured();
    choose('Action', 'type_text');
    choose('Text', 'سلام');
    press('Add to list');
    choose('Action', 'wait');
    press('Add to list');
    press('Run list');
    expect(runActions).toHaveBeenCalledWith(5, [
      { type: 'type_text', text: 'سلام', target: null, replace: false },
      { type: 'wait', seconds: 2 },
    ]);
    await screen.findByText(/Denied/);
  });

  it('shows how long a stop from the overlay or the hotkey took', async () => {
    const { runActions } = await captured();
    runActions.mockResolvedValue({ ok: true, reports: [], stop: { how: 'stopped', ms: 77 } });
    choose('Action', 'wait');
    press('Run');
    expect(await screen.findByText('Stopped (77 ms)')).toBeTruthy();
  });

  it('shows how long a stop took', async () => {
    await captured();
    press('Stop');
    expect(await screen.findByText('Stopped (42 ms)')).toBeTruthy();
  });
});
