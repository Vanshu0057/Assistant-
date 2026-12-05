"""Entry point for Chehak Voice Assistant."""

from __future__ import annotations

import argparse
import sys
import threading
import time
import webbrowser
from pathlib import Path

from chehak.brain import ChehakBrain
from chehak.config import DATA_DIR, load_config
from chehak.server import EventBus, start_dashboard_thread
from chehak.speech_io import Listener, Speaker
from chehak.system_control import LaptopController


def _ensure_streams() -> None:
    """Redirect stdout/stderr to a log file when launched via pythonw.exe."""
    if sys.stdout is None or sys.stderr is None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        log_file = (DATA_DIR / "chehak.log").open("a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = log_file
        if sys.stderr is None:
            sys.stderr = log_file


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Chehak — Windows Laptop Voice Assistant")
    parser.add_argument("--text", action="store_true", help="Run in text-input mode (no microphone required)")
    parser.add_argument("--ui", action="store_true", help="Open Chehak Control Center in your browser")
    parser.add_argument("--no-ui", action="store_true", help="Disable the local Web Dashboard server")
    parser.add_argument(
        "--always-listen",
        action="store_true",
        help="Execute spoken commands without requiring the 'Chehak' wake word",
    )
    parser.add_argument("--mute", action="store_true", help="Disable spoken TTS output")
    parser.add_argument("--lang", type=str, default=None, help="Speech recognition language (e.g. en-IN, hi-IN)")
    return parser.parse_args()


def run_text_loop(brain: ChehakBrain, speaker: Speaker, bus: EventBus) -> None:
    print("\n[Text Mode] Type commands directly (type 'bye' to exit).\n")
    while True:
        try:
            user_input = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not user_input:
            continue
        bus.emit("message", {"sender": "user", "text": user_input})
        res = brain.process(user_input, require_wake_word=False)
        if res.reply:
            bus.emit("status", {"status": "speaking"})
            bus.emit("message", {"sender": "chehak", "text": res.reply})
            speaker.say(res.reply, wait=True)
            bus.emit("status", {"status": "idle"})
        if res.should_exit:
            break


def run_voice_loop(
    brain: ChehakBrain,
    speaker: Speaker,
    listener: Listener,
    bus: EventBus,
    require_wake_word: bool,
) -> None:
    print("Calibrating microphone for ambient noise...")
    try:
        threshold = listener.calibrate(0.8)
        print(f"Microphone ready (noise threshold: {threshold:.0f}).")
    except Exception as exc:
        print(f"Calibration warning: {exc}")

    stop_event = threading.Event()
    mode_hint = "Say 'Chehak' followed by your command." if require_wake_word else "Always-listen mode active."
    speaker.say(f"Hello dost! Main Chehak hoon, aapki laptop assistant ready hai. {mode_hint}", wait=True)

    try:
        while not stop_event.is_set():
            bus.emit("status", {"status": "listening" if (not require_wake_word or brain.is_active()) else "idle"})
            heard = listener.listen_once(timeout_sec=10.0, stop_event=stop_event)
            if not heard:
                continue

            print(f"You (heard): {heard}")
            res = brain.process(heard, require_wake_word=require_wake_word)
            if res.ignored:
                continue

            bus.emit("message", {"sender": "user", "text": heard})
            if res.reply:
                bus.emit("status", {"status": "speaking"})
                bus.emit("message", {"sender": "chehak", "text": res.reply})
                speaker.say(res.reply, wait=True)
            bus.emit("status", {"status": "idle"})

            if res.should_exit:
                break
    except KeyboardInterrupt:
        print("\nStopping Chehak...")
    finally:
        stop_event.set()


def main() -> int:
    _ensure_streams()
    args = parse_args()
    config = load_config()
    if args.lang:
        config.stt_language = args.lang

    bus = EventBus()

    def _on_timer_notify(msg: str) -> None:
        bus.emit("message", {"sender": "chehak", "text": msg})
        speaker.say(msg, wait=False)

    speaker = Speaker(
        rate=config.tts_rate,
        volume=config.tts_volume,
        voice_pref=config.tts_voice_pref,
        muted=args.mute,
    )
    controller = LaptopController(config=config, notify_callback=_on_timer_notify)
    brain = ChehakBrain(config=config, controller=controller)

    mic_ok, mic_info = Listener.is_microphone_available(config.mic_device_index)
    listener = (
        Listener(
            language=config.stt_language,
            device_index=config.mic_device_index,
            speaker=speaker,
        )
        if (mic_ok and not args.text)
        else None
    )

    if not args.no_ui:
        start_dashboard_thread(config, brain, speaker, bus, listener=listener)
        url = f"http://{config.dashboard_host}:{config.dashboard_port}"
        print(f"Chehak Control Center running at: {url}", flush=True)
        if args.ui:
            time.sleep(0.5)
            webbrowser.open(url)

    try:
        if args.text:
            speaker.say("Hello dost! Main Chehak hoon. Text mode mein aapka swagat hai.", wait=True)
            run_text_loop(brain, speaker, bus)
            return 0

        if not mic_ok or listener is None:
            print(f"[Warning] Microphone not detected ({mic_info}). Switching to Text/Dashboard Mode.", flush=True)
            speaker.say("Microphone nahi mila, isliye main text aur dashboard mode mein start ho rahi hoon.", wait=True)
            if sys.stdin and sys.stdin.isatty():
                run_text_loop(brain, speaker, bus)
            elif not args.no_ui:
                print("Dashboard active. Press Ctrl+C to exit.", flush=True)
                try:
                    while True:
                        time.sleep(1)
                except KeyboardInterrupt:
                    pass
            return 0

        print(f"Using microphone: {mic_info}", flush=True)
        run_voice_loop(
            brain=brain,
            speaker=speaker,
            listener=listener,
            bus=bus,
            require_wake_word=not args.always_listen,
        )
        return 0
    finally:
        speaker.shutdown()


if __name__ == "__main__":
    sys.exit(main())
