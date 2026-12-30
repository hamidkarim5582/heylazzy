// Electron main process: creates the windows, starts the agent (or connects to a manually
// started one in dev), owns the agent connection, the stop hotkey and IPC.
// The session token lives only here and in the agent process (safety rule 6).
import type { ChildProcess } from 'node:child_process';
import { join, resolve } from 'node:path';
import { app, BrowserWindow, globalShortcut, ipcMain } from 'electron';
import type { IpcMainEvent, IpcMainInvokeEvent } from 'electron';
import { APP_NAME } from '../src/shared/appInfo';
import { IPC } from '../src/shared/ipc';
import type {
  AppInfo,
  RunOutcome,
  SaveSettingsResult,
  StopOutcome,
  TaskOutcome,
} from '../src/shared/ipc';
import { AgentBridge, agentPort, agentUrl, clampDelay } from './agentBridge';
import { DEV_TOKEN_ENV, chooseAgentMode, launchAgent } from './agentProcess';
import { registerStopHotkey } from './hotkeys';
import { createOverlayWindow, showOverlay } from './overlayWindow';
import { RunControls } from './runControls';
import { readSettings, settingsEnv, toPatch, writeSettings } from './settings';

const OVERLAY_HASH = 'overlay';

let mainWindow: BrowserWindow | null = null;
let overlayWindow: BrowserWindow | null = null;
let agentProcess: ChildProcess | null = null;
let restartAgent = false;
let quitting = false;

const settingsFile = join(app.getPath('userData'), 'settings.json');
let settings = readSettings(settingsFile);
const appInfo: AppInfo = {
  debugPanel: !app.isPackaged,
  stopHotkeyReady: false,
  animations: settings.animations,
  solidPanels: false,
};
const mode = chooseAgentMode(app.isPackaged, process.env);
const port = agentPort(process.env.AGENT_PORT);

const bridge = new AgentBridge({
  url: agentUrl(process.env.AGENT_PORT),
  token: mode.kind === 'invalid-dev-token' ? '' : mode.token,
  appPid: process.pid,
  onStatus: (status) => {
    mainWindow?.webContents.send(IPC.agentStatus, status);
  },
  onRunState: (state) => {
    controls.onRunState(state);
  },
  onConfirmRequest: (request) => {
    controls.onConfirmRequest(request);
  },
  onModel: (model) => {
    mainWindow?.webContents.send(IPC.model, model);
  },
  onTaskStep: (step) => {
    mainWindow?.webContents.send(IPC.taskStep, step);
    controls.onTaskStep(step);
  },
  onQuestion: (question) => {
    controls.onQuestion(question);
  },
});

const controls = new RunControls({
  agent: bridge,
  killAgent,
  onOverlay: (view) => {
    if (!overlayWindow) return;
    overlayWindow.webContents.send(IPC.overlay, view);
    showOverlay(overlayWindow, view);
  },
  onRunning: (running) => {
    // Out of the way while actions run, so the target window is visible and in front.
    if (!running) {
      mainWindow?.showInactive();
      return;
    }
    // Hiding alone leaves the hidden window "in front"; blur brings the one behind it forward.
    mainWindow?.blur();
    mainWindow?.hide();
  },
  onQuestion: (question) => {
    mainWindow?.webContents.send(IPC.question, question);
    if (question) mainWindow?.show(); // with keyboard focus, for the answer
  },
});

function launch(token: string): void {
  agentProcess = launchAgent({
    repoRoot: resolve(app.getAppPath(), '..', '..'),
    port,
    token,
    settings: settingsEnv(settings),
    onExit: (code) => {
      console.error(`agent exited (code ${String(code)})`);
      agentProcess = null;
      if (restartAgent && !quitting) launch(token);
      restartAgent = false;
    },
  });
}

function killAgent(): boolean {
  if (!agentProcess) return false;
  restartAgent = true;
  return agentProcess.kill();
}

/** Save what changed in Settings. The agent reads its settings only when it starts. */
function saveSettings(value: unknown): SaveSettingsResult {
  const patch = toPatch(value);
  if (!patch) return 'failed';
  const forAgent = patch.model !== undefined || patch.budgetUsd !== undefined;
  if (forAgent && mode.kind !== 'launch') return 'manual';
  if (forAgent && controls.busy) return 'busy';
  const next = { ...settings, ...patch };
  if (!writeSettings(settingsFile, next)) return 'failed';
  settings = next;
  appInfo.animations = settings.animations;
  if (forAgent && mode.kind === 'launch' && !killAgent()) launch(mode.token);
  return 'ok';
}

/** Chromium knows only after a moment whether the graphics chip draws the pages. */
const gpuChecked = new Promise<void>((resolve) => {
  app.once('gpu-info-update', () => {
    appInfo.solidPanels = !app.getGPUFeatureStatus().gpu_compositing.startsWith('enabled');
    resolve();
  });
  setTimeout(resolve, 1500);
});

