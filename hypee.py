import argparse
import ctypes
import io
import json
import math
import os
import re
import sys
import threading
import time
import urllib.request
import webbrowser
from collections import deque
from pathlib import Path

import mss
import numpy as np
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

GEMINI_MODELS = ("gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.5-pro")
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
    "dry_run": True,
    "max_steps": 6,
}

SYSTEM_PROMPT = """You are a precise, minimal Windows desktop assistant.
Execute ONLY what the user explicitly asked for—nothing extra.
Output ONLY plain-text commands, one per line. Do not explain, number, or use markdown fences.

Coordinates use a 0-1000 normalized grid (0,0 is top-left; 1000,1000 is bottom-right).

Allowed commands:
click X Y
double_click X Y
type TEXT
press KEY
hotkey KEY1 KEY2
scroll AMOUNT
wait SECONDS
done

STRICT RULES:
1. Do ONLY the exact task requested. Never add extra clicks, never click to focus a window you just opened, and never do follow-up actions the user did not ask for.
2. Prefer Windows keyboard shortcuts over mouse clicks. To open an app, output:
   hotkey win r
   wait 0.4
   type appname
   press enter
   done
3. If your commands finish the user's request (opening an app, pressing a shortcut, scrolling, typing), ALWAYS put `done` on the last line so execution stops immediately in 1 step.
4. NEVER repeat a command or re-open an app already listed in Recent actions.
5. Only use `click X Y` when the user explicitly asks to click a specific visible button, link, or field. Never guess coordinates or click empty space.
6. If the requested action is already complete on screen, output ONLY:
   done"""

BLOCKED_SUBSTRINGS = ("rm -rf", "sudo ", "mkfs", "format ", "del /f", "shutdown")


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


