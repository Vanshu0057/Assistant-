"""Speech input (sounddevice + SpeechRecognition) and output (pyttsx3 / SAPI5) for Chehak."""

from __future__ import annotations

import collections
import queue
import subprocess
import threading
import time
from typing import Callable

import numpy as np


class Speaker:
    """Thread-safe Windows Text-to-Speech engine with queue and echo suppression."""

    def __init__(
        self,
        rate: int = 178,
        volume: float = 1.0,
        voice_pref: str = "Heera",
        on_speech: Callable[[str], None] | None = None,
        muted: bool = False,
    ) -> None:
        self.rate = rate
        self.volume = max(0.0, min(1.0, volume))
        self.voice_pref = voice_pref.lower().strip()
        self.on_speech = on_speech
        self.muted = muted

        self._queue: queue.Queue[tuple[str, threading.Event | None] | None] = queue.Queue()
        self._speaking_event = threading.Event()
        self._stop_requested = threading.Event()
        self._thread = threading.Thread(target=self._worker, daemon=True, name="ChehakTTS")
        self._thread.start()

    @property
    def is_speaking(self) -> bool:
        return self._speaking_event.is_set()

    def say(self, text: str, wait: bool = True) -> None:
        """Speak text aloud (and print/emit to UI callback)."""
        clean = (text or "").strip()
        if not clean:
            return
        print(f"Chehak: {clean}")
        if self.on_speech:
            try:
                self.on_speech(clean)
            except Exception:
                pass
        if self.muted:
            return
        done = threading.Event() if wait else None
        self._queue.put((clean, done))
        if done is not None:
            done.wait(timeout=45)

    def shutdown(self) -> None:
        self._stop_requested.set()
        self._queue.put(None)

    def _init_pyttsx3(self):
        try:
            import comtypes  # type: ignore

            comtypes.CoInitialize()
        except Exception:
            pass
        import pyttsx3  # type: ignore

        engine = pyttsx3.init("sapi5")
        engine.setProperty("rate", self.rate)
        engine.setProperty("volume", self.volume)

        voices = engine.getProperty("voices") or []
        chosen = None
        if self.voice_pref:
            for v in voices:
                if self.voice_pref in (getattr(v, "name", "") or "").lower():
                    chosen = v.id
                    break
        if not chosen:
            for fallback in ("heera", "neerja", "zira", "female"):
                for v in voices:
                    if fallback in (getattr(v, "name", "") or "").lower():
                        chosen = v.id
                        break
                if chosen:
                    break
        if chosen:
            engine.setProperty("voice", chosen)
        return engine

    def _speak_powershell_fallback(self, text: str) -> None:
        escaped = text.replace("'", "''")
        ps_cmd = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"$s.Speak('{escaped}')"
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30,
        )

    def _worker(self) -> None:
        engine = None
        use_powershell = False
        try:
            engine = self._init_pyttsx3()
        except Exception:
            use_powershell = True

        while not self._stop_requested.is_set():
            item = self._queue.get()
            if item is None:
                break
            text, done = item
            self._speaking_event.set()
            try:
                if not use_powershell and engine is not None:
                    engine.say(text)
                    engine.runAndWait()
                else:
                    self._speak_powershell_fallback(text)
            except Exception:
                # Attempt recovery once with PowerShell fallback
                try:
                    self._speak_powershell_fallback(text)
                except Exception:
                    pass
            finally:
                # Brief cooldown so mic does not pick up speaker tail echo
                time.sleep(0.22)
                self._speaking_event.clear()
                if done is not None:
                    done.set()


