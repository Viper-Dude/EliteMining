import os
import sys
import json
import logging
import time
import copy
import tempfile
import threading
from typing import Dict, Any, Optional, List
VA_TTS_ANNOUNCEMENT = "ttsProspectorAnnouncement"

# Rate limiting for config loading
_last_load_time = 0
_cached_config = {}

# Rate limiting for config saving to prevent log spam
_last_save_time = 0
_pending_save = None
_save_throttle_seconds = 0.5  # Minimum time between saves

# True when _cached_config has changes not yet written to disk (throttled save)
_cache_dirty = False
_config_lock = threading.RLock()

# Get the correct config file path based on execution context
def _get_config_path() -> str:
    # Always try to use a shared config location for consistency
    # Priority: 1) Installed location, 2) Development location, 3) User Documents
    
    possible_paths = []
    
    if getattr(sys, 'frozen', False):
        # Running as compiled executable
        exe_dir = os.path.dirname(sys.executable)  # .../Configurator
        parent_dir = os.path.dirname(exe_dir)      # .../EliteMining
        
        # Primary: installed version location - ONLY use this for installed version
        installed_config = os.path.join(parent_dir, "config.json")
        possible_paths.append(installed_config)
        
        # NOTE: Removed dev fallback to prevent accidentally loading wrong config
    else:
        # Running in development mode - always use dev folder config
        script_dir = os.path.dirname(os.path.abspath(__file__))
        dev_config = os.path.join(script_dir, "config.json")
        possible_paths.append(dev_config)
    
    # Use the first existing config file, or the first path for new installs
    for path in possible_paths:
        if os.path.exists(path):
            print(f"[CONFIG] Using config file: {path}")
            return path
    
    # If no existing config found, use the first path (installed > development)
    result_path = possible_paths[0] if possible_paths else os.path.join(os.path.expanduser("~"), "Documents", "EliteMining", "config.json")
    print(f"[CONFIG] No existing config found, will create: {result_path}")
    return result_path

CONFIG_FILE = _get_config_path()
log = logging.getLogger("EliteMining.Config")

def _load_cfg() -> Dict[str, Any]:
    global _last_load_time, _cached_config
    with _config_lock:
        now = time.time()

        # Only reload if more than 2 seconds have passed
        if _cache_dirty or (now - _last_load_time < 2.0 and _cached_config):
            return _cached_config.copy()

        _last_load_time = now
        template_path = CONFIG_FILE + ".template"
        if not os.path.exists(CONFIG_FILE) and os.path.exists(template_path):
            try:
                with open(template_path, "r", encoding="utf-8") as template:
                    defaults = template.read()
                with open(CONFIG_FILE, "x", encoding="utf-8") as config:
                    config.write(defaults)
            except FileExistsError:
                pass
            except OSError as e:
                log.warning(f"Failed to create config from template: {e}")

        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    _cached_config = data
                    return data.copy()
            except Exception as e:
                log.warning(f"Failed to load config from {CONFIG_FILE}: {e}")
        else:
            log.warning(f"Config file not found: {CONFIG_FILE}")

        _cached_config = {}
        return {}

def _save_cfg(cfg: Dict[str, Any]) -> None:
    global _cached_config, _last_load_time, _last_save_time, _cache_dirty
    with _config_lock:
        try:
            snapshot = copy.deepcopy(cfg)
            _cached_config = snapshot
            _cache_dirty = True
            now = time.time()

            if now - _last_save_time < _save_throttle_seconds:
                log.debug(f"Config save throttled (last save {now - _last_save_time:.2f}s ago)")
                return

            _atomic_write_text(CONFIG_FILE, json.dumps(snapshot, indent=2), allow_fallback=False)
            _last_load_time = now
            _last_save_time = now
            _cache_dirty = False
            log.debug(f"Config saved (v{snapshot.get('config_version', 'MISSING')}): {os.path.basename(CONFIG_FILE)}")
        except Exception as e:
            log.exception("Failed saving config: %s", e)

def flush_config() -> None:
    """Force-write the cached config to disk, bypassing the save throttle.

    Call on app shutdown so a setting changed just before exit (within the
    throttle window) isn't lost because it only reached the in-memory cache.
    """
    global _last_save_time
    with _config_lock:
        if _cached_config is not None:
            _last_save_time = 0
            _save_cfg(_cached_config)
            if not _cache_dirty:
                log.info(f"Config flushed to disk on shutdown: {CONFIG_FILE}")

def update_config_value(key: str, value: Any) -> None:
    """Update a single config key without affecting other values"""
    with _config_lock:
        cfg = _load_cfg()
        cfg[key] = value
        _save_cfg(cfg)

def update_config_values(updates: Dict[str, Any]) -> None:
    """Update multiple config keys without affecting other values"""
    with _config_lock:
        cfg = _load_cfg()
        cfg.update(updates)
        _save_cfg(cfg)

def load_saved_va_folder() -> Optional[str]:
    cfg = _load_cfg()
    p = cfg.get("va_folder")
    return p if p and os.path.isdir(p) else None

def save_va_folder(folder: str) -> None:
    cfg = _load_cfg()
    cfg["va_folder"] = folder
    _save_cfg(cfg)