def resolve_bebas_font() -> str:
    """Loads Bebas Neue from ./fonts, system fonts, or auto-caches it once from Google Fonts."""
    search_dirs = [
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
    return cfg


def save_config(cfg: dict) -> Path:
    path = get_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return path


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

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Dialog
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(486)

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

        root = QVBoxLayout(self.shell)
        root.setContentsMargins(22, 18, 22, 20)
        root.setSpacing(0)

        # --- Header ---
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 10)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("Welcome to Hypee" if self.first_run else "Setup")
        title.setFont(make_crisp_font(self.font_family, 26, spacing=1.2))
        title.setStyleSheet(f"color: {TEXT_PRIMARY}; background: transparent;")
        title_col.addWidget(title)

        sub_text = (
            "Add your Gemini API key to get started. Saved locally on your PC."
            if self.first_run
            else "Voice, model, and execution preferences"
        )
        subtitle = QLabel(sub_text)
        subtitle.setFont(make_crisp_font(self.font_family, 13, spacing=0.7))
        subtitle.setStyleSheet(f"color: {TEXT_MUTED}; background: transparent;")
        title_col.addWidget(subtitle)

        header.addLayout(title_col, 1)

        close_btn = IconButton("close", size=28)
        close_btn.clicked.connect(self.reject)
        header.addWidget(close_btn, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(header)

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

        # --- Section 2: Voice & Listening ---
        root.addWidget(self._section_label("VOICE & LISTENING"))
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

        self._add_row(voice_lay, "Input Mode", self.listen_combo)
        voice_lay.addWidget(self._divider())
        self._add_row(voice_lay, "Mic Sensitivity", self.sens_combo)
        voice_lay.addWidget(self._divider())
        self._add_row(voice_lay, "Push-to-Talk Key", self.ptt_combo)
        voice_lay.addWidget(self._divider())
        self._add_row(voice_lay, "Wake Word", self.wake_input)
        root.addWidget(voice_card)

        # --- Section 3: Models ---
        root.addWidget(self._section_label("MODELS"))
        model_card, model_lay = self._card()

        self.gemini_combo = GlassComboBox(
            list(GEMINI_MODELS),
            self.config.get("gemini_model", GEMINI_MODELS[0]),
            self.font_family,
        )
        self.whisper_combo = GlassComboBox(
            list(WHISPER_MODELS),
            self.config.get("whisper_model", WHISPER_MODELS[0]),
            self.font_family,
        )

        self._add_row(model_lay, "Vision Planner", self.gemini_combo)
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
        dry_sub = QLabel("Preview planned commands without clicking or typing")
        dry_sub.setFont(make_crisp_font(self.font_family, 12, spacing=0.6))
        dry_sub.setStyleSheet(f"color: {TEXT_MUTED}; background: transparent;")
        dry_text.addWidget(dry_title)
        dry_text.addWidget(dry_sub)
        dry_row.addLayout(dry_text, 1)

        self.dry_toggle = GlassToggle(checked=bool(self.config.get("dry_run", True)))
        dry_row.addWidget(self.dry_toggle)
        safety_lay.addLayout(dry_row)
        root.addWidget(safety_card)

        # --- Footer Buttons ---
        footer = QHBoxLayout()
        footer.setContentsMargins(0, 18, 0, 0)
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
        root.addLayout(footer)

    def _section_label(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setFont(make_crisp_font(self.font_family, 12, spacing=1.6))
        lbl.setStyleSheet(
            f"""
            color: {TEXT_MUTED};
            margin-top: 11px;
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

    def __init__(self, font_family: str, on_toggle_mute, on_setup, on_close):
        super().__init__()
        self.font_family = font_family
        self.on_toggle_mute = on_toggle_mute
        self.on_setup = on_setup
        self.on_close = on_close
        self._drag_pos: QPoint | None = None

        self.setWindowTitle("Hypee")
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
        self.close_btn.clicked.connect(self._handle_close)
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
        self.waveform.state = state
        fm_title = QFontMetrics(self.title_lbl.font())
        fm_sub = QFontMetrics(self.sub_lbl.font())
        self.title_lbl.setText(fm_title.elidedText(title, Qt.TextElideMode.ElideRight, 270))
        self.sub_lbl.setText(fm_sub.elidedText(sub, Qt.TextElideMode.ElideRight, 270))
        if muted is not None:
            self.mic_btn.set_muted(bool(muted))

    def _handle_close(self):
        self._anim_timer.stop()
        self.on_close()
        self.close()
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
# Screen Capture & Action Executor
# ---------------------------------------------------------------------------


class ScreenWatcher:
    """Thread-safe screen capture with JPEG compression."""

    def __init__(self, target_size=(1024, 576)):
        self.target_size = target_size

    def capture_jpeg(self) -> bytes:
        with mss.MSS() as sct:
            monitor = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
            raw = sct.grab(monitor)
        img = Image.frombytes("RGB", raw.size, raw.rgb)
        img = img.resize(self.target_size, Image.Resampling.BILINEAR)

        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=72)
        return buf.getvalue()


def norm_to_screen(x_norm: float, y_norm: float) -> tuple[int, int]:
    pg = get_pyautogui()
    sw, sh = pg.size()
    x = max(1, min(sw - 2, int((x_norm / 1000.0) * sw)))
    y = max(1, min(sh - 2, int((y_norm / 1000.0) * sh)))
    return x, y


def execute_line(line: str, dry_run: bool, on_status) -> tuple[str, bool]:
    line = line.strip()
    if not line or line.startswith("```"):
        return "continue", False

    cmd, _, arg = line.partition(" ")
    cmd = cmd.lower().strip()
    arg = arg.strip()

    if cmd == "done":
        print("[AGENT] Goal marked complete.")
        return "done", False

    pg = get_pyautogui()
    prefix = "Preview" if dry_run else "Running"

    try:
        if cmd in ("click", "double_click"):
            parts = arg.replace(",", " ").split()
            if len(parts) < 2:
                return "continue", False
            x_norm, y_norm = float(parts[0]), float(parts[1])
            if not (0 <= x_norm <= 1000 and 0 <= y_norm <= 1000):
                return "continue", False
            x, y = norm_to_screen(x_norm, y_norm)
            msg = f"{prefix}: {cmd} ({x}, {y})"
            print(f"[{prefix.upper()}] {cmd} ({x}, {y})")
            on_status(msg)
            if not dry_run:
                pg.doubleClick(x, y) if cmd == "double_click" else pg.click(x, y)
            return "continue", True

        elif cmd == "type":
            text = arg.strip('"')
            if any(bad in text.lower() for bad in BLOCKED_SUBSTRINGS):
                print(f"[BLOCKED] Unsafe text: {text!r}")
                on_status("Blocked unsafe command")
                return "done", False
            msg = f"{prefix}: type {text!r}"
            print(f"[{prefix.upper()}] type {text!r}")
            on_status(msg)
            if not dry_run:
                pg.write(text, interval=0.015)
            return "continue", True

        elif cmd == "press":
            key = arg.lower()
            msg = f"{prefix}: press {key}"
            print(f"[{prefix.upper()}] press {key}")
            on_status(msg)
            if not dry_run:
                pg.press(key)
            return "continue", True

        elif cmd == "hotkey":
            keys = [k.lower() for k in arg.replace("+", " ").split()]
            msg = f"{prefix}: {' + '.join(keys)}"
            print(f"[{prefix.upper()}] hotkey {'+'.join(keys)}")
            on_status(msg)
            if not dry_run and keys:
                pg.hotkey(*keys)
            return "continue", True

        elif cmd == "scroll":
            amount = int(float(arg))
            msg = f"{prefix}: scroll {amount}"
            print(f"[{prefix.upper()}] scroll {amount}")
            on_status(msg)
            if not dry_run:
                pg.scroll(amount)
            return "continue", True

        elif cmd == "wait":
            secs = min(5.0, max(0.1, float(arg)))
            msg = f"{prefix}: wait {secs}s"
            print(f"[{prefix.upper()}] wait {secs}s")
            on_status(msg)
            if not dry_run:
                time.sleep(secs)
            return "continue", False
    except Exception as e:
        print(f"[WARN] Skipped line {line!r}: {e}")

    return "continue", False


# ---------------------------------------------------------------------------
# Main Voice & Agent Controller
# ---------------------------------------------------------------------------


class HypeeApp:
    def __init__(self, config: dict, font_family: str):
        self.config = config.copy()
        self.font_family = font_family
        self.client = genai.Client(api_key=self.config["api_key"])
        self.whisper: WhisperModel | None = None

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
        self.agent_stop.set()
        self.listener.stop()
        self._stop_stream()

    def _emit_status(self, state: str, title: str, sub: str, muted: bool | None = None):
        self.bridge.status_changed.emit(state, title, sub, muted)

    def _stop_stream(self):
        stream = self.stream
        self.stream = None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
        self.in_speech = False
        self.silence_blocks = 0
        self.speech_chunks = []
        self.pre_buffer.clear()
        self.hud.set_level(0.0)

    def _start_hands_free_stream(self):
        self._stop_stream()
        if self.config["listen_mode"] != "hands_free":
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
        if self.whisper is None or self.agent_busy.is_set():
            return
        self.mic_muted = not self.mic_muted
        self.in_speech = False
        self.speech_chunks = []
        self.hud.set_level(0.0)
        self._reset_hud()

    def open_setup(self):
        if self.setup_open or self.ptt_recording or self.agent_busy.is_set():
            return

        self.setup_open = True
        self._stop_stream()
        try:
            dialog = SetupDialog(
                self.config,
                font_family=self.font_family,
                first_run=False,
                parent=self.hud,
            )
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
            updated = dialog.result_config if accepted else None
        finally:
            self.setup_open = False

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
        if self.mic_muted or self.setup_open or self.agent_busy.is_set() or self.whisper is None:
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
        if self.ptt_recording:
            chunk = indata[:, 0].copy()
            self.ptt_chunks.append(chunk)
            self.hud.set_level(float(np.sqrt(np.mean(chunk * chunk))))

    def _on_press(self, key):
        if self.setup_open:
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
        if self.config["listen_mode"] != "push_to_talk":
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
        self.agent_stop.clear()
        try:
            whisper = self.whisper
            if whisper is None:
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
                    "Windows desktop voice commands: open Notepad, Chrome, YouTube, "
                    "VS Code, Calculator, File Explorer, scroll up, scroll down, "
                    "close tab, new tab, search, click, type, press enter, Close Hypee, Close."
                ),
            )
            raw_text = " ".join(seg.text.strip() for seg in segments).strip()
            print(f"[RAW HEARD] {raw_text!r}")

            goal = self._extract_command(raw_text)
            if not goal:
                return

            print(f"\n[VOICE GOAL] {goal}")
            self._run_agent(goal)
        except Exception as e:
            print(f"[ERROR] {e}")
            self._emit_status("error", "Something went wrong", str(e))
            time.sleep(2.0)
        finally:
            time.sleep(0.8)
            self.pre_buffer.clear()
            self.agent_busy.clear()
            self._reset_hud()

    def _run_agent(self, goal: str):
        watcher = ScreenWatcher()
        history: list[str] = []
        dry_run = bool(self.config["dry_run"])
        gemini_model = str(self.config["gemini_model"])
        max_steps = int(self.config.get("max_steps", 6))
        client = self.client

        config_kwargs: dict = {
            "system_instruction": SYSTEM_PROMPT,
            "temperature": 0.0,
        }
        if "flash" in gemini_model.lower():
            config_kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=0)
        gen_config = types.GenerateContentConfig(**config_kwargs)

        for step in range(1, max_steps + 1):
            if self.agent_stop.is_set():
                break

            self._emit_status("thinking", goal, "Checking screen...")
            jpeg_bytes = watcher.capture_jpeg()

            recent = "\n".join(history[-10:]) if history else "None yet."
            prompt = (
                f"Goal: {goal}\n"
                f"Recent actions already executed (DO NOT repeat these):\n{recent}\n"
                "Output ONLY the remaining commands needed, or `done` if the goal is already complete."
            )

            print(f"--- Step {step} ---")
            stream = client.models.generate_content_stream(
                model=gemini_model,
                contents=[
                    prompt,
                    types.Part.from_bytes(data=jpeg_bytes, mime_type="image/jpeg"),
                ],
                config=gen_config,
            )

            buffer = ""
            finished = False
            did_any_action = False

            def update_cmd(cmd_text: str):
                self._emit_status("thinking", goal, cmd_text)

            for chunk in stream:
                if self.agent_stop.is_set():
                    break
                if not chunk.text:
                    continue
                buffer += chunk.text
                while "\n" in buffer:
                    line, buffer = buffer.split("\n", 1)
                    if line.strip():
                        history.append(line.strip())
                        status, acted = execute_line(line, dry_run, update_cmd)
                        did_any_action = did_any_action or acted
                        if status == "done":
                            finished = True
                            break
                if finished:
                    break

            if not finished and not self.agent_stop.is_set() and buffer.strip():
                history.append(buffer.strip())
                status, acted = execute_line(buffer, dry_run, update_cmd)
                did_any_action = did_any_action or acted
                if status == "done":
                    finished = True

            if finished or dry_run or not did_any_action:
                break

            if not self.agent_stop.is_set():
                time.sleep(1.1)

    def _reset_hud(self):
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
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Hypee.VoiceAssistant.1")

    parser = argparse.ArgumentParser(description="Hypee voice desktop assistant.")
    parser.add_argument("--setup", action="store_true", help="Force the setup dialog on launch")
    parser.add_argument("--dry-run", action="store_true", help="Override saved mode to dry-run for this session")
    parser.add_argument("--live", action="store_true", help="Override saved mode to live for this session")
    args = parser.parse_args()

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    qt_app = QApplication(sys.argv)
    qt_app.setQuitOnLastWindowClosed(False)

    get_pyautogui()

    bebas_font = resolve_bebas_font()
    print(f"[UI] Active font: {bebas_font}")

    config = load_config()

    if args.setup or not config.get("api_key"):
        setup = SetupDialog(config, font_family=bebas_font, first_run=True)
        if setup.exec() != QDialog.DialogCode.Accepted or not setup.result_config:
            sys.exit(0)
        config = setup.result_config

    if args.dry_run:
        config["dry_run"] = True
    elif args.live:
        config["dry_run"] = False

    controller = HypeeApp(config, font_family=bebas_font)
    controller.start()
    sys.exit(qt_app.exec())