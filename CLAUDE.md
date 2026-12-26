# Genshin FPS unlocker

- `fps_unlocker.py`: launches the game, writes the FPS target and sets the minimum RAM. Runs elevated in its own venv.
- `game_scan.py`: finds the frame rate limit in the game's file. Standard library only, no elevation.
- `tools/decompile.py`: decompiles the code around the limit with Ghidra.
- `docs/frame-rate-limit.md`: what that code does, results by version, and the repair steps.
- `notify.py`: the Windows notification shown when the FPS unlock is off.
- `environment.py`: creates the venv.
- `paths.py`: the root for the settings, venv, logs and other generated files.
- `tools/install_shortcut.ps1`: the scheduled task and Start menu shortcut that start the unlocker without a UAC prompt.

## "Check if the code still works"

1. Run `python -X utf8 game_scan.py` and report the game version, both routes and the exit code.
2. Read `%LOCALAPPDATA%\coding_bench\fpsunlocker\build\fps_unlocker.log`, which covers the latest launch when `Logging` is on. A working launch ends with `Applied <n> FPS target.`
3. On exit code 0 for a version missing from the table in `docs/frame-rate-limit.md`, run `python -X utf8 tools/decompile.py`, confirm that the code matches the description there, and add a row.
4. On exit code 1 or 2, follow "When an update breaks it" in that file.

A passing scan shows that the address is right. Only a launch shows that the write works.

## Rules

- Investigate the file on disk, never the running game: no process handles, memory reads or debuggers.
- Game code, decompiled output and memory images stay out of the repo.
- Tests use executables built in the test, with no game bytes: `python -X utf8 -m unittest discover tests`
