"""Optional VR window: one ordinary window with the last prospector result, cargo and Auto Prices,
for showing in a headset with a window capture tool. Unlike the text overlays it never hides, and it
works with "Enable Text Overlay" off."""

import functools
import logging
import re
import tkinter as tk
import tkinter.font as tkfont

from app_utils import get_app_icon_path
from config import _load_cfg, load_pp_mode, load_theme, update_config_value
from localization import t
from overlays import _OVERLAY_SUPPORTED, _find_game_window, cargo_text_lines, is_game_focused
from ui.theme import get_theme_colors

log = logging.getLogger("EliteMining")

GEOMETRY_KEY = "vr_window_geometry"
TEXT_SIZES = {"Small": 20, "Normal": 24, "Large": 28}
DEFAULT_SIZE = (1000, 800)
MIN_SIZE = (320, 200)
MARGIN = 16
MAX_PRICES = 5


def _isolated(method):
    """Log a failure and carry on, so the VR window can never stop the desktop overlays or the refresh loop."""
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        try:
            return method(self, *args, **kwargs)
        except Exception:
            self.app._log_overlay_error_once(f"VR window {method.__name__}")
    return wrapper


def fit_blocks(blocks, max_lines):
    """Lines of (head, body, tail) blocks with an empty line between them. When they don't all fit, body rows
    are replaced by "+3 more", taking from the longest block first. Returns (row, is_heading) pairs."""
    shown = [len(body) for _head, body, _tail in blocks]

    def height(i):
        head, body, tail = blocks[i]
        return len(head) + shown[i] + (shown[i] < len(body)) + len(tail)

    while sum(map(height, range(len(blocks)))) + len(blocks) - 1 > max_lines:
        # The first cut has to hide two rows, because "+n more" takes up a row itself
        cuttable = [i for i, (_head, body, _tail) in enumerate(blocks)
                    if shown[i] >= (2 if shown[i] == len(body) else 1)]
        if not cuttable:
            break
        longest = max(cuttable, key=lambda i: (height(i), i))
        shown[longest] -= 2 if shown[longest] == len(blocks[longest][1]) else 1

    lines = []
    for i, (head, body, tail) in enumerate(blocks):
        if lines:
            lines.append(("", False))
        rows = list(head) + list(body[:shown[i]])
        if shown[i] < len(body):
            rows.append(t('settings.vr_window_more', count=len(body) - shown[i]))
        rows += tail
        lines += [(row, n == 0) for n, row in enumerate(rows)]
    if len(lines) > max_lines:
        lines = lines[:max(0, max_lines - 1)] + [("…", False)]
    return lines


def fit_text(row, width, measure):
    """Shorten a row to the width. A (start, middle, end) row loses its middle first."""
    start, middle, end = row if isinstance(row, tuple) else ("", row, "")
    if measure(start + middle + end) <= width:
        return start + middle + end
    while middle:
        middle = middle[:-1]
        text = start + middle.rstrip() + "…" + end
        if measure(text) <= width:
            return text
    return fit_text(start + end, width, measure) if start or end else "…"


def prospector_block(text):
    """Keep the heading, the remaining share, the content and the core; only minerals may be cut."""
    lines = text.split("\n")
    ends = (t('settings.overlay_material_content'), t('settings.overlay_core_detected'))
    tail = [line for line in lines[2:] if line.startswith(ends)]
    return lines[:2], [line for line in lines[2:] if not line.startswith(ends)], tail