def load_window_geometry() -> Dict[str, Any]:
    cfg = _load_cfg()
    return cfg.get("window", {})

def save_window_geometry(geom: Dict[str, Any]) -> None:
    cfg = _load_cfg()
    geom = dict(geom)
    # Callers that need the geometry tagged with a specific scale (e.g. the
    # pre-restart save right before a UI-scale change) pass ui_scale explicitly.
    # Otherwise stamp with the live scale.
    if "ui_scale" not in geom:
        geom["ui_scale"] = cfg.get("ui_scale", 1.0)
    cfg["window"] = geom
    _save_cfg(cfg)



def load_ring_finder_filters() -> Dict[str, Any]:
    """Load ring finder filter settings from config"""
    cfg = _load_cfg()
    return cfg.get("ring_finder_filters", {})

def save_ring_finder_filters(filters: Dict[str, Any]) -> None:
    """Save ring finder filter settings to config"""
    cfg = _load_cfg()
    cfg["ring_finder_filters"] = filters
    _save_cfg(cfg)

def load_mining_analysis_column_widths() -> Dict[str, int]:
    """Load Mining Analysis table column widths from config"""
    cfg = _load_cfg()
    defaults = {
        "date": 146, "duration": 106, "session_type": 90, "ship": 267,
        "system": 203, "body": 125, "tons": 80, "tph": 60, "tons_per": 85,
        "asteroids": 80, "materials": 80, "hit_rate": 90, "quality": 120,
        "cargo": 350, "prospects": 70, "eng_materials": 250, "comment": 80
    }
    return cfg.get("mining_analysis_column_widths", defaults)

def save_mining_analysis_column_widths(widths: Dict[str, int]) -> None:
    """Save Mining Analysis table column widths to config"""
    cfg = _load_cfg()
    cfg["mining_analysis_column_widths"] = widths
    _save_cfg(cfg)

def load_bookmarks_column_widths() -> Dict[str, int]:
    """Load Mining Bookmarks table column widths from config"""
    cfg = _load_cfg()
    defaults = {
        "last_mined": 100, "system": 256, "body": 120, "hotspot": 100,
        "materials": 200, "avg_yield": 80, "overlap": 80,
        "res_site": 80, "rating": 70, "notes": 105
    }
    return cfg.get("bookmarks_column_widths", defaults)

def save_bookmarks_column_widths(widths: Dict[str, int]) -> None:
    """Save Mining Bookmarks table column widths to config"""
    cfg = _load_cfg()
    cfg["bookmarks_column_widths"] = widths
    _save_cfg(cfg)

def load_ring_finder_column_widths() -> Dict[str, int]:
    """Load Ring Finder table column widths from config"""
    cfg = _load_cfg()
    defaults = {
        "Distance": 83, "LS": 96, "System": 188, "Planet/Ring": 122,
        "Sol Dist": 110, "Visits": 75, "Ring Type": 178, "Hotspots": 392,
        "Overlap": 80, "RES Site": 80, "Reserve": 110, "Source": 70
    }
    return cfg.get("ring_finder_column_widths", defaults)

def save_ring_finder_column_widths(widths: Dict[str, int]) -> None:
    """Save Ring Finder table column widths to config"""
    cfg = _load_cfg()
    cfg["ring_finder_column_widths"] = widths
    _save_cfg(cfg)

def load_ring_finder_column_visibility() -> Dict[str, bool]:
    """Load Ring Finder table column visibility from config"""
    cfg = _load_cfg()
    return cfg.get("ring_finder_column_visibility", {})

def save_ring_finder_column_visibility(visibility: Dict[str, bool]) -> None:
    """Save Ring Finder table column visibility to config"""
    cfg = _load_cfg()
    cfg["ring_finder_column_visibility"] = visibility
    _save_cfg(cfg)

def load_rank_minerals_column_widths() -> Dict[str, int]:
    """Load Rank Minerals popup table column widths from config"""
    cfg = _load_cfg()
    defaults = {
        "Mineral": 130, "Price": 110, "Station": 280, "Type": 110,
        "Dist": 80, "LS": 70, "PowerPlay": 200, "Updated": 90
    }
    return cfg.get("rank_minerals_column_widths", defaults)

def save_rank_minerals_column_widths(widths: Dict[str, int]) -> None:
    """Save Rank Minerals popup table column widths to config"""
    cfg = _load_cfg()
    cfg["rank_minerals_column_widths"] = widths
    _save_cfg(cfg)

def load_also_check_minerals() -> List[str]:
    """Load the user's persisted "Also Check" mineral picks (e.g. Osmium) - so they stay
    ticked across jumps/sessions instead of resetting every time the ranking popup opens."""
    cfg = _load_cfg()
    return cfg.get("also_check_minerals", [])

def save_also_check_minerals(materials: List[str]) -> None:
    """Save the user's "Also Check" mineral picks to config"""
    cfg = _load_cfg()
    cfg["also_check_minerals"] = materials
    _save_cfg(cfg)

