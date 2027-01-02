"""Width a window area needs so its tab names, buttons and filter rows are not cut off.

Requested widths can't be used directly: wide tables inflate them, and scrolling pages hide
them. Tables and sentences on a line of their own count as zero, since they may be narrower.
"""
import tkinter as tk
from tkinter import ttk

# Set to True on a widget that may be cut off at the minimum width
OPTIONAL_ATTR = "_optional_in_min_width"


def _pad(widget, value):
    """Total left + right padding of a Tk padding value."""
    parts = value if isinstance(value, tuple) else widget.tk.splitlist(str(value))
    parts = [widget.winfo_pixels(str(p)) for p in parts]
    if not parts:
        return 0
    return parts[0] * 2 if len(parts) == 1 else parts[0] + parts[1]


def _own_padding(widget):
    if isinstance(widget, (ttk.Frame, ttk.LabelFrame)):
        padding = widget.cget("padding")
        parts = [widget.winfo_pixels(str(p)) for p in (padding if isinstance(padding, tuple)
                                                       else widget.tk.splitlist(str(padding)))]
        padding = parts[0] + parts[2] if len(parts) > 2 else parts[0] * 2 if parts else 0
        border = str(widget.cget("borderwidth"))
        if not border and isinstance(widget, ttk.LabelFrame):
            border = str(ttk.Style().lookup(widget.cget("style") or "TLabelframe", "borderwidth")) or "2"
        return padding + 2 * widget.winfo_pixels(border or 0)
    if isinstance(widget, (tk.Frame, tk.LabelFrame)):
        return 2 * sum(widget.winfo_pixels(str(widget.cget(o))) for o in ("borderwidth", "highlightthickness", "padx"))
    return 0


def _tab_names_width(notebook):
    """Width of the tab row alone, read from an empty copy of the notebook."""
    probe = ttk.Notebook(notebook.master, style=notebook.cget("style"))
    try:
        for tab in notebook.tabs():
            options = notebook.tab(tab)
            probe.add(ttk.Frame(probe), **{k: options[k] for k in ("text", "state", "image", "compound", "padding")})
        probe.update_idletasks()
        return probe.winfo_reqwidth()
    finally:
        probe.destroy()


def _packed_width(widget):
    widest = beside = 0
    for child in widget.pack_slaves():
        info = child.pack_info()
        stacked = info["side"] in ("top", "bottom")
        if stacked and isinstance(child, (tk.Label, ttk.Label)):
            continue
        width = needed_width(child)
        if width:
            width += _pad(child, info["padx"]) + 2 * child.winfo_pixels(info["ipadx"])
        if stacked:
            widest = max(widest, beside + width)
        else:
            beside += width
    return max(widest, beside)


def _gridded_width(widget):
    cells = []
    for child in widget.grid_slaves():
        info = child.grid_info()
        cells.append((int(info["columnspan"]), int(info["column"]), int(info["row"]), child, info))
    row_sizes = {}
    for _span, _column, row, _child, _info in cells:
        row_sizes[row] = row_sizes.get(row, 0) + 1
    columns = [widget.winfo_pixels(widget.grid_columnconfigure(c)["minsize"])
               for c in range(widget.grid_size()[0])]
    for span, column, row, child, info in sorted(cells, key=lambda cell: cell[:3]):
        if row_sizes[row] == 1 and isinstance(child, (tk.Label, ttk.Label)):
            continue
        width = needed_width(child)
        if width:
            width += _pad(child, info["padx"]) + 2 * child.winfo_pixels(info["ipadx"])
        missing = width - sum(columns[column:column + span])
        if missing > 0:
            columns[column + span - 1] += missing
    return sum(columns)


def needed_width(widget):
    """Smallest width at which the controls inside `widget` are fully visible. Parts that are
    hidden for now count too, so the result does not change when they appear."""
    if getattr(widget, OPTIONAL_ATTR, False) or isinstance(widget, (ttk.Treeview, tk.Text, tk.Listbox)):
        return 0
    children = [c for c in widget.winfo_children() if not isinstance(c, (tk.Toplevel, tk.Menu))]
    if isinstance(widget, ttk.Notebook):
        # The page border is the part of the requested width that no page or tab name explains
        pages = [widget.nametowidget(tab) for tab in widget.tabs()]
        names = _tab_names_width(widget)
        border = max(widget.winfo_reqwidth() - max([names] + [p.winfo_reqwidth() for p in pages]), 0)
        return max([names] + [needed_width(page) + border for page in pages])
    if isinstance(widget, ttk.PanedWindow):
        return max((needed_width(c) for c in children), default=0)
    if isinstance(widget, tk.Canvas) and widget.cget("yscrollcommand"):
        return max((needed_width(c) for c in children), default=0)
    packed, gridded = widget.pack_slaves(), widget.grid_slaves()
    if not packed and not gridded:
        return widget.winfo_reqwidth() if not children else max(needed_width(c) for c in children)
    if not (widget.pack_propagate() if packed else widget.grid_propagate()):
        return widget.winfo_reqwidth()
    inside = max(_packed_width(widget) if packed else 0, _gridded_width(widget) if gridded else 0)
    hidden = max((needed_width(c) for c in children if not c.winfo_manager()), default=0)
    return max(inside, hidden) + _own_padding(widget)
