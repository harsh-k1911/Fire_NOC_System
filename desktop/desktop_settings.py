"""Desktop-specific Django settings wrapper.

Imports all project settings untouched and overrides MEDIA_ROOT when the
MEDIA_ROOT environment variable is provided by the Electron host.
"""

import os
from pathlib import Path

from config.settings import *  # noqa: F401, F403

if os.getenv('MEDIA_ROOT'):
    MEDIA_ROOT = Path(os.environ['MEDIA_ROOT'])
