"""PyInstaller entrypoint for the Fire NOC Django backend."""

import os
import sys
from pathlib import Path


def main():
    if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
        base_dir = Path(sys._MEIPASS)
    else:
        base_dir = Path(__file__).resolve().parent.parent

    desktop_dir = Path(__file__).resolve().parent
    for p in (str(base_dir), str(desktop_dir)):
        if p not in sys.path:
            sys.path.insert(0, p)

    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'desktop_settings')

    from django.core.management import execute_from_command_line
    execute_from_command_line(sys.argv)


if __name__ == '__main__':
    main()
