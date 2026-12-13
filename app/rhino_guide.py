"""In-game reference for the Surface Mining view."""
import tkinter as tk
from tkinter import ttk
import webbrowser

from app_utils import create_action_button, set_window_icon
from config import load_theme, scaled_font, scaled_px
from localization import t
from ui.dialogs import center_window
from ui.theme import get_theme_colors


FIELD_GUIDE_URL = "https://docs.google.com/document/d/1wfvkE73ZEhlvdhVZMjIpyzr5cAsceY4xPWTGdG2yEmo/edit"


def show_rhino_guide(parent):
    guide = parent.children.get("rhino_guide")
    if guide is not None:
        guide.deiconify()
        guide.lift()
        guide.focus_force()
        return

    colors = get_theme_colors(load_theme())
    pad = scaled_px(12)
    guide = tk.Toplevel(parent, name="rhino_guide")
    guide.withdraw()
    guide.title(t("rhino_guide.title"))
    guide.configure(bg=colors["bg"])
    set_window_icon(guide)
    guide.bind("<Escape>", lambda event: guide.destroy())

    footer = tk.Frame(guide, bg=colors["bg_accent"])
    footer.pack(side="bottom", fill="x")
    style = dict(bg=colors["btn_bg"], fg=colors["btn_fg"], activebackground=colors["btn_bg_hover"],
                 activeforeground=colors["btn_fg"], font=scaled_font(9))
    create_action_button(footer, text=t("common.close"), command=guide.destroy,
                         **style).pack(side="right", padx=pad, pady=pad)
    create_action_button(footer, text=t("rhino_guide.full_guide"),
                         command=lambda: webbrowser.open(FIELD_GUIDE_URL),
                         **style).pack(side="left", padx=pad)
    tk.Label(footer, text=t("rhino_guide.credit"), bg=colors["bg_accent"], fg=colors["fg_dim"],
             font=scaled_font(9)).pack(side="left")

    text = tk.Text(guide, width=62, height=23, wrap="word", relief="flat", highlightthickness=0,
                   padx=pad, pady=pad, font=scaled_font(10), bg=colors["bg"], fg=colors["fg"],
                   selectbackground=colors["selection_bg"], selectforeground=colors["selection_fg"])
    scroll = ttk.Scrollbar(guide, orient="vertical", command=text.yview)
    text.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    text.pack(fill="both", expand=True)
    text.tag_configure("heading", font=scaled_font(11, "bold"), foreground=colors["tip_fg"],
                       spacing3=scaled_px(4))
    for step in ("equip", "find", "mine", "sell"):
        text.insert("end", t(f"rhino_guide.{step}_heading") + "\n", "heading")
        text.insert("end", t(f"rhino_guide.{step}") + "\n\n")
    text.configure(state="disabled")

    guide.update_idletasks()
    center_window(guide, parent.winfo_toplevel())
    guide.deiconify()
    # Keep the guide available while the pilot searches and selects bodies.
    guide.attributes("-topmost", True)
    guide.lift()
    guide.focus_force()