def load_mineral_prices() -> Dict[str, Dict[str, Any]]:
    """Prices for estimated cargo value and credits per hour:
    {mineral: {'galaxy': price, 'galaxy_updated': ISO date, 'near': price, 'near_updated': ISO date,
    'near_system': name, 'user': price or None}}. Older saves hold one 'market' price instead."""
    prices = _load_cfg().get("mineral_prices", {})
    return copy.deepcopy(prices) if isinstance(prices, dict) else {}

def load_mineral_prices_scope() -> str:
    """'galaxy' or 'near': which market prices the estimates use."""
    scope = _load_cfg().get("mineral_prices_scope", "galaxy")
    return scope if scope in ("galaxy", "near") else "galaxy"

def save_mineral_prices(prices: Dict[str, Dict[str, Any]]) -> None:
    update_config_value("mineral_prices", prices)

def load_pp_mode() -> bool:
    """Load the persisted PowerPlay-mode checkbox state, shared by Rank Minerals and
    Find Best Mining System - so it stays ticked across sessions instead of resetting
    every time either popup opens."""
    cfg = _load_cfg()
    return cfg.get("pp_mode", False)

def save_pp_mode(enabled: bool) -> None:
    """Save the PowerPlay-mode checkbox state to config"""
    cfg = _load_cfg()
    cfg["pp_mode"] = enabled
    _save_cfg(cfg)

def load_reverse_search_minerals() -> List[str]:
    """Load Where to Mine selections, including an older saved single mineral."""
    cfg = _load_cfg()
    minerals = cfg.get("reverse_search_minerals")
    if isinstance(minerals, list):
        return [mineral for mineral in minerals if isinstance(mineral, str) and mineral]
    legacy = cfg.get("reverse_search_mineral", "")
    return [legacy] if isinstance(legacy, str) and legacy else []


def save_reverse_search_minerals(minerals: List[str]) -> None:
    cfg = _load_cfg()
    cfg["reverse_search_minerals"] = minerals
    _save_cfg(cfg)

def load_reverse_search_column_widths() -> Dict[str, int]:
    """Load Hotspots Finder Where to Mine table column widths from config"""
    cfg = _load_cfg()
    defaults = {
        "System": 200, "Dist": 80, "Mineral": 130, "Price": 110, "Station": 260,
        "Type": 110, "LS": 70, "PowerPlay": 200, "Updated": 90
    }
    return cfg.get("reverse_search_column_widths", defaults)

def save_reverse_search_column_widths(widths: Dict[str, int]) -> None:
    """Save Hotspots Finder Where to Mine table column widths to config"""
    cfg = _load_cfg()
    cfg["reverse_search_column_widths"] = widths
    _save_cfg(cfg)

def load_acquisition_search_column_widths() -> Dict[str, int]:
    """Load Hotspots Finder Acquisition table column widths from config"""
    cfg = _load_cfg()
    return dict(cfg.get("acquisition_search_column_widths", {}) or {})

def save_acquisition_search_column_widths(widths: Dict[str, int]) -> None:
    """Save Hotspots Finder Acquisition table column widths to config"""
    cfg = _load_cfg()
    cfg["acquisition_search_column_widths"] = widths
    _save_cfg(cfg)

def load_merit_miner_column_widths() -> Dict[str, int]:
    """Load Hotspots Finder Merit Miner table column widths from config"""
    cfg = _load_cfg()
    return dict(cfg.get("merit_miner_column_widths", {}) or {})

def save_merit_miner_column_widths(widths: Dict[str, int]) -> None:
    """Save Hotspots Finder Merit Miner table column widths to config"""
    cfg = _load_cfg()
    cfg["merit_miner_column_widths"] = widths
    _save_cfg(cfg)

def load_surface_mining_filters() -> Dict[str, Any]:
    """Surface Mining view filters: distance, body_type (Spansh subtype or 'All'), volcanic_only"""
    cfg = _load_cfg()
    return dict(cfg.get("surface_mining_filters", {}) or {})

def save_surface_mining_filters(filters: Dict[str, Any]) -> None:
    cfg = _load_cfg()
    cfg["surface_mining_filters"] = filters
    _save_cfg(cfg)

def load_merit_miner_minerals() -> list:
    """Load the mineral chosen in the Merit Miner view, as a one-item list (English name)"""
    cfg = _load_cfg()
    return list(cfg.get("merit_miner_minerals", []) or [])

def save_merit_miner_minerals(minerals: list) -> None:
    """Save the mineral chosen in the Merit Miner view, as a one-item list (English name)"""
    cfg = _load_cfg()
    cfg["merit_miner_minerals"] = list(minerals)
    _save_cfg(cfg)

def load_column_visibility(table_key: str) -> Dict[str, bool]:
    """Load column visibility for any table"""
    cfg = _load_cfg()
    return cfg.get(f"{table_key}_column_visibility", {})

def save_column_visibility(table_key: str, visibility: Dict[str, bool]) -> None:
    """Save column visibility for any table"""
    cfg = _load_cfg()
    cfg[f"{table_key}_column_visibility"] = visibility
    _save_cfg(cfg)

def load_column_order(table_key: str) -> List[str]:
    cfg = _load_cfg()
    return cfg.get(f"{table_key}_column_order", [])


