"""Natural-language (English + Hinglish) command parser and AI brain for Chehak."""

from __future__ import annotations

import datetime as dt
import re
import time
from dataclasses import dataclass
from typing import Callable

import requests

from .config import ChehakConfig
from .system_control import LaptopController


@dataclass
class CommandResult:
    reply: str
    handled: bool = True
    should_exit: bool = False
    activated: bool = False
    ignored: bool = False


class ChehakBrain:
    """Routes voice/text input to laptop actions, timers, notes, and Q&A."""

    def __init__(
        self,
        config: ChehakConfig,
        controller: LaptopController,
    ) -> None:
        self.config = config
        self.controller = controller
        self._active_until: float = 0.0
        self._pending_action: tuple[str, Callable[[], str]] | None = None

    def is_active(self) -> bool:
        return time.monotonic() < self._active_until

    def activate(self) -> None:
        self._active_until = time.monotonic() + max(5, self.config.active_window_seconds)

    def _strip_wake_word(self, text: str) -> tuple[bool, str]:
        lowered = text.strip().lower()
        for wake in self.config.wake_words:
            # Match wake word at start or anywhere as whole phrase
            pattern = rf"^(?:{re.escape(wake)})[\s,!.:?-]*(.*)$"
            m = re.match(pattern, lowered, flags=re.IGNORECASE)
            if m:
                remainder = text.strip()[len(text.strip()) - len(m.group(1)):].strip()
                return True, remainder
            # Also match if wake word appears after a filler word like "hello chehak ..."
            inner = re.search(rf"\b{re.escape(wake)}\b[\s,!.:?-]*(.*)$", text, flags=re.IGNORECASE)
            if inner:
                return True, inner.group(1).strip()
        return False, text.strip()

    def process(self, raw_text: str, require_wake_word: bool = True) -> CommandResult:
        text = (raw_text or "").strip()
        if not text:
            return CommandResult(reply="", handled=False, ignored=True)

        # Handle pending confirmation first (even without wake word)
        if self._pending_action is not None:
            desc, action_fn = self._pending_action
            low = text.lower()
            if any(w in low for w in ("yes", "confirm", "haan", "ha", "kar do", "proceed", "ok", "sure")):
                self._pending_action = None
                self.activate()
                return CommandResult(reply=action_fn(), activated=True)
            if any(w in low for w in ("no", "cancel", "nahi", "mat karo", "stop", "abort")):
                self._pending_action = None
                return CommandResult(reply=f"Cancelled {desc}.")
            # If user spoke something unrelated, clear pending or remind
            self._pending_action = None

        woke, command = self._strip_wake_word(text)

        if require_wake_word and not woke and not self.is_active():
            return CommandResult(reply="", handled=False, ignored=True)

        if woke:
            self.activate()
            if not command:
                return CommandResult(
                    reply="Ji boliye! I'm listening, how can I help you?",
                    activated=True,
                )
        else:
            command = text
            self.activate()

        return self._dispatch(command)

    def _dispatch(self, command: str) -> CommandResult:
        cmd = command.strip()
        low = cmd.lower().strip(" .!?")

        # 1. Custom macro commands from commands_config.json
        if low in self.config.custom_commands:
            spec = self.config.custom_commands[low]
            for act in spec.get("actions", []):
                atype = act.get("type", "")
                target = act.get("target", "")
                if atype == "open_app" and target:
                    self.controller.open_app(target)
                elif atype == "open_url" and target:
                    self.controller.open_url(target)
                elif atype == "shell" and target:
                    self.controller.run_shell_command(target)
            return CommandResult(reply=spec.get("say", f"Running {low}."), activated=True)

        # 2. Exit / Sleep assistant
        if low in {
            "bye",
            "goodbye",
            "bye chehak",
            "exit",
            "quit",
            "stop assistant",
            "band ho jao",
            "shutdown assistant",
        }:
            return CommandResult(
                reply="Bye dost! Jab zaroorat ho tab phir bula lena.",
                should_exit=True,
            )

        if low in {"stop listening", "go to sleep", "so jao", "standby"}:
            self._active_until = 0.0
            return CommandResult(reply="Okay, going to standby. Just say Chehak when you need me.")

        # Shell commands take priority over text/date/app patterns in their arguments.
        shell_m = re.match(
            r"^(?:run command|execute command|run|execute|powershell|terminal|cmd)\s+(.+)$",
            cmd,
            re.IGNORECASE,
        )
        if shell_m:
            raw_ps = shell_m.group(1).strip()
            return CommandResult(reply=self.controller.run_shell_command(raw_ps), activated=True)

        # 3. Identity & Greetings
        if any(
            phrase in low
            for phrase in (
                "who are you",
                "what is your name",
                "your name",
                "tum kaun ho",
                "tumhara naam",
                "aap kaun ho",
            )
        ):
            return CommandResult(
                reply=(
                    f"Mera naam {self.config.assistant_name} hai. Main aapka personal laptop voice assistant hoon — "
                    "apps kholna, volume ya brightness control karna, files dhoondhna, notes likhna, aur web search karna sab kar sakti hoon."
                ),
                activated=True,
            )

        if low in {"hello", "hi", "hey", "namaste", "hello dost", "kaise ho", "how are you"}:
            return CommandResult(
                reply="Hello dost! Main bilkul badhiya hoon. Boliye aaj laptop par kya karna hai?",
                activated=True,
            )

        if low in {"help", "what can you do", "commands", "kya kar sakti ho"}:
            return CommandResult(
                reply=(
                    "You can ask me to open or close apps, search Google or play songs on YouTube, "
                    "control volume and brightness, take screenshots, check battery and system status, "
                    "find files, save voice notes, set timers, or lock your laptop."
                ),
                activated=True,
            )

        # 4. Time & Date
        if re.search(r"\b(time|samay|baje)\b", low) and "timer" not in low:
            now = dt.datetime.now().strftime("%I:%M %p")
            return CommandResult(reply=f"Abhi time hai {now}.", activated=True)

        if re.search(r"\b(date|tarikh|today|aaj ka din)\b", low):
            today = dt.datetime.now().strftime("%A, %d %B %Y")
            return CommandResult(reply=f"Aaj {today} hai.", activated=True)

        # 5. Timers ("set timer for 5 minutes", "2 minute ka timer lagao")
        timer_match = re.search(
            r"(?:timer|alarm).*?(\d+)\s*(second|sec|seconds|minute|min|minutes|hour|hr|hours)|"
            r"(\d+)\s*(second|sec|seconds|minute|min|minutes|hour|hr|hours).*?(?:timer|alarm)",
            low,
        )
        if timer_match:
            num = int(timer_match.group(1) or timer_match.group(3))
            unit = (timer_match.group(2) or timer_match.group(4)).lower()
            mult = 3600 if unit.startswith(("hour", "hr")) else (60 if unit.startswith("min") else 1)
            return CommandResult(reply=self.controller.start_timer(num * mult), activated=True)

        # 6. Screenshot
        if "screenshot" in low or "screen capture" in low:
            return CommandResult(reply=self.controller.take_screenshot(), activated=True)

        # 7. Volume controls
        vol_set = re.search(r"(?:set\s+)?(?:volume|awaaz|awaz)\s*(?:to|at|karo|kar do)?\s*(\d{1,3})\s*%?", low)
        if vol_set:
            return CommandResult(reply=self.controller.set_volume(int(vol_set.group(1))), activated=True)

        if any(p in low for p in ("unmute", "awaaz chalu", "sound on")):
            return CommandResult(reply=self.controller.set_mute(False), activated=True)
        if any(p in low for p in ("mute", "awaaz band", "chup", "silent")):
            return CommandResult(reply=self.controller.set_mute(True), activated=True)
        if any(p in low for p in ("volume up", "increase volume", "awaaz badhao", "awaz badhao", "louder")):
            return CommandResult(reply=self.controller.change_volume(+10), activated=True)
        if any(p in low for p in ("volume down", "decrease volume", "awaaz kam", "awaz kam", "quieter")):
            return CommandResult(reply=self.controller.change_volume(-10), activated=True)

        # 8. Brightness controls
        bri_set = re.search(r"(?:set\s+)?brightness\s*(?:to|at|karo|kar do)?\s*(\d{1,3})\s*%?", low)
        if bri_set:
            return CommandResult(reply=self.controller.set_brightness(int(bri_set.group(1))), activated=True)
        if any(p in low for p in ("brightness up", "increase brightness", "brightness badhao")):
            return CommandResult(reply=self.controller.change_brightness(+15), activated=True)
        if any(p in low for p in ("brightness down", "decrease brightness", "brightness kam")):
            return CommandResult(reply=self.controller.change_brightness(-15), activated=True)

        # 9. Media playback
        if any(p in low for p in ("next song", "next track", "skip song", "agla gana")):
            return CommandResult(reply=self.controller.media_control("next"), activated=True)
        if any(p in low for p in ("previous song", "previous track", "pichla gana")):
            return CommandResult(reply=self.controller.media_control("previous"), activated=True)
        if low in {"pause", "pause music", "pause video", "resume", "play pause", "play music", "stop music"}:
            return CommandResult(reply=self.controller.media_control("play_pause"), activated=True)

        # 10. System status & Battery
        if "battery" in low:
            return CommandResult(reply=self.controller.get_battery_status(), activated=True)
        if any(p in low for p in ("system status", "laptop status", "cpu usage", "ram usage", "performance")):
            return CommandResult(reply=self.controller.get_system_status(), activated=True)

        # 11. Power actions (with confirmation)
        if any(p in low for p in ("lock laptop", "lock screen", "lock my laptop", "laptop lock")):
            return CommandResult(reply=self.controller.lock_screen(), activated=True)

        if any(p in low for p in ("shutdown laptop", "shut down laptop", "shutdown computer", "turn off laptop")):
            if self.config.confirm_power_actions:
                self._pending_action = ("shutdown", lambda: self.controller.shutdown_laptop(restart=False))
                return CommandResult(
                    reply="Are you sure you want to shut down your laptop? Say yes to confirm or no to cancel.",
                    activated=True,
                )
            return CommandResult(reply=self.controller.shutdown_laptop(restart=False), activated=True)

        if any(p in low for p in ("restart laptop", "reboot laptop", "restart computer")):
            if self.config.confirm_power_actions:
                self._pending_action = ("restart", lambda: self.controller.shutdown_laptop(restart=True))
                return CommandResult(
                    reply="Are you sure you want to restart your laptop? Say yes to confirm or no to cancel.",
                    activated=True,
                )
            return CommandResult(reply=self.controller.shutdown_laptop(restart=True), activated=True)

        if any(p in low for p in ("sleep laptop", "put laptop to sleep")):
            if self.config.confirm_power_actions:
                self._pending_action = ("sleep", self.controller.sleep_laptop)
                return CommandResult(
                    reply="Put your laptop to sleep? Say yes to confirm or no to cancel.",
                    activated=True,
                )
            return CommandResult(reply=self.controller.sleep_laptop(), activated=True)

        # 12. Notes
        note_m = re.match(r"^(?:take a note|add note|note likho|save note|write note)\s+(.+)$", cmd, re.IGNORECASE)
        if note_m:
            return CommandResult(reply=self.controller.add_note(note_m.group(1)), activated=True)
        if any(p in low for p in ("read notes", "my notes", "notes padho", "show notes")):
            return CommandResult(reply=self.controller.read_notes(), activated=True)
        if any(p in low for p in ("clear notes", "delete notes", "notes delete")):
            return CommandResult(reply=self.controller.clear_notes(), activated=True)

        # 13. Find files
        find_m = re.match(r"^(?:find file|search file|locate file|file dhoondho|find)\s+(.+)$", cmd, re.IGNORECASE)
        if find_m and "google" not in low and "youtube" not in low:
            return CommandResult(reply=self.controller.find_files(find_m.group(1)), activated=True)

        # 14. Window & Keyboard actions
        for action_kw in (
            "minimize all",
            "show desktop",
            "switch window",
            "next window",
            "close window",
            "maximize window",
            "minimize window",
            "scroll down",
            "scroll up",
            "select all",
            "copy",
            "paste",
            "undo",
            "save",
        ):
            if action_kw == low or low.startswith(action_kw):
                return CommandResult(reply=self.controller.window_action(action_kw), activated=True)

        type_m = re.match(r"^(?:type|likho)\s+(.+)$", cmd, re.IGNORECASE)
        if type_m:
            return CommandResult(reply=self.controller.type_text(type_m.group(1)), activated=True)

        # 15. Play on YouTube
        yt_play_m = re.match(r"^play\s+(.+?)(?:\s+on\s+youtube)?$", cmd, re.IGNORECASE)
        if yt_play_m:
            return CommandResult(reply=self.controller.play_on_youtube(yt_play_m.group(1)), activated=True)
        yt_hinglish_m = re.match(r"^youtube\s+(?:par|pe)\s+(.+?)\s+(?:chalao|play karo|lagao)$", cmd, re.IGNORECASE)
        if yt_hinglish_m:
            return CommandResult(reply=self.controller.play_on_youtube(yt_hinglish_m.group(1)), activated=True)

        # 16. Web Search
        yt_search_m = re.match(r"^(?:search\s+youtube\s+for|youtube\s+search)\s+(.+)$", cmd, re.IGNORECASE)
        if yt_search_m:
            return CommandResult(reply=self.controller.search_web(yt_search_m.group(1), engine="youtube"), activated=True)

        search_m = re.match(
            r"^(?:search\s+(?:google\s+for|for)?|google\s+(?:search\s+)?(?:for)?)\s+(.+)$",
            cmd,
            re.IGNORECASE,
        )
        if search_m:
            return CommandResult(reply=self.controller.search_web(search_m.group(1), engine="google"), activated=True)

        hinglish_search = re.match(r"^google\s+(?:par|pe)\s+(.+?)\s+(?:search karo|dhundo)$", cmd, re.IGNORECASE)
        if hinglish_search:
            return CommandResult(reply=self.controller.search_web(hinglish_search.group(1), engine="google"), activated=True)

        # 17. Open / Close Apps & Websites
        open_m = re.match(r"^(?:open|launch|start)\s+(.+)$", cmd, re.IGNORECASE)
        if open_m:
            return CommandResult(reply=self.controller.open_app(open_m.group(1)), activated=True)

        open_hi_m = re.match(r"^(.+?)\s+(?:kholo|khol do|open karo|chalu karo)$", cmd, re.IGNORECASE)
        if open_hi_m:
            return CommandResult(reply=self.controller.open_app(open_hi_m.group(1)), activated=True)

        close_m = re.match(r"^(?:close|quit|exit|kill)\s+(.+)$", cmd, re.IGNORECASE)
        if close_m:
            return CommandResult(reply=self.controller.close_app(close_m.group(1)), activated=True)

        close_hi_m = re.match(r"^(.+?)\s+(?:band karo|band kar do|close karo)$", cmd, re.IGNORECASE)
        if close_hi_m:
            return CommandResult(reply=self.controller.close_app(close_hi_m.group(1)), activated=True)

        # 19. General Q&A (LLM if configured, else Wikipedia / friendly fallback)
        ai_answer = self._ask_llm_if_configured(cmd)
        if ai_answer:
            return CommandResult(reply=ai_answer, activated=True)

        wiki_m = re.match(r"^(?:what is|who is|tell me about|define)\s+(.+)$", cmd, re.IGNORECASE)
        if wiki_m:
            return CommandResult(reply=self.controller.wikipedia_summary(wiki_m.group(1)), activated=True)

        return CommandResult(
            reply=(
                f"Mujhe '{cmd}' samajh nahi aaya. Aap try kar sakte hain: "
                "'open chrome', 'volume 50 percent', 'take screenshot', ya 'search Google for ...'."
            ),
            handled=False,
            activated=True,
        )

    def _ask_llm_if_configured(self, prompt: str) -> str | None:
        system_prompt = (
            f"You are {self.config.assistant_name}, a helpful, friendly Windows laptop voice assistant. "
            "Respond concisely in 1-2 short sentences suitable for text-to-speech. "
            "Match the user's language (English or Hinglish)."
        )
        if self.config.gemini_api_key:
            try:
                url = (
                    f"https://generativelanguage.googleapis.com/v1beta/models/"
                    f"{self.config.gemini_model}:generateContent?key={self.config.gemini_api_key}"
                )
                payload = {
                    "contents": [{"parts": [{"text": f"{system_prompt}\n\nUser: {prompt}"}]}]
                }
                resp = requests.post(url, json=payload, timeout=10)
                if resp.status_code == 200:
                    data = resp.json()
                    text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                    if text:
                        return text
            except Exception:
                pass

        if self.config.openai_api_key:
            try:
                resp = requests.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {self.config.openai_api_key}"},
                    json={
                        "model": self.config.openai_model,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": prompt},
                        ],
                        "max_tokens": 120,
                    },
                    timeout=10,
                )
                if resp.status_code == 200:
                    text = resp.json()["choices"][0]["message"]["content"].strip()
                    if text:
                        return text
            except Exception:
                pass

        return None
