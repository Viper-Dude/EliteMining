# -*- coding: utf-8 -*-
"""
EliteMining Dialog Helpers
Centered dialog utilities for Yes/No prompts, info messages, etc.
"""
from ui.theme import modern_color

import tkinter as tk
from tkinter import ttk

# Import translation function - will be injected at runtime
_translate_func = None


def set_translate_func(t_func):
    """Set the translation function to use for dialog text."""
    global _translate_func
    _translate_func = t_func


def _t(key, **kwargs):
    """Get translated text, falling back to key if no translator set."""
    if _translate_func:
        return _translate_func(key, **kwargs)
    # Fallback: return last part of key
    return key.split('.')[-1]


def center_window(child, parent):
    """Center `child` (Toplevel) on `parent` (Tk or Toplevel)."""
    parent.update_idletasks()
    child.update_idletasks()
    pw = parent.winfo_width()
    ph = parent.winfo_height()
    px = parent.winfo_x()
    py = parent.winfo_y()
    cw = child.winfo_reqwidth()
    ch = child.winfo_reqheight()
    if cw < 50:
        cw = child.winfo_width()
    if ch < 50:
        ch = child.winfo_height()
    x = px + (pw - cw) // 2
    y = py + (ph - ch) // 2
    child.geometry(f"{cw}x{ch}+{x}+{y}")


def centered_yesno_dialog(parent, title, message, allow_cancel=False):
    """Show a Yes/No dialog centered over parent window. Returns True for Yes, False for No.
    With allow_cancel, adds a Cancel button (also Escape/close) that returns None."""
    from config import scaled_font
    dialog = tk.Toplevel(parent)
    dialog.withdraw()  # Prevent flicker while we layout and center
    try:
        from app_utils import get_app_icon_path
        icon_path = get_app_icon_path()
        if icon_path and icon_path.endswith('.ico'):
            dialog.iconbitmap(icon_path)
        elif icon_path:
            dialog.iconphoto(False, tk.PhotoImage(file=icon_path))
    except Exception:
        pass
    dialog.title(title)
    dialog.resizable(False, False)
    
    # Use ttk frame for themed look
    frame = ttk.Frame(dialog, padding=20)
    frame.pack(fill="both", expand=True)
    
    ttk.Label(frame, text=message, font=scaled_font(10)).pack(pady=(0, 15))
    
    btn_frame = ttk.Frame(frame)
    btn_frame.pack()
    
    result = {'value': None}
    def on_yes():
        result['value'] = True
        dialog.destroy()
    def on_no():
        result['value'] = False
        dialog.destroy()
    
    yes_btn = ttk.Button(btn_frame, text=_t('common.yes'), width=10, command=on_yes)
    yes_btn.pack(side=tk.LEFT, padx=(0, 10))
    no_btn = ttk.Button(btn_frame, text=_t('common.no'), width=10, command=on_no)
    no_btn.pack(side=tk.LEFT)

    def on_cancel():
        result['value'] = None
        dialog.destroy()
    if allow_cancel:
        ttk.Button(btn_frame, text=_t('common.cancel'), width=10, command=on_cancel).pack(side=tk.LEFT, padx=(10, 0))
        dialog.protocol("WM_DELETE_WINDOW", on_cancel)

    # Keyboard bindings
    dialog.bind("<Return>", lambda e: on_yes())
    dialog.bind("<Escape>", lambda e: on_cancel() if allow_cancel else on_no())
    
    # Center on parent window manually
    dialog.update_idletasks()
    dialog_width = dialog.winfo_reqwidth()
    dialog_height = dialog.winfo_reqheight()
    
    # Get parent's actual position and size
    parent.update_idletasks()
    parent_x = parent.winfo_x()
    parent_y = parent.winfo_y()
    parent_width = parent.winfo_width()
    parent_height = parent.winfo_height()
    
    # Calculate centered position
    x = parent_x + (parent_width - dialog_width) // 2
    y = parent_y + (parent_height - dialog_height) // 2
    
    dialog.geometry(f"+{x}+{y}")
    dialog.deiconify()  # Show centered immediately
    
    # Set modal behavior - don't use transient to prevent hiding behind parent
    # dialog.transient(parent)
    dialog.attributes('-topmost', True)
    dialog.lift()
    dialog.focus_force()
    try:
        dialog.grab_set()
    except:
        pass  # grab_set can fail if another grab is active
    yes_btn.focus_set()
    
    # Keep dialog on top during wait
    def keep_on_top():
        try:
            if dialog.winfo_exists():
                dialog.lift()
                dialog.after(100, keep_on_top)
        except:
            pass
    dialog.after(100, keep_on_top)
    
    dialog.wait_window()
    return result['value']


