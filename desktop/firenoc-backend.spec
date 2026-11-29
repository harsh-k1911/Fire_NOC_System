# -*- mode: python ; coding: utf-8 -*-

import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

DESKTOP_DIR = Path(SPECPATH).resolve()
PROJECT_ROOT = DESKTOP_DIR.parent
for p in (str(PROJECT_ROOT), str(DESKTOP_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

django_datas, django_binaries, django_hidden = collect_all('django')

datas = [
    (str(PROJECT_ROOT / 'templates'), 'templates'),
    (str(PROJECT_ROOT / 'static'), 'static'),
    (str(PROJECT_ROOT / 'adminpanel' / 'migrations'), 'adminpanel/migrations'),
    (str(PROJECT_ROOT / 'applicants' / 'migrations'), 'applicants/migrations'),
    (str(PROJECT_ROOT / 'officers' / 'migrations'), 'officers/migrations'),
] + django_datas

binaries = [] + django_binaries

hiddenimports = (
    django_hidden
    + collect_submodules('config')
    + collect_submodules('adminpanel')
    + collect_submodules('applicants')
    + collect_submodules('officers')
    + collect_submodules('PIL')
    + collect_submodules('dotenv')
    + [
        'desktop_settings',
        'config',
        'config.settings',
        'config.urls',
        'config.views',
        'config.wsgi',
        'django.db.backends.sqlite3',
        'sqlite3',
    ]
)

excludes = [
    'torch',
    'whisper',
    'numba',
    'llvmlite',
    'sympy',
    'numpy',
    'playwright',
    'networkx',
    'tiktoken',
    'tqdm',
    'jinja2',
    'pygments',
    'pypdf',
    'requests',
    'tkinter',
    'unittest',
]

a = Analysis(
    [str(DESKTOP_DIR / 'backend_entry.py')],
    pathex=[str(PROJECT_ROOT), str(DESKTOP_DIR)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='firenoc-backend',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    target_arch='arm64',
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name='backend',
)
