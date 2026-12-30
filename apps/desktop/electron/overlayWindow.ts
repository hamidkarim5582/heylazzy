// The small always-on-top window with the run state, Stop / Resume and the confirmation.
// - It never takes keyboard focus: the target app keeps it, and a stray Enter cannot approve.
// - It is left out of screen captures, so the agent's screenshots do not show it.
// - Glass: Windows 11 blurs what is behind it (acrylic). Windows 10 gets a solid light-blue
//   panel. The page itself stays opaque enough for readable text over any window.
import { release } from 'node:os';
import { join } from 'node:path';
import { BrowserWindow, screen } from 'electron';
import { APP_NAME } from '../src/shared/appInfo';
import type { OverlayView } from '../src/shared/ipc';
import { forwardClicks } from './overlayClicks';
import { BAR_SIZE, overlayBounds, roundedShape, supportsAcrylic } from './overlayLayout';

const ACRYLIC = supportsAcrylic(process.platform, release());

export function createOverlayWindow(): BrowserWindow {
  const window = new BrowserWindow({
    ...BAR_SIZE,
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
    // Without thickFrame: false, Windows 10 adds an invisible border that shifts the shape.
    ...(ACRYLIC
      ? { backgroundMaterial: 'acrylic' as const }
      : { backgroundColor: '#edf7fe', thickFrame: false }),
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

/** On the screen the user is on; it stays on that screen until it is hidden. */
function place(window: BrowserWindow, view: NonNullable<OverlayView>): void {
  const point = window.isVisible() ? centre(window) : screen.getCursorScreenPoint();
  window.setBounds(overlayBounds(view, screen.getDisplayNearestPoint(point).workArea));
  if (!ACRYLIC) window.setShape(roundedShape(view)); // Windows 11 rounds the corners itself
}

function centre(window: BrowserWindow): Electron.Point {
  const { x, y, width, height } = window.getBounds();
  return { x: Math.round(x + width / 2), y: Math.round(y + height / 2) };
}

export function showOverlay(window: BrowserWindow, view: OverlayView): void {
  if (!view) {
    window.hide();
    return;
  }
  place(window, view);
  if (!window.isVisible()) window.showInactive();
  window.moveTop();
}
