# Hypee

A hands-free Windows desktop voice assistant powered by local `faster-whisper` (CPU `int8`) and Gemini vision streaming, with a monochrome frosted-glass PySide6 HUD.

Download (Windows):
[https://github.com/Umashankar-git/hypee/releases/latest]
## Features
- **Zero-token local voice recognition** using `faster-whisper`
- **Hands-free & Push-to-Talk modes** with optional wake word
- **In-app Setup** saved locally to `%APPDATA%\Hypee\config.json`
- **Safety Kill Switch:** click `✕` on the pill to stop and exit, or move your mouse to the top-left corner of the screen to abort immediately,   or just say close Hypee

## Quick Start (Recommended via 'uv')
1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/).
2. Clone and run:
```powershell:
git clone https://github.com/Umashankar-git/hypee.git
cd hypee
uv run hypee.py