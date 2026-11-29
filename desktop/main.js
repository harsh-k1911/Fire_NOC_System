const {
  app,
  BrowserWindow,
  Menu,
  Notification,
  Tray,
  dialog,
  globalShortcut,
  ipcMain,
  nativeImage,
  session,
  shell,
} = require('electron');
const { spawn } = require('child_process');
const fs = require('fs');
const http = require('http');
const net = require('net');
const path = require('path');
const { SettingsStore } = require('./settingsStore');

const APP_TITLE = 'Fire NOC Management System';
const PINNED_SECRET_KEY =
  'firenoc-desktop-pinned-secret-key-2026-do-not-change-after-seeding';
const READY_TIMEOUT_MS = 45000;
const POLL_INTERVAL_MS = 250;
const SHUTDOWN_TIMEOUT_MS = 3000;
const SHORTCUT_FOCUS = 'CommandOrControl+Shift+F';

app.setName(APP_TITLE);

let mainWindow = null;
let tray = null;
let settingsStore = null;
let backendProcess = null;
let backendPort = null;
let backendState = 'starting';
let dbFilePath = null;
let startedAt = Date.now();
let isQuitting = false;
let cleanupPromise = null;

function getUserDataDir() {
  return app.getPath('userData');
}

function getResourcePath(...segments) {
  const base = app.isPackaged
    ? process.resourcesPath
    : path.join(__dirname, 'resources');
  return path.join(base, ...segments);
}

function copyDirIfMissing(srcDir, destDir) {
  fs.mkdirSync(destDir, { recursive: true });
  for (const entry of fs.readdirSync(srcDir, { withFileTypes: true })) {
    const srcPath = path.join(srcDir, entry.name);
    const destPath = path.join(destDir, entry.name);
    if (entry.isDirectory()) {
      copyDirIfMissing(srcPath, destPath);
    } else if (!fs.existsSync(destPath)) {
      fs.copyFileSync(srcPath, destPath);
    }
  }
}

function ensureWritableStorage() {
  const supportDir = getUserDataDir();
  const dbDest = path.join(supportDir, 'firenoc.sqlite3');
  const mediaDest = path.join(supportDir, 'media');

  fs.mkdirSync(supportDir, { recursive: true });
  fs.mkdirSync(mediaDest, { recursive: true });

  const dbSeed = getResourcePath('firenoc.sqlite3');
  if (!fs.existsSync(dbDest) && fs.existsSync(dbSeed)) {
    fs.copyFileSync(dbSeed, dbDest);
  }

  const mediaSeed = getResourcePath('media');
  if (fs.existsSync(mediaSeed)) {
    copyDirIfMissing(mediaSeed, mediaDest);
  }

  dbFilePath = dbDest;
  return { supportDir, dbPath: dbDest, mediaPath: mediaDest };
}

function findFreePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.unref();
    server.on('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const { port } = server.address();
      server.close((err) => {
        if (err) reject(err);
        else resolve(port);
      });
    });
  });
}

function escapeHtml(text) {
  return String(text)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

function loadingPageUrl() {
  const html = `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>${APP_TITLE}</title>
<style>
  body {
    margin: 0;
    height: 100vh;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: #0f172a;
    color: #f8fafc;
  }
  .spinner {
    width: 40px;
    height: 40px;
    border: 4px solid rgba(248, 250, 252, 0.2);
    border-top-color: #ef4444;
    border-radius: 50%;
    animation: spin 0.9s linear infinite;
    margin-bottom: 18px;
  }
  @keyframes spin { to { transform: rotate(360deg); } }
  h1 { font-size: 18px; font-weight: 600; margin: 0 0 6px; }
  p { font-size: 13px; color: #94a3b8; margin: 0; }
</style>
</head>
<body>
  <div class="spinner"></div>
  <h1>${APP_TITLE}</h1>
  <p>Starting local application server&hellip;</p>
</body>
</html>`;
  return 'data:text/html;charset=utf-8,' + encodeURIComponent(html);
}

function errorPageUrl(title, details) {
  const html = `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>${APP_TITLE} - Error</title>
<style>
  body {
    margin: 0;
    padding: 36px;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: #111827;
    color: #f9fafb;
  }
  h1 { color: #f87171; font-size: 20px; margin-top: 0; }
  pre {
    background: #1f2937;
    border: 1px solid #374151;
    border-radius: 8px;
    padding: 16px;
    white-space: pre-wrap;
    word-break: break-word;
    font-size: 12px;
    line-height: 1.5;
    max-height: 70vh;
    overflow: auto;
  }
</style>
</head>
<body>
  <h1>${escapeHtml(title)}</h1>
  <pre>${escapeHtml(details || 'No output captured.')}</pre>
</body>
</html>`;
  return 'data:text/html;charset=utf-8,' + encodeURIComponent(html);
}

function notify(title, body) {
  if (Notification.isSupported()) {
    new Notification({ title, body }).show();
  }
}

function setBackendStatus(state, detail) {
  backendState = state;
  const payload = { state, port: backendPort, detail: detail || null };
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send('backend:status', payload);
  }
  updateTrayMenu();
}

