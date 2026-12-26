// Global hotkeys. Built in M3 (stop) and M5 (push-to-talk).
// Note for M5: Electron's globalShortcut has no key-up event, so hold-to-talk needs a
// low-level keyboard hook or a press-to-start / press-to-stop fallback.

export const DEFAULT_HOTKEYS = {
  pushToTalk: 'Control+Space',
  stop: 'Control+Alt+S',
} as const;
