# Chehak — Personal Laptop Voice Assistant

**Chehak** is a Windows voice assistant with full local laptop access, bilingual **English + Hinglish** command understanding, offline Windows TTS (`pyttsx3` SAPI5), microphone listening without needing `PyAudio` (`sounddevice` + `SpeechRecognition`), and a live web control center (`http://127.0.0.1:8765`).

## Quick Start

1. Double-click **`start_chehak.bat`** (starts Chehak Voice Mode and opens the Control Center dashboard in your browser), **or** run from PowerShell:
   ```powershell
   cd C:\Users\Vanshu\.gemini\antigravity\scratch\chehak
   .\.venv\Scripts\python.exe main.py --ui
   ```
2. Other useful launch modes:
   - **Text-only mode** (no mic needed): `.\.venv\Scripts\python.exe main.py --text`
   - **Always-listen mode** (no wake word needed): `.\.venv\Scripts\python.exe main.py --always-listen`
   - **Hindi recognition**: `.\.venv\Scripts\python.exe main.py --lang hi-IN`

## Voice Commands You Can Try

Say **"Chehak"** (or click **Mic** in the web dashboard) followed by:
- **Apps & Folders**: `"Chehak open chrome"`, `"Chehak notepad kholo"`, `"Chehak open downloads"`, `"Chehak close notepad"`
- **Web & YouTube**: `"Chehak play lofi beats on youtube"`, `"Chehak search Google for Python tutorials"`, `"Chehak open GitHub"`
- **Volume & Brightness**: `"Chehak volume 50 percent"`, `"Chehak awaaz badhao"`, `"Chehak mute"`, `"Chehak brightness 70"`, `"Chehak brightness kam karo"`
- **System & Screenshots**: `"Chehak take a screenshot"`, `"Chehak battery kitni hai"`, `"Chehak system status"`
- **Window & Keyboard**: `"Chehak show desktop"`, `"Chehak switch window"`, `"Chehak copy"`, `"Chehak paste"`, `"Chehak type hello dost"`
- **Notes & Timers**: `"Chehak note likho call mom at 7"`, `"Chehak read notes"`, `"Chehak 5 minute ka timer lagao"`
- **Files**: `"Chehak find file resume"`
- **Power & Safety**: `"Chehak lock laptop"`, `"Chehak sleep laptop"`, `"Chehak restart laptop"`, `"Chehak shutdown laptop"` (power actions ask for confirmation first!)

## Configuration

Copy `.env.example` to `.env` if you want to customize wake words, TTS voice/speed, or add an optional `GEMINI_API_KEY` or `OPENAI_API_KEY` for general AI Q&A.
Edit `commands_config.json` to add your own custom app aliases, websites, or multi-step routines.

PowerShell commands can be run directly with phrases such as `"run command Get-Date"`, `"execute command Get-Process"`, `"powershell Get-Location"`, or `"cmd dir"`. Shell commands do not use an allow-list or confirmation prompt.