def save_column_order(table_key: str, order: List[str]) -> None:
    cfg = _load_cfg()
    cfg[f"{table_key}_column_order"] = order
    _save_cfg(cfg)


def load_commodity_market_column_widths() -> Dict[str, int]:
    """Load Commodity Market table column widths from config"""
    cfg = _load_cfg()
    defaults = {
        "system": 180, "station": 210, "type": 149, "pad": 62, "distance": 116,
        "ls": 116, "demand": 128, "price": 132, "updated": 94
    }
    return cfg.get("commodity_market_column_widths", defaults)

def save_commodity_market_column_widths(widths: Dict[str, int]) -> None:
    """Save Commodity Market table column widths to config"""
    cfg = _load_cfg()
    cfg["commodity_market_column_widths"] = widths
    _save_cfg(cfg)

def load_multiple_prices_column_widths() -> Dict[str, int]:
    """Load Multiple Prices table column widths from config"""
    cfg = _load_cfg()
    return cfg.get("multiple_prices_column_widths", {})

def save_multiple_prices_column_widths(widths: Dict[str, int]) -> None:
    """Save Multiple Prices table column widths to config"""
    cfg = _load_cfg()
    cfg["multiple_prices_column_widths"] = widths
    _save_cfg(cfg)

def load_trade_commodities_column_widths() -> Dict[str, int]:
    """Load Trade Commodities table column widths from config"""
    cfg = _load_cfg()
    return cfg.get("trade_commodities_column_widths", {})

def save_trade_commodities_column_widths(widths: Dict[str, int]) -> None:
    """Save Trade Commodities table column widths to config"""
    cfg = _load_cfg()
    cfg["trade_commodities_column_widths"] = widths
    _save_cfg(cfg)

def load_prospector_report_column_widths() -> Dict[str, int]:
    """Load Prospector Report table column widths from config"""
    cfg = _load_cfg()
    defaults = {"materials": 650, "content": 432, "time": 102}
    return cfg.get("prospector_report_column_widths", defaults)

def save_prospector_report_column_widths(widths: Dict[str, int]) -> None:
    """Save Prospector Report table column widths to config"""
    cfg = _load_cfg()
    cfg["prospector_report_column_widths"] = widths
    _save_cfg(cfg)

def load_announcement_column_widths() -> Dict[str, int]:
    """Load Announcement mineral table column widths from config"""
    cfg = _load_cfg()
    return cfg.get("announcement_column_widths", {})

def save_announcement_column_widths(widths: Dict[str, int]) -> None:
    """Save Announcement mineral table column widths to config"""
    cfg = _load_cfg()
    cfg["announcement_column_widths"] = widths
    _save_cfg(cfg)

def load_mineral_analysis_column_widths() -> Dict[str, int]:
    """Load Mineral Analysis table column widths from config"""
    cfg = _load_cfg()
    defaults = {
        "material": 268, "tons": 89, "tph": 90, "tons_per": 85,
        "avg_all": 150, "avg_pct": 141, "best_pct": 107, "latest_pct": 124, "count": 91,
        "all_hits": 70, "quality_rate": 80
    }
    return cfg.get("mineral_analysis_column_widths", defaults)

def save_mineral_analysis_column_widths(widths: Dict[str, int]) -> None:
    """Save Mineral Analysis table column widths to config"""
    cfg = _load_cfg()
    cfg["mineral_analysis_column_widths"] = widths
    _save_cfg(cfg)


# --- Safe text write (atomic) ---
def _atomic_write_text(path: str, text: str, *, allow_fallback: bool = True, newline: Optional[str] = None) -> None:
    tmp_path = None
    try:
        folder = os.path.dirname(path) or "."
        os.makedirs(folder, exist_ok=True)
        if allow_fallback:
            tmp_path = path + ".tmp"
            stream = open(tmp_path, "w", encoding="utf-8", newline=newline)
        else:
            stream = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline=newline, dir=folder,
                                                 prefix=os.path.basename(path) + ".", suffix=".tmp",
                                                 delete=False)
            tmp_path = stream.name
        with stream as f:
            f.write(text)
            if not allow_fallback:
                f.flush()
                os.fsync(f.fileno())
        os.replace(tmp_path, path)
    except Exception as e:
        if not allow_fallback:
            raise
        try:
            with open(path, "w", encoding="utf-8", newline=newline) as f:
                f.write(text)
        except Exception:
            pass
        log.exception("Atomic write failed for %s: %s", path, e)
    finally:
        if not allow_fallback and tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                log.warning("Could not remove temporary config file: %s", tmp_path)