class Listener:
    """Microphone listener using sounddevice + VAD + Google SpeechRecognition (no PyAudio needed)."""

    SAMPLE_RATE = 16000
    BLOCK_MS = 100
    BLOCK_SIZE = int(SAMPLE_RATE * BLOCK_MS / 1000)

    def __init__(
        self,
        language: str = "en-IN",
        device_index: int | None = None,
        speaker: Speaker | None = None,
    ) -> None:
        self.language = language
        self.device_index = device_index
        self.speaker = speaker
        self._energy_threshold: float = 240.0
        self._mic_lock = threading.Lock()
        self._interrupt_event = threading.Event()

        import speech_recognition as sr  # type: ignore

        self._sr = sr
        self._recognizer = sr.Recognizer()

    @staticmethod
    def is_microphone_available(device_index: int | None = None) -> tuple[bool, str]:
        try:
            import sounddevice as sd  # type: ignore

            devices = sd.query_devices()
            if device_index is not None:
                info = sd.query_devices(device_index, "input")
                return True, str(info.get("name", f"Device {device_index}"))
            default_in = sd.default.device[0]
            if default_in is None or int(default_in) < 0:
                # Check if any input device exists
                for idx, dev in enumerate(devices):
                    if dev.get("max_input_channels", 0) > 0:
                        return True, str(dev.get("name", f"Device {idx}"))
                return False, "No microphone input device found."
            info = sd.query_devices(int(default_in), "input")
            return True, str(info.get("name", "Default Microphone"))
        except Exception as exc:
            return False, str(exc)

    def calibrate(self, duration_sec: float = 0.8) -> float:
        """Measure ambient room noise to set adaptive speech threshold."""
        import sounddevice as sd  # type: ignore

        frames = int(self.SAMPLE_RATE * duration_sec)
        rec = sd.rec(
            frames,
            samplerate=self.SAMPLE_RATE,
            channels=1,
            dtype="int16",
            device=self.device_index,
        )
        sd.wait()
        rms = float(np.sqrt(np.mean(rec.astype(np.float32) ** 2)))
        self._energy_threshold = max(140.0, min(950.0, rms * 1.8 + 75.0))
        return self._energy_threshold

    def listen_priority(
        self,
        timeout_sec: float = 7.0,
        max_phrase_sec: float = 10.0,
    ) -> str | None:
        """Interrupt any background idle listen and capture one command immediately."""
        self._interrupt_event.set()
        try:
            with self._mic_lock:
                self._interrupt_event.clear()
                return self._listen_once_locked(
                    timeout_sec=timeout_sec,
                    max_phrase_sec=max_phrase_sec,
                    silence_tail_sec=0.9,
                    stop_event=None,
                    interruptible=False,
                )
        finally:
            self._interrupt_event.clear()

    def listen_once(
        self,
        timeout_sec: float = 12.0,
        max_phrase_sec: float = 10.0,
        silence_tail_sec: float = 0.9,
        stop_event: threading.Event | None = None,
    ) -> str | None:
        """Listen for a single spoken phrase and return recognized text, or None."""
        with self._mic_lock:
            return self._listen_once_locked(
                timeout_sec=timeout_sec,
                max_phrase_sec=max_phrase_sec,
                silence_tail_sec=silence_tail_sec,
                stop_event=stop_event,
                interruptible=True,
            )

    def _listen_once_locked(
        self,
        timeout_sec: float = 12.0,
        max_phrase_sec: float = 10.0,
        silence_tail_sec: float = 0.9,
        stop_event: threading.Event | None = None,
        interruptible: bool = True,
    ) -> str | None:
        import sounddevice as sd  # type: ignore

        # Wait if Chehak is currently speaking
        while self.speaker and self.speaker.is_speaking:
            if stop_event and stop_event.is_set():
                return None
            if interruptible and self._interrupt_event.is_set():
                return None
            time.sleep(0.05)

        audio_q: queue.Queue[np.ndarray] = queue.Queue()

        def _callback(indata, frames, time_info, status):
            audio_q.put(indata.copy())

        pre_roll_blocks = 4  # 400ms pre-roll
        ring: collections.deque[np.ndarray] = collections.deque(maxlen=pre_roll_blocks)
        captured: list[np.ndarray] = []
        speech_started = False
        silence_blocks = 0
        max_silence_blocks = max(3, int(silence_tail_sec * 1000 / self.BLOCK_MS))
        max_phrase_blocks = int(max_phrase_sec * 1000 / self.BLOCK_MS)
        start_time = time.monotonic()

        with sd.InputStream(
            samplerate=self.SAMPLE_RATE,
            channels=1,
            dtype="int16",
            blocksize=self.BLOCK_SIZE,
            device=self.device_index,
            callback=_callback,
        ):
            while True:
                if stop_event and stop_event.is_set():
                    return None
                if interruptible and self._interrupt_event.is_set():
                    return None
                if self.speaker and self.speaker.is_speaking:
                    return None

                if not speech_started and (time.monotonic() - start_time) > timeout_sec:
                    return None

                try:
                    chunk = audio_q.get(timeout=0.25)
                except queue.Empty:
                    continue

                rms = float(np.sqrt(np.mean(chunk.astype(np.float32) ** 2)))
                if not speech_started:
                    ring.append(chunk)
                    if rms >= self._energy_threshold:
                        speech_started = True
                        captured.extend(ring)
                        silence_blocks = 0
                else:
                    captured.append(chunk)
                    if rms < self._energy_threshold * 0.78:
                        silence_blocks += 1
                    else:
                        silence_blocks = 0

                    if silence_blocks >= max_silence_blocks or len(captured) >= max_phrase_blocks:
                        break

        if not captured:
            return None

        pcm = np.concatenate(captured, axis=0).tobytes()
        audio_data = self._sr.AudioData(pcm, self.SAMPLE_RATE, 2)

        try:
            text = self._recognizer.recognize_google(audio_data, language=self.language)
            return text.strip() if text else None
        except self._sr.UnknownValueError:
            return None
        except self._sr.RequestError:
            # Retry once with default US English or report connectivity issue
            return None
