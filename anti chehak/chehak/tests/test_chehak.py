"""Unit & integration tests for Chehak Voice Assistant."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock

from chehak.brain import ChehakBrain
from chehak.config import load_config
from chehak.server import EventBus, create_app
from chehak.speech_io import Speaker
from chehak.system_control import LaptopController


class TestChehakBrain(unittest.TestCase):
    def setUp(self) -> None:
        self.config = load_config()
        self.controller = MagicMock(spec=LaptopController)
        self.controller.open_app.return_value = "Opening chrome."
        self.controller.set_volume.return_value = "Volume set to 50 percent."
        self.controller.change_volume.return_value = "Volume is now 60 percent."
        self.controller.set_brightness.return_value = "Screen brightness set to 70 percent."
        self.controller.get_battery_status.return_value = "Battery is at 85 percent."
        self.controller.get_system_status.return_value = "CPU usage is 12 percent."
        self.controller.take_screenshot.return_value = "Screenshot saved."
        self.controller.add_note.return_value = "Noted: buy milk"
        self.controller.read_notes.return_value = "Here are your latest notes: buy milk"
        self.controller.start_timer.return_value = "Timer set for 5 minutes."
        self.controller.shutdown_laptop.return_value = "Shutting down your laptop in 5 seconds."
        self.controller.search_web.return_value = "Searching Google for python."
        self.controller.play_on_youtube.return_value = "Playing lofi on YouTube."
        self.brain = ChehakBrain(self.config, self.controller)

    def test_ignores_without_wake_word(self) -> None:
        res = self.brain.process("open chrome", require_wake_word=True)
        self.assertTrue(res.ignored)
        self.controller.open_app.assert_not_called()

    def test_wake_word_and_active_window(self) -> None:
        res1 = self.brain.process("Chehak", require_wake_word=True)
        self.assertTrue(res1.activated)
        self.assertFalse(res1.ignored)

        # Follow-up inside active window doesn't need wake word
        res2 = self.brain.process("open chrome", require_wake_word=True)
        self.assertFalse(res2.ignored)
        self.controller.open_app.assert_called_once_with("chrome")

    def test_inline_wake_word_hinglish(self) -> None:
        res = self.brain.process("Hey Chehak volume 50 percent karo", require_wake_word=True)
        self.assertFalse(res.ignored)
        self.controller.set_volume.assert_called_once_with(50)

    def test_hinglish_commands(self) -> None:
        self.brain.process("Chehak", require_wake_word=True)

        self.brain.process("notepad kholo")
        self.controller.open_app.assert_called_with("notepad")

        self.brain.process("awaaz badhao")
        self.controller.change_volume.assert_called_with(10)

        self.brain.process("brightness 70 karo")
        self.controller.set_brightness.assert_called_with(70)

        self.brain.process("battery kitni hai")
        self.controller.get_battery_status.assert_called_once()

        self.brain.process("5 minute ka timer lagao")
        self.controller.start_timer.assert_called_with(300)

        self.brain.process("note likho buy milk")
        self.controller.add_note.assert_called_with("buy milk")

        self.brain.process("youtube par lofi chalao")
        self.controller.play_on_youtube.assert_called_with("lofi")

    def test_shutdown_confirmation_flow(self) -> None:
        res1 = self.brain.process("Chehak shutdown laptop", require_wake_word=True)
        self.assertIn("confirm", res1.reply.lower())
        self.controller.shutdown_laptop.assert_not_called()

        res2 = self.brain.process("no cancel", require_wake_word=True)
        self.assertIn("cancelled", res2.reply.lower())
        self.controller.shutdown_laptop.assert_not_called()

        self.brain.process("Chehak shutdown laptop", require_wake_word=True)
        res3 = self.brain.process("haan yes", require_wake_word=True)
        self.controller.shutdown_laptop.assert_called_once_with(restart=False)
        self.assertIn("shutting down", res3.reply.lower())

    def test_shell_commands_are_not_confirmed_or_limited(self) -> None:
        self.config.allow_shell_commands = False
        self.config.confirm_shell_commands = True
        self.controller.run_shell_command.return_value = "Command executed."

        res = self.brain.process("Chehak execute Get-Date", require_wake_word=True)

        self.controller.run_shell_command.assert_called_once_with("Get-Date")
        self.assertEqual(res.reply, "Command executed.")
        self.assertTrue(res.activated)

    def test_real_controller_system_status(self) -> None:
        real_ctrl = LaptopController(self.config)
        status = real_ctrl.get_system_status()
        self.assertIn("CPU usage", status)
        self.assertIn("RAM", status)

    def test_fastapi_routes_created(self) -> None:
        speaker = Speaker(muted=True)
        try:
            bus = EventBus()
            app = create_app(self.config, self.brain, speaker, bus)
            routes = {r.path for r in app.routes}
            self.assertIn("/", routes)
            self.assertIn("/api/status", routes)
            self.assertIn("/api/command", routes)
            self.assertIn("/ws", routes)
        finally:
            speaker.shutdown()


if __name__ == "__main__":
    unittest.main()
