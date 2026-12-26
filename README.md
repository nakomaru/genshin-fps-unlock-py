# Genshin FPS Unlocker (Python)

A lightweight, transparent Python script to unlock FPS in Genshin Impact. 

### Why Python?
DLL injection can be flagged as malware by Windows Defender and other antivirus software. This script uses a single memory edit, plus a Windows working set limit, done with `pymem` and a "race" strategy during process startup to gain access before the anti-cheat driver locks the process. It is written in readable Python so users can verify exactly what the code is doing.

**Credit:** Original pattern and matching method by [34736384](https://github.com/34736384/genshin-fps-unlock) (MIT). The lookup by name and the analysis of the game's code are this project's own.

---

### Configuration (`fps_config.json`)

The script creates `%LOCALAPPDATA%\coding_bench\fpsunlocker\data\fps_config.json` on first run. Each PC has its own. Any option left out takes its default.

`FPSTarget`, `UsePowerSave`, `PowerSaveFPS` and `MinimumRAMGB` apply as soon as the file is saved, while the game is running. The rest apply on the next launch. Changes are recorded in the log.

| Option | Description |
| :--- | :--- |
| `GamePath` | Absolute path to `GenshinImpact.exe`. |
| `FPSTarget` | The desired framerate. |
| `UsePowerSave` | If true, drops FPS to `PowerSaveFPS` when the game is out of focus. |
| `PowerSaveFPS` | Framerate while the game is out of focus (default 10). |
| `MinimumRAMGB` | RAM in GB that Windows leaves with the game when it trims memory, so the game isn't compressed or moved to the pagefile while idle (default 10). Capped at a quarter of installed RAM; 0 turns it off. That RAM stays unavailable to other programs while the game is open. |
| `PopupWindow` | Enables "Borderless Windowed" mode. |
| `Fullscreen` | Sets the game to Fullscreen mode if true. |
| `UseCustomRes` | If true, applies `CustomResX` and `CustomResY` on launch. |
| `CustomResX/Y` | Width and Height for custom resolution. |
| `PopupPosX/Y` | The top-left corner coordinates for the window (used with `PopupWindow`). |
| `MonitorNum` | The index of the monitor to launch on. |
| `AdditionalCommandLine` | Extra Unity launch arguments. |
| `Logging` | If true, records events and edits to `%LOCALAPPDATA%\coding_bench\fpsunlocker\build\fps_unlocker.log`. |

---

### Usage
1. Close the game completely.
2. Run the script directly using Python:
   ```bash
   python fps_unlocker.py
   ```
3. **Self-Bootstrapping**: The script will automatically:
   - Request **Administrator privileges** (required for memory access).
   - Create a **virtual environment** (`%LOCALAPPDATA%\coding_bench\fpsunlocker\venv`) if it doesn't exist.
   - Install required dependencies (`pymem`) silently.
   - Launch the game and run the unlocker service invisibly in the background.
4. The service exits automatically when the game is closed.

### Game updates

Before each launch, the script finds the frame rate limit in the game's file by two independent routes and compares them. If they disagree or find nothing, the game starts without the FPS unlock, and a Windows notification and the log say so.

To check an installed game version without starting it:

```bash
python game_scan.py
```

It only reads the game's file and needs no administrator rights. It exits with 0 when both routes agree, 1 when only one still works, and 2 when the version is not supported. [docs/frame-rate-limit.md](docs/frame-rate-limit.md) explains the routes and how to repair them.

### Start menu shortcut without a UAC prompt

```powershell
pwsh -File tools\install_shortcut.ps1
```

This creates the venv, a scheduled task named `Genshin FPS Unlocker` that runs the script with administrator rights, and a **Genshin Impact (FPS unlock)** shortcut in the Start menu that starts the task. Windows asks for administrator permission once, to create the task. `-Remove` deletes the task and the shortcut.

Any program running under the same account can start the task or edit the script it runs, and so gain administrator rights without a prompt. Where the script's folder is synced, so can anything that can change it on another device.
