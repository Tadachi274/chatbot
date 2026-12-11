import copy
import threading
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from uuid import uuid4

from ..conversation_tool import ui_style as ui
from .config import SCRIPT_DEFAULT_RALLIES
from .dialogue_brief import BRIEF_FIELDS
from .script_generation import default_script_cases, research_script_cases, script_text, batch_preview


class ScriptBatchDialog(tk.Toplevel):
    def __init__(self, parent, requirements, context, source, analysis_enabled, on_job):
        super().__init__(parent)
        self.token = uuid4().hex
        self.closed = False
        self.busy = False
        self.batch = None
        self.cancel = threading.Event()
        self.context = copy.deepcopy(context)
        self.source = copy.deepcopy(source)
        self.on_job = on_job
        self.cases = research_script_cases()
        self.selected_id = None
        self.edit_controls = []
        self.title("台本のみ一括生成")
        self.geometry(f"{min(1300, parent.winfo_screenwidth() - 80)}x{min(850, parent.winfo_screenheight() - 140)}")
        self.minsize(800, 540)
        page = ui.frame(self, bg="main_card")
        page.pack(fill="both", expand=True, padx=ui.SPACING["page_x"], pady=ui.SPACING["page_y"])
        footer = ui.frame(page, bg="main_card")
        footer.pack(side="bottom", fill="x", pady=(ui.SPACING["gap"], 0))
        self.start_button = ui.action_button(footer, text="台本を一括生成", command=self.start)
        self.start_button.pack(side="left")
        self.retry_button = ui.sub_button(footer, text="未完了を再実行", command=self.retry, state="disabled")
        self.retry_button.pack(side="left", padx=ui.SPACING["small_gap"])
        self.stop_button = ui.sub_button(footer, text="停止", command=self.stop, state="disabled")
        self.stop_button.pack(side="left")
        self.save_button = ui.sub_button(footer, text="TXTを保存", command=self.save_txt, state="disabled")
        self.save_button.pack(side="right")
        ui.sub_button(footer, text="閉じる", command=self.close).pack(side="right", padx=ui.SPACING["small_gap"])
        self.status = tk.StringVar(value="待機中")
        self.output_path = tk.StringVar(value="")
        ui.variable_label(page, self.status, font="body_bold", bg="main_card", wraplength=1000, justify="left").pack(anchor="w")
        ui.variable_label(page, self.output_path, font="small", bg="main_card", wraplength=1000, justify="left").pack(anchor="w")
        self.spinner = ttk.Progressbar(page, mode="indeterminate")
        self.spinner.pack(fill="x", pady=ui.SPACING["small_gap"])
        body = ui.frame(page, bg="main_card")
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1, uniform="script")
        body.columnconfigure(1, weight=1, uniform="script")
        body.rowconfigure(0, weight=1)
        notebook = ttk.Notebook(body)
        notebook.grid(row=0, column=0, sticky="nsew", padx=(0, ui.SPACING["gap"]))
        common = ui.frame(notebook, bg="main_card")
        case_page = ui.frame(notebook, bg="main_card")
        notebook.add(common, text="共通の要望")
        notebook.add(case_page, text="会話設定")
        settings = ui.frame(common, bg="main_card")
        settings.pack(fill="x", pady=ui.SPACING["small_gap"])
        self.analysis_var = tk.BooleanVar(value=analysis_enabled)
        ui.label(settings, text="立場判断", font="small", bg="main_card").pack(side="left")
        for text, value in (("あり", True), ("なし", False)):
            control = ui.radio(settings, text=text, variable=self.analysis_var, value=value, bg="main_card")
            control.pack(side="left")
            self.edit_controls.append(control)
        self.rallies_var = tk.IntVar(value=SCRIPT_DEFAULT_RALLIES)
        ui.label(settings, text="ラリー数", font="small", bg="main_card").pack(side="left", padx=(8, 0))
        stepper = ttk.Spinbox(settings, from_=1, to=20, textvariable=self.rallies_var, width=4)
        stepper.pack(side="left")
        self.edit_controls.append(stepper)
        review_row = ui.frame(common, bg="main_card")
        review_row.pack(fill="x", pady=6)
        self.review_var = tk.BooleanVar(value=True)
        review_toggle = ttk.Checkbutton(review_row, text="文章の検出・修正を記録", variable=self.review_var)
        review_toggle.pack(side="left")
        self.edit_controls.append(review_toggle)
        preset_row = ui.frame(case_page, bg="main_card")
        preset_row.pack(fill="x", pady=6)
        self.case_preset = tk.StringVar(value="5シーン × 各2件")
        preset = ttk.Combobox(preset_row, state="readonly", textvariable=self.case_preset,
                              values=("5シーン × 各2件", "従来の案内・家事8件"))
        preset.pack(side="left")
        preset.bind("<<ComboboxSelected>>", self.change_cases)
        self.preset_picker = preset
        self.summary_button = ui.sub_button(common, text="これまでの要望を整理", command=self.summarize)
        self.summary_button.pack(anchor="w", pady=ui.SPACING["small_gap"])
        self.requirements = self.text_editor(common)
        self.requirements.insert("1.0", requirements)
        self.edit_controls.append(self.requirements)
        self.table = ttk.Treeview(case_page, columns=("title", "status"), show="headings", height=8, selectmode="browse")
        self.table.heading("title", text="会話")
        self.table.heading("status", text="状態")
        self.table.column("title", width=260, stretch=True)
        self.table.column("status", width=70, stretch=False)
        self.table.pack(fill="x")
        for case in self.cases:
            self.table.insert("", "end", iid=case["id"], values=(case["title"], "待機"))
        fields = ui.scrollable_frame(case_page)
        self.fields = {}
        for key, label in BRIEF_FIELDS:
            ui.label(fields, text=label, font="small", bg="main_card").pack(anchor="w")
            entry = tk.Text(fields, height=2, width=1, wrap="word", font=ui.FONTS["input"], bg=ui.COLORS["card"], fg=ui.COLORS["text"], insertbackground=ui.COLORS["text"], relief="solid", bd=1)
            entry.pack(fill="x", pady=(0, ui.SPACING["small_gap"]))
            self.fields[key] = entry
            self.edit_controls.append(entry)
        self.table.bind("<<TreeviewSelect>>", self.select_case)
        self.table.selection_set(self.cases[0]["id"])
        self.select_case()
        preview = ui.frame(body, bg="main_card")
        preview.grid(row=0, column=1, sticky="nsew")
        ui.label(preview, text="台本・検出比較", font="section_title", bg="main_card").pack(anchor="w")
        self.preview = self.text_editor(preview)
        self.preview.configure(state="disabled")
        if not self.source.get("requests"):
            self.summary_button.configure(state="disabled")
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Destroy>", lambda event: setattr(self, "closed", True) if event.widget is self else None, add="+")
        self.transient(parent)
        self.grab_set()

    def text_editor(self, parent):
        host = ui.frame(parent, bg="main_card")
        host.pack(fill="both", expand=True)
        text = tk.Text(host, width=1, wrap="word", font=ui.FONTS["input"], bg=ui.COLORS["card"], fg=ui.COLORS["text"], insertbackground=ui.COLORS["text"], relief="solid", bd=1)
        scroll = ttk.Scrollbar(host, orient="vertical", command=text.yview)
        scroll.pack(side="right", fill="y")
        text.pack(side="left", fill="both", expand=True)
        text.configure(yscrollcommand=scroll.set)
        return text

    def commit_case(self):
        if self.selected_id is not None:
            case = next(case for case in self.cases if case["id"] == self.selected_id)
            case["brief"] = {key: entry.get("1.0", "end").strip() for key, entry in self.fields.items()}

    def change_cases(self, _event=None):
        if self.busy:
            return
        self.selected_id = None
        self.cases = research_script_cases() if self.case_preset.get() == "5シーン × 各2件" else default_script_cases()
        self.table.delete(*self.table.get_children())
        for case in self.cases:
            self.table.insert("", "end", iid=case["id"], values=(case["title"], "待機"))
        self.table.selection_set(self.cases[0]["id"])
        self.select_case()

    def select_case(self, _event=None):
        if self.busy or not self.table.selection():
            return
        self.commit_case()
        self.selected_id = self.table.selection()[0]
        case = next(case for case in self.cases if case["id"] == self.selected_id)
        for key, entry in self.fields.items():
            entry.delete("1.0", "end")
            entry.insert("1.0", case["brief"][key])

    def set_busy(self, busy):
        self.busy = busy
        for widget in self.edit_controls:
            widget.configure(state="disabled" if busy else "normal")
        self.table.configure(selectmode="none" if busy else "browse")
        self.preset_picker.configure(state="disabled" if busy else "readonly")
        self.start_button.configure(state="disabled" if busy else "normal")
        self.stop_button.configure(state="normal" if busy else "disabled")
        self.summary_button.configure(state="normal" if not busy and self.source.get("requests") else "disabled")
        self.retry_button.configure(state="normal" if not busy and self.batch and any(r["status"] != "完了" for r in self.batch["records"]) else "disabled")
        self.save_button.configure(state="normal" if not busy and self.batch and any(r["status"] == "完了" for r in self.batch["records"]) else "disabled")
        self.spinner.start() if busy else self.spinner.stop()

    def start(self):
        if self.busy:
            return
        try:
            rallies = self.rallies_var.get()
            if rallies < 1:
                raise ValueError("ラリー数は1以上にしてください")
            self.commit_case()
        except (ValueError, tk.TclError) as exc:
            messagebox.showerror("会話設定", str(exc), parent=self)
            return
        self.batch = None
        self.output_path.set("")
        self.preview.configure(state="normal")
        self.preview.delete("1.0", "end")
        self.preview.configure(state="disabled")
        for case in self.cases:
            self.table.set(case["id"], "status", "待機")
        self.launch("generate", {"cases": copy.deepcopy(self.cases), "requirements": self.requirements.get("1.0", "end"),
                                 "context": self.context, "analysis_enabled": self.analysis_var.get(), "rallies": rallies,
                                 "review_enabled": self.review_var.get()})

    def retry(self):
        if not self.busy and self.batch is not None:
            self.launch("retry", {"batch": copy.deepcopy(self.batch)})

    def summarize(self):
        if not self.busy:
            self.launch("summary", {"source": self.source, "context": self.context})

    def launch(self, action, payload):
        self.cancel = threading.Event()
        self.set_busy(True)
        self.status.set("要望を整理しています" if action == "summary" else "台本を生成しています")
        self.on_job(self.token, action, payload, self.cancel)

    def handle_event(self, event):
        kind = event["type"]
        if kind == "stage":
            self.status.set(f"{event['case_id']}: {event['message']}")
        elif kind == "case":
            self.table.set(event["case_id"], "status", event["status"])
            self.status.set(f"{event['case_id']}: {event['status']} {event.get('error', '')}")
            if "preview" in event:
                self.preview.configure(state="normal")
                self.preview.delete("1.0", "end")
                self.preview.insert("1.0", event["preview"])
                self.preview.configure(state="disabled")
        elif kind == "output":
            self.output_path.set(event["path"])
        elif kind == "done":
            self.batch = event["batch"]
            self.preview.configure(state="normal")
            self.preview.delete("1.0", "end")
            self.preview.insert("1.0", batch_preview(self.batch))
            self.preview.configure(state="disabled")
            completed = sum(r["status"] == "完了" for r in self.batch["records"])
            errors = [r.get("error", "") for r in self.batch["records"] if r["status"] == "エラー"]
            self.status.set(f"生成済み {completed}/{len(self.batch['records'])}" + (f" / エラー: {errors[0]}" if errors else " / 停止" if self.cancel.is_set() else ""))
            self.set_busy(False)
        elif kind == "summary":
            self.set_busy(False)
            if not self.cancel.is_set():
                self.requirements.delete("1.0", "end")
                self.requirements.insert("1.0", event["result"]["requirements"])
            self.status.set("要望整理を停止しました" if self.cancel.is_set() else "要望を整理しました")
        elif kind == "error":
            self.set_busy(False)
            self.status.set(f"エラー: {event['message']}")

    def stop(self):
        self.cancel.set()
        self.status.set("停止要求済み（受信中のAPI完了後に停止します）")

    def save_txt(self):
        if self.batch is None:
            return
        path = filedialog.asksaveasfilename(parent=self, title="台本を保存", initialdir=self.batch["output_dir"], initialfile="会話台本.txt", defaultextension=".txt", filetypes=[("テキスト", "*.txt")])
        if path:
            try:
                Path(path).write_text(script_text(self.batch), encoding="utf-8")
                self.status.set(f"保存しました: {path}")
            except OSError as exc:
                messagebox.showerror("保存エラー", str(exc), parent=self)

    def close(self):
        if self.busy and not messagebox.askyesno("停止して閉じる", "生成を停止して閉じますか？ 完了済みの台本は出力先に残ります。", parent=self):
            return
        self.cancel.set()
        self.destroy()