def centered_info_dialog(parent, title, message, value_colors=None):
    """Show an Info dialog centered over parent window with theme-aware colors. Returns when OK pressed.
    value_colors: one colour per message line, for the part after ": "."""
    from config import load_theme, scaled_font

    # Get theme colors
    theme = load_theme()
    if theme == "elite_orange":
        bg_color = "#000000"
        fg_color = "#ff8c00"
        btn_bg = "#1a1a1a"
        btn_fg = "#ff9900"
    elif theme in ("modern", "modern_slate", "modern_orange"):
        bg_color = modern_color("#14171B")
        fg_color = modern_color("#E6EAF0")
        btn_bg = modern_color("#FF9A32")
        btn_fg = modern_color("#14171B")
    else:
        bg_color = "#1e1e1e"
        fg_color = "#569cd6"
        btn_bg = "#2a3a4a"
        btn_fg = "#e0e0e0"
    
    dialog = tk.Toplevel(parent)
    dialog.withdraw()  # Prevent flicker while laying out
    dialog.configure(bg=bg_color)
    
    # Set app icon
    try:
        from app_utils import get_app_icon_path
        icon_path = get_app_icon_path()
        if icon_path and icon_path.endswith('.ico'):
            dialog.iconbitmap(icon_path)
        elif icon_path:
            dialog.iconphoto(False, tk.PhotoImage(file=icon_path))
    except Exception:
        pass
    
    dialog.title(title)
    dialog.resizable(False, False)
    # Don't use transient to prevent hiding behind parent
    # dialog.transient(parent)
    
    # Message label
    if value_colors:
        rows = tk.Frame(dialog, bg=bg_color, padx=20, pady=20)
        rows.pack(anchor="w")
        for line, color in zip(message.splitlines(), value_colors):
            name, separator, value = line.partition(": ")
            row = tk.Frame(rows, bg=bg_color)
            row.pack(anchor="w")
            for part, part_color in ((name + separator, fg_color), (value, color)):
                tk.Label(row, text=part, bg=bg_color, fg=part_color, font=scaled_font(10), padx=0).pack(side="left")
    else:
        label = tk.Label(dialog, text=message, padx=20, pady=20,
                        bg=bg_color, fg=fg_color, font=scaled_font(10),
                        justify="left", wraplength=500)
        label.pack()
    
    # Button frame
    btn_frame = tk.Frame(dialog, bg=bg_color)
    btn_frame.pack(pady=(0, 15))
    
    def on_ok():
        dialog.destroy()
    
    ok_btn = tk.Button(btn_frame, text=_t('common.ok'), width=10, command=on_ok,
                      bg=btn_bg, fg=btn_fg, font=scaled_font(10),
                      activebackground=btn_bg, activeforeground=btn_fg,
                      cursor="hand2", relief="flat", bd=0)
    ok_btn.pack()
    
    # Update and center on parent
    dialog.update_idletasks()
    
    top_parent = parent.winfo_toplevel() if parent else None
    if top_parent:
        center_window(dialog, top_parent)
    
    dialog.deiconify()  # Show centered
    dialog.attributes('-topmost', True)
    dialog.lift()
    dialog.focus_force()
    try:
        dialog.grab_set()
    except:
        pass  # grab_set can fail if another grab is active
    
    # Keep dialog on top during wait
    def keep_on_top():
        try:
            if dialog.winfo_exists():
                dialog.lift()
                dialog.after(100, keep_on_top)
        except:
            pass
    dialog.after(100, keep_on_top)
    
    dialog.wait_window()

