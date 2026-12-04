import tkinter as tk

from ..conversation_tool import ui_style as ui
from .interaction_context import CONTEXT_FIELDS, normalize_context


class InteractionContextPanel(tk.Frame):
    def __init__(self, parent, context=None):
        super().__init__(parent, bg=ui.COLORS["card"])
        self.inputs = {}
        self.columnconfigure(0, weight=1)
        for row, (key, label) in enumerate(CONTEXT_FIELDS):
            ui.label(self, text=label, font="small", bg="card").grid(row=row * 2, column=0, sticky="w", pady=(ui.SPACING["small_gap"], 0))
            entry = tk.Text(self, height=2, wrap="word", font=ui.FONTS["input"], bg=ui.COLORS["card"], fg=ui.COLORS["text"], insertbackground=ui.COLORS["text"], relief="solid", bd=1)
            entry.grid(row=row * 2 + 1, column=0, sticky="ew")
            self.inputs[key] = entry
        self.set_context(context)

    def get_context(self):
        return normalize_context({key: entry.get("1.0", "end") for key, entry in self.inputs.items()})

    def set_context(self, context):
        values = normalize_context(context)
        for key, entry in self.inputs.items():
            entry.delete("1.0", "end")
            entry.insert("1.0", values[key])
