# Fire NOC Management System — Desktop Architecture

This document describes the Electron desktop architecture wrapping the Django Fire NOC Management System. For the project problem statement and domain overview, see the root [README.md](../README.md).

## 1. Process Model & Trust Boundaries

The desktop app separates OS privileges, web rendering, and business logic across strict process boundaries (`contextIsolation: true`, `nodeIntegration: false`, `sandbox: true`).

```mermaid
flowchart LR
  subgraph Electron["Electron Runtime"]
    R["Renderer Process\n(Django HTML + Injected Status Bar)"]
    P["Preload Script\n(desktop/preload.js)\ncontextBridge only"]
    M["Main Process\n(desktop/main.js)\nMenu, Tray, IPC, SettingsStore"]
  end

  subgraph Backend["Local Backend (127.0.0.1:free-port)"]
    D["Django Child Process\n(firenoc-backend runserver --insecure --noreload)"]
  end

  subgraph Storage["~/Library/Application Support/Fire NOC Management System/"]
    DB[("firenoc.sqlite3")]
    CFG["settings.json"]
    MED["media/"]
  end

  R -- "window.firenoc.*" --> P
  P -- "ipcRenderer.invoke / backend:status" --> M
  R -- "HTTP (127.0.0.1)" --> D
  M -- "spawn / SIGTERM / SIGKILL" --> D
  M -- "atomic read/write" --> CFG
  M -- "seed copy / backup" --> DB
  D -- "SQLite ORM" --> DB
  D -- "uploads" --> MED
```

## 2. Startup Sequence

```mermaid
sequenceDiagram
  autonumber
  participant App as Main Process
  participant FS as Application Support
  participant Net as Port Finder
  participant Py as Django Backend
  participant Win as BrowserWindow

  App->>FS: Check firenoc.sqlite3
  alt First launch (absent)
    App->>FS: Copy seeded firenoc.sqlite3 from resources
  end
  App->>FS: Load settings.json (fallback to defaults if corrupt)
  App->>FS: Increment launchCount and flush settings.json
  App->>Win: Create window with saved bounds + preload.js
  Win-->>Win: Show loading screen
  App->>Net: Bind 127.0.0.1:0 -> read free port -> close
  App->>Py: Spawn with DEBUG=False, pinned SECRET_KEY, DB_NAME, --insecure --noreload
  loop Every 250ms (up to 45s)
    App->>Py: GET /verify/
    Py-->>App: 200 OK
  end
  App->>Win: Push backend:status (ready) & fire native Notification
  App->>Win: Load http://127.0.0.1:<port><lastPath>
```

## 3. Data Flow: Issuing a Fire NOC Certificate

All validation, HMAC integrity hashing, and audit logging live in the Django service layer (`adminpanel/services.py`), not in Electron.

```mermaid
sequenceDiagram
  participant U as Renderer (Admin UI)
  participant V as Django View (noc_issue)
  participant S as Service Layer (issue_noc)
  participant DB as SQLite (firenoc.sqlite3)

  U->>V: POST /admin-panel/noc/issue/<app_id>/
  V->>S: issue_noc(application, actor, remarks)
  S->>DB: Verify issuance_blockers == []
  S->>DB: Insert NOCCertificate with HMAC digest (pinned SECRET_KEY)
  S->>DB: Update Application status -> NOC_ISSUED
  S->>DB: Insert AuditLog entry
  DB-->>S: Commit transaction
  S-->>V: NOCCertificate
  V-->>U: Redirect to /admin-panel/noc/ with success banner
```

## 4. IPC Channel Reference

| Channel | Direction | Arguments | Return Value |
|---|---|---|---|
| `app:get-info` | Renderer -> Main | none | `{ name, version, port, backendState, uptimeSeconds, databasePath, userDataPath }` |
| `settings:get` | Renderer -> Main | none | `{ bounds: { x, y, width, height, isMaximized }, lastPath, launchCount }` |
| `settings:set` | Renderer -> Main | `partial` object | Updated settings object |
| `data:reveal-folder` | Renderer -> Main | none | `{ ok: true, path }` (reveals SQLite file in Finder) |
| `data:backup` | Renderer -> Main | none | `{ ok, filePath }` or `{ ok: false, canceled: true }` |
| `data:export-certificate` | Renderer -> Main | `certNumber` string | `{ ok, filePath }` (PDF via `printToPDF`) or `{ ok: false, canceled: true }` |
| `app:open-external` | Renderer -> Main | `url` string | `{ ok: true }` if `https:`, else `{ ok: false, error }` |
| `backend:restart` | Renderer -> Main | none | `{ ok, port }` after stopping and respawning Django |
| `backend:status` | Main -> Renderer | `{ state, port, detail }` | Push event (`starting`, `ready`, `crashed`) |

## 5. Shutdown Sequence

```mermaid
flowchart TD
  Q["before-quit / window-all-closed"] --> G["globalShortcut.unregisterAll()"]
  G --> T["tray.destroy()"]
  T --> F["settingsStore.flush() (atomic rename)"]
  F --> S["Send SIGTERM to Django child"]
  S --> W{"Exited within 3s?"}
  W -- Yes --> Done["app.quit()"]
  W -- No --> K["Send SIGKILL to Django child"]
  K --> Done
```

## 6. Testing Coverage

- **Django Backend:** 493 automated tests in the root Django project covering models, workflows, HMAC certificate verification, and API endpoints.
- **Desktop Persistence:** `node desktop/test_settings.js` verifies `SettingsStore` default fallback, atomic persistence, and corrupt JSON recovery.
