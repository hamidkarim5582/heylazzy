// Electron main process: creates the window, starts the agent (or connects to a manually
// started one in dev), owns the agent connection and answers IPC from the renderer.
// The session token lives only here and in the agent process (safety rule 6).
import type { ChildProcess } from 'node:child_process';
import { join, resolve } from 'node:path';
import { app, BrowserWindow, ipcMain } from 'electron';
import { APP_NAME } from '../src/shared/appInfo';
import { IPC } from '../src/shared/ipc';
import { AgentBridge, agentPort, agentUrl, clampDelay } from './agentBridge';
import { DEV_TOKEN_ENV, chooseAgentMode, launchAgent } from './agentProcess';

let mainWindow: BrowserWindow | null = null;
let agentProcess: ChildProcess | null = null;

const mode = chooseAgentMode(app.isPackaged, process.env);
const port = agentPort(process.env.AGENT_PORT);

const bridge = new AgentBridge({
  url: agentUrl(process.env.AGENT_PORT),
  token: mode.kind === 'invalid-dev-token' ? '' : mode.token,
  onStatus: (status) => {
    mainWindow?.webContents.send(IPC.agentStatus, status);
  },
});

function startAgent(): void {
  if (mode.kind === 'invalid-dev-token') {
    console.error(`${DEV_TOKEN_ENV} must be at least 32 letters, digits, '-' or '_'`);
    return;
  }
  if (mode.kind === 'manual') {
    console.warn(`manual agent mode (${DEV_TOKEN_ENV} is set): not starting the agent`);
  } else {
    agentProcess = launchAgent({
      repoRoot: resolve(app.getAppPath(), '..', '..'),
      port,
      token: mode.token,
      onExit: (code) => {
        console.error(`agent exited (code ${String(code)})`);
        agentProcess = null;
      },
    });
  }
  bridge.start();
}

function createWindow(): BrowserWindow {
  const window = new BrowserWindow({
    width: 1280,
    height: 860,
    title: APP_NAME,
    webPreferences: {
      preload: join(__dirname, '../preload/preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  window.webContents.on('will-navigate', (event) => {
    event.preventDefault();
  });

  const devServerUrl = process.env.ELECTRON_RENDERER_URL;
  if (devServerUrl) {
    void window.loadURL(devServerUrl);
  } else {
    void window.loadFile(join(__dirname, '../renderer/index.html'));
  }
  window.on('closed', () => {
    mainWindow = null;
  });
  return window;
}

void app.whenReady().then(() => {
  ipcMain.handle(IPC.getAgentStatus, () => bridge.getStatus());
  ipcMain.handle(IPC.captureScreen, (_event, delayMs: unknown) =>
    bridge.captureScreen(clampDelay(delayMs)),
  );
  mainWindow = createWindow();
  startAgent();
});

app.on('window-all-closed', () => {
  bridge.stop();
  agentProcess?.stdin?.end(); // the agent stops when its stdin closes
  agentProcess = null;
  app.quit();
});