# --- Config Migration System ---
def needs_config_migration(config: Dict[str, Any]) -> bool:
    """Check if config needs migration based on version or missing required fields"""
    from version import get_config_version
    
    current_config_version = get_config_version()
    file_config_version = config.get("config_version", "0.0.0")

    if "discord_webhook_url" in config:
        return True
    
    # Force migration for versions before 4.3.6
    if file_config_version in ["4.1.7", "4.1.8"]:
        log.info(f"Forcing migration from {file_config_version} to {current_config_version}")
        return True
    
    # Version-based migration check
    if file_config_version != current_config_version:
        log.info(f"Config version mismatch: file={file_config_version}, current={current_config_version}")
        return True
    
    # Structure-based migration check (for critical new fields)
    required_fields = [
        "announce_preset_1", "announce_preset_2", "announce_preset_3", 
        "announce_preset_4", "announce_preset_5", "last_material_settings"
    ]
    
    for field in required_fields:
        if field not in config:
            log.info(f"Missing required field: {field}")
            return True
    
    # Check if presets have Core/Non-Core fields (recent addition)
    for i in range(1, 6):
        preset_key = f"announce_preset_{i}"
        if preset_key in config:
            preset_data = config[preset_key]
            if "Core Asteroids" not in preset_data or "Non-Core Asteroids" not in preset_data:
                log.info(f"Preset {i} missing Core/Non-Core asteroid fields")
                return True
    
    return False


def should_overwrite_config() -> bool:
    """
    Determine if installer should overwrite existing config.json
    
    Returns:
        True: Overwrite (breaking changes need migration)
        False: Preserve existing config (safe to keep user settings)
    """
    try:
        existing_config = _load_cfg()
        return needs_config_migration(existing_config)
    except Exception as e:
        log.warning(f"Could not check existing config: {e}")
        return True  # If we can't read it, safer to overwrite


