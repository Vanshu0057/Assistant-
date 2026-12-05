"""Windows Laptop Access & Automation Engine for Chehak."""

from __future__ import annotations

import ctypes
import datetime as dt
import os
import re
import subprocess
import threading
import urllib.parse
import webbrowser
import winsound
from pathlib import Path
from typing import Callable

import psutil
import requests
from PIL import ImageGrab

from .config import ChehakConfig, NOTES_FILE, SCREENSHOTS_DIR

# Virtual Key Codes for Windows Media & Volume Keys
VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3
KEYEVENTF_KEYUP = 0x0002

# Protected Windows system processes that must never be killed by voice
PROTECTED_PROCESSES = {
    "system",
    "system idle process",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "services.exe",
    "lsass.exe",
    "svchost.exe",
    "winlogon.exe",
    "dwm.exe",
    "explorer.exe",
    "python.exe",
}

BUILTIN_APP_ALIASES: dict[str, str] = {
    "chrome": "chrome",
    "google chrome": "chrome",
    "edge": "msedge",
    "microsoft edge": "msedge",
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "paint": "mspaint.exe",
    "ms paint": "mspaint.exe",
    "explorer": "explorer.exe",
    "file explorer": "explorer.exe",
    "this pc": "explorer.exe",
    "my computer": "explorer.exe",
    "cmd": "cmd.exe",
    "command prompt": "cmd.exe",
    "powershell": "powershell.exe",
    "terminal": "wt.exe",
    "windows terminal": "wt.exe",
    "task manager": "taskmgr.exe",
    "control panel": "control.exe",
    "settings": "ms-settings:",
    "windows settings": "ms-settings:",
    "wifi settings": "ms-settings:network-wifi",
    "wi-fi settings": "ms-settings:network-wifi",
    "bluetooth settings": "ms-settings:bluetooth",
    "display settings": "ms-settings:display",
    "sound settings": "ms-settings:sound",
    "camera": "microsoft.windows.camera:",
    "clock": "ms-clock:",
    "store": "ms-windows-store:",
    "microsoft store": "ms-windows-store:",
    "vscode": "code",
    "vs code": "code",
    "visual studio code": "code",
    "word": "winword",
    "excel": "excel",
    "powerpoint": "powerpnt",
    "spotify": "spotify",
    "discord": "discord",
    "whatsapp": "whatsapp:",
    "vlc": "vlc",
    "snipping tool": "snippingtool.exe",
}

BUILTIN_WEBSITES: dict[str, str] = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "gmail": "https://mail.google.com",
    "github": "https://github.com",
    "chatgpt": "https://chatgpt.com",
    "gemini": "https://gemini.google.com",
    "whatsapp web": "https://web.whatsapp.com",
    "maps": "https://maps.google.com",
    "google maps": "https://maps.google.com",
    "drive": "https://drive.google.com",
    "google drive": "https://drive.google.com",
    "stackoverflow": "https://stackoverflow.com",
    "stack overflow": "https://stackoverflow.com",
    "wikipedia": "https://www.wikipedia.org",
    "netflix": "https://www.netflix.com",
    "amazon": "https://www.amazon.in",
    "flipkart": "https://www.flipkart.com",
    "linkedin": "https://www.linkedin.com",
    "instagram": "https://www.instagram.com",
    "x": "https://x.com",
    "twitter": "https://x.com",
}

USER_FOLDERS: dict[str, Path] = {
    "desktop": Path.home() / "Desktop",
    "downloads": Path.home() / "Downloads",
    "download": Path.home() / "Downloads",
    "documents": Path.home() / "Documents",
    "document": Path.home() / "Documents",
    "pictures": Path.home() / "Pictures",
    "photos": Path.home() / "Pictures",
    "screenshots": SCREENSHOTS_DIR,
    "music": Path.home() / "Music",
    "videos": Path.home() / "Videos",
    "home": Path.home(),
}


def _press_vk(vk_code: int, times: int = 1) -> None:
    user32 = ctypes.windll.user32
    for _ in range(times):
        user32.keybd_event(vk_code, 0, 0, 0)
        user32.keybd_event(vk_code, 0, KEYEVENTF_KEYUP, 0)


