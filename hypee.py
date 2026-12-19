import argparse
import asyncio
import ctypes
import datetime
import io
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from collections import deque
from pathlib import Path

import av
import edge_tts
import mss
import numpy as np
import psutil
import pyperclip
import sounddevice as sd
from faster_whisper import WhisperModel
from google import genai
from google.genai import types
from PIL import Image
from pynput import keyboard
from PySide6.QtCore import QObject, QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QFontMetrics,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

SAMPLE_RATE = 16000
BLOCK_DURATION = 0.1
BLOCK_SIZE = int(SAMPLE_RATE * BLOCK_DURATION)
APP_NAME = "Hypee"

_INSTANCE_MUTEX = None
_PYAUTOGUI = None

# Pure Monochrome Black & White Frosted Glass Palette
GLASS_WINDOW_GRAD = (
    "qlineargradient(x1:0, y1:0, x2:0, y2:1, "
    "stop:0 rgba(28, 28, 28, 224), stop:1 rgba(8, 8, 8, 242))"
)
GLASS_HUD_GRAD = (
    "qlineargradient(x1:0, y1:0, x2:0, y2:1, "
    "stop:0 rgba(30, 30, 30, 212), stop:1 rgba(10, 10, 10, 236))"
)
GLASS_CARD = "rgba(255, 255, 255, 0.055)"
GLASS_INPUT = "rgba(0, 0, 0, 0.56)"
GLASS_HOVER_CSS = "rgba(255, 255, 255, 0.12)"
GLASS_HOVER_QCOLOR = QColor(255, 255, 255, 28)
GLASS_KNOB_FILL = QColor(18, 18, 18, 240)
GLASS_POPUP_BG = "#121212"

BORDER_GLASS = "rgba(255, 255, 255, 0.16)"
BORDER_SPECULAR = "rgba(255, 255, 255, 0.30)"
BORDER_CARD = "rgba(255, 255, 255, 0.11)"
BORDER_DIVIDER = "rgba(255, 255, 255, 0.08)"

TEXT_PRIMARY = "#FFFFFF"
TEXT_MUTED = "#9E9E9E"
ACCENT = "#FFFFFF"
ACCENT_HOVER = "#E6E6E6"
ACCENT_PRESSED = "#CCCCCC"
ERROR_RED = "#FF5A5A"

BEBAS_TTF_URL = (
    "https://raw.githubusercontent.com/google/fonts/main/ofl/bebasneue/BebasNeue-Regular.ttf"
)
BEBAS_FALLBACKS = ("Bebas Neue", "Bahnschrift Condensed", "Impact", "Arial Narrow", "Segoe UI")

LISTEN_MODES: dict[str, str] = {
    "hands_free": "Hands-Free (Always Listening)",
    "push_to_talk": "Push-to-Talk (Hold Key)",
}
LABEL_TO_LISTEN_MODE = {v: k for k, v in LISTEN_MODES.items()}

MIC_SENSITIVITIES: dict[str, tuple[str, float]] = {
    "high": ("High (Quiet / Soft Mic)", 0.006),
    "medium": ("Medium (Balanced)", 0.012),
    "low": ("Low (Noisy Room)", 0.025),
}
LABEL_TO_SENSITIVITY = {label: key for key, (label, _) in MIC_SENSITIVITIES.items()}

PTT_KEYS: dict[str, tuple[str, keyboard.Key]] = {
    "ctrl_r": ("Right Ctrl", keyboard.Key.ctrl_r),
    "alt_r": ("Right Alt", keyboard.Key.alt_r),
    "f8": ("F8", keyboard.Key.f8),
    "f9": ("F9", keyboard.Key.f9),
    "f10": ("F10", keyboard.Key.f10),
}
LABEL_TO_PTT = {label: key_id for key_id, (label, _) in PTT_KEYS.items()}

TTS_VOICES: dict[str, str] = {
    "en-US-AndrewNeural": "Andrew (US Male)",
    "en-US-AriaNeural": "Aria (US Female)",
    "en-GB-RyanNeural": "Ryan (UK Male)",
    "en-IN-PrabhatNeural": "Prabhat (IN Male)",
    "en-IN-NeerjaNeural": "Neerja (IN Female)",
}
LABEL_TO_TTS_VOICE = {label: voice_id for voice_id, label in TTS_VOICES.items()}

GEMINI_MODELS = (
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-4-hydrogen",
)
WHISPER_MODELS = ("base.en", "tiny.en", "small.en")

IGNORED_PHRASES = {
    "thank you",
    "thanks",
    "thanks for watching",
    "thank you for watching",
    "you",
    "bye",
    "goodbye",
    "okay",
    "ok",
    "hmm",
    "uh",
    "um",
    "mbc",
}

DEFAULT_CONFIG: dict = {
    "api_key": "",
    "gemini_model": "gemini-2.5-flash",
    "whisper_model": "base.en",
    "listen_mode": "hands_free",
    "mic_sensitivity": "medium",
    "wake_word": "",
    "ptt_key": "ctrl_r",
    "voice_replies": True,
    "tts_voice": "en-US-AndrewNeural",
    "dry_run": False,
    "max_steps": 6,
}

BLOCKED_SUBSTRINGS = ("rm -rf", "sudo ", "mkfs", "format ", "del /f", "shutdown", "rd /s")

APP_ALIASES: dict[str, str] = {
    "chrome": "chrome",
    "google chrome": "chrome",
    "edge": "msedge",
    "microsoft edge": "msedge",
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "paint": "mspaint.exe",
    "file explorer": "explorer.exe",
    "explorer": "explorer.exe",
    "task manager": "taskmgr.exe",
    "settings": "ms-settings:",
    "terminal": "wt.exe",
    "command prompt": "cmd.exe",
    "powershell": "powershell.exe",
    "vs code": "visual studio code",
    "vscode": "visual studio code",
    "code": "visual studio code",
    "word": "winword",
    "excel": "excel",
    "powerpoint": "powerpnt",
    "whatsapp": "whatsapp:",
    "spotify": "spotify:",
    "youtube": "https://www.youtube.com",
    "gmail": "https://mail.google.com",
    "github": "https://github.com",
    "google": "https://www.google.com",
    "chatgpt": "https://chatgpt.com",
    "gemini": "https://gemini.google.com",
}

SYSTEM_PROMPT = """You are Hypee, a sharp, fast Windows desktop AI assistant.
You have real OS tools—prefer calling them directly over simulating mouse clicks.

RULES:
1. For opening apps or websites, ALWAYS call `open_app_or_url` directly (never use Win+R).
2. For volume, screen brightness, media playback, clipboard, battery/CPU/RAM/time, file lookups, or web searches, call the matching tool directly—do NOT call `inspect_screen`.
3. Only call `inspect_screen` when the user asks about what is currently on their screen (e.g., an error message, code, webpage summary) OR when you must locate a visible UI button/field before calling `ui_action`.
4. Only use `ui_action` (click/double_click/type/press/hotkey/scroll) when no dedicated OS tool can do the job.
5. Never take destructive actions (deleting files, shutting down, sending messages/emails without confirmation). If unsure, ask the user briefly instead.
6. Your final text response will be spoken aloud via TTS. Keep it natural, crisp, and brief (1 to 2 short sentences unless the user asks for a detailed explanation). Never use Markdown formatting, bullet symbols, asterisks, or backticks in your final reply."""


def get_pyautogui():
    """Imports pyautogui lazily AFTER Qt initializes Per-Monitor V2 DPI awareness."""
    global _PYAUTOGUI
    if _PYAUTOGUI is None:
        import pyautogui as pg

        pg.FAILSAFE = True
        pg.PAUSE = 0.03
        _PYAUTOGUI = pg
    return _PYAUTOGUI


def get_app_data_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.getenv("APPDATA") or Path.home() / "AppData" / "Roaming")
    else:
        base = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / APP_NAME


def get_config_path() -> Path:
    return get_app_data_dir() / "config.json"


def resource_path(filename: str) -> Path:
    """Finds bundled assets whether running from source or a PyInstaller build."""
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / filename)
    candidates.append(Path(sys.executable).resolve().parent / filename)
    candidates.append(Path(__file__).resolve().parent / filename)
    for path in candidates:
        if path.exists():
            return path
    return candidates[-1]


def load_app_icon() -> QIcon:
    icon_file = resource_path("hypee.ico")
    if icon_file.exists():
        return QIcon(str(icon_file))
    return QIcon()


