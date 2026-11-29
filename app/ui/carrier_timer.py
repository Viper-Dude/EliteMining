"""Fleet Carrier jump and cooldown timer for the bottom bar."""

import tkinter as tk

from fleet_carrier_route_tab import jump_state
from fleet_carrier_tab import _fmt_ts
from fleet_carrier_tracker import get_fleet_carrier_tracker
from localization import t
from ui.tooltip import ToolTip


def _clock(seconds):
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02d}m" if hours else f"{minutes}:{seconds:02d}"


class CarrierTimer:
    """Label and time in one cell, shown only while a timer is running."""

    def __init__(self, parent, column, prefix_style, value_style, on_click, label_text=t, padx=0, inner_padx=0):
        self._label_text = label_text
        self.frame = tk.Frame(parent, bg=prefix_style.get("bg"))
        self.frame.grid(row=0, column=column, sticky="w", padx=padx)
        self.prefix = tk.Label(self.frame, cursor="hand2", **prefix_style)
        self.value = tk.Label(self.frame, cursor="hand2", **value_style)
        self.prefix.pack(side="left", padx=(inner_padx, 0))
        self.value.pack(side="left", padx=(0, inner_padx))
        self._tooltips = []
        for label in (self.prefix, self.value):
            self._tooltips.append(ToolTip(label, "", anchor_above=True))
            label.bind("<Button-1>", lambda event: on_click(), add="+")
        self._tick()

    def _tick(self):
        self.refresh()
        self.value.after(1000, self._tick)

    def refresh(self):
        data = get_fleet_carrier_tracker().carrier_data or {}
        state = jump_state(data)
        if state is None:
            self.frame.grid_remove()
            return
        phase, seconds = state
        if phase == "cooldown":
            key, text, tip = "status_bar.carrier_cooldown", _clock(seconds), ""
        else:
            key = "status_bar.carrier_jump"
            text = _clock(seconds) if seconds > 0 else t("fleet_carrier.jumping")
            tip = "\n".join((
                f"{t('fleet_carrier.label_destination')}: {data.get('jump_destination') or t('route.carrier_unknown')}",
                f"{t('fleet_carrier.label_departure')}: {_fmt_ts(data.get('jump_departure_time'))}",
            ))
        self.prefix.config(text=self._label_text(key).rstrip() + " ")
        self.value.config(text=text)
        for tooltip in self._tooltips:
            tooltip.text = tip
        self.frame.grid()