function showAndFocusWindow() {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  if (mainWindow.isMinimized()) mainWindow.restore();
  mainWindow.show();
  mainWindow.focus();
}

function navigateTo(routePath) {
  if (!mainWindow || mainWindow.isDestroyed() || !backendPort) return;
  const cleanPath = routePath.startsWith('/') ? routePath : `/${routePath}`;
  mainWindow.loadURL(`http://127.0.0.1:${backendPort}${cleanPath}`);
  showAndFocusWindow();
}

async function performBackupDatabase() {
  if (!dbFilePath || !fs.existsSync(dbFilePath)) {
    return { ok: false, error: 'Database file not found.' };
  }
  const stamp = new Date().toISOString().slice(0, 10);
  const result = await dialog.showSaveDialog(mainWindow, {
    title: 'Back up Fire NOC Database',
    defaultPath: `firenoc-backup-${stamp}.sqlite3`,
    filters: [{ name: 'SQLite Database', extensions: ['sqlite3', 'db'] }],
  });
  if (result.canceled || !result.filePath) {
    return { ok: false, canceled: true };
  }
  fs.copyFileSync(dbFilePath, result.filePath);
  notify(
    'Database Backup Saved',
    `Copied Fire NOC database to ${path.basename(result.filePath)}.`
  );
  return { ok: true, filePath: result.filePath };
}

async function performExportCertificate(certNumber) {
  if (!mainWindow || mainWindow.isDestroyed()) {
    return { ok: false, error: 'No active window.' };
  }
  const safeName = String(certNumber || 'certificate').replace(/[^a-zA-Z0-9_-]+/g, '-');
  const result = await dialog.showSaveDialog(mainWindow, {
    title: 'Export Certificate as PDF',
    defaultPath: `FireNOC-${safeName}.pdf`,
    filters: [{ name: 'PDF Document', extensions: ['pdf'] }],
  });
  if (result.canceled || !result.filePath) {
    return { ok: false, canceled: true };
  }
  const pdfBuffer = await mainWindow.webContents.printToPDF({ printBackground: true });
  fs.writeFileSync(result.filePath, pdfBuffer);
  notify(
    'Certificate Exported',
    `Saved PDF to ${path.basename(result.filePath)}.`
  );
  return { ok: true, filePath: result.filePath };
}

