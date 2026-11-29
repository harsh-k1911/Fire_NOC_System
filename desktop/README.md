# Fire NOC Management System — Desktop Packaging (`desktop/`)

This folder packages the existing Django application into a self-contained macOS Apple Silicon (`arm64`) Electron desktop application (`.dmg`) without modifying any Django application code.

## Demo Login Credentials (Pre-seeded SQLite Database)

| Role | Login Identifier | Password |
|---|---|---|
| Administrator | `sample_admin_deshmukh` | `firenoc2026` |
| Fire Officer | `sample_officer_ranjan` | `firenoc2026` |
| Applicant (email login) | `sample_meena@example.invalid` | `firenoc2026` |

## Demonstration Walkthrough (Issuance & Verification)

1. **Verify an existing certificate (public):** Open `/verify/` and check certificate `FN/2026/00001` with verification code `216BC28B1B7B` — it reports **Genuine and currently valid**.
2. **Issue a new Fire NOC (admin):** Log in to **Admin Portal** as `sample_admin_deshmukh` / `firenoc2026`, open **NOC Certificates**, find **Agarwal Logistics Hub** under **Awaiting issue**, and click **Issue certificate**.
3. **Verify the newly issued certificate:** Copy the newly generated certificate number and verification code from the list, open `/verify/`, and confirm it reports **Genuine and currently valid**.

## Prerequisites

- macOS on Apple Silicon (`arm64`)
- Node.js & npm (verified with Node v26.7.0 / npm 11.19.0)
- Python 3.9+ with project dependencies (`Django>=4.2`, `python-dotenv`, `Pillow`) and `pyinstaller`

## Running from Source (Development)

```bash
cd desktop
npm install
npm start
```

`main.js` picks a free localhost port, launches `python3 ../manage.py runserver 127.0.0.1:<port> --insecure --noreload` against SQLite, polls `/verify/` until ready (45s timeout), and opens the native window.

## Rebuilding the Self-Contained `.dmg`

1. **Seed the SQLite database with the pinned `SECRET_KEY`** (must match `PINNED_SECRET_KEY` in `desktop/main.js` so certificate HMAC integrity digests verify as genuine):

   ```bash
   mkdir -p desktop/resources
   DEBUG=False \
   SECRET_KEY='firenoc-desktop-pinned-secret-key-2026-do-not-change-after-seeding' \
   DB_ENGINE=django.db.backends.sqlite3 \
   DB_NAME="$(pwd)/desktop/resources/firenoc.sqlite3" \
   python3 manage.py migrate --noinput

   DEBUG=False \
   SECRET_KEY='firenoc-desktop-pinned-secret-key-2026-do-not-change-after-seeding' \
   DB_ENGINE=django.db.backends.sqlite3 \
   DB_NAME="$(pwd)/desktop/resources/firenoc.sqlite3" \
   python3 manage.py sampledata
   ```

2. **Freeze the Django backend with PyInstaller**:

   ```bash
   cd desktop
   python3 -m PyInstaller --noconfirm --clean --distpath ./resources --workpath ./pyi_build firenoc-backend.spec
   ```

3. **Build the arm64 `.dmg` with `electron-builder`**:

   ```bash
   cd desktop
   npm run dist
   ```

   Output: `desktop/dist/Fire NOC Management System-1.0.0-arm64.dmg`.

## Runtime Data & Persistence

All user data and preferences are stored in Electron's `userData` directory on macOS:

```
~/Library/Application Support/Fire NOC Management System/
├── firenoc.sqlite3   # SQLite database (copied from bundle on first launch)
├── media/            # Uploaded documents and evidence
└── settings.json     # Window bounds, last visited path, and launch count
```

Existing files in `Application Support` are **preserved across launches and app upgrades** — first launch only copies the seeded `firenoc.sqlite3` when no database exists yet.

## Native Desktop Features

- **Status Bar (Preload + IPC):** Fixed bar at the bottom of the window showing live backend state/port and quick actions (**Reveal Data Folder**, **Backup DB**, **Restart Backend**).
- **Menu & Tray:** Native **Fire NOC** menu (Dashboard, Verify a Certificate, Back up Database…, Reveal Data Folder, Restart Backend) and a macOS menu bar **Tray** icon.
- **Global Shortcut:** `Cmd+Shift+F` (macOS) brings the Fire NOC window to the front.
- **Notifications & Security:** Native notifications on server ready, backup, and PDF export; external links open in the system browser; camera/mic/geolocation/page-notification permissions are denied by default.

## Gatekeeper (Unsigned App Instructions)

Because this `.dmg` is unsigned (`"identity": null`), macOS Gatekeeper will block a normal double-click on first launch:

1. Drag **Fire NOC Management System.app** into **Applications**.
2. In **Finder -> Applications**, **Right-click** (or Control-click) **Fire NOC Management System.app** and choose **Open**, then click **Open** in the confirmation dialog.
3. Fallback (if macOS still blocks it): run in Terminal:

   ```bash
   xattr -cr "/Applications/Fire NOC Management System.app"
   ```

## Architecture Note

This `.dmg` is built for **Apple Silicon (`arm64`)** Macs only and will **not** run on Intel (`x86_64`) Macs.