def resolve_bebas_font() -> str:
    """Loads Bebas Neue from ./fonts, system fonts, or auto-caches it once from Google Fonts."""
    search_dirs = [
        resource_path("fonts"),
        Path(__file__).resolve().parent / "fonts",
        get_app_data_dir() / "fonts",
    ]
    for folder in search_dirs:
        if folder.is_dir():
            for ext in ("*.ttf", "*.otf"):
                for font_file in sorted(folder.glob(ext)):
                    if "bebas" in font_file.name.lower():
                        fid = QFontDatabase.addApplicationFont(str(font_file))
                        if fid != -1:
                            fams = QFontDatabase.applicationFontFamilies(fid)
                            if fams:
                                return fams[0]

    available = set(QFontDatabase.families())
    if "Bebas Neue" in available:
        return "Bebas Neue"

    cached_ttf = get_app_data_dir() / "fonts" / "BebasNeue-Regular.ttf"
    try:
        cached_ttf.parent.mkdir(parents=True, exist_ok=True)
        print("[UI] Downloading Bebas Neue font (one-time)...")
        req = urllib.request.Request(BEBAS_TTF_URL, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            cached_ttf.write_bytes(resp.read())
        fid = QFontDatabase.addApplicationFont(str(cached_ttf))
        if fid != -1:
            fams = QFontDatabase.applicationFontFamilies(fid)
            if fams:
                return fams[0]
    except Exception as e:
        print(f"[UI] Could not auto-download Bebas Neue ({e}); using system fallback.")

    for candidate in BEBAS_FALLBACKS:
        if candidate in available:
            return candidate
    return "Segoe UI"


def make_crisp_font(family: str, px: int, spacing: float = 0.6) -> QFont:
    font = QFont(family)
    font.setPixelSize(px)
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    font.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
    return font


def paint_soft_shadow(painter: QPainter, rect: QRectF, radius: float):
    """Paints a crisp elevation shadow directly behind the glass frame without blurring child text."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    layers = (
        (6.0, 4.0, 12),
        (4.5, 3.0, 18),
        (3.0, 2.0, 24),
        (1.5, 1.0, 32),
    )
    for spread, dy, alpha in layers:
        r = rect.adjusted(-spread, -spread + dy, spread, spread + dy)
        painter.setBrush(QColor(0, 0, 0, alpha))
        painter.drawRoundedRect(r, radius + spread * 0.5, radius + spread * 0.5)
    painter.restore()


def ensure_single_instance() -> bool:
    if sys.platform != "win32":
        return True
    global _INSTANCE_MUTEX
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _INSTANCE_MUTEX = kernel32.CreateMutexW(None, False, "Local\\HypeeVoiceAgentSingleInstance")
    return ctypes.get_last_error() != 183


def load_config() -> dict:
    cfg = DEFAULT_CONFIG.copy()
    path = get_config_path()
    if path.exists():
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                cfg.update(saved)
        except Exception as e:
            print(f"[CONFIG] Could not read {path}: {e}")

    if cfg["ptt_key"] not in PTT_KEYS:
        cfg["ptt_key"] = DEFAULT_CONFIG["ptt_key"]
    if cfg["listen_mode"] not in LISTEN_MODES:
        cfg["listen_mode"] = DEFAULT_CONFIG["listen_mode"]
    if cfg["mic_sensitivity"] not in MIC_SENSITIVITIES:
        cfg["mic_sensitivity"] = DEFAULT_CONFIG["mic_sensitivity"]
    if cfg["tts_voice"] not in TTS_VOICES:
        cfg["tts_voice"] = DEFAULT_CONFIG["tts_voice"]
    return cfg


def save_config(cfg: dict) -> Path:
    path = get_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# Free Voice Reply Engine (edge-tts -> PyAV -> sounddevice, + Windows SAPI fallback)
# ---------------------------------------------------------------------------


def clean_speech_text(text: str) -> str:
    """Strips markdown symbols so spoken replies sound natural."""
    cleaned = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"[*_`#>~|]", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:420]


class VoiceSpeaker:
    """Free neural TTS using edge-tts + PyAV decoding, with offline Windows SAPI fallback."""

    def __init__(self):
        self._active_proc: subprocess.Popen | None = None

    def stop(self):
        try:
            sd.stop()
        except Exception:
            pass
        proc = self._active_proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass
        self._active_proc = None

    def speak(self, text: str, voice: str, stop_event: threading.Event):
        spoken = clean_speech_text(text)
        if not spoken or stop_event.is_set():
            return

        if self._speak_edge_tts(spoken, voice, stop_event):
            return

        if not stop_event.is_set() and sys.platform == "win32":
            self._speak_windows_sapi(spoken, stop_event)

    def _speak_edge_tts(self, text: str, voice: str, stop_event: threading.Event) -> bool:
        async def _synthesize() -> bytes:
            comm = edge_tts.Communicate(text=text, voice=voice)
            chunks: list[bytes] = []
            async for chunk in comm.stream():
                if stop_event.is_set():
                    return b""
                if chunk.get("type") == "audio":
                    data = chunk.get("data")
                    if isinstance(data, bytes):
                        chunks.append(data)
            return b"".join(chunks)

        try:
            mp3_bytes = asyncio.run(_synthesize())
            if not mp3_bytes or stop_event.is_set():
                return bool(stop_event.is_set())

            audio, sample_rate = self._decode_mp3(mp3_bytes)
            if audio.size == 0 or stop_event.is_set():
                return True

            sd.play(audio, samplerate=sample_rate, blocking=False)
            duration = len(audio) / float(sample_rate)
            deadline = time.monotonic() + duration + 0.12
            while time.monotonic() < deadline:
                if stop_event.is_set():
                    sd.stop()
                    return True
                time.sleep(0.05)
            return True
        except Exception as e:
            print(f"[TTS] edge-tts unavailable ({e}); using offline Windows voice.")
            return False

    @staticmethod
    def _decode_mp3(mp3_bytes: bytes) -> tuple[np.ndarray, int]:
        buf = io.BytesIO(mp3_bytes)
        with av.open(buf, mode="r", format="mp3") as container:
            stream = container.streams.audio[0]
            sample_rate = stream.rate or 24000
            resampler = av.AudioResampler(format="flt", layout="mono", rate=sample_rate)
            parts: list[np.ndarray] = []
            for frame in getattr(container, "decode")(audio=0):
                for out_frame in resampler.resample(frame):
                    parts.append(out_frame.to_ndarray().reshape(-1))
            for out_frame in resampler.resample(None):
                parts.append(out_frame.to_ndarray().reshape(-1))
        if not parts:
            return np.zeros(0, dtype=np.float32), sample_rate
        return np.concatenate(parts).astype(np.float32), sample_rate

    def _speak_windows_sapi(self, text: str, stop_event: threading.Event):
        safe_text = text.replace("'", "''")
        ps_cmd = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"$s.Speak('{safe_text}')"
        )
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self._active_proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creation_flags,
            )
            while self._active_proc.poll() is None:
                if stop_event.is_set():
                    self._active_proc.terminate()
                    break
                time.sleep(0.05)
        except Exception as e:
            print(f"[TTS] Offline speech failed: {e}")
        finally:
            self._active_proc = None


# ---------------------------------------------------------------------------
# Local Windows OS Tools
# ---------------------------------------------------------------------------


def get_active_window_title() -> str:
    if sys.platform != "win32":
        return "Unknown"
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return "Desktop"
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return "Desktop"
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value.strip() or "Desktop"
    except Exception:
        return "Unknown"


def launch_target(target: str) -> bool:
    """Launches URLs, Windows apps, or Start Menu shortcuts directly without Win+R."""
    clean = target.strip().strip('"')
    if not clean:
        return False

    low = clean.lower()
    mapped = APP_ALIASES.get(low, clean)

    if mapped.lower().startswith(("http://", "https://")):
        webbrowser.open(mapped)
        return True

    if mapped.lower().endswith(".exe") or ":" in mapped:
        try:
            os.startfile(mapped)
            return True
        except OSError:
            pass

    start_dirs = [
        Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        for base in (os.getenv("APPDATA"), os.getenv("PROGRAMDATA"))
        if base
    ]
    terms = {low, mapped.lower()}
    partial_match: Path | None = None

    for folder in start_dirs:
        if not folder.is_dir():
            continue
        for lnk in folder.rglob("*.lnk"):
            stem = lnk.stem.lower()
            if stem.startswith("uninstall"):
                continue
            if stem in terms:
                try:
                    os.startfile(str(lnk))
                    return True
                except OSError:
                    continue
            if partial_match is None and any(len(t) >= 3 and t in stem for t in terms):
                partial_match = lnk

    if partial_match is not None:
        try:
            os.startfile(str(partial_match))
            return True
        except OSError:
            pass

    try:
        os.startfile(mapped)
        return True
    except OSError:
        return False


VOLUME_ACTION_ALIASES: dict[str, str] = {
    "get": "get",
    "check": "get",
    "status": "get",
    "current": "get",
    "set": "set",
    "up": "up",
    "increase": "up",
    "raise": "up",
    "louder": "up",
    "higher": "up",
    "more": "up",
    "down": "down",
    "decrease": "down",
    "lower": "down",
    "quieter": "down",
    "less": "down",
    "reduce": "down",
    "mute": "mute",
    "silence": "mute",
    "off": "mute",
    "unmute": "unmute",
    "on": "unmute",
}

BRIGHTNESS_ACTION_ALIASES: dict[str, str] = {
    "get": "get",
    "check": "get",
    "status": "get",
    "current": "get",
    "set": "set",
    "up": "up",
    "increase": "up",
    "raise": "up",
    "brighter": "up",
    "higher": "up",
    "more": "up",
    "down": "down",
    "decrease": "down",
    "lower": "down",
    "dim": "down",
    "dimmer": "down",
    "less": "down",
    "reduce": "down",
    "max": "max",
    "full": "max",
    "min": "min",
    "minimum": "min",
}


def _send_win_vk(vk_code: int, taps: int = 1) -> None:
    """Sends native Windows hardware media keys (shows the Windows volume bar)."""
    if sys.platform != "win32":
        return
    user32 = ctypes.windll.user32
    key_ext = 0x0001
    key_up = 0x0002
    for _ in range(max(1, taps)):
        user32.keybd_event(vk_code, 0, key_ext, 0)
        user32.keybd_event(vk_code, 0, key_ext | key_up, 0)
        time.sleep(0.02)


def _run_with_pycaw(action_fn):
    import comtypes
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

    did_init = False
    try:
        comtypes.CoInitialize()
        did_init = True
    except OSError:
        # COM already initialized on this thread in another apartment mode
        pass

    try:
        device = AudioUtilities.GetSpeakers()
        if device is None:
            raise RuntimeError("No default audio output device found.")
        vol = getattr(device, "EndpointVolume", None)
        if vol is None:
            raw_dev = getattr(device, "_dev", device)
            activate = getattr(raw_dev, "Activate", None)
            if activate is None:
                raise RuntimeError("Audio device does not expose EndpointVolume.")
            interface = activate(IAudioEndpointVolume._iid_, comtypes.CLSCTX_ALL, None)
            vol = ctypes.cast(interface, ctypes.POINTER(IAudioEndpointVolume))
        return action_fn(vol)
    finally:
        if did_init:
            try:
                comtypes.CoUninitialize()
            except Exception:
                pass


def os_control_volume(action: str, level: int = -1, dry_run: bool = False) -> str:
    act = VOLUME_ACTION_ALIASES.get(action.strip().lower(), "")
    if not act:
        return f"Unknown volume action '{action}'."
    if dry_run and act != "get":
        return f"Dry-run preview: would change volume ({act}, level={level})."

    try:
        def _apply(vol) -> str:
            cur = int(round(float(vol.GetMasterVolumeLevelScalar()) * 100))
            muted = bool(vol.GetMute())
            if act == "get":
                return f"Volume is {cur}% ({'muted' if muted else 'unmuted'})."
            if act == "mute":
                vol.SetMute(1, None)
                return "System volume muted."
            if act == "unmute":
                vol.SetMute(0, None)
                return f"System volume unmuted at {cur}%."
            if act == "set":
                target = max(0, min(100, int(level)))
                vol.SetMute(0, None)
                vol.SetMasterVolumeLevelScalar(target / 100.0, None)
                return f"Volume set to {target}%."
            if act == "up":
                step = 15 if level <= 0 else min(50, int(level))
                target = min(100, cur + step)
                vol.SetMute(0, None)
                vol.SetMasterVolumeLevelScalar(target / 100.0, None)
                return f"Volume raised to {target}%."
            if act == "down":
                step = 15 if level <= 0 else min(50, int(level))
                target = max(0, cur - step)
                vol.SetMasterVolumeLevelScalar(target / 100.0, None)
                return f"Volume lowered to {target}%."
            return f"Unknown volume action '{action}'."

        return _run_with_pycaw(_apply)
    except Exception as e:
        print(f"[VOLUME] pycaw fallback triggered: {e}")
        taps = max(1, (16 if level <= 0 else min(50, int(level))) // 2)
        if act == "up":
            _send_win_vk(0xAF, taps=taps)
            return "Increased system volume."
        if act == "down":
            _send_win_vk(0xAE, taps=taps)
            return "Decreased system volume."
        if act in ("mute", "unmute"):
            _send_win_vk(0xAD, taps=1)
            return "Toggled system mute."
        return f"Volume control error: {e}"


def _run_hidden_ps(cmd: str) -> tuple[int, str, str]:
    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    res = subprocess.run(
        ["powershell", "-NoProfile", "-Command", cmd],
        capture_output=True,
        text=True,
        timeout=5,
        creationflags=creation_flags,
    )
    return res.returncode, res.stdout.strip(), res.stderr.strip()


def os_control_brightness(action: str, level: int = -1, dry_run: bool = False) -> str:
    act = BRIGHTNESS_ACTION_ALIASES.get(action.strip().lower(), "")
    if not act:
        return f"Unknown brightness action '{action}'."
    if dry_run and act != "get":
        return f"Dry-run preview: would change brightness ({act}, level={level})."
    if sys.platform != "win32":
        return "Brightness control is only supported on Windows."

    try:
        code, out, err = _run_hidden_ps(
            "(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness | "
            "Select-Object -First 1).CurrentBrightness"
        )
        first_line = out.splitlines()[0].strip() if out else ""
        if code != 0 or not first_line.isdigit():
            detail = err.splitlines()[0] if err else "display does not expose WMI brightness"
            return f"Could not read brightness ({detail})."

        cur = int(first_line)
        if act == "get":
            return f"Screen brightness is {cur}%."
        if act == "set":
            target = max(0, min(100, int(level)))
        elif act == "up":
            step = 15 if level <= 0 else min(50, int(level))
            target = min(100, cur + step)
        elif act == "down":
            step = 15 if level <= 0 else min(50, int(level))
            target = max(5, cur - step)
        elif act == "max":
            target = 100
        elif act == "min":
            target = 10
        else:
            return f"Unknown brightness action '{action}'."

        set_cmd = (
            "Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods | "
            "Invoke-CimMethod -MethodName WmiSetBrightness "
            f"-Arguments @{{Timeout=[uint32]1; Brightness=[byte]{target}}} | Out-Null"
        )
        set_code, _set_out, set_err = _run_hidden_ps(set_cmd)
        if set_code != 0:
            return f"Could not change brightness: {set_err or 'WMI error'}"
        return f"Screen brightness set to {target}%."
    except Exception as e:
        return f"Brightness control error: {e}"

    try:
        def _apply(vol) -> str:
            cur = int(round(float(vol.GetMasterVolumeLevelScalar()) * 100))
            muted = bool(vol.GetMute())
            if act == "get":
                return f"Volume is {cur}% ({'muted' if muted else 'unmuted'})."
            if act == "mute":
                vol.SetMute(1, None)
                return "System volume muted."
            if act == "unmute":
                vol.SetMute(0, None)
                return f"System volume unmuted at {cur}%."
            if act == "set":
                target = max(0, min(100, int(level)))
                vol.SetMute(0, None)
                vol.SetMasterVolumeLevelScalar(target / 100.0, None)
                return f"Volume set to {target}%."
            if act == "up":
                step = 10 if level <= 0 else min(50, int(level))
                target = min(100, cur + step)
                vol.SetMute(0, None)
                vol.SetMasterVolumeLevelScalar(target / 100.0, None)
                return f"Volume raised to {target}%."
            if act == "down":
                step = 10 if level <= 0 else min(50, int(level))
                target = max(0, cur - step)
                vol.SetMasterVolumeLevelScalar(target / 100.0, None)
                return f"Volume lowered to {target}%."
            return f"Unknown volume action '{act}'."

        return _run_with_pycaw(_apply)
    except Exception as e:
        pg = get_pyautogui()
        if act == "up":
            for _ in range(5):
                pg.press("volumeup")
            return "Increased volume using media keys."
        if act == "down":
            for _ in range(5):
                pg.press("volumedown")
            return "Decreased volume using media keys."
        if act in ("mute", "unmute"):
            pg.press("volumemute")
            return "Toggled mute using media key."
        return f"Volume control error: {e}"


def os_control_media(action: str, dry_run: bool = False) -> str:
    key_map = {
        "play": "playpause",
        "pause": "playpause",
        "play_pause": "playpause",
        "next": "nexttrack",
        "previous": "prevtrack",
        "stop": "stop",
    }
    act = action.strip().lower()
    key = key_map.get(act)
    if not key:
        return f"Unsupported media action '{act}'. Use play_pause, next, previous, or stop."
    if dry_run:
        return f"Dry-run preview: would trigger media '{act}'."
    get_pyautogui().press(key)
    return f"Triggered media {act}."


def os_get_system_status() -> dict:
    cpu = psutil.cpu_percent(interval=0.2)
    mem = psutil.virtual_memory()
    bat = psutil.sensors_battery()
    battery_info = (
        f"{int(round(bat.percent))}% ({'charging' if bat.power_plugged else 'on battery'})"
        if bat is not None
        else "No battery detected"
    )
    now = datetime.datetime.now()
    return {
        "time": now.strftime("%I:%M %p"),
        "date": now.strftime("%A, %B %d, %Y"),
        "battery": battery_info,
        "cpu_percent": f"{cpu:.0f}%",
        "ram_used": f"{mem.percent:.0f}% ({mem.used / (1024**3):.1f} / {mem.total / (1024**3):.1f} GB)",
        "active_window": get_active_window_title(),
    }


def os_clipboard(action: str, text: str = "", dry_run: bool = False) -> str:
    act = action.strip().lower()
    try:
        if act == "read":
            content = pyperclip.paste()
            if not content:
                return "Clipboard is empty."
            return content[:1500]
        if act == "write":
            if dry_run:
                return f"Dry-run preview: would copy {text[:80]!r} to clipboard."
            pyperclip.copy(text)
            return "Copied text to clipboard."
        return f"Unknown clipboard action '{act}'. Use read or write."
    except Exception as e:
        return f"Clipboard error: {e}"


def os_search_files(query: str, folder: str = "all") -> list[str]:
    needle = query.strip().lower()
    if not needle:
        return []

    home = Path.home()
    folder_map = {
        "desktop": [home / "Desktop", home / "OneDrive" / "Desktop"],
        "documents": [home / "Documents", home / "OneDrive" / "Documents"],
        "downloads": [home / "Downloads"],
        "all": [
            home / "Desktop",
            home / "OneDrive" / "Desktop",
            home / "Documents",
            home / "OneDrive" / "Documents",
            home / "Downloads",
        ],
    }
    roots = [p for p in folder_map.get(folder.strip().lower(), folder_map["all"]) if p.is_dir()]
    skip_dirs = {".git", ".venv", "venv", "node_modules", "__pycache__", "build", "dist", "AppData"}

    matches: list[str] = []
    seen: set[str] = set()
    deadline = time.monotonic() + 2.5

    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root):
            if time.monotonic() > deadline or len(matches) >= 10:
                return matches
            dirnames[:] = [d for d in dirnames if d not in skip_dirs and not d.startswith(".")]
            for name in filenames:
                if needle in name.lower():
                    full = str(Path(dirpath) / name)
                    if full not in seen:
                        seen.add(full)
                        matches.append(full)
                        if len(matches) >= 10:
                            return matches
    return matches


class ScreenWatcher:
    """Thread-safe screen capture with JPEG compression."""

    def __init__(self, target_size=(1280, 720)):
        self.target_size = target_size

    def capture_jpeg(self) -> bytes:
        with mss.MSS() as sct:
            monitor = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
            raw = sct.grab(monitor)
        img = Image.frombytes("RGB", raw.size, raw.rgb)
        img = img.resize(self.target_size, Image.Resampling.BILINEAR)

        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=75)
        return buf.getvalue()


def norm_to_screen(x_norm: float, y_norm: float) -> tuple[int, int]:
    pg = get_pyautogui()
    sw, sh = pg.size()
    x = max(1, min(sw - 2, int((x_norm / 1000.0) * sw)))
    y = max(1, min(sh - 2, int((y_norm / 1000.0) * sh)))
    return x, y


# ---------------------------------------------------------------------------
# Gemini Tool Declarations (Schema-Only Functions for Native Function Calling)
# ---------------------------------------------------------------------------


def open_app_or_url(target: str) -> str:
    """Open a Windows app, local file/folder path, or website URL directly without Win+R.

    Args:
        target: App name (e.g. 'notepad', 'chrome', 'vs code', 'settings'), file path, or URL (e.g. 'https://youtube.com').
    """
    return target


def control_volume(action: str, level: int = -1) -> str:
    """Read or change Windows system master volume.

    Args:
        action: One of 'get', 'set', 'up', 'down', 'mute', or 'unmute'.
        level: Volume percentage (0 to 100) for 'set', or step size for 'up'/'down'. Pass -1 if unused.
    """
    return action

def control_brightness(action: str, level: int = -1) -> str:
        """Read or change the laptop screen brightness on Windows.

        Args:
            action: One of 'get', 'set', 'up', 'down', 'max', or 'min'.
            level: Brightness percentage (0 to 100) for 'set', or step size for 'up'/'down'. Pass -1 if unused.
        """
        return action


def control_media(action: str) -> str:
    """Control currently playing audio or video media on Windows.

    Args:
        action: One of 'play_pause', 'next', 'previous', or 'stop'.
    """
    return action


def get_system_status() -> str:
    """Get current time, date, battery percentage, CPU usage, RAM usage, and active window title."""
    return ""


def clipboard_tool(action: str, text: str = "") -> str:
    """Read text from or copy text into the Windows clipboard.

    Args:
        action: Either 'read' or 'write'.
        text: The text to copy when action is 'write'.
    """
    return action


def search_files(query: str, folder: str = "all") -> str:
    """Search local Windows folders (Desktop, Documents, Downloads) for filenames matching a query.

    Args:
        query: Partial filename or keyword to search for (e.g. 'resume', '.pdf', 'project').
        folder: Where to search: 'all', 'desktop', 'documents', or 'downloads'.
    """
    return query


def web_search(query: str) -> str:
    """Open a Google web search in the default browser.

    Args:
        query: The search query to look up.
    """
    return query


def inspect_screen(focus: str) -> str:
    """Capture a live screenshot and inspect it visually. Use this to read on-screen text/errors, summarize what is visible, or get normalized 0-1000 coordinates for a button before clicking.

    Args:
        focus: Exactly what to read, diagnose, summarize, or locate on screen.
    """
    return focus


def ui_action(
    action: str,
    x: int = 0,
    y: int = 0,
    text: str = "",
    keys: str = "",
    amount: int = 0,
) -> str:
    """Perform a direct keyboard or mouse UI action when no dedicated OS tool applies.

    Args:
        action: One of 'click', 'double_click', 'type', 'press', 'hotkey', or 'scroll'.
        x: Normalized horizontal coordinate (0 to 1000) for click/double_click.
        y: Normalized vertical coordinate (0 to 1000) for click/double_click.
        text: Text to type when action is 'type'.
        keys: Key name for 'press' (e.g. 'enter') or space-separated keys for 'hotkey' (e.g. 'ctrl w', 'alt tab').
        amount: Positive scrolls up, negative scrolls down (e.g. -500) when action is 'scroll'.
    """
    return action


def clear_memory() -> str:
    """Clear Hypee's recent conversation memory when the user asks to forget or start fresh."""
    return ""


GEMINI_TOOLS = [
    open_app_or_url,
    control_volume,
    control_brightness,
    control_media,
    get_system_status,
    clipboard_tool,
    search_files,
    web_search,
    inspect_screen,
    ui_action,
    clear_memory,
]


# ---------------------------------------------------------------------------
# Crisp Monochrome Glass Widgets
# ---------------------------------------------------------------------------


class GlassComboBox(QComboBox):
    """Pure black & white glass dropdown with a crisp anti-aliased chevron."""

    def __init__(self, items: list[str], current: str, font_family: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.addItems(items)
        idx = self.findText(current)
        if idx >= 0:
            self.setCurrentIndex(idx)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumWidth(220)
        self.setFixedHeight(32)
        self.setFont(make_crisp_font(font_family, 14, spacing=0.6))
        self.setStyleSheet(
            f"""
            QComboBox {{
                background-color: {GLASS_INPUT};
                color: {TEXT_PRIMARY};
                border: 1px solid {BORDER_CARD};
                border-radius: 7px;
                padding: 3px 28px 3px 10px;
                font-family: "{font_family}";
                font-size: 14px;
                letter-spacing: 0.6px;
            }}
            QComboBox:hover {{
                border-color: rgba(255, 255, 255, 0.28);
            }}
            QComboBox:focus {{
                border-color: {ACCENT};
            }}
            QComboBox::drop-down {{
                border: none;
                width: 24px;
            }}
            QComboBox::down-arrow {{
                image: none;
                width: 0px;
                height: 0px;
            }}
            QComboBox QAbstractItemView {{
                background-color: {GLASS_POPUP_BG};
                color: {TEXT_PRIMARY};
                border: 1px solid {BORDER_GLASS};
                border-radius: 7px;
                selection-background-color: {ACCENT};
                selection-color: #0A0A0A;
                outline: 0;
                padding: 4px;
                font-family: "{font_family}";
                font-size: 14px;
            }}
            """
        )

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(
            QColor(TEXT_MUTED),
            1.4,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        painter.setPen(pen)
        cx = self.width() - 14.0
        cy = self.height() / 2.0 + 1.0
        path = QPainterPath()
        path.moveTo(cx - 3.8, cy - 2.2)
        path.lineTo(cx, cy + 1.8)
        path.lineTo(cx + 3.8, cy - 2.2)
        painter.drawPath(path)


class GlassToggle(QWidget):
    """Monochrome white & black pill toggle switch."""

    toggled = Signal(bool)

    def __init__(self, checked: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self._checked = checked
        self.setFixedSize(40, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def isChecked(self) -> bool:
        return self._checked

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._checked = not self._checked
            self.toggled.emit(self._checked)
            self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._checked:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#FFFFFF"))
            painter.drawRoundedRect(QRectF(0, 0, 40, 22), 11, 11)
            painter.setBrush(QColor("#0A0A0A"))
            painter.drawEllipse(QRectF(21.0, 3.0, 16.0, 16.0))
        else:
            painter.setPen(QPen(QColor(255, 255, 255, 48), 1.0))
            painter.setBrush(QColor(255, 255, 255, 28))
            painter.drawRoundedRect(QRectF(0.5, 0.5, 39, 21), 10.5, 10.5)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#D4D4D4"))
            painter.drawEllipse(QRectF(3.0, 3.0, 16.0, 16.0))


class IconButton(QWidget):
    """Crisp anti-aliased monochrome vector button."""

    clicked = Signal()

    def __init__(self, icon: str, size: int = 30, parent: QWidget | None = None):
        super().__init__(parent)
        self._icon = icon
        self._hovered = False
        self._muted = False
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_muted(self, muted: bool):
        if self._muted != muted:
            self._muted = muted
            self.update()

    def enterEvent(self, _event):
        self._hovered = True
        self.update()

    def leaveEvent(self, _event):
        self._hovered = False
        self.update()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            event.accept()
            self.clicked.emit()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        cx = self.width() / 2.0
        cy = self.height() / 2.0

        if self._hovered:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(GLASS_HOVER_QCOLOR)
            painter.drawEllipse(QRectF(1, 1, self.width() - 2, self.height() - 2))

        if self._icon == "mic":
            color = QColor(ERROR_RED if self._muted else (TEXT_PRIMARY if self._hovered else "#DCDCDC"))
            pen = QPen(
                color,
                1.5,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(cx - 2.8, cy - 6.8, 5.6, 8.2), 2.8, 2.8)
            painter.drawArc(QRectF(cx - 5.6, cy - 4.0, 11.2, 9.0), 195 * 16, 150 * 16)
            painter.drawLine(int(cx), int(cy + 5.0), int(cx), int(cy + 7.5))
            painter.drawLine(int(cx - 2.8), int(cy + 7.5), int(cx + 2.8), int(cy + 7.5))
            if self._muted:
                slash_pen = QPen(QColor(ERROR_RED), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
                painter.setPen(slash_pen)
                painter.drawLine(int(cx - 6), int(cy - 6), int(cx + 6), int(cy + 6))

        elif self._icon == "sliders":
            color = QColor(TEXT_PRIMARY if self._hovered else TEXT_MUTED)
            pen = QPen(color, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            for dy, knob_dx in ((-4.2, -2.5), (0.0, 2.5), (4.2, -1.5)):
                y = cy + dy
                painter.drawLine(int(cx - 6), int(y), int(cx + 6), int(y))
                painter.setBrush(GLASS_KNOB_FILL)
                painter.drawEllipse(QRectF(cx + knob_dx - 1.9, y - 1.9, 3.8, 3.8))

        elif self._icon == "close":
            color = QColor(TEXT_PRIMARY if self._hovered else TEXT_MUTED)
            pen = QPen(color, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            d = 4.2
            painter.drawLine(int(cx - d), int(cy - d), int(cx + d), int(cy + d))
            painter.drawLine(int(cx + d), int(cy - d), int(cx - d), int(cy + d))


class WaveformWidget(QWidget):
    """Smooth 4-bar monochrome live voice visualizer."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(26, 26)
        self.state = "loading"
        self.live_rms = 0.0
        self._smoothed = 0.0
        self._phase = 0.0

    def step_animation(self):
        self._phase += 0.22
        target = min(1.0, self.live_rms * 20.0)
        self._smoothed = self._smoothed * 0.6 + target * 0.4
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)

        bar_xs = (3.5, 9.0, 14.5, 20.0)
        mid_y = self.height() / 2.0

        for i, bx in enumerate(bar_xs):
            if self.state == "muted":
                half_h, color = 1.6, QColor(140, 140, 140, 120)
            elif self.state == "error":
                half_h, color = 2.2, QColor(ERROR_RED)
            elif self.state == "hearing":
                shape = (0.65, 1.0, 0.9, 0.6)[i]
                wave = 0.78 + 0.22 * math.sin(self._phase * 1.6 + i * 1.1)
                half_h = max(2.6, min(10.5, (2.6 + self._smoothed * 8.5) * shape * wave))
                color = QColor("#FFFFFF")
            elif self.state == "speaking":
                half_h = 3.2 + 6.2 * (0.5 + 0.5 * math.sin(self._phase * 1.5 + i * 1.3))
                color = QColor("#FFFFFF")
            elif self.state in ("thinking", "loading"):
                half_h = 3.0 + 4.4 * (0.5 + 0.5 * math.sin(self._phase + i * 0.85))
                color = QColor("#FFFFFF")
            else:
                half_h = 2.4 + 1.4 * (0.5 + 0.5 * math.sin(self._phase * 0.45 + i * 0.9))
                color = QColor(220, 220, 220, 210)

            painter.setBrush(color)
            painter.drawRoundedRect(QRectF(bx, mid_y - half_h, 2.8, half_h * 2.0), 1.4, 1.4)


# ---------------------------------------------------------------------------
# Pure Black & White Glass Setup Dialog (Zero-Blur Painted Shadow)
# ---------------------------------------------------------------------------


class SetupDialog(QDialog):
    """Crisp black & white frosted glass Setup and First-Time Launch dialog."""

    PAD = 12

    def __init__(
        self,
        config: dict,
        font_family: str,
        app_icon: QIcon | None = None,
        first_run: bool = False,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.config = config.copy()
        self.font_family = font_family
        self.first_run = first_run
        self.result_config: dict | None = None
        self._drag_pos: QPoint | None = None
        self.shell: QFrame | None = None

        self.setWindowTitle("Hypee Setup")
        if app_icon is not None and not app_icon.isNull():
            self.setWindowIcon(app_icon)

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Dialog
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(494)

        screen = QApplication.primaryScreen()
        if screen is not None:
            max_h = max(540, screen.availableGeometry().height() - 48)
            self.setMaximumHeight(min(780, max_h))

        self._build_ui()

    def _open_ai_studio(self) -> None:
        webbrowser.open("https://aistudio.google.com/apikey")

    def paintEvent(self, _event):
        if self.shell is not None:
            painter = QPainter(self)
            paint_soft_shadow(painter, QRectF(self.shell.geometry()), radius=14.0)

    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(self.PAD, self.PAD, self.PAD, self.PAD)

        self.shell = QFrame()
        self.shell.setObjectName("Shell")
        self.shell.setStyleSheet(
            f"""
            QFrame#Shell {{
                background: {GLASS_WINDOW_GRAD};
                border: 1px solid {BORDER_GLASS};
                border-top: 1px solid {BORDER_SPECULAR};
                border-radius: 14px;
            }}
            """
        )
        outer.addWidget(self.shell)

        shell_layout = QVBoxLayout(self.shell)
        shell_layout.setContentsMargins(22, 18, 22, 18)
        shell_layout.setSpacing(0)

        # --- Fixed Header ---
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 8)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("Welcome to Hypee" if self.first_run else "Setup")
        title.setFont(make_crisp_font(self.font_family, 26, spacing=1.2))
        title.setStyleSheet(f"color: {TEXT_PRIMARY}; background: transparent;")
        title_col.addWidget(title)

        sub_text = (
            "Add your Gemini API key to get started. Saved locally on your PC."
            if self.first_run
            else "Voice, model, replies, and execution preferences"
        )
        subtitle = QLabel(sub_text)
        subtitle.setFont(make_crisp_font(self.font_family, 13, spacing=0.7))
        subtitle.setStyleSheet(f"color: {TEXT_MUTED}; background: transparent;")
        title_col.addWidget(subtitle)

        header.addLayout(title_col, 1)

        close_btn = IconButton("close", size=28)
        close_btn.clicked.connect(self.reject)
        header.addWidget(close_btn, 0, Qt.AlignmentFlag.AlignTop)
        shell_layout.addLayout(header)

        # --- Scrollable Body (keeps footer reachable on compact laptop screens) ---
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet(
            """
            QScrollArea { background: transparent; border: none; }
            QScrollArea > QWidget > QWidget { background: transparent; }
            QScrollBar:vertical {
                background: transparent;
                width: 6px;
                margin: 2px 0px;
            }
            QScrollBar::handle:vertical {
                background: rgba(255, 255, 255, 0.18);
                border-radius: 3px;
                min-height: 24px;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
            """
        )

        body = QWidget()
        root = QVBoxLayout(body)
        root.setContentsMargins(0, 0, 4, 4)
        root.setSpacing(0)

        # --- Section 1: API Key ---
        root.addWidget(self._section_label("API CONNECTION"))
        key_card, key_lay = self._card()

        key_top = QHBoxLayout()
        key_lbl = QLabel("Gemini API Key")
        key_lbl.setFont(make_crisp_font(self.font_family, 15, spacing=0.7))
        key_lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; background: transparent;")
        key_top.addWidget(key_lbl)
        key_top.addStretch()

        link_btn = QPushButton("Get key in AI Studio ↗")
        link_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        link_btn.setFlat(True)
        link_btn.setFont(make_crisp_font(self.font_family, 13, spacing=0.6))
        link_btn.setStyleSheet(
            f"""
            QPushButton {{
                color: {TEXT_PRIMARY};
                background: transparent;
                border: none;
                padding: 0px;
            }}
            QPushButton:hover {{
                text-decoration: underline;
            }}
            """
        )
        link_btn.clicked.connect(self._open_ai_studio)
        key_top.addWidget(link_btn)
        key_lay.addLayout(key_top)

        key_row = QHBoxLayout()
        key_row.setSpacing(8)
        self.key_input = QLineEdit(self.config.get("api_key", ""))
        self.key_input.setPlaceholderText("AIzaSy...")
        self.key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_input.setFixedHeight(34)
        self.key_input.setStyleSheet(
            f"""
            QLineEdit {{
                background-color: {GLASS_INPUT};
                color: {TEXT_PRIMARY};
                border: 1px solid {BORDER_CARD};
                border-radius: 7px;
                padding: 4px 10px;
                font-family: "Consolas";
                font-size: 12px;
            }}
            QLineEdit:focus {{
                border-color: {ACCENT};
            }}
            """
        )
        key_row.addWidget(self.key_input, 1)

        self.show_key_btn = QPushButton("Show")
        self.show_key_btn.setFixedSize(60, 34)
        self.show_key_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.show_key_btn.setFont(make_crisp_font(self.font_family, 14, spacing=0.8))
        self.show_key_btn.setStyleSheet(
            f"""
            QPushButton {{
                background-color: rgba(255, 255, 255, 0.08);
                color: {TEXT_PRIMARY};
                border: 1px solid {BORDER_CARD};
                border-radius: 7px;
            }}
            QPushButton:hover {{
                background-color: rgba(255, 255, 255, 0.16);
            }}
            """
        )
        self.show_key_btn.clicked.connect(self._toggle_key_visibility)
        key_row.addWidget(self.show_key_btn)
        key_lay.addLayout(key_row)

        self.error_label = QLabel("")
        self.error_label.setFont(make_crisp_font(self.font_family, 13, spacing=0.5))
        self.error_label.setStyleSheet(f"color: {ERROR_RED}; background: transparent;")
        self.error_label.setVisible(False)
        key_lay.addWidget(self.error_label)
        root.addWidget(key_card)

        # --- Section 2: Voice & Replies ---
        root.addWidget(self._section_label("VOICE & REPLIES"))
        voice_card, voice_lay = self._card()

        self.listen_combo = GlassComboBox(
            list(LISTEN_MODES.values()),
            LISTEN_MODES[self.config.get("listen_mode", "hands_free")],
            self.font_family,
        )
        self.sens_combo = GlassComboBox(
            [label for label, _ in MIC_SENSITIVITIES.values()],
            MIC_SENSITIVITIES[self.config.get("mic_sensitivity", "medium")][0],
            self.font_family,
        )
        self.ptt_combo = GlassComboBox(
            [label for label, _ in PTT_KEYS.values()],
            PTT_KEYS[self.config.get("ptt_key", "ctrl_r")][0],
            self.font_family,
        )

        self.wake_input = QLineEdit(self.config.get("wake_word", ""))
        self.wake_input.setPlaceholderText("Optional (e.g. hypee)")
        self.wake_input.setFixedSize(220, 32)
        self.wake_input.setFont(make_crisp_font(self.font_family, 14, spacing=0.6))
        self.wake_input.setStyleSheet(
            f"""
            QLineEdit {{
                background-color: {GLASS_INPUT};
                color: {TEXT_PRIMARY};
                border: 1px solid {BORDER_CARD};
                border-radius: 7px;
                padding: 3px 10px;
                font-family: "{self.font_family}";
                font-size: 14px;
                letter-spacing: 0.6px;
            }}
            QLineEdit:focus {{
                border-color: {ACCENT};
            }}
            """
        )

        self.voice_toggle = GlassToggle(checked=bool(self.config.get("voice_replies", True)))
        self.tts_combo = GlassComboBox(
            list(TTS_VOICES.values()),
            TTS_VOICES[self.config.get("tts_voice", "en-US-AndrewNeural")],
            self.font_family,
        )

        self._add_row(voice_lay, "Input Mode", self.listen_combo)
        voice_lay.addWidget(self._divider())
        self._add_row(voice_lay, "Mic Sensitivity", self.sens_combo)
        voice_lay.addWidget(self._divider())
        self._add_row(voice_lay, "Push-to-Talk Key", self.ptt_combo)
        voice_lay.addWidget(self._divider())
        self._add_row(voice_lay, "Wake Word", self.wake_input)
        voice_lay.addWidget(self._divider())
        self._add_row(voice_lay, "Voice Replies (TTS)", self.voice_toggle)
        voice_lay.addWidget(self._divider())
        self._add_row(voice_lay, "Assistant Voice", self.tts_combo)
        root.addWidget(voice_card)

        # --- Section 3: Models ---
        root.addWidget(self._section_label("MODELS"))
        model_card, model_lay = self._card()

        saved_gemini = str(self.config.get("gemini_model", GEMINI_MODELS[0]))
        gemini_options: list[str] = [str(m) for m in GEMINI_MODELS]
        if saved_gemini and saved_gemini not in gemini_options:
            gemini_options.insert(0, saved_gemini)

        self.gemini_combo = GlassComboBox(gemini_options, saved_gemini, self.font_family)
        self.whisper_combo = GlassComboBox(
            list(WHISPER_MODELS),
            self.config.get("whisper_model", WHISPER_MODELS[0]),
            self.font_family,
        )

        self._add_row(model_lay, "Assistant Brain", self.gemini_combo)
        model_lay.addWidget(self._divider())
        self._add_row(model_lay, "Local Speech (Whisper)", self.whisper_combo)
        root.addWidget(model_card)

        # --- Section 4: Execution ---
        root.addWidget(self._section_label("EXECUTION"))
        safety_card, safety_lay = self._card()

        dry_row = QHBoxLayout()
        dry_text = QVBoxLayout()
        dry_text.setSpacing(1)
        dry_title = QLabel("Dry-Run Mode")
        dry_title.setFont(make_crisp_font(self.font_family, 15, spacing=0.7))
        dry_title.setStyleSheet(f"color: {TEXT_PRIMARY}; background: transparent;")
        dry_sub = QLabel("Preview tool actions without modifying apps, volume, or clicking")
        dry_sub.setFont(make_crisp_font(self.font_family, 12, spacing=0.6))
        dry_sub.setStyleSheet(f"color: {TEXT_MUTED}; background: transparent;")
        dry_text.addWidget(dry_title)
        dry_text.addWidget(dry_sub)
        dry_row.addLayout(dry_text, 1)

        self.dry_toggle = GlassToggle(checked=bool(self.config.get("dry_run", False)))
        dry_row.addWidget(self.dry_toggle)
        safety_lay.addLayout(dry_row)
        root.addWidget(safety_card)

        scroll.setWidget(body)
        shell_layout.addWidget(scroll, 1)

        # --- Fixed Footer Buttons ---
        footer = QHBoxLayout()
        footer.setContentsMargins(0, 14, 0, 0)
        footer.setSpacing(10)
        footer.addStretch()

        cancel_btn = QPushButton("Quit" if self.first_run else "Cancel")
        cancel_btn.setFixedHeight(34)
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.setFont(make_crisp_font(self.font_family, 15, spacing=0.9))
        cancel_btn.setStyleSheet(
            f"""
            QPushButton {{
                background-color: rgba(255, 255, 255, 0.05);
                color: {TEXT_MUTED};
                border: 1px solid {BORDER_GLASS};
                border-radius: 8px;
                padding: 0 18px;
            }}
            QPushButton:hover {{
                background-color: {GLASS_HOVER_CSS};
                color: {TEXT_PRIMARY};
            }}
            """
        )
        cancel_btn.clicked.connect(self.reject)
        footer.addWidget(cancel_btn)

        save_btn = QPushButton("Get Started" if self.first_run else "Save Changes")
        save_btn.setFixedHeight(34)
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.setDefault(True)
        save_btn.setFont(make_crisp_font(self.font_family, 15, spacing=0.9))
        save_btn.setStyleSheet(
            f"""
            QPushButton {{
                background-color: {ACCENT};
                color: #0A0A0A;
                border: none;
                border-radius: 8px;
                padding: 0 20px;
            }}
            QPushButton:hover {{
                background-color: {ACCENT_HOVER};
            }}
            QPushButton:pressed {{
                background-color: {ACCENT_PRESSED};
            }}
            """
        )
        save_btn.clicked.connect(self._save)
        footer.addWidget(save_btn)
        shell_layout.addLayout(footer)

    def _section_label(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setFont(make_crisp_font(self.font_family, 12, spacing=1.6))
        lbl.setStyleSheet(
            f"""
            color: {TEXT_MUTED};
            margin-top: 10px;
            margin-bottom: 4px;
            margin-left: 2px;
            background: transparent;
            """
        )
        return lbl

    def _card(self) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("Card")
        card.setStyleSheet(
            f"""
            QFrame#Card {{
                background-color: {GLASS_CARD};
                border: 1px solid {BORDER_CARD};
                border-radius: 10px;
            }}
            """
        )
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(8)
        return card, lay

    def _divider(self) -> QFrame:
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background-color: {BORDER_DIVIDER}; border: none;")
        return line

    def _add_row(self, layout: QVBoxLayout, label_text: str, widget: QWidget):
        row = QHBoxLayout()
        lbl = QLabel(label_text)
        lbl.setFont(make_crisp_font(self.font_family, 15, spacing=0.7))
        lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; background: transparent;")
        row.addWidget(lbl)
        row.addStretch()
        row.addWidget(widget)
        layout.addLayout(row)

    def _toggle_key_visibility(self):
        if self.key_input.echoMode() == QLineEdit.EchoMode.Password:
            self.key_input.setEchoMode(QLineEdit.EchoMode.Normal)
            self.show_key_btn.setText("Hide")
        else:
            self.key_input.setEchoMode(QLineEdit.EchoMode.Password)
            self.show_key_btn.setText("Show")

    def _save(self):
        api_key = self.key_input.text().strip()
        if not api_key:
            self.error_label.setText("Please enter a valid Gemini API key before continuing.")
            self.error_label.setVisible(True)
            self.key_input.setFocus()
            return

        self.result_config = {
            **self.config,
            "api_key": api_key,
            "listen_mode": LABEL_TO_LISTEN_MODE.get(self.listen_combo.currentText(), "hands_free"),
            "mic_sensitivity": LABEL_TO_SENSITIVITY.get(self.sens_combo.currentText(), "medium"),
            "wake_word": self.wake_input.text().strip().lower(),
            "ptt_key": LABEL_TO_PTT.get(self.ptt_combo.currentText(), "ctrl_r"),
            "voice_replies": self.voice_toggle.isChecked(),
            "tts_voice": LABEL_TO_TTS_VOICE.get(self.tts_combo.currentText(), "en-US-AndrewNeural"),
            "gemini_model": self.gemini_combo.currentText().strip() or GEMINI_MODELS[0],
            "whisper_model": self.whisper_combo.currentText().strip() or WHISPER_MODELS[0],
            "dry_run": self.dry_toggle.isChecked(),
        }
        save_config(self.result_config)
        self.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self._drag_pos is not None and bool(event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, _event):
        self._drag_pos = None


# ---------------------------------------------------------------------------
# Monochrome Black & White Glass Floating HUD (Zero-Blur Painted Shadow)
# ---------------------------------------------------------------------------


class UIBridge(QObject):
    """Thread-safe signal bridge from background audio/agent threads to Qt GUI."""

    status_changed = Signal(str, str, str, object)


class FloatingHUD(QWidget):
    """Crisp translucent black & white glass bottom voice pill."""

    PILL_W = 456
    PILL_H = 58
    PAD = 12

    def __init__(self, font_family: str, app_icon: QIcon, on_toggle_mute, on_setup, on_close):
        super().__init__()
        self.font_family = font_family
        self.on_toggle_mute = on_toggle_mute
        self.on_setup = on_setup
        self.on_close = on_close
        self._drag_pos: QPoint | None = None
        self._closing = False

        self.setWindowTitle("Hypee")
        if not app_icon.isNull():
            self.setWindowIcon(app_icon)

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(self.PILL_W + self.PAD * 2, self.PILL_H + self.PAD * 2)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(self.PAD, self.PAD, self.PAD, self.PAD)

        self.pill = QFrame()
        self.pill.setObjectName("Pill")
        self.pill.setFixedSize(self.PILL_W, self.PILL_H)
        self.pill.setStyleSheet(
            f"""
            QFrame#Pill {{
                background: {GLASS_HUD_GRAD};
                border: 1px solid {BORDER_GLASS};
                border-top: 1px solid {BORDER_SPECULAR};
                border-radius: 29px;
            }}
            """
        )
        outer.addWidget(self.pill)

        row = QHBoxLayout(self.pill)
        row.setContentsMargins(18, 0, 12, 0)
        row.setSpacing(12)

        self.waveform = WaveformWidget()
        row.addWidget(self.waveform, 0, Qt.AlignmentFlag.AlignVCenter)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 7, 0, 7)
        text_col.setSpacing(0)

        self.title_lbl = QLabel("Loading speech model...")
        self.title_lbl.setFont(make_crisp_font(self.font_family, 18, spacing=0.9))
        self.title_lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; background: transparent;")

        self.sub_lbl = QLabel("Preparing local Whisper engine")
        self.sub_lbl.setFont(make_crisp_font(self.font_family, 12, spacing=0.7))
        self.sub_lbl.setStyleSheet(f"color: {TEXT_MUTED}; background: transparent;")

        text_col.addWidget(self.title_lbl)
        text_col.addWidget(self.sub_lbl)
        row.addLayout(text_col, 1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(4)

        self.mic_btn = IconButton("mic", size=30)
        self.mic_btn.clicked.connect(self.on_toggle_mute)
        btn_row.addWidget(self.mic_btn)

        self.setup_btn = IconButton("sliders", size=30)
        self.setup_btn.clicked.connect(self.on_setup)
        btn_row.addWidget(self.setup_btn)

        self.close_btn = IconButton("close", size=30)
        self.close_btn.clicked.connect(self.close)
        btn_row.addWidget(self.close_btn)

        row.addLayout(btn_row)

        self._position_bottom_center()

        self._anim_timer = QTimer(self)
        self._anim_timer.timeout.connect(self.waveform.step_animation)
        self._anim_timer.start(33)

    def paintEvent(self, _event):
        painter = QPainter(self)
        paint_soft_shadow(painter, QRectF(self.pill.geometry()), radius=29.0)

    def _position_bottom_center(self):
        screen = QApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            x = geo.x() + (geo.width() - self.width()) // 2
            y = geo.y() + geo.height() - self.height() - 18
            self.move(x, y)

    def set_level(self, rms: float):
        self.waveform.live_rms = rms

    def apply_status(self, state: str, title: str, sub: str, muted: object):
        if self._closing:
            return
        self.waveform.state = state
        fm_title = QFontMetrics(self.title_lbl.font())
        fm_sub = QFontMetrics(self.sub_lbl.font())
        self.title_lbl.setText(fm_title.elidedText(title, Qt.TextElideMode.ElideRight, 270))
        self.sub_lbl.setText(fm_sub.elidedText(sub, Qt.TextElideMode.ElideRight, 270))
        if muted is not None:
            self.mic_btn.set_muted(bool(muted))

    def _shutdown_once(self):
        if self._closing:
            return
        self._closing = True
        self._anim_timer.stop()
        self.on_close()

    def closeEvent(self, event):
        """Ensures closing from the pill X, taskbar preview, or Alt+F4 exits completely."""
        self._shutdown_once()
        event.accept()
        QApplication.quit()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self._drag_pos is not None and bool(event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, _event):
        self._drag_pos = None


# ---------------------------------------------------------------------------
# Main Voice, Memory & Native Function-Calling Controller
# ---------------------------------------------------------------------------


class HypeeApp:
    def __init__(self, config: dict, font_family: str, app_icon: QIcon):
        self.config = config.copy()
        self.font_family = font_family
        self.app_icon = app_icon
        self.client = genai.Client(api_key=self.config["api_key"])
        self.whisper: WhisperModel | None = None
        self.watcher = ScreenWatcher()
        self.speaker = VoiceSpeaker()

        # Rolling 5-turn conversation memory: list of (user_text, assistant_reply)
        self.memory: deque[tuple[str, str]] = deque(maxlen=5)

        self.shutting_down = False
        self.agent_stop = threading.Event()
        self.agent_busy = threading.Event()
        self.setup_open = False
        self.mic_muted = False

        self.stream: sd.InputStream | None = None
        self.ptt_recording = False
        self.ptt_chunks: list[np.ndarray] = []

        self.pre_buffer: deque[np.ndarray] = deque(maxlen=6)
        self.speech_chunks: list[np.ndarray] = []
        self.in_speech = False
        self.silence_blocks = 0

        self.ptt_label, self.ptt_key = PTT_KEYS[self.config["ptt_key"]]
        self.rms_threshold = MIC_SENSITIVITIES[self.config["mic_sensitivity"]][1]

        self.bridge = UIBridge()
        self.hud = FloatingHUD(
            font_family=self.font_family,
            app_icon=self.app_icon,
            on_toggle_mute=self.toggle_mute,
            on_setup=self.open_setup,
            on_close=self.shutdown,
        )
        self.bridge.status_changed.connect(self.hud.apply_status)
        self.listener = keyboard.Listener(on_press=self._on_press, on_release=self._on_release)

    def start(self):
        self.hud.show()
        self.listener.start()
        self._start_whisper_load(self.config["whisper_model"])

    def shutdown(self):
        if self.shutting_down:
            return
        self.shutting_down = True
        self.mic_muted = True
        self.agent_stop.set()
        self.speaker.stop()
        try:
            self.listener.stop()
        except Exception:
            pass
        self._stop_stream()

    def _emit_status(self, state: str, title: str, sub: str, muted: bool | None = None):
        if self.shutting_down:
            return
        self.bridge.status_changed.emit(state, title, sub, muted)

    def _stop_stream(self):
        stream = self.stream
        self.stream = None
        if stream is not None:
            for action in (stream.abort, stream.stop, stream.close):
                try:
                    action()
                except Exception:
                    pass
        self.in_speech = False
        self.silence_blocks = 0
        self.speech_chunks = []
        self.pre_buffer.clear()
        self.hud.set_level(0.0)

    def _start_hands_free_stream(self):
        self._stop_stream()
        if self.shutting_down or self.config["listen_mode"] != "hands_free":
            return
        try:
            self.stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
                blocksize=BLOCK_SIZE,
                callback=self._hands_free_callback,
            )
            self.stream.start()
        except Exception as e:
            print(f"[MIC ERROR] {e}")
            self._emit_status("error", "Microphone unavailable", str(e))

    def _start_whisper_load(self, model_name: str):
        self.whisper = None
        self._stop_stream()
        self._emit_status("loading", f"Loading {model_name}...", "One-time download if not cached")
        threading.Thread(target=self._load_whisper, args=(model_name,), daemon=True).start()

    def _load_whisper(self, model_name: str):
        try:
            print(f"Loading faster-whisper '{model_name}' (CPU int8)...")
            model = WhisperModel(model_name, device="cpu", compute_type="int8", cpu_threads=4)
            if self.shutting_down:
                return
            self.whisper = model
            if self.config["listen_mode"] == "hands_free":
                self._start_hands_free_stream()
            mode = "Dry-Run" if self.config["dry_run"] else "Live"
            print(f"Hypee ready ({mode} • {self.config['listen_mode']}).")
            self._reset_hud()
        except Exception as e:
            print(f"[WHISPER ERROR] {e}")
            self._emit_status("error", "Whisper failed to load", str(e))

    def toggle_mute(self):
        if self.shutting_down or self.whisper is None or self.agent_busy.is_set():
            return
        self.mic_muted = not self.mic_muted
        self.in_speech = False
        self.speech_chunks = []
        self.hud.set_level(0.0)
        self._reset_hud()

    def open_setup(self):
        if self.shutting_down or self.setup_open or self.ptt_recording or self.agent_busy.is_set():
            return

        self.setup_open = True
        self._stop_stream()
        try:
            dialog = SetupDialog(
                self.config,
                font_family=self.font_family,
                app_icon=self.app_icon,
                first_run=False,
                parent=self.hud,
            )
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
            updated = dialog.result_config if accepted else None
        finally:
            self.setup_open = False

        if self.shutting_down:
            return

        if not updated:
            if self.config["listen_mode"] == "hands_free" and self.whisper is not None:
                self._start_hands_free_stream()
            return

        old_key = self.config["api_key"]
        old_whisper = self.config["whisper_model"]
        self.config = updated
        self.ptt_label, self.ptt_key = PTT_KEYS[self.config["ptt_key"]]
        self.rms_threshold = MIC_SENSITIVITIES[self.config["mic_sensitivity"]][1]

        if self.config["api_key"] != old_key:
            self.client = genai.Client(api_key=self.config["api_key"])

        if self.config["whisper_model"] != old_whisper:
            self._start_whisper_load(self.config["whisper_model"])
        else:
            if self.config["listen_mode"] == "hands_free":
                self._start_hands_free_stream()
            self._reset_hud()

        print(f"[CONFIG] Setup saved to {get_config_path()}")

    def _hands_free_callback(self, indata, _frames, _time_info, _status):
        if (
            self.shutting_down
            or self.mic_muted
            or self.setup_open
            or self.agent_busy.is_set()
            or self.whisper is None
        ):
            self.in_speech = False
            self.silence_blocks = 0
            self.speech_chunks = []
            self.pre_buffer.clear()
            self.hud.set_level(0.0)
            return

        chunk = indata[:, 0].copy()
        rms = float(np.sqrt(np.mean(chunk * chunk)))
        self.hud.set_level(rms)

        if rms >= self.rms_threshold:
            if not self.in_speech:
                self.in_speech = True
                self.speech_chunks = list(self.pre_buffer)
                self._emit_status("hearing", "Listening...", "Pause when finished")
            self.speech_chunks.append(chunk)
            self.silence_blocks = 0
        elif self.in_speech:
            self.speech_chunks.append(chunk)
            self.silence_blocks += 1

            if self.silence_blocks >= 9 or len(self.speech_chunks) >= 120:
                audio = np.concatenate(self.speech_chunks, axis=0)
                self.in_speech = False
                self.silence_blocks = 0
                self.speech_chunks = []
                self.pre_buffer.clear()
                self.hud.set_level(0.0)

                if len(audio) >= int(SAMPLE_RATE * 0.45):
                    self.agent_busy.set()
                    threading.Thread(target=self._transcribe_and_run, args=(audio,), daemon=True).start()
                else:
                    self._reset_hud()
        else:
            self.pre_buffer.append(chunk)

    def _ptt_audio_callback(self, indata, _frames, _time_info, _status):
        if self.ptt_recording and not self.shutting_down:
            chunk = indata[:, 0].copy()
            self.ptt_chunks.append(chunk)
            self.hud.set_level(float(np.sqrt(np.mean(chunk * chunk))))

    def _on_press(self, key):
        if self.shutting_down or self.setup_open:
            return

        if self.config["listen_mode"] != "push_to_talk" or self.mic_muted:
            return

        if key == self.ptt_key and not self.ptt_recording:
            if self.whisper is None or self.agent_busy.is_set():
                return
            self.ptt_recording = True
            self.ptt_chunks = []
            try:
                self.stream = sd.InputStream(
                    samplerate=SAMPLE_RATE,
                    channels=1,
                    dtype="float32",
                    callback=self._ptt_audio_callback,
                )
                self.stream.start()
                self._emit_status("hearing", "Listening...", f"Release {self.ptt_label} to run")
            except Exception as e:
                self.ptt_recording = False
                print(f"[MIC ERROR] {e}")
                self._emit_status("error", "Microphone error", str(e))

    def _on_release(self, key):
        if self.shutting_down or self.config["listen_mode"] != "push_to_talk":
            return

        if key == self.ptt_key and self.ptt_recording:
            self.ptt_recording = False
            self._stop_stream()

            if not self.ptt_chunks:
                self._reset_hud()
                return

            audio = np.concatenate(self.ptt_chunks, axis=0)
            if len(audio) < int(SAMPLE_RATE * 0.3):
                self._reset_hud()
                return

            self.agent_busy.set()
            threading.Thread(target=self._transcribe_and_run, args=(audio,), daemon=True).start()

    def _extract_command(self, raw_text: str) -> str:
        clean = raw_text.strip()
        normalized = re.sub(r"[^a-z0-9\s]", "", clean.lower()).strip()

        if len(normalized) < 3 or normalized in IGNORED_PHRASES:
            return ""

        wake_word = str(self.config.get("wake_word", "")).strip().lower()
        if wake_word:
            match = re.search(rf"\b{re.escape(wake_word)}\b[\s,.:;-]*(.*)", clean, flags=re.IGNORECASE)
            if not match:
                print(f"[IGNORED - no wake word '{wake_word}'] {clean}")
                return ""
            command = match.group(1).strip()
            if len(re.sub(r"[^a-z0-9]", "", command.lower())) < 3:
                return ""
            return command

        return clean

    def _transcribe_and_run(self, audio: np.ndarray):
        if self.shutting_down:
            self.agent_busy.clear()
            return

        self.agent_stop.clear()
        try:
            whisper = self.whisper
            if whisper is None or self.shutting_down:
                return

            peak = float(np.max(np.abs(audio)))
            if peak > 0.003:
                gain = min(6.0, 0.85 / peak)
                audio = np.clip(audio * gain, -1.0, 1.0)

            self._emit_status("thinking", "Transcribing...", "Processing locally")
            segments, _ = whisper.transcribe(
                audio,
                language="en",
                beam_size=3,
                vad_filter=False,
                without_timestamps=True,
                condition_on_previous_text=False,
                initial_prompt=(
                    "Windows desktop voice commands: Hypee, open Notepad, Chrome, YouTube, "
                    "VS Code, set volume, mute, pause music, next track, battery status, "
                    "read clipboard, find file, what is on my screen, scroll down."
                ),
            )
            if self.shutting_down or self.agent_stop.is_set():
                return

            raw_text = " ".join(seg.text.strip() for seg in segments).strip()
            print(f"[RAW HEARD] {raw_text!r}")

            goal = self._extract_command(raw_text)
            if not goal:
                return

            print(f"\n[USER] {goal}")
            reply = self._run_agent(goal)

            if reply and not self.shutting_down and not self.agent_stop.is_set():
                print(f"[HYPEE] {reply}")
                self.memory.append((goal, reply))
                if self.config.get("voice_replies", True):
                    self._emit_status("speaking", "Hypee", clean_speech_text(reply))
                    self.speaker.speak(reply, str(self.config["tts_voice"]), self.agent_stop)
                else:
                    self._emit_status("idle", "Hypee", clean_speech_text(reply))
                    self.agent_stop.wait(2.2)
        except Exception as e:
            print(f"[ERROR] {e}")
            if not self.shutting_down:
                self._emit_status("error", "Something went wrong", str(e))
                self.agent_stop.wait(2.0)
        finally:
            if not self.shutting_down:
                self.agent_stop.wait(0.55)
            self.pre_buffer.clear()
            self.agent_busy.clear()
            if not self.shutting_down:
                self._reset_hud()

    @staticmethod
    def _extract_response_text(response) -> str:
        """Reads final assistant text while skipping internal thought parts."""
        parts_text: list[str] = []
        candidates = getattr(response, "candidates", None) or []
        if candidates and getattr(candidates[0], "content", None):
            for part in getattr(candidates[0].content, "parts", None) or []:
                if getattr(part, "thought", False):
                    continue
                if getattr(part, "text", None):
                    parts_text.append(part.text)
        joined = " ".join(t.strip() for t in parts_text if t.strip()).strip()
        if joined:
            return joined
        return (getattr(response, "text", None) or "").strip()

    @staticmethod
    def _make_function_response_part(fc, payload: dict) -> types.Part:
        fc_id = getattr(fc, "id", None)
        if fc_id:
            try:
                return types.Part.from_function_response(name=fc.name, response=payload, id=fc_id)
            except TypeError:
                pass
        return types.Part.from_function_response(name=fc.name, response=payload)

    def _inspect_screen_tool(self, focus: str) -> str:
        self._emit_status("thinking", "Looking at screen...", focus)
        jpeg_bytes = self.watcher.capture_jpeg()
        if self.shutting_down or self.agent_stop.is_set():
            return "Cancelled."

        vision_model = str(self.config["gemini_model"])
        v_kwargs: dict = {"temperature": 0.0}
        if "2.5" in vision_model and "flash" in vision_model.lower():
            v_kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=0)

        vision_prompt = (
            f"Analyze this Windows screenshot for: {focus}\n"
            "Be concise and accurate. If locating clickable buttons or fields, provide their "
            "center coordinates on a 0-1000 normalized grid (0,0 top-left; 1000,1000 bottom-right)."
        )
        resp = self.client.models.generate_content(
            model=vision_model,
            contents=[
                vision_prompt,
                types.Part.from_bytes(data=jpeg_bytes, mime_type="image/jpeg"),
            ],
            config=types.GenerateContentConfig(**v_kwargs),
        )
        return self._extract_response_text(resp) or "Could not read screen content."

    def _run_ui_action_tool(self, args: dict, dry_run: bool) -> str:
        action = str(args.get("action", "")).strip().lower()
        prefix = "Dry-run preview" if dry_run else "Executed"

        if action in ("click", "double_click"):
            x_norm = float(args.get("x", 0))
            y_norm = float(args.get("y", 0))
            if not (0 <= x_norm <= 1000 and 0 <= y_norm <= 1000):
                return "Invalid coordinates (must be 0-1000)."
            x, y = norm_to_screen(x_norm, y_norm)
            if not dry_run and not self.agent_stop.is_set():
                pg = get_pyautogui()
                pg.doubleClick(x, y) if action == "double_click" else pg.click(x, y)
            return f"{prefix}: {action} at ({x}, {y})."

        if action == "type":
            text = str(args.get("text", ""))
            if any(bad in text.lower() for bad in BLOCKED_SUBSTRINGS):
                return "Blocked unsafe text input."
            if not dry_run and not self.agent_stop.is_set():
                get_pyautogui().write(text, interval=0.015)
            return f"{prefix}: typed {text[:60]!r}."

        if action == "press":
            key = str(args.get("keys", "")).strip().lower()
            if not key:
                return "Missing key name."
            if not dry_run and not self.agent_stop.is_set():
                get_pyautogui().press(key)
            return f"{prefix}: pressed {key}."

        if action == "hotkey":
            raw_keys = str(args.get("keys", ""))
            keys = [k.lower() for k in raw_keys.replace("+", " ").split() if k.strip()]
            if not keys:
                return "Missing hotkey combination."
            if not dry_run and not self.agent_stop.is_set():
                get_pyautogui().hotkey(*keys)
            return f"{prefix}: hotkey {' + '.join(keys)}."

        if action == "scroll":
            amount = int(float(args.get("amount", 0)))
            if not dry_run and not self.agent_stop.is_set():
                get_pyautogui().scroll(amount)
            return f"{prefix}: scrolled {amount}."

        return f"Unsupported UI action '{action}'."

    def _dispatch_tool(self, name: str, args: dict, dry_run: bool) -> dict:
        print(f"[TOOL] {name}({args})")
        try:
            if name == "open_app_or_url":
                target = str(args.get("target", "")).strip()
                if not target or any(bad in target.lower() for bad in BLOCKED_SUBSTRINGS):
                    return {"error": "Blocked or empty target."}
                self._emit_status("thinking", f"Opening {target}...", "Direct launch")
                if dry_run:
                    return {"result": f"Dry-run preview: would open '{target}'."}
                ok = launch_target(target)
                return {"result": f"Opened '{target}'." if ok else f"Could not find '{target}'."}

            if name == "control_volume":
                action = str(args.get("action", "get"))
                level = int(float(args.get("level", -1)))
                self._emit_status("thinking", "Adjusting volume...", action)
                return {"result": os_control_volume(action, level, dry_run=dry_run)}

            if name == "control_brightness":
                action = str(args.get("action", "get"))
                level = int(float(args.get("level", -1)))
                self._emit_status("thinking", "Adjusting brightness...", action)
                return {"result": os_control_brightness(action, level, dry_run=dry_run)}

            if name == "control_media":
                action = str(args.get("action", "play_pause"))
                self._emit_status("thinking", "Media control...", action)
                return {"result": os_control_media(action, dry_run=dry_run)}

            if name == "get_system_status":
                self._emit_status("thinking", "Checking PC stats...", "Reading local sensors")
                return os_get_system_status()

            if name == "clipboard_tool":
                action = str(args.get("action", "read"))
                text = str(args.get("text", ""))
                self._emit_status("thinking", "Clipboard...", action)
                return {"result": os_clipboard(action, text, dry_run=dry_run)}

            if name == "search_files":
                query = str(args.get("query", ""))
                folder = str(args.get("folder", "all"))
                self._emit_status("thinking", f"Searching files...", query)
                files = os_search_files(query, folder)
                return {"matches": files, "count": len(files)}

            if name == "web_search":
                query = str(args.get("query", "")).strip()
                if not query:
                    return {"error": "Empty search query."}
                self._emit_status("thinking", "Searching web...", query)
                if dry_run:
                    return {"result": f"Dry-run preview: would search Google for '{query}'."}
                url = f"https://www.google.com/search?q={urllib.parse.quote_plus(query)}"
                webbrowser.open(url)
                return {"result": f"Opened Google search for '{query}'."}

            if name == "inspect_screen":
                focus = str(args.get("focus", "describe the screen"))
                return {"screen_analysis": self._inspect_screen_tool(focus)}

            if name == "ui_action":
                act = str(args.get("action", "action"))
                self._emit_status("thinking", f"UI: {act}...", "Executing")
                return {"result": self._run_ui_action_tool(args, dry_run=dry_run)}

            if name == "clear_memory":
                self.memory.clear()
                return {"result": "Conversation memory cleared."}

            return {"error": f"Unknown tool '{name}'."}
        except Exception as e:
            return {"error": str(e)}

    def _run_agent(self, goal: str) -> str:
        dry_run = bool(self.config["dry_run"])
        gemini_model = str(self.config["gemini_model"])
        max_steps = int(self.config.get("max_steps", 6))

        config_kwargs: dict = {
            "system_instruction": SYSTEM_PROMPT,
            "temperature": 0.2,
            "tools": GEMINI_TOOLS,
            "automatic_function_calling": types.AutomaticFunctionCallingConfig(disable=True),
        }
        if "2.5" in gemini_model and "flash" in gemini_model.lower():
            config_kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=0)
        gen_config = types.GenerateContentConfig(**config_kwargs)

        # Build contents with 5-turn rolling conversation memory + live window context
        contents: list[types.Content] = []
        for past_user, past_assistant in self.memory:
            contents.append(types.Content(role="user", parts=[types.Part.from_text(text=past_user)]))
            contents.append(
                types.Content(role="model", parts=[types.Part.from_text(text=past_assistant)])
            )

        active_win = get_active_window_title()
        mode_tag = "DRY-RUN" if dry_run else "LIVE"
        user_msg = f"[Active Window: {active_win} | Mode: {mode_tag}]\nUser: {goal}"
        contents.append(types.Content(role="user", parts=[types.Part.from_text(text=user_msg)]))

        for _step in range(1, max_steps + 1):
            if self.shutting_down or self.agent_stop.is_set():
                return ""

            self._emit_status("thinking", goal, "Thinking...")
            response = self.client.models.generate_content(
                model=gemini_model,
                contents=contents,
                config=gen_config,
            )

            if self.shutting_down or self.agent_stop.is_set():
                return ""

            function_calls = getattr(response, "function_calls", None) or []
            if not function_calls:
                return self._extract_response_text(response)

            # Append full model content verbatim to preserve any thought signatures
            candidates = getattr(response, "candidates", None) or []
            if candidates and getattr(candidates[0], "content", None):
                contents.append(candidates[0].content)

            fn_parts: list[types.Part] = []
            for fc in function_calls:
                if self.shutting_down or self.agent_stop.is_set():
                    return ""
                result = self._dispatch_tool(fc.name, dict(fc.args or {}), dry_run=dry_run)
                print(f"[TOOL RESULT] {result}")
                fn_parts.append(self._make_function_response_part(fc, result))

            contents.append(types.Content(role="user", parts=fn_parts))

        return "Done."

    def _reset_hud(self):
        if self.shutting_down:
            return
        mode = "Dry-Run" if self.config["dry_run"] else "Live"
        if self.mic_muted:
            self._emit_status("muted", "Muted", f"{mode} • Click mic to resume", muted=True)
            return

        if self.config["listen_mode"] == "hands_free":
            wake = str(self.config.get("wake_word", "")).strip()
            title = "Listening" if not wake else f"Say '{wake}...'"
            self._emit_status("idle", title, f"{mode} • Speak naturally", muted=False)
        else:
            self._emit_status(
                "idle",
                f"Hold {self.ptt_label}",
                f"{mode} • Release to run",
                muted=False,
            )


if __name__ == "__main__":
    if not ensure_single_instance():
        print("Hypee is already running.")
        sys.exit(0)

    parser = argparse.ArgumentParser(description="Hypee voice desktop assistant.")
    parser.add_argument("--setup", action="store_true", help="Force the setup dialog on launch")
    parser.add_argument("--dry-run", action="store_true", help="Override saved mode to dry-run for this session")
    parser.add_argument("--live", action="store_true", help="Override saved mode to live for this session")
    args = parser.parse_args()

    if sys.platform == "win32" and not getattr(sys, "frozen", False):
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Hypee.VoiceAssistant.1")

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    qt_app = QApplication(sys.argv)
    qt_app.setQuitOnLastWindowClosed(False)

    app_icon = load_app_icon()
    if not app_icon.isNull():
        qt_app.setWindowIcon(app_icon)

    get_pyautogui()

    bebas_font = resolve_bebas_font()
    print(f"[UI] Active font: {bebas_font}")

    config = load_config()

    if args.setup or not config.get("api_key"):
        setup = SetupDialog(config, font_family=bebas_font, app_icon=app_icon, first_run=True)
        if setup.exec() != QDialog.DialogCode.Accepted or not setup.result_config:
            sys.exit(0)
        config = setup.result_config

    if args.dry_run:
        config["dry_run"] = True
    elif args.live:
        config["dry_run"] = False

    controller = HypeeApp(config, font_family=bebas_font, app_icon=app_icon)
    qt_app.aboutToQuit.connect(controller.shutdown)
    controller.start()

    exit_code = qt_app.exec()
    controller.shutdown()
    os._exit(exit_code)