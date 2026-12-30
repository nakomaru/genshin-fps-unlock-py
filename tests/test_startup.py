"""Tests the claim that keeps a second copy of the unlocker away from a game that is still starting."""

import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
# The claim needs no memory access, and pymem is only installed in the unlocker's venv.
pymem = types.ModuleType("pymem")
pymem.process = types.ModuleType("pymem.process")
sys.modules.setdefault("pymem", pymem)
sys.modules.setdefault("pymem.process", pymem.process)

import fps_unlocker


class Game:
    """Stands in for the launched process."""

    pid = 0

    def __init__(self, exit_code=None):
        self.exit_code = exit_code

    def poll(self):
        return self.exit_code


@mock.patch.object(fps_unlocker, "STARTUP_MUTEX", "Local\\FPSUnlockerTest")
class StartupTest(unittest.TestCase):
    def assert_released_by(self, game, window=False, timeout=60):
        handle = fps_unlocker.claim_startup()
        self.assertTrue(handle)
        self.assertIsNone(fps_unlocker.claim_startup())
        with mock.patch.object(fps_unlocker, "has_real_window", return_value=window), \
                mock.patch.object(fps_unlocker, "STARTUP_TIMEOUT", timeout):
            fps_unlocker.hold_startup(handle, game)
        again = fps_unlocker.claim_startup()
        self.assertTrue(again)
        fps_unlocker.kernel32.CloseHandle(again)

    def test_released_when_the_window_shows(self):
        self.assert_released_by(Game(), window=True)

    def test_released_when_the_game_exits(self):
        self.assert_released_by(Game(exit_code=0))

    def test_released_when_the_time_runs_out(self):
        self.assert_released_by(Game(), timeout=0)


if __name__ == "__main__":
    unittest.main()
