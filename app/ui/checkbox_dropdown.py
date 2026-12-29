import tkinter as tk
from tkinter import font as tkfont, ttk

from ui.theme import get_theme_colors
from ui.themed_checkbox import ThemedCheckbutton
from ui.themed_slider import slider_colors


class CheckboxDropdown(ttk.Combobox):
    def __init__(self, parent, choices, any_label, theme, scale, *,
                 width, command=None, allow_clear=False, allow_add=None, max_rows=8):
        self._summary = tk.StringVar(parent, value=any_label)
        super().__init__(parent, textvariable=self._summary, values=tuple(choices), width=width, state="readonly")
        self._choices = choices
        self._checked = {value: tk.BooleanVar(self, value=False) for value in choices}
        self._selection = []
        self._clear_checked = tk.BooleanVar(self, value=True)
        self._any_label = any_label
        self._command = command
        self._allow_clear = allow_clear
        self._allow_add = allow_add
        self._max_rows = max_rows
        self.single_selection = False
        self._colors = get_theme_colors(theme)
        self._accent = slider_colors(theme)["accent"]
        self._scale = scale
        style_font = ttk.Style(self).lookup("TCombobox", "font") or "TkTextFont"
        self._font = tkfont.Font(root=self, font=style_font)
        self._popup = None
        self._owner = self.winfo_toplevel()

        # Use the combobox layout without its single-selection bindings.
        self.bindtags(tuple(tag for tag in self.bindtags() if tag != "TCombobox"))
        for sequence in ("<Button-1>", "<space>", "<Return>", "<Down>", "<Up>"):
            self.bind(sequence, self._toggle_popup)
        self.bind("<Unmap>", self._close)
        self.bind("<Configure>", self._update_summary)
        self.bind("<Destroy>", self._detach)
        self._outside_click = self._owner.bind("<ButtonPress>", self._close_on_outside_click, add="+")
        self._owner_move = self._owner.bind("<Configure>", self._close_on_owner_move, add="+")

    def selected(self):
        return self._selection.copy()

    def set_selected(self, values):
        if isinstance(values, str):
            values = (values,)
        self._selection = list(dict.fromkeys(value for value in (values or ()) if value in self._choices))
        for value, checked in self._checked.items():
            checked.set(value in self._selection)
        self._clear_checked.set(not self._selection)
        self._update_summary()

    def set_choices(self, choices):
        if choices != self._choices:
            self._close()
            self._choices = choices
            self.configure(values=tuple(choices))
            self._checked = {value: tk.BooleanVar(self, value=False) for value in choices}
            self.set_selected(self._selection)

    def _choose(self, value):
        if value is None:
            values = []
        elif not self._checked[value].get():
            values = [selected for selected in self._selection if selected != value]
        elif self.single_selection:
            values = [value]
        else:
            if self._allow_add is not None and not self._allow_add(len(self._selection) + 1):
                self._checked[value].set(False)
                return
            values = [*self._selection, value]
        self.set_selected(values)
        if self._command is not None:
            self._command()

    def _update_summary(self, event=None):
        labels = [self._choices[value] for value in self.selected()]
        summary = ", ".join(labels) or self._any_label
        width = self.cget("width") * self._font.measure("0")
        if labels and self._font.measure(summary) > width:
            suffix = f" +{len(labels) - 1}" if len(labels) > 1 else ""
            first = labels[0]
            if self._font.measure(first + suffix) > width:
                suffix = "…" + suffix
                while first and self._font.measure(first + suffix) > width:
                    first = first[:-1]
            summary = first + suffix
        if self._summary.get() != summary:
            self._summary.set(summary)
            self.xview_moveto(0)

    def _toggle_popup(self, event):
        if self.instate(("disabled",)):
            return "break"
        if self._popup is None:
            self._open()
        else:
            self._close(restore_focus=True)
        return "break"

    def _open(self):
        popup = self._popup = tk.Toplevel(self)
        popup.withdraw()
        popup.overrideredirect(True)
        colors = self._colors
        bg = colors["bg_accent"]
        popup.configure(bg=bg, highlightthickness=1,
                        highlightbackground=colors.get("border", colors["btn_bg_hover"]))

        canvas = tk.Canvas(popup, bg=bg, highlightthickness=0, takefocus=False)
        scrollbar = ttk.Scrollbar(popup, orient="vertical", command=canvas.yview, takefocus=False)
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        content = tk.Frame(canvas, bg=bg)
        rows = []
        choices = list(self._choices.items())
        if self._allow_clear:
            choices.insert(0, (None, self._any_label))
        for value, label in choices:
            row = ThemedCheckbutton(
                content, text=label, variable=self._checked.get(value, self._clear_checked),
                command=lambda value=value: self._choose(value),
                accent=self._accent, scale=self._scale, bg=bg, fg=colors["fg"], font=self._font,
                anchor="w", padx=round(8 * self._scale), pady=round(4 * self._scale),
            )
            row.pack(fill="x")
            row.bind("<Enter>", lambda e: e.widget.configure(bg=colors["btn_bg_hover"]))
            row.bind("<Leave>", lambda e: e.widget.configure(bg=bg))
            row.bind("<FocusIn>", lambda e: e.widget.configure(bg=colors["btn_bg_hover"]))
            row.bind("<FocusOut>", lambda e: e.widget.configure(bg=bg))
            row.bind("<Button-1>", lambda e: e.widget.focus_set())
            rows.append(row)

        popup.update_idletasks()
        row_height = rows[0].winfo_reqheight()
        content_height = content.winfo_reqheight()
        height = min(content_height, row_height * self._max_rows) + 2
        width = max(self.winfo_width(), content.winfo_reqwidth() + scrollbar.winfo_reqwidth() + 2)
        canvas.configure(yscrollincrement=row_height, scrollregion=(0, 0, width, content_height))
        canvas.create_window(0, 0, window=content, anchor="nw", width=width - scrollbar.winfo_reqwidth() - 2)

        def move_focus(event, step):
            index = max(0, min(rows.index(event.widget) + step, len(rows) - 1))
            rows[index].focus_set()
            top, bottom = canvas.yview()
            if index / len(rows) < top:
                canvas.yview_moveto(index / len(rows))
            elif (index + 1) / len(rows) > bottom:
                canvas.yview_moveto((index + 1) / len(rows) - (bottom - top))
            return "break"

        def scroll(event):
            canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
            return "break"

        popup.bind("<Up>", lambda e: move_focus(e, -1))
        popup.bind("<Down>", lambda e: move_focus(e, 1))
        popup.bind("<Escape>", lambda e: self._close(restore_focus=True))
        popup.bind("<Tab>", lambda e: self._tab_out(self.tk_focusNext()))
        popup.bind("<Shift-Tab>", lambda e: self._tab_out(self.tk_focusPrev()))
        popup.bind("<MouseWheel>", scroll)
        popup.bind("<FocusOut>", lambda e: self.after_idle(self._close_if_unfocused, popup))

        x = self.winfo_rootx()
        y = self.winfo_rooty() + self.winfo_height()
        if y + height > self.winfo_screenheight() and self.winfo_rooty() >= height:
            y = self.winfo_rooty() - height
        popup.geometry(f"{width}x{height}+{x}+{y}")
        popup.deiconify()
        popup.attributes("-topmost", True)
        popup.lift()
        rows[0].focus_set()

    def _tab_out(self, next_widget):
        self._close()
        next_widget.focus_set()
        return "break"

    def _close_if_unfocused(self, popup):
        if self._popup is popup:
            focus = self.focus_get()
            if focus is None or focus.winfo_toplevel() is not popup:
                self._close()

    def _close_on_outside_click(self, event):
        if self._popup is not None and event.widget is not self:
            self._close()

    def _close_on_owner_move(self, event):
        if event.widget is self._owner:
            self._close()

    def _close(self, event=None, *, restore_focus=False):
        if self._popup is not None:
            popup, self._popup = self._popup, None
            popup.destroy()
            if restore_focus:
                self.focus_set()
        return "break"

    def _detach(self, event):
        self._popup = None
        self._owner.unbind("<ButtonPress>", self._outside_click)
        self._owner.unbind("<Configure>", self._owner_move)
