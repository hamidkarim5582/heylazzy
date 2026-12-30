import { describe, expect, it } from 'vitest';
import type { OverlayView } from '../src/shared/ipc';
import { overlayBounds, overlaySize, roundedShape, supportsAcrylic } from './overlayLayout';

const BAR: NonNullable<OverlayView> = {
  kind: 'running',
  index: 0,
  total: 1,
  reason: null,
  step: null,
};
const CONFIRM: NonNullable<OverlayView> = {
  kind: 'confirming',
  request: {
    type: 'confirm_request',
    id: 1,
    action: { type: 'press_key', key: 'enter' },
    rule: 'enter_key',
    role: '',
    name: '',
    program: '',
    timeout_s: 60,
  },
};

describe('overlayBounds', () => {
  it.each([BAR, CONFIRM])('stays inside the work area, in its corner ($kind)', (view) => {
    const area = { x: -1920, y: 40, width: 1920, height: 1000 };
    const { x, y, width, height } = overlayBounds(view, area);
    expect(x + width).toBe(-16);
    expect(y + height).toBe(1024);
  });
});

describe('roundedShape', () => {
  it.each([BAR, CONFIRM])('cuts only the corners ($kind)', (view) => {
    const { width, height } = overlaySize(view);
    const shape = roundedShape(view);
    const covers = (x: number, y: number): boolean =>
      shape.some((r) => x >= r.x && x < r.x + r.width && y >= r.y && y < r.y + r.height);
    expect(covers(0, 0) || covers(width - 1, height - 1)).toBe(false);
    for (let y = 0; y < height; y += 1) expect(covers(width / 2, y)).toBe(true);
    // The buttons keep their distance from the corners; none of them may be cut off.
    expect(covers(width - 24, height - 24) && covers(24, height - 24)).toBe(true);
    expect(covers(width - 24, 24) && covers(24, 24)).toBe(true);
  });
});

describe('supportsAcrylic', () => {
  it.each([
    ['win32', '10.0.19045', false],
    ['win32', '10.0.22000', false],
    ['win32', '10.0.22621', true],
    ['win32', '10.0.26100', true],
    ['linux', '10.0.26100', false],
    ['win32', 'odd', false],
  ])('%s %s: %s', (platform, release, expected) => {
    expect(supportsAcrylic(platform, release)).toBe(expected);
  });
});
