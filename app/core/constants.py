"""Application constants and mappings"""
from ui.theme import modern_color

from typing import Dict, List, Optional

# Application info
APP_TITLE = "Elite Mining – Configuration"
APP_VERSION = "v4.3.8"
PRESET_INDENT = "   "

# Firegroup mappings
FIREGROUPS: List[str] = [chr(c) for c in range(ord("A"), ord("H") + 1)]  # A..H
NATO: Dict[str, str] = {
    "A": "Alpha", "B": "Bravo", "C": "Charlie", "D": "Delta",
    "E": "Echo", "F": "Foxtrot", "G": "Golf", "H": "Hotel",
}
NATO_REVERSE: Dict[str, str] = {v.upper(): k for k, v in NATO.items()}  # "ALPHA" -> "A"

# VoiceAttack variable mappings
VA_VARS: Dict[str, Dict[str, Optional[str]]] = {
    "Mining lasers/MVR:": {"fg": "fgLasers", "btn": "btnLasers"},
    "Discovery scanner:": {"fg": "fgDiscoveryScanner", "btn": "btndiscovery"},
    "Prospector limpet:": {"fg": "fgProspector", "btn": "btnprospector"},
    "Pulse wave analyser:": {"fg": "fgPulsewave", "btn": "btnpwa"},
    "Seismic charge launcher:": {"fg": "fgScl", "btn": None},
    "Weapons:": {"fg": "fgWeapons", "btn": None},
    "Sub-surface displacement missile:": {"fg": "fgSsm", "btn": None},
}
VA_TTS_ANNOUNCEMENT = "ttsProspectorAnnouncement"
TOOL_ORDER = list(VA_VARS.keys())

# Announcement Toggles
ANNOUNCEMENT_TOGGLES = {
    "Core Asteroids": (None, "Speak only when a core (motherlode) is detected."),
    "Non-Core Asteroids": (None, "Speak for regular (non-core) prospector results."),
}

# Toggles and Timers
TOGGLES = {
    "Auto Honk": ("toggleHonk.txt", "Enable/disable automatic system honk on entering a new system. FSD Jump Sequence waits for this to finish before jumping."),
    "Cargo Scoop": ("cargoScoopToggle.txt", "Retracts the cargo scoop when laser mining is completed."),
    "Headtracker Docking Control": ("toggleHeadtracker.txt", "Enable/disable automatic headtracker docking control (toggles the F9 key)."),
    "Repeated Mining Cycles": ("laserminingextraToggle.txt", "Enables additional laser mining cycles."),
    "Night Vision": ("nightvisionToggle.txt", "Auto-enables on mining start/reset. Turns off on 'Clear and Jump'."),
    "FSD Jump Sequence": ("FsdSeqToggle.txt", "Auto-jumps to the next system after each FSD jump. Optionally opens the system map first."),
    "Open System Map": ("toggleSystem.txt", "Open/close the system map as part of the FSD Jump Sequence."),
    "Power Settings": ("powersettingsToggle.txt", "Choose how power is distributed when laser mining ends."),
    "Prospector Sequence": ("prospectorSeq.txt", "Enable prospector sequence features (master control for Target Prospector and Thrust Up)."),
    "Continuous Prospector Sequence": ("ContProspectorSeq.txt", "Keep repeating the prospector sequence continuously."),
    "Prospector Sound Effect": ("soundeffectToggle.txt", "Play sound effect when prospector sequence is ready for firing next prospector."),
    "Target Prospector": ("prospectorTarget.txt", "Automatically target the prospector after launching it."),
    "Thrust Up": ("thrustUp.txt", "Apply upward thrust when firing a prospector. Adjust timing in ((Thrust Up)) command in VA Called Commands - Misc category."),
    "Pulse Wave Analyser": ("Pulsewavetoggle.txt", "Switch back to the Pulse Wave Analyser firegroup when laser mining is completed."),
    "Continuous Pulsewave": ("continousePulsewave.txt", "Enable continuous Pulse Wave Analyser mode."),
    "Auto Deselect Prospector": ("targetToggle.txt", "Deselect prospector when laser mining is completed."),
    "Voice Feedback": ("voiceFeedbackToggle.txt", "Enable/disable spoken feedback from VoiceAttack."),
}

