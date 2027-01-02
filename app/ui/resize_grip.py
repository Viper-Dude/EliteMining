"""Dotted grip at the right end of a window's bottom bar, for resizing the window."""
import sys
import tkinter as tk
from tkinter import ttk


def add_resize_grip(window, bar, size, color, background):
    """Place a grip of `size` pixels in the corner of `bar`. It is hidden while maximized."""
    dot = max(2, round(size / 9))
    step = dot * 2
    image = tk.PhotoImage(master=window, width=size, height=size)
    for row in range(3):
        for column in range(3 - row):
            x, y = size - step * (column + 1), size - step * (row + 1)
            image.put(color, to=(x, y, x + dot, y + dot))

    style = ttk.Style(window)
    style.element_create("Dots.sizegrip", "image", image)
    style.layout("Dots.TSizegrip", [("Dots.sizegrip", {"sticky": "se"})])
    style.configure("Dots.TSizegrip", background=background)
    grip = ttk.Sizegrip(window, style="Dots.TSizegrip",
                        cursor="size_nw_se" if sys.platform == "win32" else "bottom_right_corner")
    grip.image = image

    def update(event=None):
        if event is not None and event.widget is not window:
            return
        if window.state() == "zoomed":
            grip.place_forget()
        elif not grip.winfo_manager():
            grip.place(in_=bar, bordermode="outside", relx=1, rely=1, anchor="se")

    window.bind("<Configure>", update, add="+")
    update()
    return grip
