// User-facing text, kept out of components so it can be translated later.
import type { AgentStatus } from './agentStatus';
import type { CaptureErrorCode } from './ipc';
import type { TreeStatus } from './protocol';

export const strings = {
  agentStatus: {
    connecting: 'Connecting to agent…',
    connected: 'Agent connected',
    disconnected: 'Agent not connected',
    rejected: 'Agent refused the connection',
  } satisfies Record<AgentStatus, string>,
  agentHint: {
    disconnected: 'The app starts the agent itself. If it does not connect, check the terminal.',
    rejected:
      'Session token or version mismatch. Restart the app (and the agent, if started by hand).',
  } satisfies Partial<Record<AgentStatus, string>>,
  capture: {
    title: 'Perception debug',
    captureNow: 'Capture screen',
    captureDelayed: 'Capture in 3 s',
    capturing: 'Capturing…',
    delayedHint: 'Switch to the window you want to capture.',
    screenshotAlt: 'Captured screenshot',
    treeTitle: 'UI tree (as the model will see it)',
    errors: {
      not_connected: 'The agent is not connected.',
      timeout: 'The capture took too long.',
      disconnected: 'The agent disconnected during the capture.',
      capture_failed: 'The agent could not capture the screen.',
    } satisfies Record<CaptureErrorCode, string>,
    treeStatus: {
      complete: 'complete',
      limit: 'element limit reached',
      timeout: 'time limit reached',
      busy: 'previous read still running',
    } satisfies Record<TreeStatus, string>,
  },
} as const;

export interface CaptureStatsText {
  screenshotMs: number;
  treeMs: number;
  elements: number;
  tokens: number;
  treeStatus: TreeStatus;
  monitor: string;
  image: string;
  scale: number;
}

export function formatCaptureStats(s: CaptureStatsText): string {
  return [
    `Screenshot ${s.screenshotMs.toFixed(0)} ms`,
    `Tree ${s.treeMs.toFixed(0)} ms`,
    `${String(s.elements)} elements (${strings.capture.treeStatus[s.treeStatus]})`,
    `~${String(s.tokens)} tokens`,
    `Monitor ${s.monitor} → ${s.image} (scale ${s.scale.toFixed(3)})`,
  ].join(' · ');
}