PRESET_EXCLUDED_TOGGLES = {"Voice Feedback"}

SOUND_EVENT_CATEGORIES = {
    "starting_mining_seq": "mining",
    "mining_sequence_reset_initiated": "mining",
    "mining_sequence_reset_complete": "mining",
    "cargo_scoop_retraction_aborted": "mining",
    "executing_clear_and_vector_protocol": "ship",
    "retract_scoop_set_power_and_firegroup": "mining",
    "seismic_charge_system_online": "mining",
    "sub_surface_displacement_system_online": "mining",
    "continuous_pulse_wave_scanning_initiated": "mining",
    "prospector_sequence_initiated": "mining",
    "core_scanning_initiated": "mining",
    "core_scanning_terminated": "mining",
    "all_profile_commands_stopped_and_reset": "mining",
    "pulse_wave_scanning_terminated": "mining",
    "continuous_boost_initiated": "ship",
    "continuous_boost_terminated": "ship",
    "weapons_activated": "ship",
    "requesting_docking_clearance": "ship",
}
SOUND_CATEGORY_ORDER = ["mining", "ship", "other"]

TIMERS = {
    "Duration for firing mining lasers (standard)": ("delayLaserMining.txt", 1, 50, "Duration for firing mining lasers (standard mining)."),
    "Pause between mining cycles for weapon recharge/cooldown": ("delayPause.txt", 1, 50, "Pause between mining cycles for weapon recharge/cooldown (when Repeated Mining Cycles is enabled)."),
    "Duration for repeated mining cycles (per cycle)": ("delayLaserminingExtra.txt", 1, 50, "Duration for repeated mining cycles (per cycle)."),
    "Delay before targeting the prospector after launching": ("delayTarget.txt", 1, 50, "Delay before targeting the prospector after launching."),
    "Delay before retracting cargo scoop after mining sequence": ("delayCargoscoop.txt", 1, 50, "Delay before retracting cargo scoop after mining sequence."),
    "Boost Interval (Core Mining)": ("boostinterval.txt", 1, 30, "Interval between boosts when scanning for cores."),
    "FSD Jump Pause Timer": ("FsdJumpTimer.txt", 8, 30, "Pause before initiating the next FSD jump when Open System Map is disabled."),
    "FSD System Map Timer": ("Fsd_System_map.txt", 8, 30, "How long the system map stays open before closing and initiating the next FSD jump."),
    "Continuous Prospector Sequence Timer": ("Cont_prospector_seq.txt", 1, 30, "Pause between each cycle of the Continuous Prospector Sequence."),
}

# UI Color Schemes
MENU_COLORS = {
    "bg": "#2d2d2d",
    "fg": "#ffffff", 
    "activebackground": "#404040",
    "activeforeground": "#ffffff",
    "selectcolor": "#404040"
}

# Orange theme menu colors
MENU_COLORS_ORANGE = {
    "bg": "#1a1a1a",
    "fg": "#ff8c00", 
    "activebackground": "#ff8c00",
    "activeforeground": "#000000",
    "selectcolor": "#ff8c00"
}

# Modern theme menu colors
MENU_COLORS_MODERN = {
    "bg": modern_color("#1D2228"),
    "fg": modern_color("#E6EAF0"),
    "activebackground": modern_color("#4A3520"),
    "activeforeground": "#FFFFFF",
    "selectcolor": modern_color("#FF9A32")
}

# Theme is fixed for the session (changing it restarts the app), so the shared non-orange
# MENU_COLORS can simply become the Modern palette; every menu using it picks it up.
try:
    from config import load_theme as _load_theme_for_menus
    if _load_theme_for_menus() in ("modern", "modern_slate", "modern_orange"):
        MENU_COLORS.update(MENU_COLORS_MODERN)
except Exception:
    pass


