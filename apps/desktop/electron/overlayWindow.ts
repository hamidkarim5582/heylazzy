// The small always-on-top window with the run state, Stop / Resume and the confirmation.
// - It never takes keyboard focus: the target app keeps it, and a stray Enter cannot approve.
// - It is left out of screen captures, so the agent's screenshots do not show it.
import { join } from 'node:path';
import { BrowserWindow, screen } from 'electron';
import { APP_NAME } from '../src/shared/appInfo';
import type { OverlayView } from '../src/shared/ipc';
import { forwardClicks } from './overlayClicks';

const SIZE = { width: 440, height: 190 };
const MARGIN = 16;

export function createOverlayWindow(): BrowserWindow {
  const window = new BrowserWindow({
    ...SIZE,
    title: APP_NAME,
    show: false,
    frame: false,
    resizable: false,
    minimizable: false,
    maximizable: false,
    fullscreenable: false,
    skipTaskbar: true,
    focusable: false,
    alwaysOnTop: true,
    webPreferences: {
      preload: join(__dirname, '../preload/preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      backgroundThrottling: false,
    },
  });
  window.setAlwaysOnTop(true, 'screen-saver');
  window.setContentProtection(true);
  forwardClicks(window, () => screen.getCursorScreenPoint());
  return window;
}

/** Bottom right corner of the screen the user is on. */
function place(window: BrowserWindow): void {
  const { workArea } = screen.getDisplayNearestPoint(screen.getCursorScreenPoint());
  window.setBounds({
    ...SIZE,
    x: workArea.x + workArea.width - SIZE.width - MARGIN,
    y: workArea.y + workArea.height - SIZE.height - MARGIN,
  });
}

export function showOverlay(window: BrowserWindow, view: OverlayView): void {
  if (!view) {
    window.hide();
    return;
  }
  if (!window.isVisible()) {
    place(window);
    window.showInactive();
  }
  window.moveTop();
}