def migrate_config(config: Dict[str, Any]) -> Dict[str, Any]:
    """Migrate config to current version, preserving user settings where possible"""
    import logging
    from datetime import datetime
    from version import get_config_version
    
    log = logging.getLogger("EliteMining.Migration")
    log.info(f"Starting config migration at {datetime.now().isoformat()}")
    
    original_version = config.get("config_version", "unknown")
    target_version = get_config_version()
    log.info(f"Migrating from {original_version} to {target_version}")
    
    # Add version field if missing
    config["config_version"] = target_version
    log.info(f"Updated config_version to {target_version}")
    
    # Add missing presets with defaults
    default_preset_structure = {
        "announce_map": {},
        "min_pct_map": {},
        "announce_threshold": 20.0,
        "Core Asteroids": True,
        "Non-Core Asteroids": True
    }
    
    presets_added = 0
    for i in range(1, 6):
        preset_key = f"announce_preset_{i}"
        if preset_key not in config:
            config[preset_key] = default_preset_structure.copy()
            presets_added += 1
        else:
            # Ensure Core/Non-Core fields exist in existing presets
            if "Core Asteroids" not in config[preset_key]:
                config[preset_key]["Core Asteroids"] = (i % 2 == 1)  # Alternate defaults
                log.info(f"Added Core Asteroids field to preset {i}")
            if "Non-Core Asteroids" not in config[preset_key]:
                config[preset_key]["Non-Core Asteroids"] = (i % 2 == 0)
                log.info(f"Added Non-Core Asteroids field to preset {i}")
    
    
    # Ensure last_material_settings exists and has Core/Non-Core fields
    if "last_material_settings" not in config:
        config["last_material_settings"] = {
            "announce_map": {},
            "min_pct_map": {},
            "announce_threshold": 20.0,
            "Core Asteroids": True,
            "Non-Core Asteroids": False
        }
        log.info("Added missing last_material_settings configuration")
    else:
        last_settings = config["last_material_settings"]
        if "Core Asteroids" not in last_settings:
            last_settings["Core Asteroids"] = True
            log.info("Added Core Asteroids field to last_material_settings")
        if "Non-Core Asteroids" not in last_settings:
            last_settings["Non-Core Asteroids"] = False
            log.info("Added Non-Core Asteroids field to last_material_settings")
    
    # Add Tritium to all presets and main announce/min_pct maps
    materials_added = []
    if "announce_map" in config and "Tritium" not in config["announce_map"]:
        config["announce_map"]["Tritium"] = True
        materials_added.append("Tritium")
    if "min_pct_map" in config and "Tritium" not in config["min_pct_map"]:
        config["min_pct_map"]["Tritium"] = 20.0
    
    # Add Tritium to all saved presets
    for i in range(1, 6):
        preset_key = f"announce_preset_{i}"
        if preset_key in config:
            if "announce_map" in config[preset_key] and "Tritium" not in config[preset_key]["announce_map"]:
                config[preset_key]["announce_map"]["Tritium"] = True
            if "min_pct_map" in config[preset_key] and "Tritium" not in config[preset_key]["min_pct_map"]:
                config[preset_key]["min_pct_map"]["Tritium"] = 20.0
    
    # Add Tritium to last_material_settings
    if "last_material_settings" in config:
        if "announce_map" in config["last_material_settings"] and "Tritium" not in config["last_material_settings"]["announce_map"]:
            config["last_material_settings"]["announce_map"]["Tritium"] = True
        if "min_pct_map" in config["last_material_settings"] and "Tritium" not in config["last_material_settings"]["min_pct_map"]:
            config["last_material_settings"]["min_pct_map"]["Tritium"] = 20.0
    
    # Add Coltan to all presets and main announce/min_pct maps
    if "announce_map" in config and "Coltan" not in config["announce_map"]:
        config["announce_map"]["Coltan"] = True
        materials_added.append("Coltan")
    if "min_pct_map" in config and "Coltan" not in config["min_pct_map"]:
        config["min_pct_map"]["Coltan"] = 20.0
    
    # Add Coltan to all saved presets
    for i in range(1, 6):
        preset_key = f"announce_preset_{i}"
        if preset_key in config:
            if "announce_map" in config[preset_key] and "Coltan" not in config[preset_key]["announce_map"]:
                config[preset_key]["announce_map"]["Coltan"] = True
            if "min_pct_map" in config[preset_key] and "Coltan" not in config[preset_key]["min_pct_map"]:
                config[preset_key]["min_pct_map"]["Coltan"] = 20.0
    
    # Add Coltan to last_material_settings
    if "last_material_settings" in config:
        if "announce_map" in config["last_material_settings"] and "Coltan" not in config["last_material_settings"]["announce_map"]:
            config["last_material_settings"]["announce_map"]["Coltan"] = True
        if "min_pct_map" in config["last_material_settings"] and "Coltan" not in config["last_material_settings"]["min_pct_map"]:
            config["last_material_settings"]["min_pct_map"]["Coltan"] = 20.0
    
    if materials_added:
        log.info(f"Added new materials: {', '.join(materials_added)}")
    
    # Add Discord integration fields if missing
    config.pop("discord_webhook_url", None)
    discord_fields_added = []
    if "discord_enabled" not in config:
        config["discord_enabled"] = True
        discord_fields_added.append("discord_enabled")
    if "discord_username" not in config:
        config["discord_username"] = ""
        discord_fields_added.append("discord_username")
    
    if discord_fields_added:
        log.info(f"Added Discord integration fields: {', '.join(discord_fields_added)}")
    
    # Add API upload fields if missing
    api_fields_added = []
    if "api_upload_enabled" not in config:
        config["api_upload_enabled"] = False
        api_fields_added.append("api_upload_enabled")
    if "api_endpoint_url" not in config:
        config["api_endpoint_url"] = "https://elitemining.example.com"
        api_fields_added.append("api_endpoint_url")
    if "api_key" not in config:
        config["api_key"] = ""
        api_fields_added.append("api_key")
    if "cmdr_name_for_api" not in config:
        config["cmdr_name_for_api"] = ""
        api_fields_added.append("cmdr_name_for_api")
    if "player_power" not in config:
        config["player_power"] = ""
        api_fields_added.append("player_power")

    if api_fields_added:
        log.info(f"Added API upload fields: {', '.join(api_fields_added)}")
    
    # Add Distance Calculator fields if missing
    distance_fields_added = []
    if "home_system" not in config:
        config["home_system"] = ""
        distance_fields_added.append("home_system")
    if "fleet_carrier_system" not in config:
        config["fleet_carrier_system"] = ""
        distance_fields_added.append("fleet_carrier_system")
    if "distance_calculator_system_a" not in config:
        config["distance_calculator_system_a"] = ""
        distance_fields_added.append("distance_calculator_system_a")
    if "distance_calculator_system_b" not in config:
        config["distance_calculator_system_b"] = ""
        distance_fields_added.append("distance_calculator_system_b")
    
    if distance_fields_added:
        log.info(f"Added Distance Calculator fields: {', '.join(distance_fields_added)}")
    
    # Fix auto_switch_tabs - ensure it's a proper boolean (fixes issue after update)
    if "auto_switch_tabs" in config:
        # Re-save as proper boolean to fix any type issues
        config["auto_switch_tabs"] = bool(config["auto_switch_tabs"])
    else:
        config["auto_switch_tabs"] = True  # Default to enabled
        log.info("Added auto_switch_tabs setting (default: enabled)")
    
    log.info(f"Config migration completed successfully from {original_version} to {target_version}")
    return config


# API Upload Configuration
def load_api_upload_enabled() -> bool:
    """Load API upload enabled state from config"""
    cfg = _load_cfg()
    return cfg.get("api_upload_enabled", False)

def save_api_upload_enabled(enabled: bool) -> None:
    """Save API upload enabled state to config"""
    cfg = _load_cfg()
    cfg["api_upload_enabled"] = enabled
    _save_cfg(cfg)

def load_api_endpoint_url() -> str:
    """Load API endpoint URL from config"""
    cfg = _load_cfg()
    return cfg.get("api_endpoint_url", "https://elitemining.example.com")

def save_api_endpoint_url(url: str) -> None:
    """Save API endpoint URL to config (validates URL format)"""
    url = url.strip().rstrip('/')
    if url and not (url.startswith('http://') or url.startswith('https://')):
        raise ValueError("URL must start with http:// or https://")
    cfg = _load_cfg()
    cfg["api_endpoint_url"] = url
    _save_cfg(cfg)

def load_api_key() -> str:
    """Load API key from config"""
    cfg = _load_cfg()
    return cfg.get("api_key", "")

def save_api_key(key: str) -> None:
    """Save API key to config"""
    cfg = _load_cfg()
    cfg["api_key"] = key.strip()
    _save_cfg(cfg)