class VrWindow:
    def __init__(self, app):
        self.app = app
        self.window = None
        self.canvas = None
        self.system = None  # last system the journal reported, None until then
        self._prospector_text = ""
        self._prices = None  # (system, results)
        self._price_block = None  # (in-system setting, block) built from _prices
        self._cargo_block = None
        self._drawn = None
        self._save_job = None

    # -- window ---------------------------------------------------------------
    @_isolated
    def apply(self):
        """Open or close the window to match the setting."""
        if self.app.vr_window_enabled.get() and _OVERLAY_SUPPORTED:
            if self.window is None:
                self._open()
        else:
            self.close()

    def _open(self):
        self._colors = get_theme_colors(load_theme())
        window = tk.Toplevel(self.app)
        window.withdraw()
        try:
            window.title(t('settings.vr_window_title'))
            window.configure(bg=self._colors['bg'])
            window.minsize(*MIN_SIZE)
            window.geometry(self._start_geometry())
            try:
                window.iconbitmap(get_app_icon_path())
            except Exception:
                pass
            self._font = tkfont.Font(root=window, family="Consolas", size=self._font_size())
            self._heading_font = tkfont.Font(root=window, family="Consolas", size=self._font_size(), weight="bold")
            self.canvas = tk.Canvas(window, bg=self._colors['bg'], highlightthickness=0, bd=0)
            self.canvas.pack(fill="both", expand=True)
            self.canvas.bind("<Configure>", lambda e: self._draw())
            window.bind("<Configure>", self._on_configure)
            window.protocol("WM_DELETE_WINDOW", lambda: self.app.vr_window_enabled.set(False))
            window.update_idletasks()
            self._show_without_focus(window)
        except Exception:
            window.destroy()
            self.canvas = None
            raise
        self.window = window
        self._drawn = None
        self.update_cargo(self.app.cargo_monitor, *self.app._cargo_overlay_figures())
        self._draw()

    @staticmethod
    def _show_without_focus(window):
        """deiconify() can take the keyboard focus, and with it the ship controls."""
        import ctypes
        import ctypes.wintypes
        hwnd = ctypes.wintypes.HWND(int(window.wm_frame(), 16))
        behind = _find_game_window() if is_game_focused() else None
        # SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE | SWP_SHOWWINDOW
        ctypes.windll.user32.SetWindowPos(hwnd, ctypes.wintypes.HWND(behind), 0, 0, 0, 0, 0x1 | 0x2 | 0x10 | 0x40)

    def _start_geometry(self):
        match = re.fullmatch(r'(\d+)x(\d+)\+(-?\d+)\+(-?\d+)', str(_load_cfg().get(GEOMETRY_KEY, "")))
        width, height = DEFAULT_SIZE
        if match:
            width, height, x, y = map(int, match.groups())
            if self._on_a_screen(x, y, width):
                return f"{width}x{height}+{x}+{y}"
        screen_w, screen_h = self.app.winfo_screenwidth(), self.app.winfo_screenheight()
        # Room for the title bar and the taskbar
        width, height = min(width, screen_w - 40), min(height, screen_h - 120)
        return f"{width}x{height}+{(screen_w - width) // 2}+{max(0, (screen_h - 80 - height) // 2)}"

    @staticmethod
    def _on_a_screen(x, y, width):
        """True if enough of the title bar is on a connected screen to drag the window by."""
        import ctypes
        import ctypes.wintypes
        rect = ctypes.wintypes.RECT(x + 60, y + 5, x + width - 60, y + 25)
        return bool(ctypes.windll.user32.MonitorFromRect(ctypes.byref(rect), 0))  # MONITOR_DEFAULTTONULL

    def _on_configure(self, event):
        if event.widget is not self.window:
            return
        if self._save_job:
            self.window.after_cancel(self._save_job)
        self._save_job = self.window.after(500, self._save_geometry)

    @_isolated
    def _save_geometry(self):
        self._save_job = None
        if self.window.state() == "normal":  # a minimized or maximized window has no size worth keeping
            geometry = self.window.geometry()
            if geometry != _load_cfg().get(GEOMETRY_KEY):
                update_config_value(GEOMETRY_KEY, geometry)

    @_isolated
    def close(self):
        """Close the window; the setting is left alone, so it is back after a restart."""
        if self.window is None:
            return
        window = self.window
        if self._save_job:
            window.after_cancel(self._save_job)
            self._save_geometry()
        self.window = self.canvas = None
        window.destroy()

    # -- content --------------------------------------------------------------
    @_isolated
    def set_text_size(self):
        if self.window is not None:
            self._font.configure(size=self._font_size())
            self._heading_font.configure(size=self._font_size())
            self._draw()

    def _font_size(self):
        return TEXT_SIZES.get(self.app.vr_window_text_size.get(), TEXT_SIZES["Normal"])

    @_isolated
    def show_prospector(self, text):
        self._prospector_text = text
        self._draw()

    @_isolated
    def show_prices(self, system, results):
        if self.system is not None and system != self.system:
            return  # looked up for a system the player has already left
        self._prices, self._price_block = (system, results), None
        self._draw()

    @_isolated
    def clear_prices(self):
        self._prices = self._price_block = None
        self._draw()

    @_isolated
    def set_system(self, system, jumped):
        """Drop what belongs to the previous system. jumped is False for a login, which can be in the same system."""
        if not system or system == self.system:
            return
        left_a_system = jumped or self.system is not None
        self.system = system
        if left_a_system:
            self._prospector_text = ""
            self._prices = self._price_block = None
            self._draw()

    @_isolated
    def update_cargo(self, cargo, tph=None, eta=None, value=0):
        if self.window is None:
            return
        if cargo.cargo_items or cargo.current_cargo or cargo.materials_collected or cargo.last_cargo_mtime:
            labels = {
                'status': t('mining_session.cargo_status').upper(),
                'limpet': t('sidebar.limpet'),
                'total': t('sidebar.total'),
                'empty': t('sidebar.empty_cargo'),
                'materials': t('mining_session.engineering_materials').upper(),
            }
            head, body = cargo_text_lines(cargo, tph, eta, value, labels)
            self._cargo_block = ([line.rstrip() for line in head], [line.rstrip() for line in body], [])
        else:
            self._cargo_block = None  # the game hasn't reported any cargo yet
        self._draw()

    def _prices_block(self):
        if self._prices is None:
            return None
        in_system_only = load_pp_mode()  # can change while the prices are shown
        if self._price_block is None or self._price_block[0] != in_system_only:
            heading, rows = self.app.ring_finder.vr_price_rows(*self._prices, in_system_only, MAX_PRICES)
            self._price_block = (in_system_only, ([heading], rows, []))
        return self._price_block[1]

    @_isolated
    def _draw(self):
        if self.window is None:
            return
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        if width <= 1:
            return  # not laid out yet; <Configure> draws it
        blocks = [block for block in (
            prospector_block(self._prospector_text) if self._prospector_text else None,
            self._cargo_block, self._prices_block()) if block]
        key = (blocks, self._font.cget("size"), width, height)
        if key == self._drawn:
            return
        line_height = self._font.metrics("linespace")
        lines = fit_blocks(blocks, max(1, (height - 2 * MARGIN) // line_height)) \
            or [(t('settings.vr_window_waiting'), False)]
        self.canvas.delete("all")
        for n, (row, is_heading) in enumerate(lines):
            font = self._heading_font if is_heading else self._font
            self.canvas.create_text(MARGIN, MARGIN + n * line_height, anchor="nw", font=font,
                                    text=fit_text(row, width - 2 * MARGIN, font.measure),
                                    fill=self._colors['value' if is_heading else 'fg'])
        self._drawn = key
