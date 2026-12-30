# Genshin FPS Unlocker

Starts Genshin Impact and raises its frame rate limit. It is a Python script that changes one number in the game's memory, the frame rate limit, with no DLL injection.

The game's terms of service don't allow third-party tools that change it. Use this at your own risk.

## Requirements

- Windows
- Python 3.10 or later
- An internet connection on the first run, to install `pymem`

Game version 7.3.0 (`GenshinImpact.exe`) is supported. Other versions work when the script can find the limit in them (see [Game updates](#game-updates)).

## Run it

1. Close the game.
2. Run:
   ```powershell
   python fps_unlocker.py
   ```
3. Allow the administrator prompt, which the script needs to access the game's memory.

The script creates its virtual environment on the first run, starts the game, and then works in the background with no window until the game closes.

If the game is already running and responding, the script leaves it alone and exits. It closes a game that has stopped responding or has no window, and starts it again. A game the script is starting has two minutes to show its window before another run may close it.

If the game is not installed in `C:\Program Files\HoYoPlay\games\Genshin Impact game`, a notification says it was not found. Set `GamePath` in the settings file and run the script again.

## Settings

The first run creates `%LOCALAPPDATA%\coding_bench\fpsunlocker\data\fps_config.json`. Write backslashes in paths twice, as in `"C:\\Games\\Genshin Impact\\GenshinImpact.exe"`. An option left out takes its default.

These apply as soon as the file is saved:

| Option | Default | Effect |
| :--- | :--- | :--- |
| `FPSTarget` | `120` | Frame rate limit. |
| `UsePowerSave` | `true` | Lowers the limit while another window is in front. |
| `PowerSaveFPS` | `10` | The lowered limit. |
| `MinimumRAMGB` | `0` (off) | RAM in GB that Windows leaves with the game when memory is short, so an idle game isn't compressed or paged out. Other programs can't use that RAM while the game is open. At most a quarter of installed RAM. |

These apply the next time the game starts:

| Option | Default | Effect |
| :--- | :--- | :--- |
| `GamePath` | HoYoPlay's folder | The game's executable, `GenshinImpact.exe` or `YuanShen.exe`. |
| `Fullscreen` | `false` | Starts in fullscreen. |
| `PopupWindow` | `true` | Starts in a window without a border. |
| `PopupPosX`, `PopupPosY` | `0`, `0` | Where that window goes, from the top left of its monitor. |
| `UseCustomRes` | `true` | Starts at the resolution below. |
| `CustomResX`, `CustomResY` | `1920`, `1042` | Width and height. |
| `MonitorNum` | `1` | Monitor to start on. `0` leaves the choice to the game. |
| `AdditionalCommandLine` | empty | More Unity launch arguments, separated by spaces. |
| `Logging` | `true` | Writes a log of the latest run to `%LOCALAPPDATA%\coding_bench\fpsunlocker\build\fps_unlocker.log`. |

## Start menu shortcut

To start the game without an administrator prompt each time, run this with [PowerShell 7](https://github.com/PowerShell/PowerShell):

```powershell
pwsh -File tools\install_shortcut.ps1
```

It asks for administrator permission once, then adds a **Genshin Impact (FPS unlock)** shortcut that starts the script through a scheduled task named `Genshin FPS Unlocker`. Run it again after moving the folder. To remove the task and the shortcut:

```powershell
pwsh -File tools\install_shortcut.ps1 -Remove
```

**Security:** while the task exists, any program running under your account can start it or edit the script it runs, and so gain administrator rights without a prompt. If the folder is synced, so can anything that changes it on another device.

## Game updates

Before each start, the script looks for the frame rate limit in the game's file in two independent ways. If they disagree, or neither gives a usable answer, the game starts with its normal limit and a Windows notification says so.

To check a game version without starting it:

```powershell
python game_scan.py "C:\Program Files\HoYoPlay\games\Genshin Impact game\GenshinImpact.exe"
```

The path can be left out once the settings file exists. The exit code is 0 when both ways agree, 1 when only one works, and 2 when the version is not supported. [docs/frame-rate-limit.md](docs/frame-rate-limit.md) describes both and how to repair them.

## Tests

```powershell
python -m unittest discover tests
```

## Credit

One of the two ways of finding the limit uses the byte pattern from [34736384/genshin-fps-unlock](https://github.com/34736384/genshin-fps-unlock) (MIT). The other, through the name `target_frame_rate`, and the analysis of the game's code are this project's own.
