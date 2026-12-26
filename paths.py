"""Where the unlocker keeps its settings and what it generates."""

import os
from pathlib import Path

DATA_DIR = Path(os.environ["LOCALAPPDATA"]) / "coding_bench" / "fpsunlocker"
VENV_DIR = DATA_DIR / "venv"
BUILD_DIR = DATA_DIR / "build"
CONFIG_PATH = DATA_DIR / "data" / "fps_config.json"
