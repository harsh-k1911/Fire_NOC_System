const assert = require('assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { SettingsStore } = require('./settingsStore');

const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'firenoc-settings-test-'));

try {
  // 1. Missing file falls back to defaults
  const s1 = new SettingsStore(tmpDir);
  const d1 = s1.get();
  assert.strictEqual(d1.bounds.width, 1440);
  assert.strictEqual(d1.bounds.height, 900);
  assert.strictEqual(d1.lastPath, '/');
  assert.strictEqual(d1.launchCount, 0);

  // 2. Atomic update + flush persists across instances
  s1.update(
    { bounds: { x: 120, y: 80, width: 1280, height: 800, isMaximized: false }, lastPath: '/admin-panel/noc/', launchCount: 3 },
    { immediate: true }
  );
  const s2 = new SettingsStore(tmpDir);
  const d2 = s2.get();
  assert.strictEqual(d2.bounds.x, 120);
  assert.strictEqual(d2.bounds.width, 1280);
  assert.strictEqual(d2.lastPath, '/admin-panel/noc/');
  assert.strictEqual(d2.launchCount, 3);

  // 3. Corrupt JSON falls back cleanly without crashing
  fs.writeFileSync(path.join(tmpDir, 'settings.json'), '{not valid json!!!', 'utf8');
  const s3 = new SettingsStore(tmpDir);
  assert.strictEqual(s3.get().bounds.width, 1440);
  assert.strictEqual(s3.get().lastPath, '/');

  console.log('All SettingsStore unit tests passed.');
} finally {
  fs.rmSync(tmpDir, { recursive: true, force: true });
}