def load_cmdr_name_for_api() -> str:
    """Load Commander name for API from config"""
    cfg = _load_cfg()
    return cfg.get("cmdr_name_for_api", "")

def save_cmdr_name_for_api(name: str) -> None:
    """Save Commander name for API to config"""
    cfg = _load_cfg()
    cfg["cmdr_name_for_api"] = name.strip()
    _save_cfg(cfg)

def load_player_power() -> str:
    """Load player's pledged Powerplay power from config"""
    cfg = _load_cfg()
    return cfg.get("player_power", "")

def save_player_power(power: str) -> None:
    """Save player's pledged Powerplay power to config"""
    cfg = _load_cfg()
    cfg["player_power"] = power.strip()
    _save_cfg(cfg)

def load_player_power_journal_time() -> str:
    """Timestamp of the journal pledge event last applied to the pledged power"""
    cfg = _load_cfg()
    return cfg.get("player_power_journal_time", "")

def save_player_power_journal_time(timestamp: str) -> None:
    cfg = _load_cfg()
    cfg["player_power_journal_time"] = timestamp
    _save_cfg(cfg)

def load_api_upload_settings() -> Dict[str, Any]:
    """Load all API upload settings as a dict"""
    cfg = _load_cfg()
    return {
        "enabled": cfg.get("api_upload_enabled", False),
        "endpoint_url": cfg.get("api_endpoint_url", "https://elitemining.example.com"),
        "api_key": cfg.get("api_key", ""),
        "cmdr_name": cfg.get("cmdr_name_for_api", "")
    }

def save_api_upload_settings(settings: Dict[str, Any]) -> None:
    """Save all API upload settings from a dict"""
    cfg = _load_cfg()
    if "enabled" in settings:
        cfg["api_upload_enabled"] = settings["enabled"]
    if "endpoint_url" in settings:
        url = settings["endpoint_url"].strip().rstrip('/')
        if url and not (url.startswith('http://') or url.startswith('https://')):
            raise ValueError("URL must start with http:// or https://")
        cfg["api_endpoint_url"] = url
    if "api_key" in settings:
        cfg["api_key"] = settings["api_key"].strip()
    if "cmdr_name" in settings:
        cfg["cmdr_name_for_api"] = settings["cmdr_name"].strip()
    _save_cfg(cfg)


# Distance Calculator Configuration
def load_home_system() -> str:
    """Load home system from config"""
    cfg = _load_cfg()
    return cfg.get("home_system", "")

def save_home_system(system_name: str) -> None:
    """Save home system to config"""
    cfg = _load_cfg()
    cfg["home_system"] = system_name.strip()
    _save_cfg(cfg)

def load_fleet_carrier_system() -> str:
    """Load fleet carrier system from config"""
    cfg = _load_cfg()
    return cfg.get("fleet_carrier_system", "")

def save_fleet_carrier_system(system_name: str) -> None:
    """Save fleet carrier system to config"""
    cfg = _load_cfg()
    cfg["fleet_carrier_system"] = system_name.strip()
    _save_cfg(cfg)

def load_distance_calculator_systems() -> tuple:
    """Load System A and System B from config"""
    cfg = _load_cfg()
    system_a = cfg.get("distance_calculator_system_a", "")
    system_b = cfg.get("distance_calculator_system_b", "")
    return system_a, system_b

def save_distance_calculator_systems(system_a: str, system_b: str) -> None:
    """Save System A and System B to config"""
    cfg = _load_cfg()
    cfg["distance_calculator_system_a"] = system_a.strip()
    cfg["distance_calculator_system_b"] = system_b.strip()
    _save_cfg(cfg)

# Theme settings
def load_theme() -> str:
    """Load current theme setting. Default is 'modern'.

    One-time migration: users who had another theme saved before Modern became the default are
    switched to Modern once (they can switch back; their choice is then kept)."""
    cfg = _load_cfg()
    if not cfg.get("theme_modern_default_applied") and cfg:
        if cfg.get("theme") not in (None, "modern"):
            cfg["theme"] = "modern"
        cfg["theme_modern_default_applied"] = True
        _save_cfg(cfg)
        flush_config()
    return cfg.get("theme", "modern")

def save_theme(theme: str) -> None:
    """Save theme setting (an explicit choice, so the one-time Modern migration never reruns)"""
    cfg = _load_cfg()
    cfg["theme"] = theme
    cfg["theme_modern_default_applied"] = True
    _save_cfg(cfg)
    flush_config()  # the app restarts right after a theme change; don't leave it in the throttle window

def load_ui_scale() -> float:
    """Load UI scale factor applied to fonts/row heights. Default is 1.0 (100%)."""
    cfg = _load_cfg()
    return cfg.get("ui_scale", 1.0)

def save_ui_scale(scale: float) -> None:
    """Save UI scale factor"""
    cfg = _load_cfg()
    cfg["ui_scale"] = scale
    _save_cfg(cfg)

def scaled_font(base_size: int, weight: str = "normal", family: str = "Segoe UI"):
    """Return a font tuple scaled by the configured UI scale factor"""
    size = round(base_size * load_ui_scale())
    return (family, size) if weight == "normal" else (family, size, weight)

