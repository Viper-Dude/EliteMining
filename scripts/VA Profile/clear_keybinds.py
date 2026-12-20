"""
Clear all keybinds from VoiceAttack profile
Creates clean profile for installer with no keybinds
"""

import sys
import logging
import re
import xml.etree.ElementTree as ET
from pathlib import Path

# Add app directory to path
app_dir = Path(__file__).parent.parent.parent / "app"
sys.path.insert(0, str(app_dir))

from va_profile_parser import VAProfileParser

sys.path.insert(0, str(Path(__file__).parent.parent))
from update_version import NEW_VERSION, VA_PROFILE_VERSION

logging.basicConfig(level=logging.INFO, format='%(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


def clear_keybinds_from_profile(input_profile: str, output_profile: str):
    """
    Remove all keybinds from profile
    
    Args:
        input_profile: Path to source profile
        output_profile: Path to save cleaned profile
    """
    logger.info("="*60)
    logger.info("Clearing Keybinds from Profile")
    logger.info("="*60)
    
    # Parse profile
    logger.info(f"\nReading: {input_profile}")
    parser = VAProfileParser()
    tree = parser.parse(input_profile)
    
    # Clear keybinds from all commands
    cleared_count = 0
    
    for command in tree.findall(".//Command"):
        cmd_name_elem = command.find("CommandString")
        cmd_name = cmd_name_elem.text if cmd_name_elem is not None else "Unknown"
        
        had_keybind = False
        
        # Remove keyboard shortcut elements
        use_shortcut = command.find("UseShortcut")
        if use_shortcut is not None and use_shortcut.text == "true":
            had_keybind = True
        if use_shortcut is not None:
            command.remove(use_shortcut)
        
        shortcut_value = command.find("CommandKeyValue")
        if shortcut_value is not None:
            command.remove(shortcut_value)
        
        keys_released = command.find("KeysReleased")
        if keys_released is not None:
            command.remove(keys_released)
        
        # Remove joystick shortcut elements (CORRECT element names)
        use_joystick = command.find("UseJoystick")
        if use_joystick is not None and use_joystick.text == "true":
            had_keybind = True
        if use_joystick is not None:
            command.remove(use_joystick)
        
        # Remove lowercase joystick elements
        joystick_num = command.find("joystickNumber")
        if joystick_num is not None:
            command.remove(joystick_num)
        
        joystick_btn = command.find("joystickButton")
        if joystick_btn is not None:
            command.remove(joystick_btn)
        
        joystick_num2 = command.find("joystickNumber2")
        if joystick_num2 is not None:
            command.remove(joystick_num2)
        
        joystick_btn2 = command.find("joystickButton2")
        if joystick_btn2 is not None:
            command.remove(joystick_btn2)
        
        joystick_up = command.find("joystickUp")
        if joystick_up is not None:
            command.remove(joystick_up)
        
        joystick_exclusive = command.find("joystickExclusive")
        if joystick_exclusive is not None:
            command.remove(joystick_exclusive)
        
        joystick_value = command.find("JoystickValue")
        if joystick_value is not None:
            command.remove(joystick_value)
        
        joystick_released = command.find("JoystickButtonsReleased")
        if joystick_released is not None:
            command.remove(joystick_released)
        
        # Remove mouse shortcut elements
        use_mouse = command.find("UseMouse")
        if use_mouse is not None and use_mouse.text == "true":
            had_keybind = True
        if use_mouse is not None:
            command.remove(use_mouse)
        
        # Remove all Mouse elements
        for i in range(1, 10):
            mouse_elem = command.find(f"Mouse{i}")
            if mouse_elem is not None:
                command.remove(mouse_elem)
        
        mouse_up = command.find("MouseUpOnly")
        if mouse_up is not None:
            command.remove(mouse_up)
        
        mouse_pass = command.find("MousePassThru")
        if mouse_pass is not None:
            command.remove(mouse_pass)
        
        mouse_value = command.find("MouseValue")
        if mouse_value is not None:
            command.remove(mouse_value)
        
        mouse_released = command.find("MouseButtonsReleased")
        if mouse_released is not None:
            command.remove(mouse_released)
        
        # Remove shortcut options (long press, double tap, etc.)
        # These are the ACTUAL element names used by VoiceAttack
        shortcut_options_to_remove = [
            # Invoked flags
            "DoubleTapInvoked",
            "LongTapInvoked",
            "ShortTapDelayedInvoked",
            # Level settings (controls which input triggers long/double tap)
            "HotkeyDoubleTapLevel",
            "MouseDoubleTapLevel",
            "JoystickDoubleTapLevel",
            "HotkeyLongTapLevel",
            "MouseLongTapLevel",
            "JoystickLongTapLevel",
            # Repeat settings
            "KeepRepeating",
            "RepeatIfKeysDown",
            "RepeatIfMouseDown",
            "RepeatIfJoystickDown",
            # Variable shortcuts
            "UseVariableMouseShortcut",
            "UseVariableJoystickShortcut",
            "VariableJoystickShortcut",
            "VariableMouseShortcut",
            # Other options
            "NoOtherKeysDown",
            "NoOtherMouseButtonsDown",
            "NoOtherJoystickButtonsDown",
            # Legacy names (just in case)
            "DoubleTap",
            "LongPress",
            "InvokeOnSingleTap",
            "InvokeOnShortPress",
            "NoOtherButtonsDown",
            "RepeatWhileHeld",
        ]
        
        for option_name in shortcut_options_to_remove:
            option_elem = command.find(option_name)
            if option_elem is not None:
                command.remove(option_elem)
        
        if had_keybind:
            cleared_count += 1
            logger.debug(f"  Cleared: {cmd_name}")
    
    # Save cleaned profile
    logger.info(f"\n✓ Cleared keybinds from {cleared_count} commands")
    logger.info(f"\nSaving: {output_profile}")
    
    xml = ET.tostring(tree.getroot(), encoding='utf-8', xml_declaration=True).decode('utf-8')
    xml = xml.replace('\r\n', '\n').replace('\n', '\r\n')
    Path(output_profile).write_bytes(xml.encode('utf-8-sig'))
    
    logger.info("\n✓ Clean profile created successfully!")
    logger.info("="*60)


def main():
    """Main entry point"""
    
    # Standard path for VoiceAttack profile
    project_root = Path(__file__).parent.parent.parent
    standard_profile_dir = project_root / "Voiceattack Profile"
    profile_version = VA_PROFILE_VERSION
    if not profile_version:
        # No profile update this release: use the version of the .vap that is actually shipped
        vap_files = list(standard_profile_dir.glob("EliteMining v*-Profile.vap"))
        m = re.search(r'EliteMining v([\d.]+)-Profile\.vap', vap_files[0].name) if len(vap_files) == 1 else None
        profile_version = m.group(1) if m else NEW_VERSION

    # Check if arguments provided
    if len(sys.argv) >= 2:
        input_profile = sys.argv[1]
        if len(sys.argv) >= 3:
            output_profile = sys.argv[2]
        else:
            output_profile = input_profile
    else:
        # Interactive mode
        print("\n" + "="*60)
        print("VoiceAttack Profile Keybind Cleaner")
        print("="*60)
        
        default_input = standard_profile_dir / f"EliteMining v{profile_version}-Profile.vap"
        if default_input.is_file():
            input_profile = str(default_input)
            print(f"\nFound profile: {default_input.name}")
        else:
            print(f"\nProfile not found: {default_input}")
            input_choice = input("\nEnter input profile filename or path: ").strip().strip('"')
            input_path_obj = Path(input_choice)
            if not input_path_obj.is_absolute():
                input_profile = str(standard_profile_dir / input_choice)
            else:
                input_profile = input_choice
        
        output_profile = input_profile
        
        print()
    
    if not Path(input_profile).exists():
        logger.error(f"Input profile not found: {input_profile}")
        return 1
    
    try:
        clear_keybinds_from_profile(input_profile, output_profile)
        notice_file = standard_profile_dir / "VA_PROFILE_UPDATE_NOTICE.txt"
        notice = notice_file.read_bytes().decode('utf-8')
        notice = re.sub(r'(EliteMining v)[\d.]+', lambda m: m.group(1) + profile_version, notice)
        notice = re.sub(r'(VoiceAttack profile \(v)[\d.]+', lambda m: m.group(1) + profile_version, notice)
        notice_file.write_bytes(notice.encode('utf-8'))
        logger.info(f"Updated profile notice to v{profile_version}")
        return 0
    except Exception as e:
        logger.error(f"Failed: {e}", exc_info=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
