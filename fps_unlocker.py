import sys
import os
import subprocess
import ctypes
import csv
import time
import json
import traceback
import signal
import struct
import threading
from datetime import datetime
from pathlib import Path

import game_scan
import notify
from environment import ensure_venv
from paths import BUILD_DIR, CONFIG_PATH

def ensure_bootstrap():
    """Relaunches the script elevated to Administrator, then inside its own virtual environment."""
    if os.name == 'nt':
        try:
            if not ctypes.windll.shell32.IsUserAnAdmin():
                # sys.executable keeps the current interpreter, global or venv.
                ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, f'"{Path(__file__).resolve()}"', None, 1)
                sys.exit(0)
        except Exception as e:
            print(f"Failed to elevate: {e}")
            sys.exit(1)

    if sys.prefix != sys.base_prefix:
        return

    venv_python = ensure_venv()

    # Popen, not os.execv: on Windows execv splits arguments at their spaces.
    subprocess.Popen([str(venv_python), str(Path(__file__).resolve())] + sys.argv[1:])
    sys.exit(0)

if __name__ == "__main__":
    ensure_bootstrap()

# Imported after bootstrap, which installs it.
import pymem
import pymem.process

# Windows API constants
SW_HIDE = 0
HWND_TOP = 0
SWP_NOSIZE = 0x0001
SWP_NOZORDER = 0x0004
SWP_SHOWWINDOW = 0x0040
MONITOR_DEFAULTTONEAREST = 2
STILL_ACTIVE = 259
ERROR_ALREADY_EXISTS = 183
QUOTA_LIMITS_HARDWS_MIN_ENABLE = 0x1
QUOTA_LIMITS_HARDWS_MIN_DISABLE = 0x2
QUOTA_LIMITS_HARDWS_MAX_DISABLE = 0x8

GB = 1 << 30
# The limits Windows gives a new process.
DEFAULT_WORKING_SET = (204800, 1413120)

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateMutexW.restype = ctypes.c_void_p
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
kernel32.SetProcessWorkingSetSizeEx.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t, ctypes.c_ulong]
kernel32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
kernel32.GetProcessWorkingSetSizeEx.argtypes = [
    ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_ulong)]

class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_ulong), ("rcMonitor", RECT), ("rcWork", RECT), ("dwFlags", ctypes.c_ulong)]

WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

DEFAULT_CONFIG = {
    "GamePath": "C:\\Program Files\\HoYoPlay\\games\\Genshin Impact game\\GenshinImpact.exe",
    "PopupWindow": True,
    "Fullscreen": False,
    "UseCustomRes": True,
    "UsePowerSave": True,
    "FPSTarget": 120,
    "PowerSaveFPS": 10,
    "MinimumRAMGB": 0,
    "CustomResX": 1920,
    "CustomResY": 1042,
    "PopupPosX": 0,
    "PopupPosY": 0,
    "MonitorNum": 1,
    "AdditionalCommandLine": "",
    "Logging": True
}
# Settings read again on every pass of the service loop, so an edit applies at once.
LIVE_KEYS = ("FPSTarget", "UsePowerSave", "PowerSaveFPS", "MinimumRAMGB")
SERVICE_INTERVAL = 0.062
STARTUP_MUTEX = "Local\\GenshinFPSUnlockerStartup"
# Seconds the game has to show its window before another copy may treat it as hung.
STARTUP_TIMEOUT = 120

log_file = None

def setup_logging(config):
    global log_file
    if config.get("Logging", True):
        BUILD_DIR.mkdir(parents=True, exist_ok=True)
        log_file = open(BUILD_DIR / "fps_unlocker.log", "w", buffering=1, encoding="utf-8", newline="\n")
        sys.stdout = log_file
        sys.stderr = log_file

def log(message):
    if log_file:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        print(f"{timestamp} {message}")

def config_mtime():
    try:
        return CONFIG_PATH.stat().st_mtime_ns
    except OSError:
        return None

