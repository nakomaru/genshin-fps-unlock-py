# Genshin FPS Unlocker

Starts Genshin Impact and raises its frame rate limit by changing one number in memory, with no DLL injection. The game's terms of service don't allow third-party tools that change it, so use it at your own risk.

## Run

Needs Windows and Python 3.10+. Close the game, then:

```powershell
python fps_unlocker.py
```

Allow the administrator prompt. The first run installs `pymem` into its own virtual environment. The script then works in the background until the game closes. Running it again restarts a game that is frozen or has no window.

## Settings

`%LOCALAPPDATA%\coding_bench\fpsunlocker\data\fps_config.json`, created on the first run. Write backslashes in paths twice. The first four apply on save, the rest at the next game start.

| Option | Default | Effect |
| :--- | :--- | :--- |
| `FPSTarget` | `120` | Frame rate limit |
| `UsePowerSave` | `true` | Lower the limit while the game is in the background |
| `PowerSaveFPS` | `10` | The lower limit |
| `MinimumRAMGB` | `0` (off) | RAM reserved for the game, up to a quarter of what's installed |
| `GamePath` | HoYoPlay's folder | Path to `GenshinImpact.exe` or `YuanShen.exe` |
| `Fullscreen` | `false` | Start in fullscreen |
| `PopupWindow` | `true` | Borderless window |
| `PopupPosX`, `PopupPosY` | `0`, `0` | Window position on its monitor |
| `UseCustomRes` | `true` | Use the resolution below |
| `CustomResX`, `CustomResY` | `1920`, `1042` | Resolution |
| `MonitorNum` | `1` | Monitor to use; `0` lets the game choose |
| `AdditionalCommandLine` | empty | Extra Unity arguments |
| `Logging` | `true` | Log to `%LOCALAPPDATA%\coding_bench\fpsunlocker\build\fps_unlocker.log` |

## Shortcut without the administrator prompt

With [PowerShell 7](https://github.com/PowerShell/PowerShell):

```powershell
pwsh -File tools\install_shortcut.ps1
```

This adds a Start menu shortcut backed by a scheduled task. Add `-Remove` to delete both, and run it again if you move the folder.

**Security:** while the task exists, anything that can run it or edit the script gets administrator rights without a prompt, including other devices if the folder is synced.

## Game updates

The script finds the frame rate limit itself, so it will probably keep working on future game versions. If it can't find the limit, the game starts without the unlock and you get a notification. To check without starting the game:

```powershell
python game_scan.py "path\to\GenshinImpact.exe"
```

Exit code 0 means supported, 1 supported but in need of repair, 2 unsupported. See [docs/frame-rate-limit.md](docs/frame-rate-limit.md).

## Credit

One of the two ways of finding the limit uses the byte pattern from [34736384/genshin-fps-unlock](https://github.com/34736384/genshin-fps-unlock) (MIT). The other, and the code analysis, are this project's own.
