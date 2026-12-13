"""Spoken warning when a mining ship undocks with too few limpets (played by the app, no VoiceAttack needed)."""

import os

import announcer
from app_utils import get_app_data_dir
from config import _load_cfg
from localization import t

SOUND_EVENT = "limpet_stock_insufficient_for_mining"
ENABLED_KEY = "limpet_departure_reminder"
MINIMUMS_KEY = "limpet_minimums"
VOICE_KEY = "limpet_alert_voice"  # sound pack label such as "UK 01 Female", or "tts" / "off"
VOICES_KEY = "limpet_alert_voices"  # {ship key: voice}; VOICE_KEY is the fallback saved before voices were per ship
DEFAULT_VOICE = "UK 01 Female"
_MINING_CONTROLLERS = ("dronecontrol_prospector", "dronecontrol_collection")


def has_mining_limpet_controller(loadout) -> bool:
    modules = (loadout or {}).get("Modules") or []
    return any(c in str(m.get("Item", "")).lower() for m in modules for c in _MINING_CONTROLLERS)


def should_warn(loadout, limpet_count: int, minimum: int) -> bool:
    """A minimum of 0 still warns when the ship has no limpets at all"""
    return has_mining_limpet_controller(loadout) and limpet_count < max(1, minimum)


def ship_minimum(cfg: dict, ship_key) -> int:
    try:
        return max(0, int((cfg.get(MINIMUMS_KEY) or {}).get(ship_key, 0)))
    except (TypeError, ValueError):
        return 0


def voice_packs(app) -> list:
    """Sound pack voices that have a recording of the alert"""
    return app._list_sound_events().get(SOUND_EVENT, [])


def saved_voice(cfg: dict, packs: list, ship_key=None) -> str:
    ship_choice = (cfg.get(VOICES_KEY) or {}).get(ship_key) if ship_key else None
    for choice in (ship_choice, cfg.get(VOICE_KEY)):
        if choice in ("tts", "off") or choice in packs:
            return choice
    if DEFAULT_VOICE in packs:
        return DEFAULT_VOICE
    return next((p for p in packs if p.endswith(" Female")), packs[0] if packs else "tts")


def play(app, choice: str) -> None:
    if choice == "off":
        return
    pack, voice = app._sound_label_map.get(choice, ("", ""))
    path = os.path.join(get_app_data_dir(), "Sound_Packs", pack, f"{pack}_{voice}", f"{SOUND_EVENT}.wav")
    if pack and os.path.isfile(path):
        app._play_wav_scaled(path, announcer.get_volume() * app._WAV_VOLUME_FACTOR, 0)
    else:
        announcer.say(t('settings.limpet_alert_tts'))


def attach(app) -> None:
    monitor = app.cargo_monitor

    def on_events(events):
        if not any(e.get("event") == "Undocked" for e in events):
            return
        cfg = _load_cfg()
        if not cfg.get(ENABLED_KEY, True):
            return
        ship_key = app._current_ship_key()
        if should_warn(monitor.latest_loadout, monitor._get_prospector_count(), ship_minimum(cfg, ship_key)):
            play(app, saved_voice(cfg, voice_packs(app), ship_key))

    monitor.add_journal_listener(on_events)
