// Electron main process: creates the window, owns the agent connection, answers IPC.
import { join } from 'node:path';
import { app, BrowserWindow, ipcMain } from 'electron';
import { APP_NAME } from '../src/shared/appInfo';
import { IPC } from '../src/shared/ipc';
import { AgentBridge, agentUrl } from './agentBridge';

let mainWindow: BrowserWindow | null = null;

const bridge = new AgentBridge({
  url: agentUrl(process.env.AGENT_PORT),
  onStatus: (status) => {
    mainWindow?.webContents.send(IPC.agentStatus, status);
  },
});

function createWindow(): BrowserWindow {
  const window = new BrowserWindow({
    width: 480,
    height: 260,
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
  mainWindow = createWindow();
  bridge.start();
});

app.on('window-all-closed', () => {
  bridge.stop();
  app.quit();
});
