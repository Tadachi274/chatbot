import tkinter as tk
from tkinter import messagebox, ttk
from uuid import uuid4

from ..conversation_tool import ui_style as ui
from .dialogue_brief import BRIEF_FIELDS, normalize_brief


class RequirementsTransferDialog(tk.Toplevel):
    def __init__(self, parent, scene_label, analysis_enabled, on_generate, on_retry, brief=None, method_label=None):
        super().__init__(parent)
        self.token = uuid4().hex
        self.closed = False
        self.draft = ""
        self.summary_model = None
        self.on_generate = on_generate
        self.on_retry = on_retry
        self.title("他の対話を生成")
        self.geometry(f"{min(1100, parent.winfo_screenwidth() - 80)}x{min(780, parent.winfo_screenheight() - 140)}")
        self.minsize(680, 440)
        self.transient(parent)
        page = ui.frame(self, bg="main_card")
        page.pack(fill="both", expand=True, padx=ui.SPACING["page_x"], pady=ui.SPACING["page_y"])
        footer = ui.frame(page, bg="main_card")
        footer.pack(side="bottom", fill="x", pady=(ui.SPACING["gap"], 0))
        self.analysis_var = tk.BooleanVar(value=analysis_enabled)
        if method_label is not None:
            ui.label(footer, text=method_label, font="small", bg="main_card").pack(side="left")
        else:
            ui.label(footer, text="立場判断", font="small", bg="main_card").pack(side="left")
            ui.radio(footer, text="あり", variable=self.analysis_var, value=True, bg="main_card").pack(side="left")
            ui.radio(footer, text="なし", variable=self.analysis_var, value=False, bg="main_card").pack(side="left")
        self.generate_button = ui.action_button(footer, text="この要望で生成", command=self.submit)
        self.generate_button.pack(side="right")
        ui.sub_button(footer, text="戻る", command=self.destroy).pack(side="right", padx=ui.SPACING["small_gap"])
        ui.label(page, text="新しい対話", font="section_title", bg="main_card").pack(anchor="w")
        status_row = ui.frame(page, bg="main_card")
        status_row.pack(fill="x", pady=ui.SPACING["small_gap"])
        self.status = tk.StringVar(value="これまでの要望を整理しています")
        ui.variable_label(status_row, self.status, font="small", bg="main_card", wraplength=700, justify="left").pack(side="left", fill="x", expand=True)
        self.retry_button = ui.sub_button(status_row, text="再試行", command=lambda: self.on_retry(self))
        self.retry_button.pack(side="right")
        self.spinner = ttk.Progressbar(page, mode="indeterminate")
        self.spinner.pack(fill="x", pady=(0, ui.SPACING["small_gap"]))
        body = ui.frame(page, bg="main_card")
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1, uniform="brief")
        body.columnconfigure(1, weight=2, uniform="brief")
        body.rowconfigure(0, weight=1)
        fields_host = ui.frame(body, bg="main_card")
        fields_host.grid(row=0, column=0, sticky="nsew", padx=(0, ui.SPACING["gap"]))
        fields = ui.scrollable_frame(fields_host)
        values = normalize_brief(brief or {"scene": scene_label})
        self.brief_inputs = {}
        for key, label in BRIEF_FIELDS:
            ui.label(fields, text=label, font="body_bold", bg="main_card").pack(anchor="w")
            entry = tk.Text(fields, width=1, height=3, wrap="word", font=ui.FONTS["input"],
                            bg=ui.COLORS["card"], fg=ui.COLORS["text"], insertbackground=ui.COLORS["text"], relief="solid", bd=1)
            entry.pack(fill="x", pady=(ui.SPACING["small_gap"], ui.SPACING["gap"]))
            entry.insert("1.0", values[key])
            self.brief_inputs[key] = entry
        text_area = ui.frame(body, bg="main_card")
        text_area.grid(row=0, column=1, sticky="nsew")
        ui.label(text_area, text="引き継ぐ要望", font="body_bold", bg="main_card").pack(anchor="w")
        editor = ui.frame(text_area, bg="main_card")
        editor.pack(fill="both", expand=True, pady=(ui.SPACING["small_gap"], 0))
        self.text = tk.Text(editor, width=1, wrap="word", font=ui.FONTS["input"], bg=ui.COLORS["card"],
                            fg=ui.COLORS["text"], insertbackground=ui.COLORS["text"], relief="solid", bd=1)
        scroll = ttk.Scrollbar(editor, orient="vertical", command=self.text.yview)
        scroll.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self.text.configure(yscrollcommand=scroll.set)
        self.bind("<Destroy>", self.on_destroy, add="+")
        self.bind("<Escape>", lambda _event: self.destroy())
        self.set_busy()
        self.grab_set()

    def on_destroy(self, event):
        if event.widget is self:
            self.closed = True

    def set_busy(self):
        self.status.set("これまでの要望を整理しています")
        self.text.configure(state="disabled")
        self.generate_button.configure(state="disabled")
        self.retry_button.configure(state="disabled")
        self.spinner.start()

    def show_result(self, result):
        self.spinner.stop()
        self.draft = result["requirements"]
        self.summary_model = result["model"]
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", self.draft)
        self.status.set("引き継ぐ要望" if self.draft else "引き継ぐ履歴がありません")
        self.generate_button.configure(state="normal")
        self.text.focus_set()

    def show_error(self, message):
        self.spinner.stop()
        self.status.set(f"要望整理エラー: {message}")
        self.retry_button.configure(state="normal")
        self.generate_button.configure(state="disabled")

    def submit(self):
        edited = self.text.get("1.0", "end").strip()
        if not edited:
            messagebox.showwarning("要望", "次の対話に使う要望を入力してください", parent=self)
            return
        brief = normalize_brief({key: entry.get("1.0", "end") for key, entry in self.brief_inputs.items()})
        if self.on_generate(edited, self.analysis_var.get(), self.draft, self.summary_model, brief):
            self.destroy()