function startAgent(): void {
  if (mode.kind === 'invalid-dev-token') {
    console.error(`${DEV_TOKEN_ENV} must be at least 32 letters, digits, '-' or '_'`);
    return;
  }
  if (mode.kind === 'manual') {
    console.warn(`manual agent mode (${DEV_TOKEN_ENV} is set): not starting the agent`);
  } else {
    launch(mode.token);
  }
  bridge.start();
}

function loadPage(window: BrowserWindow, hash = ''): void {
  window.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  window.webContents.on('will-navigate', (event) => {
    event.preventDefault();
  });
  const devServerUrl = process.env.ELECTRON_RENDERER_URL;
  if (devServerUrl) void window.loadURL(hash ? `${devServerUrl}#${hash}` : devServerUrl);
  else void window.loadFile(join(__dirname, '../renderer/index.html'), { hash });
}

function createWindow(): BrowserWindow {
  const window = new BrowserWindow({
    width: 1280,
    height: 860,
    minWidth: 420,
    minHeight: 480,
    title: APP_NAME,
    backgroundColor: '#e8f4fd',
    autoHideMenuBar: true,
    webPreferences: {
      preload: join(__dirname, '../preload/preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  loadPage(window);
  window.on('closed', () => {
    mainWindow = null;
    app.quit(); // the hidden overlay must not keep the app running
  });
  return window;
}

const from = (window: BrowserWindow | null, event: IpcMainEvent | IpcMainInvokeEvent): boolean =>
  window !== null && event.sender === window.webContents;

function handleIpc(): void {
  ipcMain.handle(IPC.getAgentStatus, () => bridge.getStatus());
  ipcMain.handle(IPC.captureScreen, (_event, delayMs: unknown) =>
    bridge.captureScreen(clampDelay(delayMs)),
  );
  ipcMain.handle(IPC.getAppInfo, async () => {
    await gpuChecked;
    return appInfo;
  });
  ipcMain.handle(IPC.saveSettings, (event, patch: unknown): SaveSettingsResult =>
    from(mainWindow, event) ? saveSettings(patch) : 'failed',
  );
  ipcMain.handle(
    IPC.runActions,
    (event, captureId: unknown, actions: unknown): Promise<RunOutcome> | RunOutcome =>
      appInfo.debugPanel && from(mainWindow, event)
        ? controls.run(captureId, actions)
        : { ok: false, error: 'invalid' },
  );
  ipcMain.handle(IPC.getModel, () => bridge.getModel());
  ipcMain.handle(
    IPC.runTask,
    (event, task: unknown, script: unknown): Promise<TaskOutcome> | TaskOutcome =>
      from(mainWindow, event)
        ? controls.runTask(task, script, bridge.getModel()?.max_steps ?? 1)
        : { ok: false, error: 'invalid' },
  );
  ipcMain.handle(IPC.confirmAccount, (event, account: unknown) =>
    from(mainWindow, event) && typeof account === 'string' ? bridge.confirmAccount(account) : false,
  );
  ipcMain.on(IPC.answerQuestion, (event, id: unknown, text: unknown) => {
    if (from(mainWindow, event)) controls.answerQuestion(id, text);
  });
  ipcMain.handle(IPC.stopRun, (): Promise<StopOutcome> => controls.stop());
  ipcMain.on(IPC.pauseRun, () => {
    controls.pause();
  });
  ipcMain.on(IPC.resumeRun, () => {
    controls.resume();
  });
  ipcMain.handle(IPC.getOverlay, () => controls.getView());
  ipcMain.on(IPC.answerConfirm, (event, id: unknown, allow: unknown) => {
    if (from(overlayWindow, event)) controls.answer(id, allow);
  });
}

async function stopFromHotkey(): Promise<void> {
  const { how, ms } = await controls.stop();
  console.warn(`stop hotkey: ${how} in ${String(ms)} ms`);
}

void app.whenReady().then(() => {
  appInfo.stopHotkeyReady = registerStopHotkey(globalShortcut, () => {
    void stopFromHotkey();
  });
  handleIpc();
  overlayWindow = createOverlayWindow();
  overlayWindow.on('closed', () => {
    overlayWindow = null;
  });
  loadPage(overlayWindow, OVERLAY_HASH);
  mainWindow = createWindow();
  startAgent();
});

app.on('will-quit', () => {
  quitting = true;
  globalShortcut.unregisterAll();
  bridge.stop();
  agentProcess?.stdin?.end(); // the agent stops when its stdin closes
  agentProcess = null;
});

app.on('window-all-closed', () => {
  app.quit();
});
