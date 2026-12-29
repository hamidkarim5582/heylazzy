// Global hotkeys: stop (M3); push-to-talk comes in M5.
// Note for M5: Electron's globalShortcut has no key-up event, so hold-to-talk needs a
// low-level keyboard hook or a press-to-start / press-to-stop fallback.

export const DEFAULT_HOTKEYS = {
  pushToTalk: 'Control+Space',
  stop: 'Control+Alt+S',
} as const;

export interface ShortcutRegistry {
  register(accelerator: string, callback: () => void): boolean;
}

/** False when another program already owns the hotkey. */
export function registerStopHotkey(shortcuts: ShortcutRegistry, onStop: () => void): boolean {
  try {
    return shortcuts.register(DEFAULT_HOTKEYS.stop, onStop);
  } catch {
    return false;
  }
}
