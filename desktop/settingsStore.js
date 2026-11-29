const fs = require('fs');
const path = require('path');

const DEFAULTS = {
  bounds: {
    x: undefined,
    y: undefined,
    width: 1440,
    height: 900,
    isMaximized: false,
  },
  lastPath: '/',
  launchCount: 0,
};

function cloneDefaults() {
  return {
    bounds: { ...DEFAULTS.bounds },
    lastPath: DEFAULTS.lastPath,
    launchCount: DEFAULTS.launchCount,
  };
}

function sanitize(raw) {
  const base = cloneDefaults();
  if (!raw || typeof raw !== 'object') return base;

  if (raw.bounds && typeof raw.bounds === 'object') {
    if (Number.isFinite(raw.bounds.x)) base.bounds.x = Math.round(raw.bounds.x);
    if (Number.isFinite(raw.bounds.y)) base.bounds.y = Math.round(raw.bounds.y);
    if (Number.isFinite(raw.bounds.width) && raw.bounds.width >= 1100) {
      base.bounds.width = Math.round(raw.bounds.width);
    }
    if (Number.isFinite(raw.bounds.height) && raw.bounds.height >= 700) {
      base.bounds.height = Math.round(raw.bounds.height);
    }
    if (typeof raw.bounds.isMaximized === 'boolean') {
      base.bounds.isMaximized = raw.bounds.isMaximized;
    }
  }

  if (typeof raw.lastPath === 'string' && raw.lastPath.startsWith('/')) {
    base.lastPath = raw.lastPath;
  }

  if (Number.isInteger(raw.launchCount) && raw.launchCount >= 0) {
    base.launchCount = raw.launchCount;
  }

  return base;
}

class SettingsStore {
  constructor(userDataDir) {
    this.filePath = path.join(userDataDir, 'settings.json');
    this.tempPath = path.join(userDataDir, 'settings.json.tmp');
    this.data = this._load();
    this._saveTimer = null;
  }

  _load() {
    try {
      if (!fs.existsSync(this.filePath)) {
        return cloneDefaults();
      }
      const raw = fs.readFileSync(this.filePath, 'utf8');
      return sanitize(JSON.parse(raw));
    } catch (_err) {
      // Missing or corrupt settings.json must never crash app startup;
      // fall back cleanly to default bounds, path, and launch count.
      return cloneDefaults();
    }
  }

  get() {
    return {
      bounds: { ...this.data.bounds },
      lastPath: this.data.lastPath,
      launchCount: this.data.launchCount,
    };
  }

  update(partial, { immediate = false } = {}) {
    if (partial && typeof partial === 'object') {
      const merged = {
        ...this.data,
        ...partial,
        bounds: {
          ...this.data.bounds,
          ...(partial.bounds && typeof partial.bounds === 'object' ? partial.bounds : {}),
        },
      };
      this.data = sanitize(merged);
    }

    if (immediate) {
      this.flush();
    } else {
      this.scheduleSave();
    }
    return this.get();
  }

  scheduleSave(delayMs = 500) {
    if (this._saveTimer) {
      clearTimeout(this._saveTimer);
    }
    this._saveTimer = setTimeout(() => {
      this._saveTimer = null;
      this.flush();
    }, delayMs);
  }

  flush() {
    if (this._saveTimer) {
      clearTimeout(this._saveTimer);
      this._saveTimer = null;
    }
    try {
      fs.mkdirSync(path.dirname(this.filePath), { recursive: true });
      // Write atomically via a temporary file + rename so a mid-write crash
      // cannot leave a truncated or corrupt settings.json behind.
      fs.writeFileSync(this.tempPath, JSON.stringify(this.data, null, 2), 'utf8');
      fs.renameSync(this.tempPath, this.filePath);
    } catch (_err) {
      // Ignore write errors on shutdown rather than throwing an uncaught exception.
    }
  }
}

module.exports = { SettingsStore };
