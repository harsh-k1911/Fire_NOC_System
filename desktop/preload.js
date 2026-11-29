const { contextBridge, ipcRenderer } = require('electron');

const api = {
  getAppInfo: () => ipcRenderer.invoke('app:get-info'),
  getSettings: () => ipcRenderer.invoke('settings:get'),
  saveSettings: (partial) => ipcRenderer.invoke('settings:set', partial),
  revealDataFolder: () => ipcRenderer.invoke('data:reveal-folder'),
  backupDatabase: () => ipcRenderer.invoke('data:backup'),
  exportCertificate: (number) => ipcRenderer.invoke('data:export-certificate', number),
  openExternal: (url) => ipcRenderer.invoke('app:open-external', url),
  restartBackend: () => ipcRenderer.invoke('backend:restart'),
  onBackendStatus: (cb) => {
    if (typeof cb !== 'function') return () => {};
    const listener = (_event, status) => cb(status);
    ipcRenderer.on('backend:status', listener);
    return () => ipcRenderer.removeListener('backend:status', listener);
  },
};

contextBridge.exposeInMainWorld('firenoc', api);

function injectStatusBar() {
  if (!document.body || document.getElementById('firenoc-desktop-statusbar')) {
    return;
  }

  // Reserve space so the fixed bar never obscures page footer controls.
  document.body.style.paddingBottom = '40px';

  const bar = document.createElement('div');
  bar.id = 'firenoc-desktop-statusbar';
  bar.setAttribute(
    'style',
    [
      'position:fixed',
      'left:0',
      'right:0',
      'bottom:0',
      'height:34px',
      'z-index:99999',
      'display:flex',
      'align-items:center',
      'justify-content:space-between',
      'padding:0 14px',
      'background:#0f172a',
      'color:#e2e8f0',
      'border-top:1px solid #334155',
      'font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif',
      'font-size:12px',
      'box-sizing:border-box',
    ].join(';')
  );

  const left = document.createElement('div');
  left.setAttribute('style', 'display:flex;align-items:center;gap:8px;');

  const dot = document.createElement('span');
  dot.id = 'firenoc-status-dot';
  dot.setAttribute(
    'style',
    'width:8px;height:8px;border-radius:50%;background:#f59e0b;display:inline-block;'
  );

  const label = document.createElement('span');
  label.id = 'firenoc-status-label';
  label.textContent = 'Backend: starting...';

  left.appendChild(dot);
  left.appendChild(label);

  const right = document.createElement('div');
  right.setAttribute('style', 'display:flex;align-items:center;gap:8px;');

  function makeButton(id, text, onClick) {
    const btn = document.createElement('button');
    btn.id = id;
    btn.type = 'button';
    btn.textContent = text;
    btn.setAttribute(
      'style',
      [
        'background:#1e293b',
        'color:#f8fafc',
        'border:1px solid #475569',
        'border-radius:4px',
        'padding:3px 9px',
        'font-size:11px',
        'cursor:pointer',
      ].join(';')
    );
    btn.addEventListener('click', onClick);
    return btn;
  }

  const revealBtn = makeButton('firenoc-btn-reveal', 'Reveal Data Folder', () => {
    api.revealDataFolder();
  });
  const backupBtn = makeButton('firenoc-btn-backup', 'Backup DB', async () => {
    backupBtn.disabled = true;
    try {
      await api.backupDatabase();
    } finally {
      backupBtn.disabled = false;
    }
  });
  const restartBtn = makeButton('firenoc-btn-restart', 'Restart Backend', async () => {
    restartBtn.disabled = true;
    try {
      await api.restartBackend();
    } finally {
      restartBtn.disabled = false;
    }
  });

  right.appendChild(revealBtn);
  right.appendChild(backupBtn);
  right.appendChild(restartBtn);

  bar.appendChild(left);
  bar.appendChild(right);
  document.body.appendChild(bar);

  function applyStatus(status) {
    if (!status) return;
    const state = status.state || 'starting';
    const portText = status.port ? `127.0.0.1:${status.port}` : 'pending';
    if (state === 'ready') {
      dot.style.background = '#22c55e';
      label.textContent = `Backend: ready (${portText})`;
    } else if (state === 'crashed') {
      dot.style.background = '#ef4444';
      label.textContent = `Backend: crashed (${status.detail || 'error'})`;
    } else {
      dot.style.background = '#f59e0b';
      label.textContent = `Backend: starting (${portText})`;
    }
  }

  api.onBackendStatus(applyStatus);
  api.getAppInfo().then((info) => {
    if (info) {
      applyStatus({ state: info.backendState, port: info.port });
    }
  }).catch(() => {});
}

window.addEventListener('DOMContentLoaded', injectStatusBar);