# Put before every label in a menu with check marks: at higher display scaling Windows draws
# the mark over the first letter
MENU_CHECK_PAD = "  "

def get_menu_colors(theme: str = None) -> dict:
    """Get menu colors based on theme. If theme is None, try to load from config."""
    if theme is None:
        try:
            from config import load_theme
            theme = load_theme()
        except Exception:
            theme = "dark"
    
    if theme == "elite_orange":
        return MENU_COLORS_ORANGE
    return MENU_COLORS

# All mineable commodities, alphabetical (Commodity Market dropdown, Bookmarks mineral filter)
MINING_COMMODITY_ORDER = ["Alexandrite", "Bauxite", "Benitoite", "Bertrandite", "Bromellite",
                          "Cobalt", "Coltan", "Gallite", "Gold", "Grandidierite", "Haematite", "Indite",
                          "Lepidolite", "Low Temperature Diamonds", "Monazite", "Musgravite",
                          "Osmium", "Painite", "Palladium", "Platinum", "Praseodymium",
                          "Rhodplumsite", "Rutile", "Samarium", "Serendibite", "Silver",
                          "Tritium", "Uraninite", "Void Opals"]

# Mined on planet surfaces only: sellable in Commodity Market, but never found in rings
SURFACE_COMMODITIES = ["Bastnasite", "Deuterium", "Diamond", "Helium", "Helium-3", "Iridium", "Jadeite", "Magnesite", "Olivine", "Periclase Dunite", "Quartz Pyroxenite", "Ruby", "Sapphire", "Thortveitite"]
MARKET_COMMODITY_ORDER = sorted(MINING_COMMODITY_ORDER + SURFACE_COMMODITIES)

# Mining Materials Database
MINING_MATERIALS = {
    # Core materials (most common)
    "Painite": {"tier": "core", "typical_yield": "high"},
    "Low Temperature Diamonds": {"tier": "core", "typical_yield": "high"},
    "Void Opals": {"tier": "core", "typical_yield": "high"},
    "Alexandrite": {"tier": "core", "typical_yield": "medium"},
    "Benitoite": {"tier": "core", "typical_yield": "medium"},
    "Bromellite": {"tier": "core", "typical_yield": "medium"},
    "Grandidierite": {"tier": "core", "typical_yield": "medium"},
    "Jadeite": {"tier": "core", "typical_yield": "medium"},
    "Monazite": {"tier": "core", "typical_yield": "medium"},
    "Musgravite": {"tier": "core", "typical_yield": "medium"},
    "Red Beryl": {"tier": "core", "typical_yield": "medium"},
    "Rhodplumsite": {"tier": "core", "typical_yield": "medium"},
    "Serendibite": {"tier": "core", "typical_yield": "medium"},
    
    # Standard materials (laser mining)
    "Platinum": {"tier": "standard", "typical_yield": "high"},
    "Osmium": {"tier": "standard", "typical_yield": "medium"},
    "Gold": {"tier": "standard", "typical_yield": "medium"},
    "Silver": {"tier": "standard", "typical_yield": "medium"},
    "Palladium": {"tier": "standard", "typical_yield": "medium"},
    "Tritium": {"tier": "standard", "typical_yield": "high"},
    "Bauxite": {"tier": "standard", "typical_yield": "medium"},
    "Bertrandite": {"tier": "standard", "typical_yield": "low"},
    "Indite": {"tier": "standard", "typical_yield": "low"},
    "Gallite": {"tier": "standard", "typical_yield": "low"},
    "Coltan": {"tier": "standard", "typical_yield": "low"},
    "Uraninite": {"tier": "standard", "typical_yield": "low"},
    "Lepidolite": {"tier": "standard", "typical_yield": "low"},
    "Cobalt": {"tier": "standard", "typical_yield": "low"},
    "Lithium": {"tier": "standard", "typical_yield": "low"},
    "Titanium": {"tier": "standard", "typical_yield": "low"},
    "Copper": {"tier": "standard", "typical_yield": "low"}
}