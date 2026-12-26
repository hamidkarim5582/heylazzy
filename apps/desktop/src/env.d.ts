// Types for globals the preload script adds to the renderer.
import type { HeyLazzyApi } from './shared/ipc';

declare global {
  interface Window {
    heylazzy: HeyLazzyApi;
  }
}

export {};