def load_config(previous=None):
    """The config file merged over the defaults. A missing file is created
    with the defaults; an unreadable one keeps `previous`, so a half-saved
    edit never resets live settings."""
    if not CONFIG_PATH.exists():
        try:
            CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
            with open(CONFIG_PATH, "w", encoding="utf-8", newline="\n") as f:
                json.dump(DEFAULT_CONFIG, f, indent=2)
        except OSError:
            pass
        return dict(DEFAULT_CONFIG)
    fallback = previous if previous is not None else DEFAULT_CONFIG
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            config = {**DEFAULT_CONFIG, **json.load(f)}
    except (OSError, ValueError) as e:
        log(f"Could not read {CONFIG_PATH.name}: {e}")
        return dict(fallback)
    for key in ("FPSTarget", "PowerSaveFPS"):
        value = config[key]
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            log(f"Ignoring {key}: {value!r} is not a positive whole number.")
            config[key] = fallback[key]
    value = config["MinimumRAMGB"]
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value < float("inf"):
        log(f"Ignoring MinimumRAMGB: {value!r} is not zero or a positive number.")
        config["MinimumRAMGB"] = fallback["MinimumRAMGB"]
    return config

def reload_config(config):
    """Reads the config again and logs what changed."""
    updated = load_config(config)
    for key in sorted(set(config) | set(updated)):
        if config.get(key) != updated.get(key):
            note = "" if key in LIVE_KEYS else " (applies on next launch)"
            log(f"Config {key}: {config.get(key)!r} -> {updated.get(key)!r}{note}")
    return updated

def fps_target(config, pid):
    if config["UsePowerSave"] and get_window_thread_process_id(get_foreground_window()) != pid:
        return config["PowerSaveFPS"]
    return config["FPSTarget"]