function buildMenu() {
  const template = [
    {
      label: APP_TITLE,
      submenu: [
        { role: 'about', label: `About ${APP_TITLE}` },
        { type: 'separator' },
        { role: 'hide' },
        { role: 'hideOthers' },
        { role: 'unhide' },
        { type: 'separator' },
        { role: 'quit', label: 'Quit' },
      ],
    },
    {
      label: 'Fire NOC',
      submenu: [
        {
          label: 'Dashboard',
          accelerator: 'CmdOrCtrl+1',
          click: () => navigateTo('/admin-panel/dashboard/'),
        },
        {
          label: 'Verify a Certificate',
          accelerator: 'CmdOrCtrl+2',
          click: () => navigateTo('/verify/'),
        },
        { type: 'separator' },
        {
          label: 'Back up Database…',
          accelerator: 'CmdOrCtrl+B',
          click: () => performBackupDatabase(),
        },
        {
          label: 'Reveal Data Folder',
          click: () => {
            if (dbFilePath) shell.showItemInFolder(dbFilePath);
          },
        },
        { type: 'separator' },
        {
          label: 'Restart Backend',
          click: () => restartBackendAndReload(),
        },
      ],
    },
    {
      label: 'Edit',
      submenu: [
        { role: 'undo' },
        { role: 'redo' },
        { type: 'separator' },
        { role: 'cut' },
        { role: 'copy' },
        { role: 'paste' },
        { role: 'selectAll' },
      ],
    },
    {
      label: 'View',
      submenu: [
        { role: 'reload', label: 'Reload' },
        { role: 'forceReload', label: 'Force Reload' },
        { type: 'separator' },
        { role: 'toggleDevTools', label: 'Toggle DevTools' },
      ],
    },
    {
      label: 'Window',
      submenu: [
        { role: 'minimize' },
        { role: 'zoom' },
        { type: 'separator' },
        { role: 'front' },
      ],
    },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

function createTrayIcon() {
  // Minimal 16x16 monochrome template icon (solid flame/shield badge PNG)
  const pngBase64 =
    'iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAAAWElEQVR4nGNgGAWjgP7AxMREw8DAwMjAwMAwC4gXAvFyIF4MxAsYGBgYgHgZEC9gYGBgBuJlQLwAiBcA8QIgXgDECxgYGBiAeBkQL2BgYGAG4mVAvAAAIg8NA3h9q08AAAAASUVORK5CYII=';
  const img = nativeImage.createFromDataURL(`data:image/png;base64,${pngBase64}`);
  img.setTemplateImage(true);
  return img;
}

function updateTrayMenu() {
  if (!tray || tray.isDestroyed()) return;
  const statusLabel =
    backendState === 'ready'
      ? `Backend: Ready (127.0.0.1:${backendPort})`
      : backendState === 'crashed'
      ? 'Backend: Crashed'
      : 'Backend: Starting…';

  const contextMenu = Menu.buildFromTemplate([
    { label: 'Show Window', click: () => showAndFocusWindow() },
    { label: statusLabel, enabled: false },
    { type: 'separator' },
    { label: 'Restart Backend', click: () => restartBackendAndReload() },
    { type: 'separator' },
    { label: 'Quit', click: () => app.quit() },
  ]);
  tray.setContextMenu(contextMenu);
}

function setupTray() {
  if (tray) return;
  tray = new Tray(createTrayIcon());
  tray.setToolTip(APP_TITLE);
  tray.on('click', () => showAndFocusWindow());
  updateTrayMenu();
}

function registerIpcHandlers() {
  ipcMain.handle('app:get-info', () => ({
    name: APP_TITLE,
    version: app.getVersion(),
    port: backendPort,
    backendState,
    uptimeSeconds: Math.floor((Date.now() - startedAt) / 1000),
    databasePath: dbFilePath,
    userDataPath: getUserDataDir(),
  }));

  ipcMain.handle('settings:get', () => {
    return settingsStore ? settingsStore.get() : null;
  });

  ipcMain.handle('settings:set', (_event, partial) => {
    return settingsStore ? settingsStore.update(partial) : null;
  });

  ipcMain.handle('data:reveal-folder', () => {
    if (dbFilePath && fs.existsSync(dbFilePath)) {
      shell.showItemInFolder(dbFilePath);
      return { ok: true, path: dbFilePath };
    }
    shell.openPath(getUserDataDir());
    return { ok: true, path: getUserDataDir() };
  });

  ipcMain.handle('data:backup', () => performBackupDatabase());

  ipcMain.handle('data:export-certificate', (_event, certNumber) =>
    performExportCertificate(certNumber)
  );

  ipcMain.handle('app:open-external', async (_event, rawUrl) => {
    try {
      const parsed = new URL(String(rawUrl));
      if (parsed.protocol !== 'https:') {
        return { ok: false, error: 'Only https: URLs are allowed.' };
      }
      await shell.openExternal(parsed.toString());
      return { ok: true };
    } catch (err) {
      return { ok: false, error: err.message };
    }
  });

  ipcMain.handle('backend:restart', () => restartBackendAndReload());
}

function configurePermissionsAndLinks() {
  const deniedPermissions = new Set([
    'media',
    'geolocation',
    'notifications',
    'midi',
    'pointerLock',
    'fullscreen',
    'openExternal',
  ]);

  session.defaultSession.setPermissionRequestHandler((_webContents, permission, callback) => {
    if (deniedPermissions.has(permission)) {
      callback(false);
      return;
    }
    callback(false);
  });
}

function checkBackendReady(port) {
  return new Promise((resolve) => {
    const req = http.get(
      {
        hostname: '127.0.0.1',
        port,
        path: '/verify/',
        timeout: 1500,
      },
      (res) => {
        res.resume();
        resolve(res.statusCode === 200);
      }
    );
    req.on('error', () => resolve(false));
    req.on('timeout', () => {
      req.destroy();
      resolve(false);
    });
  });
}

function waitForBackend(port, earlyExitPromise) {
  const deadline = Date.now() + READY_TIMEOUT_MS;
  return new Promise((resolve, reject) => {
    let settled = false;

    earlyExitPromise.then((exitInfo) => {
      if (!settled) {
        settled = true;
        reject(new Error(`Backend exited prematurely (${exitInfo})`));
      }
    });

    async function poll() {
      if (settled) return;
      const ok = await checkBackendReady(port);
      if (settled) return;
      if (ok) {
        settled = true;
        resolve();
        return;
      }
      if (Date.now() >= deadline) {
        settled = true;
        reject(new Error(`Backend did not become ready within ${READY_TIMEOUT_MS / 1000}s`));
        return;
      }
      setTimeout(poll, POLL_INTERVAL_MS);
    }

    poll();
  });
}

function stopBackend() {
  if (cleanupPromise) return cleanupPromise;
  cleanupPromise = new Promise((resolve) => {
    if (!backendProcess || backendProcess.exitCode !== null || backendProcess.killed) {
      backendProcess = null;
      cleanupPromise = null;
      resolve();
      return;
    }

    const proc = backendProcess;
    let finished = false;

    const done = () => {
      if (finished) return;
      finished = true;
      backendProcess = null;
      cleanupPromise = null;
      resolve();
    };

    proc.once('exit', done);

    try {
      proc.kill('SIGTERM');
    } catch {
      done();
      return;
    }

    const forceTimer = setTimeout(() => {
      if (!finished && proc.exitCode === null) {
        try {
          proc.kill('SIGKILL');
        } catch {
          // ignore
        }
      }
      setTimeout(done, 250);
    }, SHUTDOWN_TIMEOUT_MS);

    proc.once('exit', () => clearTimeout(forceTimer));
  });
  return cleanupPromise;
}

async function launchBackend({ targetPath = '/' } = {}) {
  const { supportDir, dbPath, mediaPath } = ensureWritableStorage();
  const port = await findFreePort();
  backendPort = port;
  setBackendStatus('starting');

  const env = {
    ...process.env,
    DEBUG: 'False',
    SECRET_KEY: PINNED_SECRET_KEY,
    DB_ENGINE: 'django.db.backends.sqlite3',
    DB_NAME: dbPath,
    MEDIA_ROOT: mediaPath,
    ALLOWED_HOSTS: '127.0.0.1,localhost',
    SITE_BASE_URL: `http://127.0.0.1:${port}`,
    PYTHONUNBUFFERED: '1',
  };

  let command;
  let args;
  let cwd;

  if (app.isPackaged) {
    command = getResourcePath('backend', 'firenoc-backend');
    args = ['runserver', `127.0.0.1:${port}`, '--insecure', '--noreload'];
    cwd = supportDir;
  } else {
    const projectRoot = path.resolve(__dirname, '..');
    command = process.env.PYTHON_BIN || '/usr/bin/python3';
    args = [
      path.join(projectRoot, 'manage.py'),
      'runserver',
      `127.0.0.1:${port}`,
      '--insecure',
      '--noreload',
    ];
    cwd = projectRoot;
  }

  let outputLog = '';
  const appendLog = (chunk) => {
    outputLog += chunk.toString();
    if (outputLog.length > 32000) {
      outputLog = outputLog.slice(-32000);
    }
  };

  backendProcess = spawn(command, args, {
    cwd,
    env,
    detached: false,
    stdio: ['ignore', 'pipe', 'pipe'],
  });

  backendProcess.stdout.on('data', appendLog);
  backendProcess.stderr.on('data', appendLog);

  const earlyExitPromise = new Promise((resolve) => {
    backendProcess.once('exit', (code, signal) => {
      resolve(`code=${code}, signal=${signal}`);
    });
    backendProcess.once('error', (err) => {
      appendLog(`\nSpawn error: ${err.message}\n`);
      resolve(`spawn error: ${err.message}`);
    });
  });

  try {
    await waitForBackend(port, earlyExitPromise);
    setBackendStatus('ready');
    notify('Fire NOC Server Ready', `Local backend listening on 127.0.0.1:${port}`);
    if (mainWindow && !mainWindow.isDestroyed()) {
      const cleanPath = targetPath && targetPath.startsWith('/') ? targetPath : '/';
      await mainWindow.loadURL(`http://127.0.0.1:${port}${cleanPath}`);
    }
    return { ok: true, port };
  } catch (err) {
    setBackendStatus('crashed', err.message);
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.loadURL(
        errorPageUrl(
          'Failed to start Fire NOC backend',
          `${err.message}\n\nCommand: ${command} ${args.join(' ')}\n\nOutput:\n${outputLog}`
        )
      );
    }
    return { ok: false, error: err.message };
  }
}

async function restartBackendAndReload() {
  let currentPath = '/';
  if (mainWindow && !mainWindow.isDestroyed()) {
    try {
      const u = new URL(mainWindow.webContents.getURL());
      if (u.hostname === '127.0.0.1') {
        currentPath = u.pathname + u.search;
      }
    } catch {
      // keep '/'
    }
    mainWindow.loadURL(loadingPageUrl());
  }
  await stopBackend();
  return launchBackend({ targetPath: currentPath });
}

function captureWindowBounds() {
  if (!mainWindow || mainWindow.isDestroyed() || !settingsStore) return;
  const isMaximized = mainWindow.isMaximized();
  const bounds = isMaximized ? mainWindow.getNormalBounds() : mainWindow.getBounds();
  settingsStore.update({
    bounds: {
      x: bounds.x,
      y: bounds.y,
      width: bounds.width,
      height: bounds.height,
      isMaximized,
    },
  });
}

function createWindow() {
  const saved = settingsStore.get();
  const { bounds } = saved;

  const windowOptions = {
    width: bounds.width || 1440,
    height: bounds.height || 900,
    minWidth: 1100,
    minHeight: 700,
    title: APP_TITLE,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  };

  if (Number.isFinite(bounds.x) && Number.isFinite(bounds.y)) {
    windowOptions.x = bounds.x;
    windowOptions.y = bounds.y;
  }

  mainWindow = new BrowserWindow(windowOptions);
  if (bounds.isMaximized) {
    mainWindow.maximize();
  }

  mainWindow.on('page-title-updated', (e) => {
    e.preventDefault();
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.setTitle(APP_TITLE);
    }
  });

  mainWindow.on('moved', captureWindowBounds);
  mainWindow.on('resized', captureWindowBounds);
  mainWindow.on('close', () => {
    captureWindowBounds();
    if (settingsStore) settingsStore.flush();
  });

  mainWindow.webContents.on('did-navigate', (_event, navUrl) => {
    if (!settingsStore) return;
    try {
      const parsed = new URL(navUrl);
      if (parsed.hostname === '127.0.0.1') {
        settingsStore.update({ lastPath: parsed.pathname + parsed.search });
      }
    } catch {
      // ignore data: URLs
    }
  });

  // Open external links (target="_blank" or window.open) in the system browser
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    try {
      const parsed = new URL(url);
      if (parsed.hostname === '127.0.0.1' || parsed.hostname === 'localhost') {
        if (String(parsed.port) === String(backendPort)) {
          mainWindow.loadURL(url);
          return { action: 'deny' };
        }
      }
      if (parsed.protocol === 'https:' || parsed.protocol === 'http:') {
        shell.openExternal(url);
      }
    } catch {
      // ignore invalid URLs
    }
    return { action: 'deny' };
  });

  mainWindow.on('closed', () => {
    mainWindow = null;
  });

  mainWindow.loadURL(loadingPageUrl());
}

