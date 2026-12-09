import tkinter as tk
from tkinter import messagebox, ttk

from ..conversation_tool import ui_style as ui
from .experience_survey import QUESTIONS, save_survey, survey_mode_experience


class SurveyDialog(tk.Toplevel):
    def __init__(self, parent, experience, run_state, on_saved=None):
        super().__init__(parent)
        self.title("体験アンケート")
        self.geometry(f"760x{min(820, self.winfo_screenheight() - 100)}")
        self.transient(parent)
        self.experience = experience
        self.run_state = run_state
        self.on_saved = on_saved
        self.fields = {}
        self.researcher_var = tk.BooleanVar(value=False)
        footer = ui.frame(self, bg="main_card")
        footer.pack(side="bottom", fill="x", padx=16, pady=12)
        ui.action_button(footer, text="回答を保存", command=self.save).pack(side="right")
        ui.sub_button(footer, text="戻る", command=self.destroy).pack(side="right", padx=8)
        content = ui.scrollable_frame(self)
        ttk.Checkbutton(content, text="研究者用（実演なし）", variable=self.researcher_var).pack(anchor="w", padx=12, pady=8)
        project = experience["project"]
        ui.label(content, text=f"{project['participant_id']} / {project['scene_label']}", font="section_title",
                 bg="main_card").pack(anchor="w", padx=12, pady=12)
        requests = "\n".join(item["request"] for item in experience["requests"]) or "要望なし（基準会話）"
        text = tk.Text(content, height=5, width=1, wrap="word", font=ui.FONTS["body"])
        text.insert("1.0", requests)
        text.configure(state="disabled")
        text.pack(fill="x", padx=12, pady=(0, 12))
        for key, title, low, high in QUESTIONS:
            area = ui.frame(content, bg="main_card")
            area.pack(fill="x", padx=12, pady=(0, 18))
            ui.label(area, text=title, font="body_bold", bg="main_card").pack(anchor="w")
            ui.label(area, text=f"1：{low} 〜 7：{high}", font="small", bg="main_card").pack(anchor="w")
            row = ui.frame(area, bg="main_card")
            row.pack(fill="x", pady=8)
            score = tk.IntVar(value=0)
            for number in range(1, 8):
                ui.radio(row, text=str(number), variable=score, value=number).pack(side="left", expand=True)
            ui.label(area, text="理由（必須）", font="small", bg="main_card").pack(anchor="w")
            reason = tk.Text(area, height=3, width=1, wrap="word", font=ui.FONTS["input"])
            reason.pack(fill="x")
            self.fields[key] = (score, reason)

    def save(self):
        answers = {key: {"score": score.get(), "reason": reason.get("1.0", "end-1c")}
                   for key, (score, reason) in self.fields.items()}
        try:
            researcher = self.researcher_var.get()
            experience = survey_mode_experience(self.experience, researcher)
            save_survey(experience, answers, "not_performed" if researcher else self.run_state)
        except Exception as exc:
            messagebox.showerror("回答の保存", str(exc), parent=self)
            return
        self.destroy()
        if self.on_saved is not None:
            self.on_saved(answers["liking"]["reason"])
