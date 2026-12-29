// Makes the buttons of a window that never takes focus clickable.
// Windows asks such a window what to do with a click (WM_MOUSEACTIVATE), and Chromium
// answers "do not activate, and discard the click". The question still reaches us, so the
// click is passed on to the page here. The window stays without keyboard focus.
import type { BrowserWindow, Point } from 'electron';

const WM_MOUSEACTIVATE = 0x0021;
const LEFT_PRESSES: readonly number[] = [0x0201, 0x0203]; // WM_LBUTTONDOWN, WM_LBUTTONDBLCLK

export type ClickableWindow = Pick<BrowserWindow, 'hookWindowMessage' | 'getContentBounds'> & {
  webContents: Pick<BrowserWindow['webContents'], 'sendInputEvent'>;
};

export function forwardClicks(window: ClickableWindow, cursor: () => Point): void {
  window.hookWindowMessage(WM_MOUSEACTIVATE, (_wParam: Buffer, lParam: Buffer) => {
    if (!LEFT_PRESSES.includes(lParam.readUInt16LE(2))) return; // the mouse message
    const at = cursor();
    const { x: left, y: top, width, height } = window.getContentBounds();
    const [x, y] = [at.x - left, at.y - top];
    if (x < 0 || y < 0 || x >= width || y >= height) return;
    const click = { x, y, button: 'left', clickCount: 1 } as const;
    window.webContents.sendInputEvent({ type: 'mouseDown', ...click });
    window.webContents.sendInputEvent({ type: 'mouseUp', ...click });
  });
}
