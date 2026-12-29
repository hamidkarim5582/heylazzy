import { describe, expect, it, vi } from 'vitest';
import { forwardClicks } from './overlayClicks';
import type { ClickableWindow } from './overlayClicks';

const LEFT_DOWN = 0x0201;
const RIGHT_DOWN = 0x0204;

function setup(cursor: { x: number; y: number }) {
  const sendInputEvent = vi.fn();
  const hooks = new Map<number, (wParam: Buffer, lParam: Buffer) => void>();
  const window: ClickableWindow = {
    hookWindowMessage: (message, callback) => hooks.set(message, callback),
    getContentBounds: () => ({ x: 1000, y: 500, width: 440, height: 190 }),
    webContents: { sendInputEvent },
  };
  forwardClicks(window, () => cursor);
  const press = (mouseMessage: number): void => {
    const lParam = Buffer.alloc(8);
    lParam.writeUInt16LE(1, 0);
    lParam.writeUInt16LE(mouseMessage, 2);
    hooks.get(0x0021)?.(Buffer.alloc(8), lParam);
  };
  return { sendInputEvent, press };
}

describe('forwardClicks', () => {
  it('passes one left click to the page, at the pointer', () => {
    const { sendInputEvent, press } = setup({ x: 1100, y: 650 });
    press(LEFT_DOWN);
    const click = { x: 100, y: 150, button: 'left', clickCount: 1 };
    expect(sendInputEvent.mock.calls).toEqual([
      [{ type: 'mouseDown', ...click }],
      [{ type: 'mouseUp', ...click }],
    ]);
  });

  it('ignores other buttons and a pointer outside the window', () => {
    const inside = setup({ x: 1100, y: 650 });
    inside.press(RIGHT_DOWN);
    expect(inside.sendInputEvent).not.toHaveBeenCalled();
    const outside = setup({ x: 999, y: 650 });
    outside.press(LEFT_DOWN);
    expect(outside.sendInputEvent).not.toHaveBeenCalled();
  });
});
