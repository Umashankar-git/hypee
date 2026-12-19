# Hypee

A hands-free Windows desktop voice assistant powered by local `faster-whisper` (CPU `int8`) and Gemini vision streaming, with a monochrome frosted-glass PySide6 HUD.

Download (Windows):
[https://github.com/Umashankar-git/hypee/releases/latest]
## Features
- **Free Voice Replies (TTS):** Speaks responses aloud using neural `edge-tts` voices (configurable in Setup) with automatic offline Windows speech fallback and mic-echo protection.
- **Direct App & URL Launching:** Opens apps and websites directly without popping up the `Win + R` Run dialog.
- **Native Windows OS Controls:** Control system volume (`pycaw`), laptop screen brightness (WMI), media playback, clipboard read/write, local file search, web search, and live battery/CPU/RAM status.
- **5-Turn Conversation Memory:** Remembers recent turns and your active window title so natural follow-up commands work.
- **On-Demand Screen Vision:** Captures screenshots only when you ask about what's on your screen or need UI interaction.
- **Stability & UI Fixes:** Fixed background process leakage on close, defaulted Dry-Run Mode to OFF, and unified the taskbar icon into a single glass **H** icon.

## Quick Start (Recommended via 'uv')
1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/).
2. Clone and run:
```powershell:
git clone https://github.com/Umashankar-git/hypee.git
cd hypee
uv run hypee.py
