"""Window-free checks for the limpet departure reminder."""
import sys
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))

import limpet_reminder  # noqa: E402

MINING = {"Modules": [{"Slot": "Slot05_Size3", "Item": "int_dronecontrol_prospector_size3_class5"}]}
TRADING = {"Modules": [{"Slot": "Slot05_Size3", "Item": "int_cargorack_size3_class1"}]}
PACKS = ["UK 01 Female", "UK 01 Male", "US 01 Female", "US 01 Male"]


class ShouldWarn(unittest.TestCase):
    def test_no_mining_controller_never_warns(self):
        self.assertFalse(limpet_reminder.should_warn(TRADING, 0, 20))
        self.assertFalse(limpet_reminder.should_warn(None, 0, 0))

    def test_minimum_zero_warns_only_when_empty(self):
        self.assertTrue(limpet_reminder.should_warn(MINING, 0, 0))
        self.assertFalse(limpet_reminder.should_warn(MINING, 1, 0))

    def test_below_and_at_minimum(self):
        self.assertTrue(limpet_reminder.should_warn(MINING, 10, 20))
        self.assertFalse(limpet_reminder.should_warn(MINING, 20, 20))

    def test_ship_minimum_reads_per_ship_value(self):
        cfg = {"limpet_minimums": {"F1:5": 30, "F1:6": "bad"}}
        self.assertEqual(limpet_reminder.ship_minimum(cfg, "F1:5"), 30)
        self.assertEqual(limpet_reminder.ship_minimum(cfg, "F1:6"), 0)
        self.assertEqual(limpet_reminder.ship_minimum(cfg, None), 0)


class Voice(unittest.TestCase):
    def test_saved_voice_defaults_to_female_then_tts(self):
        self.assertEqual(limpet_reminder.saved_voice({}, PACKS), "UK 01 Female")
        self.assertEqual(limpet_reminder.saved_voice({"limpet_alert_voice": "US 01 Male"}, PACKS), "US 01 Male")
        self.assertEqual(limpet_reminder.saved_voice({"limpet_alert_voice": "off"}, PACKS), "off")
        self.assertEqual(limpet_reminder.saved_voice({"limpet_alert_voice": "Gone Pack Male"}, []), "tts")

    def test_saved_voice_per_ship_then_old_shared_choice(self):
        cfg = {"limpet_alert_voices": {"F1:5": "US 01 Female"}, "limpet_alert_voice": "US 01 Male"}
        self.assertEqual(limpet_reminder.saved_voice(cfg, PACKS, "F1:5"), "US 01 Female")
        self.assertEqual(limpet_reminder.saved_voice(cfg, PACKS, "F1:6"), "US 01 Male")
        self.assertEqual(limpet_reminder.saved_voice({"limpet_alert_voices": {"F1:5": "off"}}, PACKS, "F1:5"), "off")

    def test_off_is_silent_and_missing_file_speaks(self):
        app = Mock(_sound_label_map={})
        with patch.object(limpet_reminder.announcer, "say") as say:
            limpet_reminder.play(app, "off")
            say.assert_not_called()
            limpet_reminder.play(app, "UK 01 Female")
            say.assert_called_once()
        app._play_wav_scaled.assert_not_called()


class Listener(unittest.TestCase):
    def _attach(self, limpets):
        app = Mock()
        app._current_ship_key.return_value = "F1:5"
        app._list_sound_events.return_value = {limpet_reminder.SOUND_EVENT: PACKS}
        app.cargo_monitor.latest_loadout = MINING
        app.cargo_monitor._get_prospector_count.return_value = limpets
        limpet_reminder.attach(app)
        return app, app.cargo_monitor.add_journal_listener.call_args[0][0]

    def test_undock_with_too_few_plays_once(self):
        app, listener = self._attach(5)
        cfg = {"limpet_minimums": {"F1:5": 20}, "limpet_alert_voices": {"F1:5": "US 01 Male"}}
        with patch.object(limpet_reminder, "_load_cfg", return_value=cfg), \
                patch.object(limpet_reminder, "play") as play:
            listener([{"event": "Undocked"}])
            listener([{"event": "FSDJump"}])
        play.assert_called_once_with(app, "US 01 Male")

    def test_switched_off_is_silent(self):
        app, listener = self._attach(0)
        with patch.object(limpet_reminder, "_load_cfg", return_value={"limpet_departure_reminder": False}), \
                patch.object(limpet_reminder, "play") as play:
            listener([{"event": "Undocked"}])
        play.assert_not_called()


if __name__ == "__main__":
    unittest.main()
