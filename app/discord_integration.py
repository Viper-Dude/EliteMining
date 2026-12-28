"""Share a mining card on Discord: copy the image and open the channel to paste it in."""

import io
import logging
import os
import shutil
import subprocess
import sys
import webbrowser

from path_utils import open_path

log = logging.getLogger(__name__)

DISCORD_CHANNEL_URL = "https://discord.com/channels/1424426669334069361/1428414528600932382"
DISCORD_APP_URL = DISCORD_CHANNEL_URL.replace("https://discord.com/", "discord://-/")


def open_channel() -> bool:
    """Open the channel in the Discord app, or in the browser when the app isn't installed."""
    try:
        if _desktop_app_installed():
            open_path(DISCORD_APP_URL)
            return True
    except Exception as e:
        log.warning(f"[CARD] Could not open the Discord app: {e}")
    try:
        return webbrowser.open(DISCORD_CHANNEL_URL)
    except Exception as e:
        log.warning(f"[CARD] Could not open Discord in the browser: {e}")
        return False


def _desktop_app_installed() -> bool:
    """Whether a program is registered for discord:// links."""
    if sys.platform == "win32":
        import winreg
        try:
            return bool(winreg.QueryValue(winreg.HKEY_CLASSES_ROOT, r"discord\shell\open\command"))
        except OSError:
            return False
    result = subprocess.run(["xdg-mime", "query", "default", "x-scheme-handler/discord"],
                            capture_output=True, text=True, timeout=5)
    return bool(result.stdout.strip())


def copy_card_image(card_path: str) -> bool:
    """Put the card on the clipboard as an image; False when that isn't possible."""
    try:
        return _copy_windows(card_path) if sys.platform == "win32" else _copy_linux(card_path)
    except Exception as e:
        log.warning(f"[CARD] Could not copy card image: {e}")
        return False


def _copy_windows(card_path: str) -> bool:
    import win32clipboard
    from PIL import Image

    bmp = io.BytesIO()
    with Image.open(card_path) as img:
        img.convert("RGB").save(bmp, "BMP")
    win32clipboard.OpenClipboard()
    try:
        win32clipboard.EmptyClipboard()
        # CF_DIB is a BMP without its 14-byte file header
        win32clipboard.SetClipboardData(win32clipboard.CF_DIB, bmp.getvalue()[14:])
    finally:
        win32clipboard.CloseClipboard()
    return True


def _copy_linux(card_path: str) -> bool:
    tools = [["xclip", "-selection", "clipboard", "-t", "image/png"]]
    if os.environ.get("WAYLAND_DISPLAY"):
        tools.insert(0, ["wl-copy", "--type", "image/png"])
    for command in tools:
        if not shutil.which(command[0]):
            continue
        try:
            with open(card_path, "rb") as card:
                # Both tools stay in the background holding the image, so their output must not be piped
                subprocess.run(command, stdin=card, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=5, check=True)
            return True
        except (OSError, subprocess.SubprocessError) as e:
            log.warning(f"[CARD] {command[0]} could not copy the card: {e}")
    return False