class LaptopController:
    """Executes local Windows laptop commands safely and reliably."""

    def __init__(
        self,
        config: ChehakConfig,
        notify_callback: Callable[[str], None] | None = None,
    ) -> None:
        self.config = config
        self.notify_callback = notify_callback
        self._start_menu_cache: dict[str, Path] | None = None
        self._timers: list[threading.Timer] = []

    def _build_start_menu_cache(self) -> dict[str, Path]:
        if self._start_menu_cache is not None:
            return self._start_menu_cache
        cache: dict[str, Path] = {}
        roots = [
            Path(os.environ.get("ProgramData", r"C:\ProgramData"))
            / "Microsoft"
            / "Windows"
            / "Start Menu"
            / "Programs",
            Path(os.environ.get("APPDATA", ""))
            / "Microsoft"
            / "Windows"
            / "Start Menu"
            / "Programs",
        ]
        for root in roots:
            if not root.exists():
                continue
            for lnk in root.rglob("*.lnk"):
                key = lnk.stem.lower().strip()
                if key and key not in cache and "uninstall" not in key:
                    cache[key] = lnk
        self._start_menu_cache = cache
        return cache

    # ------------------------------------------------------------------
    # Apps & Websites
    # ------------------------------------------------------------------
    def open_app(self, app_name: str) -> str:
        target = app_name.strip().lower()
        aliases = {**BUILTIN_APP_ALIASES, **self.config.custom_apps}

        # Check user folders first if user says "open downloads"
        if target in USER_FOLDERS:
            folder = USER_FOLDERS[target]
            folder.mkdir(parents=True, exist_ok=True)
            os.startfile(str(folder))
            return f"Opening {folder.name} folder."

        # Check websites if user says "open youtube"
        websites = {**BUILTIN_WEBSITES, **self.config.custom_websites}
        if target in websites:
            webbrowser.open(websites[target])
            return f"Opening {target}."

        # Check direct alias
        cmd = aliases.get(target)
        if cmd:
            try:
                if ":" in cmd and not cmd.lower().startswith(("c:", "d:", "e:")):
                    os.startfile(cmd)
                else:
                    subprocess.Popen(
                        f'start "" "{cmd}"',
                        shell=True,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                return f"Opening {app_name}."
            except Exception as exc:
                return f"Could not open {app_name}: {exc}"

        # Search Windows Start Menu shortcuts (.lnk)
        shortcuts = self._build_start_menu_cache()
        if target in shortcuts:
            os.startfile(str(shortcuts[target]))
            return f"Opening {shortcuts[target].stem}."

        for name, path in shortcuts.items():
            if target in name:
                os.startfile(str(path))
                return f"Opening {path.stem}."

        # Check if it looks like a URL or domain
        if re.match(r"^[\w.-]+\.(com|in|org|net|io|dev|edu|gov)$", target):
            webbrowser.open(f"https://{target}")
            return f"Opening {target}."

        # Final fallback: Windows shell start
        try:
            subprocess.Popen(
                f'start "" "{app_name}"',
                shell=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return f"Trying to open {app_name}."
        except Exception as exc:
            return f"I couldn't find or open {app_name}. ({exc})"

    def close_app(self, app_name: str) -> str:
        target = app_name.strip().lower()
        exe_map = {
            "chrome": "chrome.exe",
            "google chrome": "chrome.exe",
            "edge": "msedge.exe",
            "microsoft edge": "msedge.exe",
            "notepad": "notepad.exe",
            "calculator": "CalculatorApp.exe",
            "calc": "calc.exe",
            "paint": "mspaint.exe",
            "vscode": "Code.exe",
            "vs code": "Code.exe",
            "word": "WINWORD.EXE",
            "excel": "EXCEL.EXE",
            "powerpoint": "POWERPNT.EXE",
            "spotify": "Spotify.exe",
            "discord": "Discord.exe",
            "vlc": "vlc.exe",
            "terminal": "WindowsTerminal.exe",
        }
        proc_query = exe_map.get(target, target).lower()
        if proc_query in PROTECTED_PROCESSES or f"{proc_query}.exe" in PROTECTED_PROCESSES:
            return f"For safety, I cannot close system process {app_name}."

        closed = 0
        for proc in psutil.process_iter(["name"]):
            try:
                pname = (proc.info.get("name") or "").lower()
                if not pname or pname in PROTECTED_PROCESSES:
                    continue
                if pname == proc_query or pname == f"{proc_query}.exe" or target in pname.replace(".exe", ""):
                    proc.terminate()
                    closed += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        if closed > 0:
            return f"Closed {app_name} ({closed} process{'es' if closed > 1 else ''})."
        return f"I didn't find {app_name} running."

    def open_url(self, url: str) -> str:
        clean = url.strip()
        if not clean.startswith(("http://", "https://")):
            clean = f"https://{clean}"
        webbrowser.open(clean)
        return f"Opening {clean}."

    def search_web(self, query: str, engine: str = "google") -> str:
        q = query.strip()
        if not q:
            return "Please tell me what to search for."
        encoded = urllib.parse.quote_plus(q)
        if engine == "youtube":
            webbrowser.open(f"https://www.youtube.com/results?search_query={encoded}")
            return f"Searching YouTube for {q}."
        webbrowser.open(f"https://www.google.com/search?q={encoded}")
        return f"Searching Google for {q}."

    def play_on_youtube(self, query: str) -> str:
        q = query.strip()
        if not q:
            webbrowser.open("https://www.youtube.com")
            return "Opening YouTube."
        # Try fetching first video ID from YouTube search page for direct play
        encoded = urllib.parse.quote_plus(q)
        search_url = f"https://www.youtube.com/results?search_query={encoded}"
        try:
            resp = requests.get(
                search_url,
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=4,
            )
            match = re.search(r'"videoId":"([a-zA-Z0-9_-]{11})"', resp.text)
            if match:
                vid = match.group(1)
                webbrowser.open(f"https://www.youtube.com/watch?v={vid}")
                return f"Playing {q} on YouTube."
        except Exception:
            pass
        webbrowser.open(search_url)
        return f"Showing YouTube results for {q}."

    def wikipedia_summary(self, topic: str) -> str:
        q = topic.strip()
        if not q:
            return "What topic should I look up?"
        try:
            slug = urllib.parse.quote(q.replace(" ", "_"))
            url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{slug}"
            resp = requests.get(
                url,
                headers={"User-Agent": "ChehakVoiceAssistant/1.0"},
                timeout=5,
            )
            if resp.status_code == 200:
                extract = resp.json().get("extract", "").strip()
                if extract:
                    sentences = re.split(r"(?<=[.!?])\s+", extract)
                    return " ".join(sentences[:2])
        except Exception:
            pass
        return self.search_web(q, engine="google")

    # ------------------------------------------------------------------
    # Volume & Media Control
    # ------------------------------------------------------------------
    def _get_endpoint_volume(self):
        import comtypes  # type: ignore
        from ctypes import POINTER, cast
        from comtypes import CLSCTX_ALL  # type: ignore
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume  # type: ignore

        comtypes.CoInitialize()
        devices = AudioUtilities.GetSpeakers()
        if hasattr(devices, "EndpointVolume"):
            return devices.EndpointVolume
        interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        return cast(interface, POINTER(IAudioEndpointVolume))

    def set_volume(self, level: int) -> str:
        clamped = max(0, min(100, level))
        try:
            volume = self._get_endpoint_volume()
            volume.SetMute(0, None)
            volume.SetMasterVolumeLevelScalar(clamped / 100.0, None)
            return f"Volume set to {clamped} percent."
        except Exception:
            return "Could not set exact volume level on this audio device."

    def change_volume(self, delta: int) -> str:
        try:
            volume = self._get_endpoint_volume()
            current = round(volume.GetMasterVolumeLevelScalar() * 100)
            target = max(0, min(100, current + delta))
            volume.SetMute(0, None)
            volume.SetMasterVolumeLevelScalar(target / 100.0, None)
            return f"Volume is now {target} percent."
        except Exception:
            steps = max(1, abs(delta) // 2)
            _press_vk(VK_VOLUME_UP if delta > 0 else VK_VOLUME_DOWN, times=steps)
            return "Volume increased." if delta > 0 else "Volume decreased."

    def set_mute(self, mute: bool) -> str:
        try:
            volume = self._get_endpoint_volume()
            volume.SetMute(1 if mute else 0, None)
            return "System muted." if mute else "System unmuted."
        except Exception:
            _press_vk(VK_VOLUME_MUTE, times=1)
            return "Toggled mute."

    def media_control(self, action: str) -> str:
        act = action.lower().strip()
        if act in {"play", "pause", "play_pause", "resume"}:
            _press_vk(VK_MEDIA_PLAY_PAUSE)
            return "Toggled media playback."
        if act in {"next", "skip"}:
            _press_vk(VK_MEDIA_NEXT_TRACK)
            return "Skipped to next track."
        if act in {"previous", "prev", "back"}:
            _press_vk(VK_MEDIA_PREV_TRACK)
            return "Playing previous track."
        return "Unknown media action."

    # ------------------------------------------------------------------
    # Brightness
    # ------------------------------------------------------------------
    def set_brightness(self, level: int) -> str:
        clamped = max(5, min(100, level))
        ps = (
            f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods)"
            f".WmiSetBrightness(1, {clamped})"
        )
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True,
            text=True,
            timeout=6,
        )
        if res.returncode == 0:
            return f"Screen brightness set to {clamped} percent."
        return "Brightness control is not supported on this display."

    def change_brightness(self, delta: int) -> str:
        ps = "(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightness).CurrentBrightness"
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True,
            text=True,
            timeout=6,
        )
        if res.returncode == 0 and res.stdout.strip().isdigit():
            current = int(res.stdout.strip())
            return self.set_brightness(current + delta)
        return "Could not read current screen brightness."

    # ------------------------------------------------------------------
    # System Status, Screenshots & Power
    # ------------------------------------------------------------------
    def get_system_status(self) -> str:
        cpu = psutil.cpu_percent(interval=0.4)
        mem = psutil.virtual_memory()
        disk = psutil.disk_usage("C:\\")
        parts = [
            f"CPU usage is {cpu:.0f} percent",
            f"RAM is {mem.percent:.0f} percent used",
            f"C drive has {disk.free / (1024 ** 3):.1f} GB free",
        ]
        batt = psutil.sensors_battery()
        if batt is not None:
            plug = "plugged in" if batt.power_plugged else "on battery"
            parts.append(f"battery is at {batt.percent:.0f} percent and {plug}")
        return ", ".join(parts) + "."

    def get_battery_status(self) -> str:
        batt = psutil.sensors_battery()
        if batt is None:
            return "No battery detected. You seem to be on AC desktop power."
        state = "charging" if batt.power_plugged else "discharging"
        return f"Battery is at {batt.percent:.0f} percent and currently {state}."

    def take_screenshot(self) -> str:
        SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = SCREENSHOTS_DIR / f"chehak_{stamp}.png"
        try:
            img = ImageGrab.grab()
            img.save(out_path)
            return f"Screenshot saved to Pictures inside Chehak_Screenshots as {out_path.name}."
        except Exception:
            pass
        try:
            img = ImageGrab.grab(all_screens=True)
            img.save(out_path)
            return f"Screenshot saved to Pictures inside Chehak_Screenshots as {out_path.name}."
        except Exception:
            pass
        # PowerShell .NET CopyFromScreen fallback
        ps = (
            "Add-Type -AssemblyName System.Windows.Forms,System.Drawing; "
            "$b = [System.Windows.Forms.SystemInformation]::VirtualScreen; "
            "$bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height; "
            "$g = [System.Drawing.Graphics]::FromImage($bmp); "
            "$g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size); "
            f"$bmp.Save('{str(out_path).replace(chr(39), chr(39)*2)}', [System.Drawing.Imaging.ImageFormat]::Png); "
            "$g.Dispose(); $bmp.Dispose()"
        )
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=8)
        if res.returncode == 0 and out_path.exists():
            return f"Screenshot saved to Pictures inside Chehak_Screenshots as {out_path.name}."
        return "Screen grab failed in background session. Launch Chehak via start_chehak.bat on your desktop for screenshot capture."

    def lock_screen(self) -> str:
        ctypes.windll.user32.LockWorkStation()
        return "Locking your laptop now."

    def sleep_laptop(self) -> str:
        subprocess.Popen(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])
        return "Putting your laptop to sleep."

    def shutdown_laptop(self, restart: bool = False) -> str:
        flag = "/r" if restart else "/s"
        subprocess.Popen(["shutdown", flag, "/t", "5"])
        return "Restarting your laptop in 5 seconds." if restart else "Shutting down your laptop in 5 seconds."

    # ------------------------------------------------------------------
    # Window & Keyboard Automation
    # ------------------------------------------------------------------
    def window_action(self, action: str) -> str:
        import pyautogui  # type: ignore

        pyautogui.FAILSAFE = True
        act = action.lower().strip()
        if act in {"minimize all", "show desktop", "desktop"}:
            pyautogui.hotkey("win", "d")
            return "Showing desktop."
        if act in {"switch window", "next window", "alt tab"}:
            pyautogui.hotkey("alt", "tab")
            return "Switched window."
        if act in {"close window", "close this"}:
            pyautogui.hotkey("alt", "f4")
            return "Closed the active window."
        if act in {"maximize", "maximize window"}:
            pyautogui.hotkey("win", "up")
            return "Maximized window."
        if act in {"minimize", "minimize window"}:
            pyautogui.hotkey("win", "down")
            return "Minimized window."
        if act == "copy":
            pyautogui.hotkey("ctrl", "c")
            return "Copied."
        if act == "paste":
            pyautogui.hotkey("ctrl", "v")
            return "Pasted."
        if act == "undo":
            pyautogui.hotkey("ctrl", "z")
            return "Undone."
        if act == "save":
            pyautogui.hotkey("ctrl", "s")
            return "Saved."
        if act == "select all":
            pyautogui.hotkey("ctrl", "a")
            return "Selected all."
        if act == "scroll down":
            pyautogui.scroll(-500)
            return "Scrolled down."
        if act == "scroll up":
            pyautogui.scroll(500)
            return "Scrolled up."
        return "Window action completed."

    def type_text(self, text: str) -> str:
        import pyautogui  # type: ignore

        if not text:
            return "What should I type?"
        pyautogui.write(text, interval=0.02)
        return f"Typed: {text}"

    # ------------------------------------------------------------------
    # Files, Notes & Timers
    # ------------------------------------------------------------------
    def find_files(self, query: str) -> str:
        q = query.strip().lower()
        if not q:
            return "Tell me the file name to search."
        search_roots = [
            Path.home() / "Desktop",
            Path.home() / "Downloads",
            Path.home() / "Documents",
        ]
        matches: list[Path] = []
        for root in search_roots:
            if not root.exists():
                continue
            for item in root.rglob("*"):
                if q in item.name.lower():
                    matches.append(item)
                    if len(matches) >= 5:
                        break
            if len(matches) >= 5:
                break

        if not matches:
            return f"I couldn't find any file matching {query} in Desktop, Downloads, or Documents."
        if len(matches) == 1:
            os.startfile(str(matches[0].parent))
            return f"Found {matches[0].name} in {matches[0].parent.name}. Opening its folder."
        names = ", ".join(m.name for m in matches[:3])
        os.startfile(str(matches[0].parent))
        return f"Found {len(matches)} files including {names}. Opening {matches[0].parent.name}."

    def add_note(self, text: str) -> str:
        clean = text.strip()
        if not clean:
            return "Please tell me what to write in the note."
        NOTES_FILE.parent.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
        with NOTES_FILE.open("a", encoding="utf-8") as f:
            f.write(f"[{stamp}] {clean}\n")
        return f"Noted: {clean}"

    def read_notes(self) -> str:
        if not NOTES_FILE.exists():
            return "You don't have any saved notes yet."
        lines = [ln.strip() for ln in NOTES_FILE.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if not lines:
            return "Your notes file is empty."
        recent = lines[-5:]
        return f"Here are your latest notes: {' | '.join(recent)}"

    def clear_notes(self) -> str:
        if NOTES_FILE.exists():
            NOTES_FILE.write_text("", encoding="utf-8")
        return "All notes cleared."

    def start_timer(self, seconds: int, label: str = "Timer") -> str:
        if seconds <= 0:
            return "Please specify a valid duration for the timer."

        def _on_done():
            for _ in range(3):
                try:
                    winsound.Beep(1000, 350)
                except Exception:
                    break
            msg = f"Time's up! Your {label} timer has finished."
            if self.notify_callback:
                self.notify_callback(msg)

        t = threading.Timer(seconds, _on_done)
        t.daemon = True
        t.start()
        self._timers.append(t)

        if seconds >= 60:
            mins = seconds // 60
            rem = seconds % 60
            dur_str = f"{mins} minute{'s' if mins != 1 else ''}" + (f" and {rem} seconds" if rem else "")
        else:
            dur_str = f"{seconds} seconds"
        return f"Timer set for {dur_str}."

    # ------------------------------------------------------------------
    # Safe Shell Execution
    # ------------------------------------------------------------------
    def run_shell_command(self, cmd: str) -> str:
        clean = cmd.strip()
        if not clean:
            return "Please provide a command to run."
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", cmd],
            capture_output=True,
            text=True,
            timeout=15,
        )
        out = (res.stdout or res.stderr or "").strip()
        if not out:
            return "Command executed." if res.returncode == 0 else f"Command exited with code {res.returncode}."
        snippet = out[:240].replace("\r", " ").replace("\n", " ")
        return f"Output: {snippet}"
