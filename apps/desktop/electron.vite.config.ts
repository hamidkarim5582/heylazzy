// Build config for the Electron main process, the preload script and the React renderer.
// Paths are relative to apps/desktop (npm scripts run from there).
import { resolve } from 'node:path';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'electron-vite';

export default defineConfig({
  main: {
    build: { rolldownOptions: { input: { main: resolve('electron/main.ts') } } },
  },
  preload: {
    build: { rolldownOptions: { input: { preload: resolve('electron/preload.ts') } } },
  },
  renderer: {
    root: resolve('.'),
    build: { rolldownOptions: { input: resolve('index.html') } },
    plugins: [react()],
  },
});
