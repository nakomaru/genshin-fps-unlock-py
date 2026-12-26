"""The unlocker's virtual environment. Run directly, creates it and prints its interpreter's path."""

import subprocess
import venv

from paths import VENV_DIR


def ensure_venv():
    """Creates the virtual environment if needed and returns its interpreter."""
    venv_python = VENV_DIR / "Scripts" / "python.exe"

    if not venv_python.exists():
        VENV_DIR.parent.mkdir(parents=True, exist_ok=True)
        venv.create(VENV_DIR, with_pip=True)
        # Keeps compiled caches inside the venv.
        (VENV_DIR / "Lib" / "site-packages" / "fpsunlocker-pycache.pth").write_text(
            "import os, sys; sys.pycache_prefix = os.path.join(sys.prefix, 'pycache')\n", encoding="utf-8", newline="\n")

    try:
        subprocess.check_call([str(venv_python), "-c", "import pymem"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except subprocess.CalledProcessError:
        subprocess.check_call([str(venv_python), "-m", "pip", "install", "pymem"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    return venv_python


if __name__ == "__main__":
    print(ensure_venv())
