import tkinter as tk
from tkinter import ttk

from ..conversation_tool import ui_style as ui
from .interaction_context import context_display
from .request_analysis import format_analysis


class HistorySelectionDialog(tk.Toplevel):
    def __init__(self, parent, targets, on_restore):
        super().__init__(parent)
        self.title("戻す対話を選択")
        self.geometry(f"{min(1000, parent.winfo_screenwidth() - 80)}x{min(640, parent.winfo_screenheight() - 140)}")
        self.transient(parent)
        self.targets = targets
        self.on_restore = on_restore
        page = ui.frame(self, bg="main_card")
        page.pack(fill="both", expand=True, padx=ui.SPACING["page_x"], pady=ui.SPACING["page_y"])
        ui.label(page, text="要望を反映した対話の履歴", font="section_title", bg="main_card").pack(anchor="w")
        list_frame = ui.frame(page, bg="main_card")
        list_frame.pack(fill="both", expand=True, pady=ui.SPACING["gap"])
        self.table = ttk.Treeview(list_frame, columns=("date", "request"), show="headings", selectmode="browse", height=9)
        self.table.heading("date", text="生成日時")
        self.table.heading("request", text="要望（反映後の対話）")
        self.table.column("date", width=170, stretch=False)
        self.table.column("request", width=600, stretch=True)
        self.table.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(list_frame, orient="vertical", command=self.table.yview)
        scroll.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=scroll.set)
        for index, target in enumerate(targets):
            date = str(target["created_at"]).replace("T", " ")
            self.table.insert("", "end", iid=str(index), values=(date, target["label"].replace("\n", " ")))
        self.detail = tk.Text(page, height=9, wrap="word", font=ui.FONTS["small"], bg=ui.COLORS["card"], fg=ui.COLORS["text"], relief="solid", bd=1)
        self.detail.pack(fill="both", expand=True, pady=(0, ui.SPACING["gap"]))
        self.detail.configure(state="disabled")
        buttons = ui.frame(page, bg="main_card")
        buttons.pack(fill="x")
        ui.sub_button(buttons, text="戻る", command=self.destroy).pack(side="left")
        self.restore_button = ui.action_button(buttons, text="選択した対話に戻す", command=self.restore_selected)
        self.restore_button.pack(side="right")
        self.table.bind("<<TreeviewSelect>>", self.show_selected)
        self.bind("<Escape>", lambda _event: self.destroy())
        self.table.selection_set("0")
        self.table.focus("0")
        self.show_selected()
        self.grab_set()

    def show_selected(self, _event=None):
        selected = self.table.selection()
        if not selected:
            self.restore_button.configure(state="disabled")
            return
        self.restore_button.configure(state="normal")
        target = self.targets[int(selected[0])]
        text = target["request"] or target["label"]
        text += "\n\n" + context_display(target["snapshot"].get("interaction_context"))
        if target.get("request_analysis"):
            text += "\n\n" + format_analysis(target["request_analysis"])
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", text)
        self.detail.configure(state="disabled")

    def restore_selected(self):
        selected = self.table.selection()
        if selected and self.on_restore(self.targets[int(selected[0])]):
            self.destroy()