def is_running(handle):
    code = ctypes.c_ulong()
    return bool(kernel32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == STILL_ACTIVE

def installed_ram():
    kilobytes = ctypes.c_ulonglong()
    if not kernel32.GetPhysicallyInstalledSystemMemory(ctypes.byref(kilobytes)):
        raise ctypes.WinError(ctypes.get_last_error())
    return kilobytes.value * 1024

def minimum_ram(handle):
    """The hard minimum working set of the process in bytes, or 0 without one."""
    low, high, flags = ctypes.c_size_t(), ctypes.c_size_t(), ctypes.c_ulong()
    if not kernel32.GetProcessWorkingSetSizeEx(handle, ctypes.byref(low), ctypes.byref(high), ctypes.byref(flags)):
        raise ctypes.WinError(ctypes.get_last_error())
    return low.value if flags.value & QUOTA_LIMITS_HARDWS_MIN_ENABLE else 0

def set_minimum_ram(handle, gigabytes):
    """Sets how much of the process Windows keeps in RAM when it trims memory.
    0 restores the Windows default. A refusal is logged and leaves the game running."""
    try:
        size = int(min(gigabytes * GB, installed_ram() // 4))
        if size:
            low, high = size, size * 2
            flags = QUOTA_LIMITS_HARDWS_MIN_ENABLE | QUOTA_LIMITS_HARDWS_MAX_DISABLE
        else:
            low, high = DEFAULT_WORKING_SET
            flags = QUOTA_LIMITS_HARDWS_MIN_DISABLE | QUOTA_LIMITS_HARDWS_MAX_DISABLE
        if not kernel32.SetProcessWorkingSetSizeEx(handle, low, high, flags):
            raise ctypes.WinError(ctypes.get_last_error())
        capped = f" (capped from {gigabytes:g} GB, a quarter of installed RAM)" if size < int(gigabytes * GB) else ""
        log(f"Minimum RAM set to {minimum_ram(handle) / GB:.1f} GB{capped}.")
    except OSError as e:
        log(f"Could not set minimum RAM: {e}")

def log_minimum_ram(handle):
    try:
        log(f"Minimum RAM in effect: {minimum_ram(handle) / GB:.1f} GB.")
    except OSError as e:
        log(f"Could not read minimum RAM: {e}")

def get_foreground_window():
    return ctypes.windll.user32.GetForegroundWindow()

def get_window_thread_process_id(hwnd):
    pid = ctypes.c_ulong()
    ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value

def snap_window_to_monitor_top_left(pid, config):
    """Finds the game window and moves it to the specified position on its monitor."""
    if config["Fullscreen"] or not config["PopupWindow"]:
        return

    snapped = [False]
    def enum_handler(hwnd, lParam):
        if ctypes.windll.user32.IsWindowVisible(hwnd):
            window_pid = ctypes.c_ulong()
            ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(window_pid))
            if window_pid.value == pid:
                hMonitor = ctypes.windll.user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
                mi = MONITORINFO()
                mi.cbSize = ctypes.sizeof(MONITORINFO)
                if ctypes.windll.user32.GetMonitorInfoW(hMonitor, ctypes.byref(mi)):
                    x = mi.rcMonitor.left + config.get("PopupPosX", 0)
                    y = mi.rcMonitor.top + config.get("PopupPosY", 0)
                    ctypes.windll.user32.SetWindowPos(hwnd, HWND_TOP, x, y, 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_SHOWWINDOW)
                    log(f"Snapped window to: ({x}, {y})")
                    snapped[0] = True
                return False
        return True

    proc_handler = WNDENUMPROC(enum_handler)
    for _ in range(60):
        ctypes.windll.user32.EnumWindows(proc_handler, 0)
        if snapped[0]: break
        time.sleep(0.5)

def kill_process(pid):
    """Forcefully terminates a process and verifies its closure."""
    try:
        log(f"Terminating process {pid}...")

        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            PROCESS_TERMINATE = 0x0001
            handle = ctypes.windll.kernel32.OpenProcess(PROCESS_TERMINATE, False, pid)
            if handle:
                ctypes.windll.kernel32.TerminateProcess(handle, 1)
                ctypes.windll.kernel32.CloseHandle(handle)

        for _ in range(40):
            time.sleep(0.1)
            try:
                os.kill(pid, 0)
            except OSError:
                log(f"Process {pid} confirmed dead.")
                return True

        log(f"Process {pid} failed to terminate after timeout.")
        return False
    except Exception as e:
        log(f"Error during termination of process {pid}: {e}")
        return False

def has_real_window(pid):
    """Whether the process has a visible window with a title."""
    found = [False]

    def enum_handler(hwnd, lParam):
        if ctypes.windll.user32.IsWindowVisible(hwnd):
            window_pid = ctypes.c_ulong()
            ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(window_pid))
            if window_pid.value == pid:
                length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    found[0] = True
                    return False
        return True

    ctypes.windll.user32.EnumWindows(WNDENUMPROC(enum_handler), 0)
    return found[0]

def find_process_with_status():
    """Locates the game process and evaluates its responsiveness and visibility."""
    for name in ["GenshinImpact.exe", "YuanShen.exe"]:
        try:
            output = subprocess.check_output(
                ["tasklist", "/FI", f"IMAGENAME eq {name}", "/V", "/FO", "CSV", "/NH"],
                stderr=subprocess.STDOUT,
                # tasklist writes in the console's code page, which PYTHONUTF8 would otherwise override.
                encoding="oem",
                errors="replace"
            ).strip()
        except (OSError, subprocess.CalledProcessError):
            continue

        # The memory column holds commas of its own ("1,234,567 K"), so the
        # quoted fields need a real CSV parse.
        for parts in csv.reader(output.splitlines()):
            if len(parts) >= 6 and parts[1].isdigit():
                pid = int(parts[1])
                is_responding = "not responding" not in parts[5].lower()
                return pid, name, is_responding, has_real_window(pid)
    return None, None, False, False

def claim_startup():
    """A handle marking this copy as the one starting the game, or None while another copy holds it."""
    handle = kernel32.CreateMutexW(None, False, STARTUP_MUTEX)
    if handle and ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        kernel32.CloseHandle(handle)
        return None
    return handle

def hold_startup(handle, game):
    """Releases the startup claim once the game shows its window, exits or runs out of time."""
    deadline = time.monotonic() + STARTUP_TIMEOUT
    while game.poll() is None and not has_real_window(game.pid) and time.monotonic() < deadline:
        time.sleep(0.5)
    kernel32.CloseHandle(handle)

def report_unlock_off(reason):
    """Tells the user that the game keeps its own FPS limit, since the log is easy to miss."""
    log(f"FPS unlock is off: {reason}")
    if not notify.warn("Genshin FPS unlock is off", f"{reason} The game runs at its normal FPS limit."):
        log("Could not show the notification.")

def locate_limit(game_path):
    """The scan of the game file, or None when it holds no usable frame rate limit."""
    try:
        result = game_scan.scan_file(game_path)
    except (OSError, ValueError, struct.error) as e:
        log(f"Could not scan the game file: {e}")
        return None
    log(f"Frame rate limit in game version {game_scan.game_version(game_path)}: {game_scan.summary(result)}")
    if result.address is None:
        log("Run game_scan.py for details.")
        return None
    return result

def loaded_as_scanned(pm, module_base, result):
    """Whether the running game has the scanned file's setter at the expected place."""
    if result.setter is None:
        return False
    code = pm.read_bytes(module_base + result.setter, 7)
    match = game_scan.SETTER.match(code)
    return bool(match) and game_scan.operand(result.setter + 2, match[1]) == result.address

def unlock_fps():
    startup = claim_startup()
    if not startup:
        return
    config = load_config()
    pid, name, is_responding, has_window = find_process_with_status()
    # Returns before the log opens, which keeps the log of the copy serving this game.
    if pid and is_responding and has_window:
        return

    setup_logging(config)
    # Read again so that problems with the file reach the log.
    load_config(config)
    ctypes.windll.user32.ShowWindow(ctypes.windll.kernel32.GetConsoleWindow(), SW_HIDE)

    pm = None
    module_base = None
    log("--- STARTING BACKGROUND SERVICE ---")

    if pid:
        reason = "not responding" if not is_responding else "no visible window"
        log(f"Detected hanging process ({name}, PID {pid}, {reason}).")
        if not kill_process(pid):
            log(f"Fatal: Unable to clear hanging process {pid}. Aborting.")
            return

    game_path = config["GamePath"]
    if not os.path.exists(game_path):
        log(f"Error: Game not found at {game_path}")
        notify.warn("Genshin Impact did not start", f"Game not found. Set GamePath in {CONFIG_PATH}")
        return

    limit = locate_limit(game_path)

    # Unity command line arguments
    cmd = [
        game_path,
        "-screen-fullscreen", "1" if config["Fullscreen"] else "0"
    ]

    if config["UseCustomRes"]:
        cmd.extend([
            "-screen-width", str(config["CustomResX"]),
            "-screen-height", str(config["CustomResY"])
        ])

    if config["PopupWindow"]: cmd.append("-popupwindow")
    if config["MonitorNum"]: cmd.extend(["-monitor", str(config["MonitorNum"])])
    if config["AdditionalCommandLine"]: cmd.extend(config["AdditionalCommandLine"].split())

    log(f"Launching game: {' '.join(cmd)}")
    proc = subprocess.Popen(cmd, cwd=os.path.dirname(game_path))
    pid = proc.pid
    # A thread of its own, so the claim also lasts when the unlock is off.
    threading.Thread(target=hold_startup, args=(startup, proc)).start()

    # Retries with no pause: memory access has to be won before the
    # anti-cheat driver locks the process.
    log(f"Attaching to PID {pid}...")
    start_time = time.time()
    while module_base is None:
        try:
            pm = pymem.Pymem(pid)
            base_val = pm.process_base
            module_base = base_val.lpBaseOfDll if hasattr(base_val, 'lpBaseOfDll') else int(base_val)
            pm.read_bytes(module_base, 1)
            log(f"Attachment successful in {int((time.time() - start_time) * 1000)}ms!")
            break
        except Exception:
            pm = None
            module_base = None
            if time.time() - start_time > 60:
                report_unlock_off("Could not get access to the game.")
                return

    applied_minimum_ram = config["MinimumRAMGB"]
    if applied_minimum_ram:
        set_minimum_ram(pm.process_handle, applied_minimum_ram)

    if limit is None:
        report_unlock_off("This game version is not supported yet.")
        return
    try:
        matches = loaded_as_scanned(pm, module_base, limit)
    except Exception as e:
        log(f"Error: Could not read the game's code: {e}")
        report_unlock_off("Could not read the game's memory.")
        return
    if not matches:
        report_unlock_off("The running game does not match its file.")
        return
    fps_address = module_base + limit.address
    log(f"Resolved FPS Address: {hex(fps_address)}")

    if config["PopupWindow"]:
        log("Waiting for window to snap...")
        snap_window_to_monitor_top_left(pid, config)

    last_applied_target = None
    last_mtime = config_mtime()
    log("FPS Unlock Active.")
    log_minimum_ram(pm.process_handle)

    while True:
        mtime = config_mtime()
        if mtime != last_mtime:
            last_mtime = mtime
            config = reload_config(config)
            if config["MinimumRAMGB"] != applied_minimum_ram:
                applied_minimum_ram = config["MinimumRAMGB"]
                set_minimum_ram(pm.process_handle, applied_minimum_ram)

        target = fps_target(config, pid)
        # Written on every pass; a failed write ends the service.
        try:
            pm.write_int(fps_address, target)
        except Exception as e:
            if is_running(pm.process_handle):
                log(f"Could not write the FPS target while the game is running: {e}")
                report_unlock_off("Could not change the FPS limit.")
            else:
                log("Game closed.")
            break
        if target != last_applied_target:
            log(f"Applied {target} FPS target.")
            last_applied_target = target

        time.sleep(SERVICE_INTERVAL)

    log("Service stopping.")
    if log_file: log_file.close()
    sys.exit(0)

if __name__ == "__main__":
    try:
        unlock_fps()
    except Exception:
        if log_file:
            log(traceback.format_exc())
            log_file.close()