async function startApp() {
  ensureWritableStorage();
  settingsStore = new SettingsStore(getUserDataDir());
  const current = settingsStore.get();
  settingsStore.update({ launchCount: current.launchCount + 1 }, { immediate: true });

  configurePermissionsAndLinks();
  registerIpcHandlers();
  buildMenu();
  setupTray();
  createWindow();

  globalShortcut.register(SHORTCUT_FOCUS, () => {
    showAndFocusWindow();
  });

  await launchBackend({ targetPath: current.lastPath || '/' });
}

app.whenReady().then(startApp);

app.on('window-all-closed', async () => {
  if (!isQuitting) {
    isQuitting = true;
    globalShortcut.unregisterAll();
    if (tray && !tray.isDestroyed()) {
      tray.destroy();
      tray = null;
    }
    if (settingsStore) settingsStore.flush();
    await stopBackend();
    app.quit();
  }
});

app.on('before-quit', async (event) => {
  if (!isQuitting) {
    event.preventDefault();
    isQuitting = true;
    globalShortcut.unregisterAll();
    if (tray && !tray.isDestroyed()) {
      tray.destroy();
      tray = null;
    }
    if (settingsStore) settingsStore.flush();
    await stopBackend();
    app.quit();
  }
});

for (const sig of ['SIGINT', 'SIGTERM']) {
  process.on(sig, () => {
    if (!isQuitting) {
      app.quit();
    }
  });
}