def scaled_px(base_px: int) -> int:
    """Return a pixel size (e.g. rowheight) scaled by the configured UI scale factor"""
    return round(base_px * load_ui_scale())

def load_sidebar_cargo_on_top(default: bool) -> bool:
    return _load_cfg().get("sidebar_cargo_on_top", default)

def save_sidebar_cargo_on_top(cargo_on_top: bool) -> None:
    cfg = _load_cfg()
    cfg["sidebar_cargo_on_top"] = cargo_on_top
    _save_cfg(cfg)

def load_sidebar_sash_position() -> Optional[int]:
    """Load saved sidebar sash position (Ship Presets / Cargo Monitor split)"""
    cfg = _load_cfg()
    return cfg.get("sidebar_sash_position")

def save_sidebar_sash_position(position: int) -> None:
    """Save sidebar sash position"""
    cfg = _load_cfg()
    cfg["sidebar_sash_position"] = position
    _save_cfg(cfg)

def load_modern_sidebar_sash_position() -> Optional[int]:
    """Saved Cargo Monitor (top pane) height for the Modern theme's sidebar. Separate from the
    classic key because there the top pane is Ship Presets."""
    cfg = _load_cfg()
    return cfg.get("sidebar_sash_position_modern")

def save_modern_sidebar_sash_position(position: int) -> None:
    """Save Modern theme sidebar sash position (Cargo Monitor pane height)"""
    cfg = _load_cfg()
    cfg["sidebar_sash_position_modern"] = position
    _save_cfg(cfg)

def load_main_sash_position() -> Optional[int]:
    """Load saved main horizontal sash position (content / sidebar split)"""
    cfg = _load_cfg()
    return cfg.get("main_sash_position")

def save_main_sash_position(position: int) -> None:
    """Save main horizontal sash position"""
    cfg = _load_cfg()
    cfg["main_sash_position"] = position
    _save_cfg(cfg)

def load_sysfinder_sash_position() -> Optional[int]:
    """Load saved system finder vertical sash position (filters / results split)"""
    cfg = _load_cfg()
    return cfg.get("sysfinder_sash_position")

def save_sysfinder_sash_position(position: int) -> None:
    """Save system finder vertical sash position"""
    cfg = _load_cfg()
    cfg["sysfinder_sash_position"] = position
    _save_cfg(cfg)

def load_prospector_tables_sash_position() -> Optional[int]:
    """Load saved prospector tables sash position (Prospector Reports / Material Analysis split)"""
    cfg = _load_cfg()
    return cfg.get("prospector_tables_sash_position")

def save_prospector_tables_sash_position(position: int) -> None:
    """Save prospector tables sash position"""
    cfg = _load_cfg()
    cfg["prospector_tables_sash_position"] = position
    _save_cfg(cfg)

def load_preset_expanded_groups() -> list:
    """Load list of expanded ship preset groups"""
    cfg = _load_cfg()
    return cfg.get("preset_expanded_groups", [])

def save_preset_expanded_groups(groups: list) -> None:
    """Save list of expanded ship preset groups"""
    cfg = _load_cfg()
    cfg["preset_expanded_groups"] = groups
    _save_cfg(cfg)

def load_active_ship_preset() -> Optional[str]:
    """Load the name of the currently active ship preset"""
    cfg = _load_cfg()
    return cfg.get("active_ship_preset")

def save_active_ship_preset(name: Optional[str]) -> None:
    """Save the name of the currently active ship preset"""
    cfg = _load_cfg()
    if name:
        cfg["active_ship_preset"] = name
    else:
        cfg.pop("active_ship_preset", None)
    _save_cfg(cfg)

def load_ship_preset_auto_load() -> dict:
    return dict(_load_cfg().get("ship_preset_auto_load", {}))

def save_ship_preset_auto_load(assignments: dict) -> None:
    update_config_value("ship_preset_auto_load", assignments)

def load_ship_preset_ships() -> dict:
    """Per-ship presets, keyed by '<commander FID>:<ShipID>' (ship IDs repeat across commanders)."""
    data = _load_cfg().get("ship_preset_ships", {})
    data = data if isinstance(data, dict) else {}
    return {key: dict(data.get(key) or {}) for key in ("presets", "auto_load", "labels")}

def save_ship_preset_ships(data: dict) -> None:
    update_config_value("ship_preset_ships", data)

# Layout version for migration - increment when layout changes require reset
LAYOUT_VERSION = 3  # v4.6.4 - fixed sash initialization timing

def migrate_layout_settings() -> None:
    """Check and migrate layout settings when upgrading versions.
    Resets sash positions if layout version has changed."""
    cfg = _load_cfg()
    saved_layout_version = cfg.get("layout_version", 0)
    
    if saved_layout_version < LAYOUT_VERSION:
        # Reset sash positions to defaults for new layout
        if "sidebar_sash_position" in cfg:
            del cfg["sidebar_sash_position"]
        if "main_sash_position" in cfg:
            del cfg["main_sash_position"]
        
        # Update layout version
        cfg["layout_version"] = LAYOUT_VERSION
        _save_cfg(cfg)
