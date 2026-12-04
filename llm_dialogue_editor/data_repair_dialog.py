import copy
import json
import tkinter as tk
from tkinter import messagebox, ttk

from .data_repair import find_repair_issue, node_at, replace_node
from .emotion_catalog import emotion_catalog
from .nod_motion import normalize_nod, nod_parameters
from .voice_parameters import validated_voice_params
from .plot_defaults import BASE_VOICE


class DataRepairDialog(tk.Toplevel):
    def __init__(self, parent, plot, validate):
        super().__init__(parent)
        self.title("会話データの修正")
        self.geometry(f"{min(850, self.winfo_screenwidth() - 70)}x{min(720, self.winfo_screenheight() - 100)}")
        self.transient(parent)
        self.working = copy.deepcopy(plot)
        self.validate = validate
        self.result = None
        self.changes = []
        self.body = ttk.Frame(self, padding=12)
        self.body.pack(fill="both", expand=True)
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.render_issue()
        self.grab_set()

    def render_issue(self):
        self.issue = find_repair_issue(self.working, self.validate)
        if self.issue is None:
            self.result = self.validate(self.working)
            self.destroy()
            return
        for child in self.body.winfo_children():
            child.destroy()
        issue = self.issue
        value = node_at(self.working, issue.path)
        ttk.Label(self.body, text=issue.label, font=("TkDefaultFont", 14, "bold")).pack(anchor="w")
        ttk.Label(self.body, text=issue.message, wraplength=760, foreground="#b42318").pack(anchor="w", fill="x", pady=(8, 10))
        buttons = ttk.Frame(self.body)
        buttons.pack(fill="x", pady=(0, 8))
        if issue.kind == "nod":
            for strength, label in (("small", "小"), ("small_one", "小・ゆっくり1回"), ("normal", "中"), ("large", "大")):
                ttk.Button(buttons, text=label, command=lambda selected=strength: self.use_nod(selected)).pack(side="left", padx=(0, 6))
        elif issue.kind == "voice":
            ttk.Button(buttons, text="不正値を基準値に置換", command=self.use_voice).pack(side="left")
        elif issue.kind == "face":
            self.faces = {f"{name} {level}": (name, level) for name, levels in emotion_catalog().items() for level in levels}
            self.face_choice = tk.StringVar()
            ttk.Combobox(buttons, values=list(self.faces), textvariable=self.face_choice, state="readonly", width=30).pack(side="left")
            ttk.Button(buttons, text="この表情に置き換え", command=self.use_face).pack(side="left", padx=6)
        ttk.Label(self.body, text="修正する値").pack(anchor="w")
        editor = ttk.Frame(self.body)
        editor.pack(fill="both", expand=True, pady=6)
        scroll = ttk.Scrollbar(editor)
        scroll.pack(side="right", fill="y")
        self.editor = tk.Text(editor, wrap="word", undo=True, yscrollcommand=scroll.set)
        self.editor.pack(fill="both", expand=True)
        scroll.configure(command=self.editor.yview)
        self.set_value(value)
        footer = ttk.Frame(self.body)
        footer.pack(fill="x", pady=(6, 0))
        ttk.Button(footer, text="戻る", command=self.destroy).pack(side="left")
        if issue.kind in ("nod", "behavior"):
            ttk.Button(footer, text="この動作を削除", command=self.remove_behavior).pack(side="left", padx=6)
        ttk.Button(footer, text="修正を適用", command=self.apply_value).pack(side="right")

    def set_value(self, value):
        self.editor.delete("1.0", "end")
        self.editor.insert("1.0", json.dumps(value, ensure_ascii=False, indent=2))

    def use_nod(self, strength):
        value = dict(node_at(self.working, self.issue.path))
        value["strength"] = strength
        value = normalize_nod(value)
        params = nod_parameters(value)
        value["duration_sec"] = params["duration"] * params["times"] / 1000
        self.set_value(value)

    def use_voice(self):
        original = node_at(self.working, self.issue.path)
        original = original.get("params", original) if isinstance(original, dict) else {}
        params = {}
        for key, baseline in BASE_VOICE.items():
            try:
                params[key] = validated_voice_params({key: original.get(key)})[key]
            except (ValueError, TypeError, AttributeError):
                params[key] = baseline
        self.set_value(params)

    def use_face(self):
        selected = self.faces.get(self.face_choice.get())
        if selected is None:
            return
        name, level = selected
        original = node_at(self.working, self.issue.path)
        value = {"type": "emotion", "emotion": name, "level": level}
        if isinstance(original, dict):
            for key in ("smile_overlay", "priority"):
                if key in original:
                    value[key] = copy.deepcopy(original[key])
        self.set_value(value)

    def apply_value(self):
        try:
            value = json.loads(self.editor.get("1.0", "end"))
            candidate = replace_node(self.working, self.issue.path, value)
            following = find_repair_issue(candidate, self.validate)
            if following is not None and following.path == self.issue.path:
                raise ValueError(following.message)
            self.changes.append({"path": list(self.issue.path), "before": copy.deepcopy(node_at(self.working, self.issue.path)), "after": value})
            self.working = candidate
            self.render_issue()
        except Exception as exc:
            messagebox.showerror("修正内容の確認", str(exc), parent=self)

    def remove_behavior(self):
        if not messagebox.askyesno("削除の確認", "この動作を削除しますか？", parent=self):
            return
        candidate = copy.deepcopy(self.working)
        parent = node_at(candidate, self.issue.path[:-1])
        del parent[self.issue.path[-1]]
        self.changes.append({"path": list(self.issue.path), "before": copy.deepcopy(node_at(self.working, self.issue.path)), "after": None})
        self.working = candidate
        self.render_issue()
