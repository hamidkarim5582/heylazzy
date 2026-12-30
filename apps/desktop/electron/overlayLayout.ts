// Size, place, shape and material of the floating bar. No Electron imports, so it is testable.
import type { OverlayView } from '../src/shared/ipc';

export interface Rect {
  x: number;
  y: number;
  width: number;
  height: number;
}

export const BAR_SIZE = { width: 540, height: 92 };
export const CONFIRM_SIZE = { width: 480, height: 264 };
const MARGIN = 16;
const BAR_RADIUS = 34;
const CONFIRM_RADIUS = 24;

/** The first Windows build with acrylic for app windows (Windows 11 22H2). */
const ACRYLIC_BUILD = 22621;

/** `release` as in os.release(), e.g. "10.0.19045". */
export function supportsAcrylic(platform: string, release: string): boolean {
  const [major = 0, , build = 0] = release.split('.').map(Number);
  return platform === 'win32' && major >= 10 && build >= ACRYLIC_BUILD;
}

type Shown = NonNullable<OverlayView>;

export function overlaySize(view: Shown): { width: number; height: number } {
  return view.kind === 'confirming' ? CONFIRM_SIZE : BAR_SIZE;
}

/** Bottom right corner of the screen area without the taskbar. */
export function overlayBounds(view: Shown, workArea: Rect): Rect {
  const { width, height } = overlaySize(view);
  return {
    width,
    height,
    x: workArea.x + workArea.width - width - MARGIN,
    y: workArea.y + workArea.height - height - MARGIN,
  };
}

/** Rounded corners as rectangles, for Windows 10, which has square windows only. */
export function roundedShape(view: Shown): Rect[] {
  const { width, height } = overlaySize(view);
  const r = view.kind === 'confirming' ? CONFIRM_RADIUS : BAR_RADIUS;
  const rows: Rect[] = [{ x: 0, y: r, width, height: height - 2 * r }];
  for (let row = 0; row < r; row += 1) {
    const inset = Math.ceil(r - Math.sqrt(r * r - (r - row - 0.5) ** 2));
    const line = { x: inset, width: width - 2 * inset, height: 1 };
    rows.push({ ...line, y: row }, { ...line, y: height - 1 - row });
  }
  return rows;
}
