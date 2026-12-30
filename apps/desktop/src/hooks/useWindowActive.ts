// React hook: is this window in use? The background stands still when it is not.
import { useSyncExternalStore } from 'react';

function subscribe(onChange: () => void): () => void {
  window.addEventListener('focus', onChange);
  window.addEventListener('blur', onChange);
  document.addEventListener('visibilitychange', onChange);
  return () => {
    window.removeEventListener('focus', onChange);
    window.removeEventListener('blur', onChange);
    document.removeEventListener('visibilitychange', onChange);
  };
}

export function useWindowActive(): boolean {
  return useSyncExternalStore(subscribe, () => document.hasFocus() && !document.hidden);
}
