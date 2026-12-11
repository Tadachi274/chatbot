import queue
import copy
import os
import threading
import traceback
import tkinter as tk
from tkinter import ttk, messagebox
from tkinter import font as tkfont

from ..conversation_tool import ui_style as ui
from ..robot_style_editor.config import (
    MIC_SILENCE_HOLD_SEC_DEFAULT,
    apply_robot_command_environment,
    apply_robot_tts_environment,
    get_default_mic_activity_mode,
    get_robot_tcp_config,
    get_robot_tts_play_url,
    get_tts_playback_target,
    set_mic_activity_mode,
    set_tts_engine,
    set_tts_playback_target,
)

from .config import AITALK_SPEAKERS, DEFAULT_PARTICIPANT_ID, DEFAULT_PROJECT_ID, DEFAULT_SCENE_ID, DEFAULT_SCENE_LABEL, REQUEST_ANALYSIS_DEFAULT, DEFAULT_TTS_ENGINE
from .converter import plot_to_runtime_turns
from .llm_pipeline import DialoguePipeline, GENERATION_STEPS
from .plot_defaults import create_initial_plot
from .store import DialogueProjectStore, DialogueStorageError
from .ui_notification import UINotification
from .robot_run_tab import DialogueRobotRunTab
from .speaker import apply_tts_settings, speaker_description, openai_voice_choices
from .optional_fields import normalize_optional_plot
from .interaction_context import context_display, InteractionContextState
from .dialogue_history import history_restore_targets, make_restore_entry
from .history_dialog import HistorySelectionDialog
from .progress_updates import coalesce_progress_events
from .data_repair import find_repair_issue, make_repair_entry
from .data_repair_dialog import DataRepairDialog
from .position_judgment import format_position as format_analysis
from .position_tasks import format_role_instruction
from .wrapping_label import bind_stable_wrapping
from .history_progress import restored_progress_events
from .timeline_details import timeline_items, hit_items, TimelineDetailsDialog
from .methods import METHODS, METHOD_LABELS
from .tts_preflight import check_nikola_connection, needs_nikola_connection
from .generation_session import GenerationSession, GenerationCancelled
from .requirements_transfer import transfer_source, summarize_requirements, fresh_transfer_plot, transfer_generation_context, attach_transfer_history
from .requirements_dialog import RequirementsTransferDialog
from .dialogue_brief import initial_brief, normalize_brief, context_with_brief
from .script_generation import ScriptBatchGenerator
from .script_batch_dialog import ScriptBatchDialog
from .scene_presets import SCENES, scene_preset
from .experience_survey import new_experience
from .survey_dialog import SurveyDialog
from .data_directory import prepare_data_directory
from .continuing_requests import displayed_requests
from .face_return import face_identity, planned_behaviors
from .dialogue_comparison import aligned_items, turn_changes
from ..robot_style_editor.clients.openai_tts import DEFAULT_OPENAI_TTS_VOICE


TIMELINE_PIXELS_PER_SECOND = 105
TIMELINE_MIN_SECONDS = 8.0


class LLMDialogueEditorApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("LLM対話生成エディタ")
        self.geometry(self.initial_geometry())
        self.minsize(980, 620)
        ui.apply_app_style(self)
        self.timeline_text_font = tkfont.Font(root=self, font=ui.FONTS["small"])

        self.status_var = tk.StringVar(value="要望を入力して対話を作成してください")
        self.participant_var = tk.StringVar(value=DEFAULT_PARTICIPANT_ID)
        self.scene_id_var = tk.StringVar(value=DEFAULT_SCENE_ID)
        self.scene_label_var = tk.StringVar(value=DEFAULT_SCENE_LABEL)
        self.project_id_var = tk.StringVar(value=DEFAULT_PROJECT_ID)
        self.method_var = tk.StringVar(value="naive")
        self.method_sessions = {}
        self.tts_playback_var = tk.StringVar(value=get_tts_playback_target())
        self.tts_engine_var = tk.StringVar(value=DEFAULT_TTS_ENGINE)
        self.mic_activity_var = tk.StringVar(value=get_default_mic_activity_mode())
        self.mic_silence_hold_var = tk.DoubleVar(value=float(MIC_SILENCE_HOLD_SEC_DEFAULT))
        self.analysis_enabled_var = tk.BooleanVar(value=REQUEST_ANALYSIS_DEFAULT)
        self.skip_tts_var = tk.BooleanVar(value=False)
        self.generation_analysis_var = tk.StringVar(value="立場判断: 待機中")

        self.pipeline = DialoguePipeline(position_resolver=self.confirm_position_from_worker)
        self.store = self.current_store()
        self.store.initialize_participant()
        storage_problem = False
        try:
            self.store.load_history()
            self.plot = self.store.load_plot() or create_initial_plot(
                self.participant_var.get(),
                scene_id=self.scene_id_var.get(),
                scene_label=self.scene_label_var.get(),
            )
        except DialogueStorageError as exc:
            storage_problem = True
            messagebox.showerror("読み込みエラー", str(exc))
            self.plot = create_initial_plot(
                self.participant_var.get(),
                scene_id=self.scene_id_var.get(),
                scene_label=self.scene_label_var.get(),
            )
        self.plot["project"]["method"] = self.method_var.get()
        self.plot = self.repair_legacy_data(self.plot, save=True)
        if self.plot is None:
            self.destroy()
            return
        self.scene_label_var.set(self.plot["project"]["scene_label"])
        tts_settings = self.plot.get("runtime_defaults", {}).get("tts", {})
        self.speaker_var = tk.StringVar(value=tts_settings.get("speaker", AITALK_SPEAKERS[0]))
        self.speaker_description_var = tk.StringVar(value=speaker_description(self.speaker_var.get()))
        self.openai_voice_var = tk.StringVar(value=tts_settings.get("openai_voice", os.environ.get("OPENAI_TTS_VOICE", DEFAULT_OPENAI_TTS_VOICE)))
        self.tts_engine_var.set(set_tts_engine(DEFAULT_TTS_ENGINE))
        apply_tts_settings(self.plot, self.tts_engine_var.get(), self.speaker_var.get(), self.openai_voice_var.get())
        self.run_tab = None
        self.request_text = None
        self.plot_summary_frame = None
        self.generation_progress_frame = None
        self.generation_request_var = tk.StringVar(value="")
        self.generation_context_var = tk.StringVar(value="")
        self.context_panel = InteractionContextState(self.plot.get("interaction_context"))
        self.generation_queue = queue.SimpleQueue()
        self.generation_events = []
        self.last_history_entry = None
        self.latest_experience = None
        self.survey_dialog = None
        self.is_generating = False
        self.active_generation = None
        self.storage_blocked = storage_problem
        self.bind("<Destroy>", self.on_generation_destroy, add="+")
        self.generation_busy_label = None
        self.generation_spinner = None
        self.generation_element_widgets = {}
        self.generation_reason_var = tk.StringVar(value="要望分解を待っています")
        self.generation_stage_var = tk.StringVar(value="待機中")
        self.notebook = None
        self.other_dialogue_dialog = None
        self.script_batch_dialog = None

        self.generation_notification = UINotification(self, self.handle_generation_queue_event)
        self.apply_initial_runtime_choices()
        self.build_ui()
        if not self.plot.get("turns"):
            try:
                shared = self.store.load_initial_request()
                if shared is not None:
                    self.request_text.insert("1.0", shared["request"])
            except Exception as exc:
                self.status_var.set(f"共通初期要望を読み込めません: {exc}")

    def initial_geometry(self):
        width = min(1600, self.winfo_screenwidth() - 70)
        height = min(980, max(640, self.winfo_screenheight() - 130))
        return f"{width}x{height}"

    def apply_initial_runtime_choices(self):
        if self.tts_playback_var.get() == "robot":
            apply_robot_tts_environment("real")
            apply_robot_command_environment("real")
        if self.mic_activity_var.get() != "mic":
            self.mic_activity_var.set(set_mic_activity_mode("mic"))

    def current_store(self):
        return DialogueProjectStore(
            participant_id=self.participant_var.get(),
            scene_id=self.scene_id_var.get(),
            project_id=self.project_id_var.get(),
            method=self.method_var.get() if getattr(self, "method_var", None) is not None else None,
        )

    def cache_method_session(self):
        self.apply_current_tts_settings()
        draft = self.request_text.get("1.0", "end-1c")
        key = (self.store.participant_id, self.store.scene_id, self.store.method)
        self.method_sessions[key] = {
            "plot": copy.deepcopy(self.plot), "draft": draft,
            "events": copy.deepcopy(self.generation_events), "experience": copy.deepcopy(self.latest_experience),
            "last_history": copy.deepcopy(self.last_history_entry),
        }

    def workspace_busy(self):
        return (self.is_generating or (self.run_tab is not None and self.run_tab.run_state in ("running", "preparing"))
                or (self.survey_dialog is not None and self.survey_dialog.winfo_exists())
                or any(dialog is not None and not dialog.closed for dialog in (
                    getattr(self, "other_dialogue_dialog", None), getattr(self, "script_batch_dialog", None))))

    def switch_method(self, method):
        old = self.store.method
        if method == old:
            return
        if self.workspace_busy():
            self.method_var.set(old)
            self.status_var.set("生成・実演を終了し、開いている補助画面を閉じてから方式を切り替えてください")
            return
        self.cache_method_session()
        self.method_var.set(method)
        if not self.activate_workspace():
            self.method_var.set(old)

    def open_participant_workspace(self):
        if self.workspace_busy():
            self.status_var.set("生成・実演・アンケートを終了してから参加者を変更してください")
            return
        self.cache_method_session()
        self.activate_workspace()

    def activate_workspace(self):
        previous_store = self.store
        try:
            store = self.current_store()
            store.initialize_participant()
            key = (store.participant_id, store.scene_id, store.method)
            cached = self.method_sessions.get(key)
            history = store.load_history()
            plot = copy.deepcopy(cached["plot"]) if cached else store.load_plot()
            if plot is None:
                plot = create_initial_plot(store.participant_id, store.scene_id, self.scene_label_var.get())
                plot["project"]["method"] = store.method
            self.store = store
            repaired = self.repair_legacy_data(plot, save=False)
            if repaired is None:
                self.store = previous_store
                return False
            shared = store.load_initial_request() if not repaired.get("turns") else None
            draft = cached["draft"] if cached else shared["request"] if shared else ""
        except Exception as exc:
            self.store = previous_store
            messagebox.showerror("方式・参加者の読み込み", str(exc), parent=self)
            return False
        self.plot = repaired
        self.participant_var.set(store.participant_id)
        self.storage_blocked = False
        self.scene_id_var.set(store.scene_id)
        self.scene_label_var.set(repaired["project"]["scene_label"])
        self.context_panel.set_context(repaired.get("interaction_context"))
        self.analysis_enabled_var.set(store.method != "naive")
        self.restore_tts_selection()
        self.request_text.delete("1.0", "end")
        self.request_text.insert("1.0", draft)
        self.latest_experience = copy.deepcopy(cached["experience"]) if cached else None
        self.last_history_entry = copy.deepcopy(cached["last_history"]) if cached else None
        self.generation_events = copy.deepcopy(cached["events"]) if cached else []
        self.generation_request_var.set("")
        if not cached:
            from .history_progress import progress_record_for_snapshot
            refs = repaired.get("request_history_refs", [])
            if refs:
                record = progress_record_for_snapshot(history, refs[-1], "after_snapshot")
                self.generation_events = restored_progress_events(record, GENERATION_STEPS)
                self.generation_request_var.set((record or {}).get("user_request", ""))
        self.render_generation_progress()
        self.refresh_request_history()
        self.refresh_scene_picker()
        self.render_plot_summary()
        if self.run_tab is not None:
            self.run_tab.cleanup_generated_wavs()
            self.run_tab.show_overview(self.current_runtime_turns(), label=METHOD_LABELS[store.method])
        self.notebook.select(0)
        self.status_var.set(f"{store.participant_id} / {METHOD_LABELS[store.method]} / {self.scene_label_var.get()}")
        return True

    def build_ui(self):
        root = ui.frame(self, bg="app_bg")
        root.pack(fill="both", expand=True, padx=ui.SPACING["small_gap"], pady=ui.SPACING["small_gap"])

        main = ui.bordered_frame(root, bg="main_card", border="border", thickness=1)
        main.pack(fill="both", expand=True)

        header = ui.frame(main, bg="main_card")
        header.pack(fill="x", padx=ui.SPACING["page_x"], pady=(ui.SPACING["page_y"], ui.SPACING["gap"]))
        ui.label(header, text="LLM対話生成エディタ", font="page_title", bg="main_card").pack(side="left")
        ui.sub_button(header, text="対話作成", command=lambda: self.notebook.select(0)).pack(side="right")
        ui.sub_button(header, text="台本のみ一括生成", command=self.open_script_batch).pack(side="right", padx=ui.SPACING["small_gap"])
        ui.action_button(header, text="実演へ", command=self.show_run_tab).pack(side="right", padx=(0, ui.SPACING["small_gap"]))

        participant_row = ui.frame(main, bg="main_card")
        participant_row.pack(fill="x", padx=ui.SPACING["page_x"], pady=(0, ui.SPACING["small_gap"]))
        self.meta_entry(participant_row, "参加者", self.participant_var, width=20).pack(side="left")
        ui.sub_button(participant_row, text="参加者を開く", command=self.open_participant_workspace).pack(side="left", padx=ui.SPACING["small_gap"])

        for method, label in METHOD_LABELS.items():
            ui.radio(participant_row, text=label, variable=self.method_var, value=method,
                     command=lambda selected=method: self.switch_method(selected), bg="main_card").pack(
                         side="left", padx=(0, ui.SPACING["small_gap"]))
        self.notebook = ttk.Notebook(main, style="Research.TNotebook")
        self.notebook.pack(fill="both", expand=True, padx=ui.SPACING["page_x"], pady=(0, ui.SPACING["gap"]))

        create_tab = ui.frame(self.notebook, bg="main_card")
        progress_tab = ui.frame(self.notebook, bg="main_card")
        dialogue_tab = ui.frame(self.notebook, bg="main_card")
        run_tab_container = ui.frame(self.notebook, bg="main_card")
        self.notebook.add(create_tab, text="対話作成")
        self.notebook.add(progress_tab, text="生成過程")
        self.notebook.add(dialogue_tab, text="生成対話")
        self.notebook.add(run_tab_container, text="実演")

        self.build_create_tab(create_tab)
        self.build_progress_tab(progress_tab)
        self.build_dialogue_tab(dialogue_tab)
        self.run_tab = DialogueRobotRunTab(
            run_tab_container,
            get_turns=self.current_runtime_turns,
            status_var=self.status_var,
            get_mic_silence_hold_sec=self.get_mic_silence_hold_sec,
            get_tts_engine=self.get_tts_engine,
            get_plot=self.current_audio_plot,
            on_audio_required=self.request_audio_preparation,
            on_experience_start=self.record_experience_start,
            on_survey=self.open_experience_survey,
        )
        self.run_tab.pack(fill="both", expand=True)

        footer = ui.frame(main, bg="main_card")
        footer.pack(fill="x", padx=ui.SPACING["page_x"], pady=(0, ui.SPACING["section_y"]))
        ui.variable_label(footer, self.status_var, font="small", bg="main_card", fg="sub_text", anchor="w").pack(
            fill="x", pady=(0, ui.SPACING["small_gap"])
        )
        self.build_runtime_controls(footer)

    def record_experience_start(self, plot):
        if self.is_generating:
            raise ValueError("生成をキャンセルするか、保存完了後に実演してください")
        if getattr(self, "storage_blocked", False):
            raise ValueError("保存状態を確認するため、会話を再読込してください")
        if self.survey_dialog is not None and self.survey_dialog.winfo_exists():
            raise ValueError("開いているアンケートを保存するか閉じてから実演してください")
        project = plot["project"]
        store = DialogueProjectStore(project["participant_id"], project["scene_id"], self.store.project_id, method=getattr(self.store, "method", None))
        self.latest_experience = new_experience(plot, store.load_history(), store.project_id)

    def open_experience_survey(self):
        if self.is_generating:
            self.status_var.set("生成が終わってからアンケートを開いてください")
            return
        if self.run_tab is not None and self.run_tab.run_state in ("running", "preparing"):
            messagebox.showinfo("体験アンケート", "実演を終了または停止してから回答してください")
            return
        if self.survey_dialog is not None and self.survey_dialog.winfo_exists():
            self.survey_dialog.lift()
            return
        if self.latest_experience is not None:
            self.survey_dialog = SurveyDialog(self, copy.deepcopy(self.latest_experience), self.run_tab.run_state,
                                              on_saved=self.on_experience_survey_saved)
            return
        try:
            project = self.plot["project"]
            store = DialogueProjectStore(project["participant_id"], project["scene_id"], self.store.project_id, method=getattr(self.store, "method", None))
            preview = new_experience(self.plot, store.load_history(), store.project_id, researcher_preview=True)
        except Exception as exc:
            messagebox.showerror("アンケート確認", str(exc), parent=self)
            return
        self.survey_dialog = SurveyDialog(self, preview, "not_performed", on_saved=self.on_experience_survey_saved)

    def on_experience_survey_saved(self, reason):
        self.notebook.select(0)
        existing = self.request_text.get("1.0", "end-1c")
        replace = not existing.strip()
        if existing.strip() and existing != reason:
            choice = messagebox.askyesnocancel(
                "次の要望への転記", "要望欄に入力があります。\nはい: 評価理由で置き換える\nいいえ: 末尾に追記する\nキャンセル: 現在の入力を残す", parent=self)
            if choice is None:
                self.request_text.focus_set()
                return
            replace = choice
            if choice is False:
                self.request_text.insert("end-1c", "\n\n" + reason)
        if replace:
            self.request_text.delete("1.0", "end")
            self.request_text.insert("1.0", reason)
        self.request_text.focus_set()

    def build_create_tab(self, parent):
        content = ui.scrollable_frame(parent, pady=(ui.SPACING["section_y"], 0))
        ui.label(content, text="要望から対話を作成", font="page_title", bg="main_card").pack(anchor="w")
        ui.label(
            content,
            text="参加者の要望を自由記述で入力すると、要望分解と要素別生成を行い、固定sceneの会話プロットJSONとして保存します。",
            font="body",
            bg="main_card",
            fg="sub_text",
            wraplength=980,
            justify="left",
        ).pack(anchor="w", pady=(ui.SPACING["small_gap"], ui.SPACING["section_y"]))

        meta = ui.bordered_frame(content, bg="card", border="border")
        meta.pack(fill="x", pady=(0, ui.SPACING["gap"]))
        self.build_meta_row(meta)

        request_card = ui.bordered_frame(content, bg="card", border="border")
        request_card.pack(fill="x", pady=(0, ui.SPACING["gap"]))
        button_row = ui.frame(request_card, bg="card")
        button_row.pack(fill="x", padx=ui.SPACING["card_x"], pady=(ui.SPACING["card_y"], ui.SPACING["small_gap"]))
        ui.action_button(button_row, text="対話を作成", command=self.create_dialogue).pack(side="left")
        ui.sub_button(button_row, text="保存済みを読み込み", command=self.load_current_plot).pack(
            side="left", padx=(ui.SPACING["small_gap"], 0)
        )
        ui.sub_button(button_row, text="初期化", command=self.reset_plot).pack(side="left", padx=(ui.SPACING["small_gap"], 0))
        ui.sub_button(button_row, text="履歴から戻す", command=self.undo_dialogue).pack(side="left", padx=(ui.SPACING["small_gap"], 0))
        analysis_row = ui.frame(button_row, bg="card")
        analysis_row.pack(side="left", padx=(ui.SPACING["gap"], 0))
        ttk.Checkbutton(analysis_row, text="TTS生成を省略（研究者用）", variable=self.skip_tts_var).pack(side="left", padx=(ui.SPACING["small_gap"], 0))
        ui.label(request_card, text="参加者の要望", font="section_title", bg="card").pack(
            anchor="w", padx=ui.SPACING["card_x"], pady=(ui.SPACING["card_y"], ui.SPACING["small_gap"])
        )
        self.request_text = tk.Text(
            request_card,
            height=8,
            font=ui.FONTS["input"],
            relief="solid",
            bd=1,
            bg=ui.COLORS["card"],
            fg=ui.COLORS["text"],
            insertbackground=ui.COLORS["text"],
            wrap="word",
        )
        self.request_text.pack(fill="x", padx=ui.SPACING["card_x"], pady=(0, ui.SPACING["small_gap"]))
        self.request_history_frame = ui.frame(request_card, bg="card")
        self.request_history_frame.pack(fill="x", padx=ui.SPACING["card_x"], pady=(0, ui.SPACING["small_gap"]))
        self.refresh_request_history()


    def refresh_request_history(self):
        for child in self.request_history_frame.winfo_children():
            child.destroy()
        try:
            project = self.plot["project"]
            if project["scene_id"] != self.scene_id_var.get() or project["participant_id"] != self.participant_var.get():
                return
            store = DialogueProjectStore(project["participant_id"], project["scene_id"], self.store.project_id, method=getattr(self.store, "method", None))
            requests = displayed_requests(self.plot, store.load_history())
        except Exception as exc:
            ui.label(self.request_history_frame, text=f"要望履歴を読み込めません: {exc}",
                     font="small", bg="card").pack(anchor="w")
            return
        if not requests:
            return
        for index, item in enumerate(requests, 1):
            label = ui.label(self.request_history_frame, text=f"{index}個前の要望：{item['request']}",
                             font="small", bg="card", fg="sub_text", justify="left", anchor="w", wraplength=600)
            label.pack(fill="x", pady=(0, 6))
            bind_stable_wrapping(label)

    def build_dialogue_tab(self, parent):
        content = ui.scrollable_frame(parent, pady=(ui.SPACING["section_y"], 0))
        title_row = ui.frame(content, bg="main_card")
        title_row.pack(fill="x")
        ui.label(title_row, text="生成された対話", font="page_title", bg="main_card").pack(side="left")
        ui.sub_button(title_row, text="履歴から戻す", command=self.undo_dialogue).pack(side="right")
        ui.sub_button(title_row, text="音声を準備", command=self.prepare_existing_audio).pack(side="right", padx=6)
        ui.sub_button(title_row, text="他の対話を生成", command=self.open_other_dialogue).pack(side="right", padx=6)
        self.plot_summary_frame = ui.frame(content, bg="main_card")
        self.plot_summary_frame.pack(fill="x")
        self.render_plot_summary()

    def build_progress_tab(self, parent):
        content = ui.scrollable_frame(parent, pady=(ui.SPACING["section_y"], 0))
        ui.label(content, text="生成過程", font="page_title", bg="main_card").pack(anchor="w")
        ui.label(
            content,
            text="元の要望がどのように分解され、どの要素担当に渡されたかを確認できます。",
            font="body",
            bg="main_card",
            fg="sub_text",
            wraplength=980,
            justify="left",
        ).pack(anchor="w", pady=(ui.SPACING["small_gap"], ui.SPACING["section_y"]))

        request_card = ui.bordered_frame(content, bg="card", border="border")
        request_card.pack(fill="x", pady=(0, ui.SPACING["gap"]))
        ui.label(request_card, text="元の要望", font="section_title", bg="card").pack(
            anchor="w", padx=ui.SPACING["card_x"], pady=(ui.SPACING["card_y"], ui.SPACING["small_gap"])
        )
        ui.variable_label(
            request_card,
            self.generation_request_var,
            font="body",
            bg="card",
            fg="text",
            wraplength=980,
            justify="left",
        ).pack(anchor="w", fill="x", padx=ui.SPACING["card_x"], pady=(0, ui.SPACING["card_y"]))

        ui.variable_label(request_card, self.generation_context_var, font="small", bg="card", wraplength=980, justify="left").pack(anchor="w", fill="x", padx=ui.SPACING["card_x"], pady=(0, ui.SPACING["card_y"]))
        analysis_card = ui.bordered_frame(content, bg="card", border="border")
        analysis_card.pack(fill="x", pady=(0, ui.SPACING["gap"]))
        ui.label(analysis_card, text="立場判断結果・要望分析", font="section_title", bg="card").pack(
            anchor="w", padx=ui.SPACING["card_x"], pady=(ui.SPACING["card_y"], ui.SPACING["small_gap"]))
        ui.variable_label(
            analysis_card, self.generation_analysis_var, font="small", bg="card",
            wraplength=980, justify="left",
        ).pack(anchor="w", fill="x", padx=ui.SPACING["card_x"], pady=(0, ui.SPACING["card_y"]))

        busy_card = ui.bordered_frame(content, bg="card", border="border")
        busy_card.pack(fill="x", pady=(0, ui.SPACING["gap"]))
        busy_row = ui.frame(busy_card, bg="card")
        busy_row.pack(fill="x", padx=ui.SPACING["card_x"], pady=ui.SPACING["card_y"])
        self.generation_busy_label = ui.label(
            busy_row,
            text="待機中",
            font="body_bold",
            bg="card",
            fg="muted",
        )
        self.generation_busy_label.pack(side="left")
        self.generation_spinner = ttk.Progressbar(busy_row, mode="indeterminate", length=180)
        self.generation_spinner.pack(side="left", padx=(ui.SPACING["gap"], 0))
        self.cancel_generation_button = ui.sub_button(busy_row, text="キャンセル", command=self.cancel_generation, state="disabled")
        self.cancel_generation_button.pack(side="right")
        self.update_generation_busy_state()

        self.generation_progress_frame = ui.frame(content, bg="main_card")
        self.generation_progress_frame.pack(fill="x")
        ui.variable_label(self.generation_progress_frame, self.generation_stage_var, font="body_bold", bg="main_card", fg="accent").pack(anchor="w")
        ui.variable_label(self.generation_progress_frame, self.generation_reason_var, font="small", bg="main_card", wraplength=980, justify="left").pack(anchor="w", fill="x")
        for element, label in GENERATION_STEPS:
            card = ui.bordered_frame(self.generation_progress_frame, bg="card", border="border")
            card.pack(fill="x", pady=(ui.SPACING["small_gap"], 0))
            inner = ui.frame(card, bg="card")
            inner.pack(fill="x", padx=ui.SPACING["card_x"], pady=ui.SPACING["card_y"])
            status = ui.label(inner, text=label, font="body_bold", bg="card")
            status.pack(anchor="w")
            instruction = tk.StringVar(value="分解待ち")
            result = tk.StringVar(value="結果: 未受信")
            ui.variable_label(inner, instruction, font="small", bg="card", wraplength=980, justify="left").pack(anchor="w", fill="x")
            ui.variable_label(inner, result, font="small", bg="card", fg="sub_text", wraplength=980, justify="left").pack(anchor="w", fill="x")
            self.generation_element_widgets[element] = (status, instruction, result)
        self.render_generation_progress()

    def update_generation_busy_state(self):
        session = getattr(self, "active_generation", None)
        button = getattr(self, "cancel_generation_button", None)
        if button is not None:
            button.configure(state="normal" if self.is_generating and session is not None and session.state == "generating" else "disabled")
        if self.generation_spinner is None or self.generation_busy_label is None:
            return
        if self.is_generating:
            self.generation_busy_label.configure(text="保存中（キャンセル不可）" if session is not None and session.state == "saving" else "生成中です", fg=ui.COLORS["accent"])
            self.generation_spinner.start(12)
            return
        self.generation_spinner.stop()
        if self.last_history_entry:
            self.generation_busy_label.configure(text="作成完了", fg=ui.COLORS["sub_text"])
        else:
            self.generation_busy_label.configure(text="待機中", fg=ui.COLORS["muted"])

    def render_generation_progress(self):
        self.generation_analysis_var.set("立場判断: 待機中")
        self.generation_stage_var.set("要望分解待ち" if self.is_generating else "待機中")
        self.generation_reason_var.set("要望分解を待っています")
        for element, (status, instruction, result) in self.generation_element_widgets.items():
            status.configure(text=f"{self.element_label(element)}: 分解待ち", fg=ui.COLORS["muted"])
            instruction.set("指示: 未受信")
            result.set("結果: 未受信")
        for event in coalesce_progress_events(self.generation_events):
            self.update_generation_progress(event)

    def update_generation_progress(self, event):
        self.generation_stage_var.set(event.get("message", ""))
        data = event.get("data") or {}
        if "request_analysis" in data:
            self.generation_analysis_var.set(format_analysis(data["request_analysis"]))
        if "interaction_context" in data:
            self.generation_context_var.set(context_display(data["interaction_context"]))
        if event.get("stage") == "分解された要望":
            self.generation_reason_var.set(f"分解理由: {data.get('reason', '')}")
            requests = {item["element"]: item for item in data.get("element_requests", [])}
            for element, (status, instruction, result) in self.generation_element_widgets.items():
                item = requests.get(element)
                state = "送信待ち" if item else "未使用"
                status.configure(text=f"{self.element_label(element)}: {state}")
                instruction.set(f"指示: {format_role_instruction(item)}" if item else "指示: 対象外")
                result.set("結果: 未受信" if item else "結果: 対象外")
        for item in data.get("element_statuses", []):
            status, instruction, result = self.generation_element_widgets[item["element"]]
            state = item["status"]
            display_state = {"処理待ち": "送信待ち", "処理中": "送信済み・返信待ち", "完了": "結果受信・検証完了"}.get(state, state)
            if item["element"] == "tts":
                display_state = {"処理待ち": "言葉・声質の確定待ち", "処理中": "音声生成・計測中", "完了": "音声生成・計測完了"}.get(state, state)
            status.configure(text=f"{item['label']}: {display_state}", fg=ui.COLORS[self.element_status_color(state)])
            instruction.set(f"指示: {item.get('instruction') or '対象外'}")
            if state in ("完了", "未記録", "未使用"):
                result.set(f"結果: {item.get('summary', '')}")
            elif item["element"] == "tts" and item.get("summary"):
                result.set(item["summary"])

    def render_generation_event_detail(self, parent, data):
        if not data:
            return
        if data.get("request"):
            ui.label(parent, text=data["request"], font="small", bg="card", fg="muted", wraplength=980, justify="left").pack(anchor="w")
        if data.get("reason"):
            ui.label(parent, text=f"理由: {data['reason']}", font="small", bg="card", fg="muted", wraplength=980, justify="left").pack(anchor="w")
        if data.get("element") and data.get("instruction"):
            ui.label(
                parent,
                text=f"→ {self.element_label(data.get('element', ''))}: {data.get('instruction', '')}",
                font="small",
                bg="card",
                fg="sub_text",
                wraplength=980,
                justify="left",
            ).pack(anchor="w")
        if data.get("element") and data.get("summary"):
            ui.label(
                parent,
                text=f"✓ {self.element_label(data.get('element', ''))}: {data.get('summary', '')}",
                font="small",
                bg="card",
                fg="sub_text",
                wraplength=980,
                justify="left",
            ).pack(anchor="w")
        for item in data.get("element_requests", []) or []:
            element = item.get("element", "")
            instruction = item.get("instruction", "")
            ui.label(
                parent,
                text=f"→ {self.element_label(element)}: {instruction}",
                font="small",
                bg="card",
                fg="sub_text",
                wraplength=980,
                justify="left",
            ).pack(anchor="w")
        for item in data.get("element_results", []) or []:
            ui.label(
                parent,
                text=f"✓ {self.element_label(item.get('element', ''))}: {item.get('summary', '')}",
                font="small",
                bg="card",
                fg="sub_text",
                wraplength=980,
                justify="left",
            ).pack(anchor="w")
        statuses = data.get("element_statuses", []) or []
        if statuses:
            table = ui.frame(parent, bg="card")
            table.pack(anchor="w", fill="x", pady=(ui.SPACING["small_gap"], 0))
            for item in statuses:
                row = ui.frame(table, bg="card")
                row.pack(anchor="w", fill="x", pady=1)
                status = item.get("status", "")
                fg = self.element_status_color(status)
                ui.label(
                    row,
                    text=f"{item.get('label') or self.element_label(item.get('element', ''))}: {status}",
                    font="body_bold",
                    bg="card",
                    fg=fg,
                    width=24,
                    anchor="w",
                ).pack(side="left")
                detail = item.get("summary") or item.get("instruction") or ""
                if detail:
                    ui.label(
                        row,
                        text=detail,
                        font="small",
                        bg="card",
                        fg="sub_text",
                        wraplength=720,
                        justify="left",
                    ).pack(side="left", fill="x", expand=True)

    def render_generation_history_summary(self, parent, history_entry):
        card = ui.bordered_frame(parent, bg="card", border="border")
        card.pack(fill="x", pady=(ui.SPACING["gap"], ui.SPACING["small_gap"]))
        inner = ui.frame(card, bg="card")
        inner.pack(fill="x", padx=ui.SPACING["card_x"], pady=ui.SPACING["card_y"])
        ui.label(inner, text="分解結果まとめ", font="section_title", bg="card").pack(anchor="w")

        if history_entry.get("request_analysis"):
            ui.label(inner, text=format_analysis(history_entry["request_analysis"]), font="small", bg="card", wraplength=980, justify="left").pack(anchor="w", fill="x", pady=(ui.SPACING["small_gap"], 0))

        decomposition = history_entry.get("decomposition") or {}
        if decomposition.get("reason"):
            ui.label(
                inner,
                text=f"分解理由: {decomposition.get('reason')}",
                font="body",
                bg="card",
                fg="text",
                wraplength=980,
                justify="left",
            ).pack(anchor="w", pady=(ui.SPACING["small_gap"], 0))
        for item in decomposition.get("element_requests", []) or []:
            ui.label(
                inner,
                text=f"{self.element_label(item.get('element', ''))}: {item.get('instruction', '')}",
                font="small",
                bg="card",
                fg="sub_text",
                wraplength=980,
                justify="left",
            ).pack(anchor="w")

        results = history_entry.get("element_results") or []
        if results:
            ui.label(inner, text="要素担当LLMの結果", font="body_bold", bg="card").pack(anchor="w", pady=(ui.SPACING["small_gap"], 0))
            for item in results:
                ui.label(
                    inner,
                    text=f"{self.element_label(item.get('element', ''))}: {item.get('summary', '')}",
                    font="small",
                    bg="card",
                    fg="sub_text",
                    wraplength=980,
                    justify="left",
                ).pack(anchor="w")

    def element_label(self, element):
        return {
            "text": "言葉担当LLM",
            "voice": "声質担当LLM",
            "face": "表情担当LLM",
            "motion": "動作担当LLM",
            "timing": "タイミング担当LLM",
            "tts": "TTS音声生成・長さ取得",
        }.get(element, element or "要素担当LLM")

    def element_status_color(self, status):
        if status == "完了":
            return "customer"
        if status == "処理中":
            return "accent"
        if status == "処理待ち":
            return "event_nod"
        return "muted"

    def build_meta_row(self, parent):
        ui.label(parent, text="保存設定", font="section_title", bg="card").pack(
            anchor="w", padx=ui.SPACING["card_x"], pady=(ui.SPACING["card_y"], ui.SPACING["small_gap"])
        )
        row = ui.frame(parent, bg="card")
        row.pack(fill="x", padx=ui.SPACING["card_x"], pady=(0, ui.SPACING["card_y"]))
        picker = ui.frame(row, bg="card")
        picker.pack(side="left", padx=(0, ui.SPACING["gap"]))
        ui.label(picker, text="シーン", font="small", bg="card", fg="muted").pack(anchor="w")
        self.scene_options = {(f"{i}. {preset['label']}" if i else preset["label"]): key
                              for i, (key, preset) in enumerate(SCENES.items())}
        self.scene_choice = ttk.Combobox(picker, state="readonly", values=(*self.scene_options, "自由入力"), width=34)
        self.scene_choice.pack(anchor="w")
        self.scene_choice.bind("<<ComboboxSelected>>", self.select_scene)
        self.meta_entry(row, "project", self.project_id_var, width=18).pack(side="left")
        self.custom_scene_row = ui.frame(parent, bg="card")
        self.meta_entry(self.custom_scene_row, "scene id", self.scene_id_var, width=16).pack(side="left", padx=(0, ui.SPACING["gap"]))
        self.meta_entry(self.custom_scene_row, "scene名", self.scene_label_var, width=26).pack(side="left")
        self.refresh_scene_picker()

    def refresh_scene_picker(self):
        selected = next((label for label, key in self.scene_options.items() if key == self.scene_id_var.get()), "自由入力")
        self.scene_choice.set(selected)
        if selected == "自由入力":
            self.custom_scene_row.pack(fill="x", padx=ui.SPACING["card_x"], pady=(0, ui.SPACING["card_y"]))
        else:
            self.custom_scene_row.pack_forget()

    def select_scene(self, _event=None):
        if self.workspace_busy():
            self.refresh_scene_picker()
            return
        key = self.scene_options.get(self.scene_choice.get(), DEFAULT_SCENE_ID)
        if key != self.scene_id_var.get():
            self.cache_method_session()
            self.scene_id_var.set(key)
            self.scene_label_var.set(SCENES[key]["label"] if key in SCENES else DEFAULT_SCENE_LABEL)
            self.activate_workspace()
            self.status_var.set(f"シーン: {self.scene_label_var.get()}")
        self.refresh_scene_picker()

    def meta_entry(self, parent, label, variable, width=14):
        frame = ui.frame(parent, bg="card")
        ui.label(frame, text=label, font="small", bg="card", fg="muted").pack(anchor="w")
        ui.entry(frame, variable, font="small", width=width).pack(anchor="w")
        return frame

    def render_plot_summary(self, before=None):
        if self.plot_summary_frame is None:
            return
        self.plot = normalize_optional_plot(self.plot)
        for child in self.plot_summary_frame.winfo_children():
            child.destroy()
        if self.plot.get("research_audio", {}).get("timing_provisional"):
            ui.label(self.plot_summary_frame, text="研究者用：TTS省略時の秒数・動作配置は仮です。実音声長に合わせた確認が必要です。",
                     font="small", bg="main_card", fg="comparison_changed", wraplength=850).pack(anchor="w")

        ui.label(self.plot_summary_frame, text="現在の対話", font="section_title", bg="main_card").pack(
            anchor="w", pady=(ui.SPACING["gap"], ui.SPACING["small_gap"])
        )
        turns = self.display_turns(self.plot)
        if not turns:
            ui.label(self.plot_summary_frame, text="まだ対話がありません。", font="body", bg="main_card", fg="muted").pack(anchor="w")
            return
        if before and before.get("turns"):
            self.render_comparison(normalize_optional_plot(before), turns)
            return
        for index, turn in enumerate(turns, start=1):
            self.render_turn_card(self.plot_summary_frame, index, turn).pack(fill="x", pady=(0, ui.SPACING["small_gap"]))

    def display_turns(self, plot):
        defaults = plot.get("runtime_defaults") or {}
        return [{**turn, "behaviors": planned_behaviors(turn, defaults.get("default_face")),
                 "head_tracking": turn.get("head_tracking", defaults.get("head_tracking", "auto"))}
                for turn in plot["turns"]]

    def comparison_label(self, parent, text, *, changed=False, font="small", fg="muted"):
        label = ui.label(parent, text=text, font=font, bg="card",
                         fg="comparison_changed" if changed else fg, justify="left", anchor="w", wraplength=360)
        label.pack(fill="x", anchor="w")
        bind_stable_wrapping(label)
        return label

    def render_comparison(self, before, turns):
        table = ui.frame(self.plot_summary_frame, bg="main_card")
        table.pack(fill="x")
        previous = self.display_turns(before)
        before_face = before.get("runtime_defaults", {}).get("default_face")
        after_face = self.plot.get("runtime_defaults", {}).get("default_face")
        face_changed = face_identity(before_face) != face_identity(after_face)
        for col, (title, face) in enumerate(zip(("生成前", "生成後"), (before_face, after_face))):
            table.columnconfigure(col, weight=1, uniform="comparison")
            header = ui.frame(table, bg="card")
            header.grid(row=0, column=col, sticky="nsew", padx=3, pady=(0, 6))
            self.comparison_label(header, title, font="body_bold", fg="sub_text")
            name = self.behavior_label({"type": "face", "face": face}) if face else "未指定"
            self.comparison_label(header, f"基本表情: {name}", changed=face_changed)
        for row, (i, j) in enumerate(aligned_items(previous, turns, kind=lambda t: t["speaker"]), start=1):
            left = previous[i] if i is not None else None
            right = turns[j] if j is not None else None
            duration = max(TIMELINE_MIN_SECONDS, self.turn_timeline_duration(left or {}),
                           self.turn_timeline_duration(right or {}))
            highlights = turn_changes(left, right)
            for col, (index, turn, other) in enumerate(((i, left, right), (j, right, left))):
                if turn is None:
                    card = ui.frame(table, bg="card")
                    self.comparison_label(card, "追加された発話" if col == 0 else "削除された発話", changed=True)
                else:
                    card = self.render_turn_card(table, index + 1, turn, highlights=highlights[col],
                                                 other=other, duration=duration,
                                                 side="生成前" if col == 0 else "生成後",
                                                 status=("削除" if col == 0 else "追加") if other is None else "")
                card.grid(row=row, column=col, sticky="nsew", padx=3, pady=(0, 6))

    def render_turn_card(self, parent, index, turn, *, highlights=None, other=None, duration=None, status="", side="現在"):
        card = ui.bordered_frame(parent, bg="card", border="border")
        inner = ui.frame(card, bg="card")
        inner.pack(fill="x", padx=ui.SPACING["card_x"], pady=ui.SPACING["card_y"])
        robot = turn.get("speaker") == "robot"
        role = "ロボ" if robot else "自分"
        self.comparison_label(inner, f"{index}. {role}" + (f"（{status}）" if status else ""),
                              font="body_bold", fg="staff" if robot else "customer", changed=bool(status))
        changed = highlights is not None and (other is None or self.turn_text(turn) != self.turn_text(other))
        self.comparison_label(inner, self.turn_text(turn), font="body", fg="sub_text", changed=changed)
        tracking = turn.get("head_tracking")
        tracking_changed = other is not None and tracking != other.get("head_tracking")
        if tracking == "fixed" or tracking_changed:
            label = "既定姿勢を維持（意図的な動作中は中断）" if tracking == "fixed" else "自動追従"
            self.comparison_label(inner, f"首: {label}", changed=tracking_changed)
        if robot:
            timing = self.timing_values(turn)
            timing_changed = highlights is not None and (other is None or timing != self.timing_values(other))
            self.comparison_label(inner, f"終了判定 {timing[0]:.2f}s / 追加待ち {timing[1]:.2f}s", changed=timing_changed)
            self.render_robot_timeline(inner, turn, duration=duration, highlights=highlights, side=side)
        return card

    def timing_values(self, turn):
        timing = turn.get("response_timing") or {}
        return (float(timing.get("silence_hold_sec", 0.4)), float(timing.get("additional_delay_sec", 0.0)))

    def turn_text(self, turn):
        if turn.get("speaker") == "user":
            return turn.get("text", "")
        return "".join(
            segment.get("text", "")
            for segment in turn.get("segments", [])
            if segment.get("type") == "sentence"
        )

    def render_robot_timeline(self, parent, turn, *, duration=None, highlights=None, side="現在"):
        timeline = ui.frame(parent, bg="card")
        timeline.pack(fill="x", pady=(ui.SPACING["small_gap"], 0))

        duration = duration or max(self.turn_timeline_duration(turn), TIMELINE_MIN_SECONDS)
        highlights = highlights or {}
        left = 60
        lane_h = 30
        top = 22
        lanes = [
            ("segments", "言葉"),
            ("voice", "声質"),
            ("face", "表情"),
            ("gaze", "視線"),
            ("nod", "頷き"),
            ("head_motion", "頭"),
        ]
        canvas_h = top + len(lanes) * lane_h + 12
        canvas = tk.Canvas(
            timeline,
            height=canvas_h,
            width=1,
            bg=ui.COLORS["rail"],
            highlightthickness=1,
            highlightbackground=ui.COLORS["soft_border"],
            bd=0,
        )
        canvas.pack(fill="x", expand=True)
        details = timeline_items(turn)
        def redraw(event):
            width = max(left + 24, event.width)
            scale = (width - left - 22) / duration
            canvas.delete("all")
            canvas.configure(scrollregion=(0, 0, width, canvas_h))
            tick_seconds = max(1, int(32 / scale) + 1) if scale < 32 else 1
            for sec in range(0, int(duration) + 1, tick_seconds):
                x = left + int(sec * scale)
                canvas.create_line(x, top - 4, x, canvas_h - 8, fill=ui.COLORS["soft_border"])
                canvas.create_text(x + 2, top - 5, text=f"{sec}s", anchor="sw", fill=ui.COLORS["muted"], font=ui.FONTS["small"])
            for lane_index, (_lane_id, lane_label) in enumerate(lanes):
                y = top + lane_index * lane_h
                canvas.create_text(12, y + 13, text=lane_label, anchor="w", fill=ui.COLORS["sub_text"], font=ui.FONTS["small"])
                canvas.create_line(left, y + 26, width - 14, y + 26, fill=ui.COLORS["soft_border"])
            self.draw_segment_lane(canvas, turn, left, top, scale, highlights.get("segments", ()))
            self.draw_voice_lane(canvas, turn, left, top + lane_h, scale, highlights.get("voice", ()))
            for index, kind in enumerate(("face", "gaze", "nod", "head_motion"), start=2):
                self.draw_behavior_lane(canvas, turn, kind, left, top + lane_h * index, scale, highlights.get("behaviors", ()))

        canvas.bind("<Configure>", redraw)

        def inspect(event):
            width = max(left + 24, canvas.winfo_width())
            scale = (width - left - 22) / duration
            selected = hit_items(details, canvas.canvasx(event.x), canvas.canvasy(event.y), scale, left, top, lane_h)
            if selected:
                TimelineDetailsDialog(self, selected, side)

        canvas.bind("<Button-1>", inspect)

    def draw_segment_lane(self, canvas, turn, left, y, pixels_per_second=TIMELINE_PIXELS_PER_SECOND, highlighted=()):
        start = 0.0
        for index, segment in enumerate(turn.get("segments", [])):
            duration = float(segment.get("duration_sec", 0.8))
            x = left + int(start * pixels_per_second)
            width = max(1, int(duration * pixels_per_second))
            is_pause = segment.get("type") == "pause"
            color = ui.COLORS["event_pause"] if is_pause else ui.COLORS["staff"]
            if index in highlighted:
                color = ui.COLORS["comparison_changed"]
            label = "間" if is_pause else segment.get("text", "")
            self.draw_bar(canvas, x, y, width, color, f"{start:.1f}s {label} ({duration:.1f}s)")
            start += duration

    def draw_voice_lane(self, canvas, turn, left, y, pixels_per_second=TIMELINE_PIXELS_PER_SECOND, highlighted=()):
        start = 0.0
        for index, segment in enumerate(turn.get("segments", [])):
            duration = float(segment.get("duration_sec", 0.8))
            if segment.get("type") == "sentence":
                voice = segment.get("voice") or {}
                label = (
                    f"{start:.1f}s 速{float(voice.get('rate', 1.0)):.2f} "
                    f"高{float(voice.get('pitch', 1.0)):.2f} "
                    f"喜{float(voice.get('joy', 0.0)):.2f} "
                    f"悲{float(voice.get('sadness', 0.0)):.2f} "
                    f"怒{float(voice.get('anger', 0.0)):.2f}"
                )
                x = left + int(start * pixels_per_second)
                width = max(1, int(duration * pixels_per_second))
                color = "comparison_changed" if index in highlighted else "event_voice"
                self.draw_bar(canvas, x, y, width, ui.COLORS[color], label)
            start += duration

    def draw_behavior_lane(self, canvas, turn, behavior_type, left, y, pixels_per_second=TIMELINE_PIXELS_PER_SECOND, highlighted=()):
        color = {
            "face": ui.COLORS["event_face"],
            "gaze": ui.COLORS["event_gaze"],
            "nod": ui.COLORS["event_nod"],
            "head_motion": ui.COLORS["accent"],
        }.get(behavior_type, ui.COLORS["accent"])
        for index, behavior in enumerate(turn.get("behaviors", [])):
            if behavior.get("type") != behavior_type:
                continue
            start = float(behavior.get("start_sec", 0.0))
            duration = float(behavior.get("duration_sec", 0.8))
            x = left + int(start * pixels_per_second)
            width = max(1, int(duration * pixels_per_second))
            fill = ui.COLORS["comparison_changed"] if index in highlighted else color
            self.draw_bar(canvas, x, y, width, fill, f"{start:.1f}s {self.behavior_label(behavior)} ({duration:.1f}s)")

    def draw_bar(self, canvas, x, y, width, color, label):
        canvas.create_rectangle(x, y, x + width, y + 22, fill=color, outline=color)
        if width < 24:
            return
        canvas.create_text(
            x + 6,
            y + 11,
            text=self.compact_label(label, width),
            anchor="w",
            fill="#ffffff",
            font=ui.FONTS["small"],
        )

    def compact_label(self, label, width):
        label = str(label)
        available = max(0, width - 12)
        if self.timeline_text_font.measure(label) <= available:
            return label
        if self.timeline_text_font.measure("…") > available:
            return ""
        shortened = ""
        for character in label:
            if self.timeline_text_font.measure(shortened + character + "…") > available:
                break
            shortened += character
        return shortened + "…"

    def behavior_label(self, behavior):
        behavior_type = behavior.get("type")
        if behavior_type == "face":
            face = behavior.get("face") or {}
            face_type = face.get("type", "emotion")
            if face_type == "axis":
                if behavior.get("face_return"):
                    return "基本表情へ（軸補間）"
                axes = face.get("axes") or {}
                return "軸 " + ", ".join(f"{axis}:{value}" for axis, value in list(axes.items())[:4])
            if face_type == "neutral":
                return "ニュートラル"
            emotion = face.get("emotion", "emotion")
            level = face.get("level")
            smile = face.get("smile_overlay") or {}
            suffix = f"{emotion}{level}" if level is not None else emotion
            if face.get("axis_deltas"):
                suffix += " 差分 " + ", ".join(f"{axis}:{delta:+d}" for axis, delta in face["axis_deltas"].items())
            if smile.get("enabled"):
                suffix += f" + smile{smile.get('level', 3)}"
            return suffix
        if behavior_type == "gaze":
            return self.gaze_label(behavior.get("direction", "front"))
        if behavior_type == "nod":
            if behavior.get("strength"):
                return self.nod_label(behavior["strength"])
            return f"うなづき 振幅{behavior.get('amplitude', '')}"
        if behavior_type == "head_motion":
            axes = behavior.get("axes") or {}
            if axes:
                return "首 " + ", ".join(f"{axis}:{value}" for axis, value in axes.items())
            return behavior.get("label", "頭部動作")
        return behavior_type

    def gaze_label(self, direction):
        return {
            "front": "自分の方",
            "up": "上",
            "down": "下",
            "right": "右",
            "left": "左",
            "right_up": "右上",
            "left_up": "左上",
            "right_down": "右下",
            "left_down": "左下",
        }.get(direction, direction)

    def nod_label(self, strength):
        return {
            "small": "小",
            "small_one": "小・ゆっくり1回",
            "normal": "中",
            "medium": "中",
            "large": "大",
            "bow": "お辞儀",
        }.get(strength, strength)

    def turn_timeline_duration(self, turn):
        duration = 0.0
        for segment in turn.get("segments", []):
            duration += float(segment.get("duration_sec", 0.8))
        for behavior in turn.get("behaviors", []):
            end = float(behavior.get("start_sec", 0.0)) + float(behavior.get("duration_sec", 0.0))
            duration = max(duration, end)
        return duration

    def create_dialogue(self):
        if self.is_generating:
            return
        run_tab = getattr(self, "run_tab", None)
        if run_tab is not None and run_tab.run_state in ("running", "preparing"):
            self.status_var.set("実演を停止してから対話を生成してください")
            return
        if getattr(self, "storage_blocked", False):
            messagebox.showerror("保存状態の確認", "保存済み会話を再読込してから生成してください", parent=self)
            return
        request = self.request_text.get("1.0", "end-1c")
        if not request.strip() and scene_preset(self.scene_id_var.get()) is not None:
            if not messagebox.askyesno("要望なしの基準会話", "参加者の要望を入れず、研究者用の基準会話を作成しますか？", parent=self):
                return
        store = self.current_store()
        if getattr(store, "method", None) in METHODS and store.plot_path != self.store.plot_path:
            messagebox.showinfo("参加者の選択", "先に「参加者を開く」で保存先を切り替えてください", parent=self)
            return
        if store.plot_path == self.store.plot_path and store.project_id == self.store.project_id:
            candidate = self.plot
        else:
            try:
                candidate = store.load_plot() or create_initial_plot(self.participant_var.get(), self.scene_id_var.get(), self.scene_label_var.get())
            except DialogueStorageError as exc:
                messagebox.showerror("読み込みエラー", str(exc), parent=self)
                return
        repaired = self.repair_legacy_data(candidate, save=False)
        if repaired is None:
            return
        self.plot = repaired
        replace_initial_request = False
        if getattr(store, "method", None) in METHODS and not repaired.get("turns"):
            shared = store.load_initial_request()
            if shared is not None and request.strip() and request != shared["request"]:
                choice = messagebox.askyesnocancel(
                    "共通初期要望",
                    "保存済みの共通初期要望と入力が異なります。\n\n"
                    "はい: 保存済みの要望を使用\n"
                    "いいえ: 今回の入力を新しい共通初期要望にする\n"
                    "キャンセル: 生成しない\n\n"
                    "置き換えても、他方式の生成済み会話・履歴は変更しません。", parent=self)
                if choice is None:
                    return
                if choice:
                    request = shared["request"]
                    self.request_text.delete("1.0", "end")
                    self.request_text.insert("1.0", request)
                else:
                    replace_initial_request = True
        interaction_context = self.context_panel.get_context()
        self.apply_current_tts_settings()
        self.store = store
        session = LLMDialogueEditorApp.begin_generation(self)
        self.generation_events = []
        self.last_history_entry = None
        self.is_generating = True
        self.generation_request_var.set(request)
        self.generation_context_var.set(context_display(interaction_context))
        self.update_generation_busy_state()
        self.render_generation_progress()
        self.notebook.select(1)
        self.status_var.set("対話を生成しています")
        threading.Thread(
            target=self.create_dialogue_worker,
            args=(request, self.participant_var.get(), self.scene_id_var.get(), self.scene_label_var.get(), copy.deepcopy(self.plot), self.store, interaction_context, self.analysis_enabled_var.get()),
            kwargs={"generate_audio": not (self.skip_tts_var.get() if getattr(self, "skip_tts_var", None) is not None else False),
                    "replace_initial_request": replace_initial_request, "session": session},
            daemon=True,
        ).start()

    def open_script_batch(self):
        if self.is_generating or (self.run_tab is not None and self.run_tab.run_state in ("running", "preparing")):
            self.status_var.set("生成・実演が終わってから台本を生成してください")
            return
        if self.script_batch_dialog is not None and not self.script_batch_dialog.closed:
            self.script_batch_dialog.lift()
            return
        try:
            source = transfer_source(self.plot, self.store.load_history())
            requirements = "\n\n".join(item["request"] for item in source["requests"])
            if not requirements:
                requirements = self.request_text.get("1.0", "end").strip()
            dialog = ScriptBatchDialog(self, requirements, self.context_panel.get_context(), source,
                                       self.analysis_enabled_var.get(), self.start_script_batch_job)
            self.script_batch_dialog = dialog
        except Exception as exc:
            messagebox.showerror("台本生成", str(exc))

    def start_script_batch_job(self, token, action, payload, cancel):
        threading.Thread(target=self.script_batch_worker, args=(token, action, payload, cancel), daemon=True).start()

    def script_batch_worker(self, token, action, payload, cancel):
        def emit(event):
            self.generation_queue.put({"type": "script_batch", "token": token, "event": event})
            self.wake_generation_queue()

        try:
            if action == "summary":
                result = summarize_requirements(self.pipeline, payload["source"], payload["context"])
                emit({"type": "summary", "result": result})
                return
            generator = ScriptBatchGenerator(self.pipeline)
            batch = generator.new_batch(**payload) if action == "generate" else copy.deepcopy(payload["batch"])
            emit({"type": "output", "path": str(os.path.join(batch["output_dir"], "会話台本.txt"))})
            self.pipeline.print_llm_log("台本専用出力", batch["output_dir"])
            result = generator.run_batch(batch, emit, cancel)
            emit({"type": "done", "batch": result})
        except Exception as exc:
            traceback.print_exc()
            emit({"type": "error", "message": str(exc)})

    def open_other_dialogue(self):
        if self.is_generating or (self.run_tab is not None and self.run_tab.run_state in ("running", "preparing")):
            self.status_var.set("生成・実演が終わってから他の対話を生成してください")
            return
        if self.other_dialogue_dialog is not None and not self.other_dialogue_dialog.closed:
            self.other_dialogue_dialog.lift()
            return
        if not self.plot.get("turns"):
            messagebox.showinfo("他の対話を生成", "先に対話を作成してください")
            return
        try:
            store = self.current_store()
            project = self.plot["project"]
            source_store = DialogueProjectStore(project["participant_id"], project["scene_id"], self.store.project_id, method=getattr(self.store, "method", None))
            if store.plot_path != source_store.plot_path or store.project_id != self.store.project_id:
                raise ValueError("表示中の対話と保存先が異なります。保存設定を戻すか、対象の対話を読み込んでください")
            source_plot = copy.deepcopy(self.plot)
            self.apply_current_tts_settings()
            source_plot["runtime_defaults"]["tts"] = copy.deepcopy(self.plot["runtime_defaults"]["tts"])
            source = transfer_source(source_plot, store.load_history())
            context = self.context_panel.get_context()
            brief_defaults = initial_brief(source_plot, context)
        except Exception as exc:
            messagebox.showerror("要望の読み込みエラー", str(exc))
            return

        def generate(edited, analysis_enabled, draft, model, brief):
            return self.start_other_dialogue(source_plot, source, store, context, edited, analysis_enabled, draft, model, brief)

        def retry(dialog):
            dialog.set_busy()
            threading.Thread(target=self.summarize_requirements_worker, args=(dialog.token, source, context), daemon=True).start()

        dialog = RequirementsTransferDialog(self, project["scene_label"], self.analysis_enabled_var.get(), generate, retry,
                                            brief=brief_defaults, method_label=METHOD_LABELS.get(getattr(store, "method", None)))
        self.other_dialogue_dialog = dialog
        retry(dialog)

    def summarize_requirements_worker(self, token, source, context):
        try:
            result = summarize_requirements(self.pipeline, source, context)
            self.generation_queue.put({"type": "requirements_summary", "token": token, "result": result})
        except Exception as exc:
            traceback.print_exc()
            self.generation_queue.put({"type": "requirements_summary", "token": token, "error": str(exc)})
        self.wake_generation_queue()

    def start_other_dialogue(self, source_plot, source, store, context, edited, analysis_enabled, draft, model, brief=None):
        if self.is_generating or (self.run_tab is not None and self.run_tab.run_state in ("running", "preparing")):
            return False
        if getattr(self, "storage_blocked", False):
            messagebox.showerror("保存状態の確認", "会話を再読込してください", parent=self)
            return False
        edited = edited.strip()
        if not edited:
            return False
        project = source_plot["project"]
        scene_label = project["scene_label"]
        if brief is not None:
            brief = normalize_brief(brief)
            context = context_with_brief(context, brief)
            scene_label = brief["scene"] or DEFAULT_SCENE_LABEL
        self.store = store
        session = LLMDialogueEditorApp.begin_generation(self)
        self.generation_events = []
        self.last_history_entry = None
        self.is_generating = True
        self.analysis_enabled_var.set(analysis_enabled)
        self.request_text.delete("1.0", "end")
        self.request_text.insert("1.0", edited)
        self.generation_request_var.set(edited)
        self.generation_context_var.set(context_display(context))
        self.update_generation_busy_state()
        self.render_generation_progress()
        self.notebook.select(1)
        self.status_var.set("引き継ぐ要望で他の対話を生成しています")
        transfer = {"source": copy.deepcopy(source), "draft": draft, "model": model}
        if brief is not None:
            transfer["settings"] = copy.deepcopy(brief)
        threading.Thread(
            target=self.create_dialogue_worker,
            args=(edited, project["participant_id"], project["scene_id"], scene_label, source_plot, store, context, analysis_enabled, transfer),
            kwargs={"generate_audio": not (self.skip_tts_var.get() if getattr(self, "skip_tts_var", None) is not None else False), "session": session},
            daemon=True,
        ).start()
        return True

    def begin_generation(self):
        previous = {"plot": copy.deepcopy(self.plot), "store": self.store,
                    "events": copy.deepcopy(getattr(self, "generation_events", [])),
                    "last_history": copy.deepcopy(getattr(self, "last_history_entry", None)),
                    "request": self.generation_request_var.get(), "context": self.generation_context_var.get()}
        session = GenerationSession(previous)
        session.pipeline = DialoguePipeline(model=getattr(getattr(self, "pipeline", None), "model", None),
            cancellation_check=session.check,
            position_resolver=lambda question: LLMDialogueEditorApp.confirm_generation_question(self, session, question))
        self.active_generation = session
        return session

    def cancel_generation(self):
        session = getattr(self, "active_generation", None)
        if session is None or not session.cancel():
            return
        LLMDialogueEditorApp.restore_generation(self, session)
        self.notebook.select(0)
        self.status_var.set("生成をキャンセルしました。会話は変更していません。要望はそのまま残しています")

    def on_generation_destroy(self, event):
        if event.widget is self:
            session = getattr(self, "active_generation", None)
            if session is not None:
                session.cancel()

    def restore_generation(self, session):
        self.active_generation = None
        self.plot = session.previous["plot"]
        self.store = session.previous["store"]
        self.generation_events = session.previous["events"]
        self.last_history_entry = session.previous["last_history"]
        self.generation_request_var.set(session.previous["request"])
        self.generation_context_var.set(session.previous["context"])
        self.is_generating = False
        self.render_generation_progress()
        self.update_generation_busy_state()

    def adopt_generation(self, item, session):
        if not session.begin_commit():
            return
        self.update_generation_busy_state()
        self.generation_stage_var.set("保存中（キャンセル不可）")
        try:
            item["store"].commit_generation(item["plot"], item["history_entry"], session.expected_history)
        except Exception:
            session.finish(False)
            LLMDialogueEditorApp.restore_generation(self, session)
            try:
                item["store"].recover_generation()
                self.storage_blocked = item["store"].load_history() != session.expected_history
            except Exception:
                self.storage_blocked = True
            raise
        session.finish(True)
        # Storage is committed even if the following UI rendering fails.
        self.active_generation = None
        try:
            self.on_dialogue_generation_done(item["plot"], item["history_entry"], item["runtime_turns"], str(item["store"].plot_path))
        except Exception as exc:
            raise RuntimeError(f"保存は完了していますが画面表示に失敗しました。保存済み対話を再読込してください: {exc}") from exc

    def confirm_generation_question(self, session, question):
        session.check()
        reply = queue.Queue(maxsize=1)
        self.generation_queue.put({"type": "position_confirmation", "generation_id": session.id,
                                   "question": question, "reply": reply})
        self.wake_generation_queue()
        answer = session.wait_for_reply(reply)
        if answer is None:
            raise GenerationCancelled("立場変更の確認で生成を中止しました")
        return answer

    def create_dialogue_worker(self, request, participant_id, scene_id, scene_label, current_plot, store, interaction_context, analysis_enabled=REQUEST_ANALYSIS_DEFAULT, transfer=None, generate_audio=True, replace_initial_request=False, session=None):
        session = session or GenerationSession(pipeline=self.pipeline)
        pipeline = session.pipeline

        def notify(kind, **data):
            session.check()
            self.generation_queue.put({"type": kind, "generation_id": session.id, **data})
            self.wake_generation_queue()

        def progress(event):
            notify("progress", event=event)

        try:
            session.check()
            if generate_audio and needs_nikola_connection(current_plot):
                progress({"stage": "TTS接続確認", "message": "ニコラPCの音声サーバーへの接続を確認しています"})
                play_url = get_robot_tts_play_url()
                try:
                    check_nikola_connection(play_url)
                except Exception as exc:
                    session.check()
                    reply = queue.Queue(maxsize=1)
                    notify("tts_connection_confirmation", url=play_url, message=str(exc), reply=reply)
                    if session.wait_for_reply(reply) is not True:
                        notify("generation_cancelled")
                        return
                    generate_audio = False
            session.check()
            shared = None
            if getattr(store, "method", None) is not None and not current_plot.get("turns"):
                shared = session.while_generating(lambda: store.claim_initial_request(request, replace_existing=replace_initial_request))
            generation_plot = fresh_transfer_plot(current_plot, participant_id, scene_id, scene_label, interaction_context) if transfer is not None else current_plot
            if transfer is not None and "settings" in transfer:
                generation_plot["dialogue_brief"] = normalize_brief(transfer["settings"])
            session.expected_history = store.load_history()
            session.check()
            plot, history_entry = pipeline.create_dialogue(
                request_text=request,
                participant_id=participant_id,
                scene_id=scene_id,
                scene_label=scene_label,
                current_plot=generation_plot,
                progress_callback=progress,
                interaction_context=interaction_context,
                request_history=session.expected_history,
                analysis_enabled=analysis_enabled,
                generate_audio=generate_audio,
                method=getattr(store, "method", None),
                new_dialogue_context=transfer_generation_context(transfer["source"], transfer.get("settings")) if transfer is not None else None,
            )
            session.check()
            history_entry["generation_id"] = session.id
            if shared is not None:
                history_entry["initial_request"] = copy.deepcopy(shared)
                history_entry["submitted_request"] = request
            if transfer is not None:
                attach_transfer_history(history_entry, current_plot, transfer["source"], transfer["draft"], request, transfer["model"])
                if "settings" in transfer:
                    history_entry["requirements_transfer"]["settings"] = copy.deepcopy(transfer["settings"])
            # Playback configuration belongs to the UI, not to the style LLMs.
            plot["runtime_defaults"]["tts"] = copy.deepcopy(current_plot["runtime_defaults"]["tts"])
            history_entry["after_snapshot"] = copy.deepcopy(plot)
            progress({"stage": "実演準備・検証", "message": "候補の実演用データを検証しています（まだ保存していません）"})
            runtime_turns = plot_to_runtime_turns(plot)
            notify("candidate_ready", plot=plot, history_entry=history_entry, runtime_turns=runtime_turns, store=store)
        except GenerationCancelled:
            if session.state != "cancelled":
                notify("generation_cancelled")
        except Exception as exc:
            if session.state == "cancelled":
                return
            traceback.print_exc()
            notify("error", message=str(exc))

    def confirm_position_from_worker(self, question):
        reply = queue.Queue(maxsize=1)
        self.generation_queue.put({"type": "position_confirmation", "question": question, "reply": reply})
        self.wake_generation_queue()
        return reply.get()

    def queue_generation_progress(self, event):
        self.generation_queue.put({"type": "progress", "event": event})
        self.wake_generation_queue()

    def wake_generation_queue(self):
        self.generation_notification.notify()

    def handle_generation_queue_event(self, _event=None):
        pending_progress = []

        def display_progress():
            if not pending_progress:
                return
            self.generation_events.extend(pending_progress)
            for event in coalesce_progress_events(pending_progress):
                self.update_generation_progress(event)
            self.status_var.set(pending_progress[-1].get("message", "対話を生成しています"))
            pending_progress.clear()

        while True:
            try:
                item = self.generation_queue.get_nowait()
            except queue.Empty:
                break
            try:
                if "generation_id" in item:
                    session = getattr(self, "active_generation", None)
                    if session is None or session.id != item["generation_id"] or session.state != "generating":
                        if "reply" in item:
                            try:
                                item["reply"].put_nowait(None)
                            except queue.Full:
                                pass
                        continue
                if item.get("type") == "tts_connection_confirmation":
                    display_progress()
                    answer = False
                    try:
                        answer = messagebox.askyesno(
                            "TTS接続確認",
                            "ニコラPCの音声サーバーに接続できませんでした。\n"
                            f"接続先: {item['url']}\n原因: {item['message']}\n\n"
                            "今回だけTTS生成を省略して、対話を作成しますか？\n"
                            "はい: 音声なしで生成\nいいえ: 生成せず要望画面に戻る",
                            parent=self)
                    finally:
                        item["reply"].put_nowait(answer)
                elif item.get("type") == "candidate_ready":
                    display_progress()
                    LLMDialogueEditorApp.adopt_generation(self, item, session)
                elif item.get("type") == "generation_cancelled":
                    display_progress()
                    if getattr(self, "active_generation", None) is not None:
                        LLMDialogueEditorApp.cancel_generation(self)
                        continue
                    self.is_generating = False
                    self.update_generation_busy_state()
                    self.generation_stage_var.set("接続確認後に生成を中止しました（LLMは呼び出していません）")
                    self.status_var.set("対話生成を中止しました。要望はそのまま残しています")
                    self.notebook.select(0)
                elif item.get("type") == "position_confirmation":
                    display_progress()
                    question = item["question"]
                    choice = None
                    try:
                        label = ("人間らしい要素の好み" if question["axis"] == "human_likeness" else
                                 "自由推論による全体方針" if question["axis"] == "free_profile" else "望む関係性")
                        answer = messagebox.askyesnocancel(
                            "立場変更の確認",
                            f"{label}: {question['previous']} → {question['candidate']['value']}\n"
                            f"根拠: {question['candidate']['reason']}\n\n"
                            + ("はい: 方針を変更し、自由推論の調整指示で全体調整する\n" if question["axis"] == "free_profile" else
                               "はい: 立場を変更し、定型ルールで全体調整する（未確定項目を除く）\n") +
                            "いいえ: 立場を維持し、今回の個別要望だけ変更する\n"
                            "キャンセル: 今回の生成を中止する", parent=self)
                        choice = "change_position" if answer is True else "individual_only" if answer is False else None
                    finally:
                        item["reply"].put_nowait(choice)
                    if choice is None and getattr(self, "active_generation", None) is not None:
                        LLMDialogueEditorApp.cancel_generation(self)
                elif item.get("type") == "script_batch":
                    dialog = getattr(self, "script_batch_dialog", None)
                    if dialog is not None and not dialog.closed and dialog.token == item["token"]:
                        dialog.handle_event(item["event"])
                elif item.get("type") == "requirements_summary":
                    dialog = getattr(self, "other_dialogue_dialog", None)
                    if dialog is not None and not dialog.closed and dialog.token == item["token"]:
                        if "error" in item:
                            dialog.show_error(item["error"])
                        else:
                            dialog.show_result(item["result"])
                elif item.get("type") == "progress":
                    pending_progress.append(item.get("event") or {})
                elif item.get("type") == "done":
                    display_progress()
                    self.on_dialogue_generation_done(item["plot"], item["history_entry"], item["runtime_turns"], item["plot_path"])
                    if item.get("completion_message"):
                        self.generation_stage_var.set(item["completion_message"])
                elif item.get("type") == "error":
                    display_progress()
                    self.on_generation_error(item.get("message", "不明なエラー"))
            except Exception as exc:
                pending_progress.clear()
                traceback.print_exc()
                self.on_generation_error(f"UI反映に失敗しました: {exc}")
        try:
            display_progress()
        except Exception as exc:
            traceback.print_exc()
            self.on_generation_error(f"UI反映に失敗しました: {exc}")

    def on_generation_error(self, message):
        session = getattr(self, "active_generation", None)
        if session is not None and session.cancel():
            LLMDialogueEditorApp.restore_generation(self, session)
        self.is_generating = False
        self.update_generation_busy_state()
        self.generation_busy_label.configure(text="エラー")
        self.generation_stage_var.set(f"エラー: {message}")
        self.status_var.set(f"対話生成エラー: {message}")
        messagebox.showerror("対話生成エラー", message)

    def on_dialogue_generation_done(self, plot, history_entry, runtime_turns, plot_path):
        self.pipeline.print_llm_log("UI", "完了通知受信・タイムライン描画開始")
        self.plot = plot
        if "settings" in (history_entry.get("requirements_transfer") or {}):
            self.context_panel.set_context(plot.get("interaction_context"))
            self.scene_label_var.set(plot["project"]["scene_label"])
        self.render_plot_summary(before=history_entry.get("before_snapshot"))
        self.pipeline.print_llm_log("UI", "タイムライン描画完了・実演概要描画開始")
        if self.run_tab is not None:
            self.run_tab.show_overview(runtime_turns, label="LLM生成対話")
        self.last_history_entry = history_entry
        if history_entry.get("operation") not in ("audio_prepare", "repair"):
            # Do not erase a new draft typed while generation was running.
            if self.request_text.get("1.0", "end").strip() == history_entry.get("user_request", "").strip():
                self.request_text.delete("1.0", "end")
        self.refresh_request_history()
        self.is_generating = False
        self.update_generation_busy_state()
        self.generation_stage_var.set("全要素の生成・保存・UI反映が完了しました")
        self.status_var.set(f"対話を保存しました: {plot_path}")
        self.show_run_tab()
        self.pipeline.print_llm_log("UI", "完了後のUI反映完了")

    def load_current_plot(self):
        if self.is_generating:
            self.status_var.set("生成をキャンセルするか、保存完了後に読み込んでください")
            return
        store = self.current_store()
        try:
            loaded = store.load_plot()
            store.load_history()
        except DialogueStorageError as exc:
            self.storage_blocked = True
            messagebox.showerror("読み込みエラー", str(exc))
            self.status_var.set(f"読み込みエラー: {exc}")
            return
        if loaded is None:
            self.storage_blocked = False
            messagebox.showinfo("読み込み", "保存済みの対話がありません")
            return
        previous_store = self.store
        self.store = store
        repaired = self.repair_legacy_data(loaded, save=True)
        if repaired is None:
            self.store = previous_store
            return
        self.plot = repaired
        self.storage_blocked = False
        self.request_text.delete("1.0", "end")
        self.refresh_request_history()
        self.context_panel.set_context(repaired.get("interaction_context"))
        self.scene_label_var.set(repaired["project"]["scene_label"])
        self.restore_tts_selection()
        self.render_plot_summary()
        if self.run_tab is not None:
            self.run_tab.show_overview(self.current_runtime_turns(), label="保存済み対話")
        self.status_var.set(f"読み込みました: {self.store.plot_path}")

    def undo_dialogue(self):
        if self.is_generating or (self.run_tab is not None and self.run_tab.run_state in ("running", "preparing")):
            self.status_var.set("生成・実演が終わってから履歴へ戻してください")
            return
        try:
            if self.current_store().plot_path != self.store.plot_path:
                messagebox.showinfo("履歴から戻す", "先に選択したシーンの保存済み対話を読み込んでください")
                return
            history = self.store.load_history()
            targets = history_restore_targets(history)
            if not targets:
                messagebox.showinfo("履歴から戻す", "戻れる対話の履歴がありません")
                return
        except Exception as exc:
            messagebox.showerror("履歴読み込みエラー", str(exc))
            return
        HistorySelectionDialog(self, targets, self.restore_history_target)

    def restore_history_target(self, target):
        if self.is_generating or (self.run_tab is not None and self.run_tab.run_state in ("running", "preparing")):
            self.status_var.set("生成・実演が終わってから履歴へ戻してください")
            return False
        try:
            saved = target["snapshot"]
            restored = self.repair_legacy_data(saved, save=False)
            if restored is None:
                return False
            runtime_turns = plot_to_runtime_turns(restored)
            restore_entry = make_restore_entry(target, self.plot, restored)
            restore_entry["repair_changes"] = copy.deepcopy(self.last_data_repair_changes)
            self.store.save_plot(restored)
            self.store.append_history(restore_entry)
        except Exception as exc:
            traceback.print_exc()
            messagebox.showerror("復元エラー", str(exc))
            self.status_var.set(f"対話を戻せませんでした: {exc}")
            return False
        self.plot = restored
        self.context_panel.set_context(restored.get("interaction_context"))
        self.scene_label_var.set(restored["project"]["scene_label"])
        self.restore_tts_selection()
        self.render_plot_summary()
        if self.run_tab is not None:
            self.run_tab.cleanup_generated_wavs()
            self.run_tab.show_overview(runtime_turns, label="履歴から復元した対話")
        self.last_history_entry = None
        progress_record = target.get("progress_record")
        self.generation_events = restored_progress_events(progress_record, GENERATION_STEPS)
        self.render_generation_progress()
        self.generation_request_var.set((progress_record or {}).get("user_request") or target["request"])
        self.request_text.delete("1.0", "end")
        self.refresh_request_history()
        self.generation_context_var.set(context_display(restored.get("interaction_context")))
        self.update_generation_busy_state()
        self.generation_stage_var.set("選択した履歴の対話に戻しました")
        self.status_var.set(f"選択した対話に戻して保存しました: {target['label']}")
        self.notebook.select(2)
        return True

    def repair_legacy_data(self, plot, save=False):
        self.last_data_repair_changes = []
        project = plot.get("project", {}) if isinstance(plot, dict) else {}

        def validate(candidate):
            candidate = self.pipeline.normalize_plot(
                candidate, project.get("participant_id", self.store.participant_id),
                project.get("scene_id", self.store.scene_id), project.get("scene_label", DEFAULT_SCENE_LABEL),
            )
            plot_to_runtime_turns(candidate)
            return candidate

        try:
            issue = find_repair_issue(plot, validate)
            if issue is None:
                return validate(copy.deepcopy(plot))
            dialog = DataRepairDialog(self, plot, validate)
            self.wait_window(dialog)
            if dialog.result is None:
                return None
            self.last_data_repair_changes = dialog.changes
            if save:
                self.store.append_history(make_repair_entry(plot, dialog.result, dialog.changes))
                self.store.save_plot(dialog.result)
            return dialog.result
        except Exception as exc:
            messagebox.showerror("データ修正エラー", str(exc), parent=self)
            return None

    def request_audio_preparation(self, message):
        if messagebox.askyesno("音声の準備", message + "\n\n言葉・声質を維持して音声を準備し、必要に応じてタイミング担当LLMで時間配置を調整しますか？", parent=self):
            self.prepare_existing_audio()

    def prepare_existing_audio(self):
        if self.is_generating or (self.run_tab is not None and self.run_tab.run_state in ("running", "preparing")):
            self.status_var.set("生成・実演が終わってから音声を準備してください")
            return
        repaired = self.repair_legacy_data(self.plot, save=True)
        if repaired is None:
            return
        self.plot = repaired
        self.apply_current_tts_settings()
        self.is_generating = True
        self.last_history_entry = None
        self.generation_events = []
        self.generation_request_var.set("保存済み対話の音声を準備")
        self.update_generation_busy_state()
        self.render_generation_progress()
        self.notebook.select(1)
        threading.Thread(target=self.prepare_existing_audio_worker, args=(copy.deepcopy(self.plot), self.store), daemon=True).start()

    def prepare_existing_audio_worker(self, before, store):
        try:
            plot, timing_result = self.pipeline.prepare_audio_and_retime(before, self.queue_generation_progress)
            runtime_turns = plot_to_runtime_turns(plot)
            entry = make_repair_entry(before, plot, timing_result["changes"])
            entry.update(operation="audio_prepare", summary="保存済みの音声準備・実測長に合わせた時間配置調整",
                         audio_retiming=timing_result)
            store.append_history(entry)
            store.save_plot(plot)
            self.generation_queue.put({"type": "done", "plot": plot, "history_entry": entry,
                                       "runtime_turns": runtime_turns, "plot_path": str(store.plot_path),
                                       "completion_message": "音声準備と必要な時間配置調整が完了しました"})
            self.wake_generation_queue()
        except Exception as exc:
            traceback.print_exc()
            self.generation_queue.put({"type": "error", "message": str(exc)})
            self.wake_generation_queue()

    def reset_plot(self):
        if self.is_generating:
            self.status_var.set("生成をキャンセルするか、保存完了後に初期化してください")
            return
        self.plot = create_initial_plot(
            self.participant_var.get(),
            scene_id=self.scene_id_var.get(),
            scene_label=self.scene_label_var.get(),
        )
        self.store = self.current_store()
        if getattr(self.store, "method", None) is not None:
            self.plot["project"]["method"] = self.store.method
        self.apply_current_tts_settings()
        self.context_panel.set_context(None)
        self.plot["interaction_context"] = self.context_panel.get_context()
        self.store.save_plot(self.plot)
        self.request_text.delete("1.0", "end")
        self.refresh_request_history()
        self.render_plot_summary()
        if self.run_tab is not None:
            self.run_tab.show_overview(self.current_runtime_turns(), label="初期対話")
        self.status_var.set("初期対話に戻しました")

    def current_runtime_turns(self):
        if getattr(self, "storage_blocked", False):
            return []
        self.apply_current_tts_settings()
        return plot_to_runtime_turns(self.plot)

    def current_audio_plot(self):
        if getattr(self, "storage_blocked", False):
            raise ValueError("保存状態を確認するため、会話を再読込してください")
        self.apply_current_tts_settings()
        return copy.deepcopy(self.plot)

    def show_run_tab(self):
        if self.is_generating:
            self.status_var.set("生成をキャンセルするか、保存完了後に実演してください")
            return
        if getattr(self, "storage_blocked", False):
            messagebox.showerror("保存状態の確認", "会話を再読込してから実演してください", parent=self)
            return
        if self.run_tab is not None:
            self.run_tab.show_overview(self.current_runtime_turns(), label="LLM生成対話")
        self.notebook.select(3)

    def build_runtime_controls(self, footer):
        runtime_row = ui.frame(footer, bg="main_card")
        runtime_row.pack(fill="x")

        playback_frame = ui.frame(runtime_row, bg="main_card")
        playback_frame.pack(side="right", padx=(ui.SPACING["gap"], 0))
        ui.label(playback_frame, text="音声", font="small", bg="main_card", fg="sub_text").pack(side="left")
        ui.radio(playback_frame, text="ノートPC", variable=self.tts_playback_var, value="local", command=self.on_tts_playback_changed, bg="main_card").pack(side="left")
        ui.radio(playback_frame, text="ニコラ", variable=self.tts_playback_var, value="robot", command=self.on_tts_playback_changed, bg="main_card").pack(side="left")

        engine_frame = ui.frame(runtime_row, bg="main_card")
        engine_frame.pack(side="right", padx=(ui.SPACING["gap"], 0))
        ui.label(engine_frame, text="TTS", font="small", bg="main_card", fg="sub_text").pack(side="left")
        ui.radio(engine_frame, text="AITalk", variable=self.tts_engine_var, value="aitalk", command=self.on_tts_engine_changed, bg="main_card").pack(side="left")
        ui.radio(engine_frame, text="ChatGPT", variable=self.tts_engine_var, value="openai", command=self.on_tts_engine_changed, bg="main_card").pack(side="left")

        mic_frame = ui.frame(runtime_row, bg="main_card")
        mic_frame.pack(side="right", padx=(ui.SPACING["gap"], 0))
        ui.label(mic_frame, text="検出", font="small", bg="main_card", fg="sub_text").pack(side="left")
        ui.radio(mic_frame, text="Macマイク", variable=self.mic_activity_var, value="mic", command=self.on_mic_activity_changed, bg="main_card").pack(side="left")
        ui.radio(mic_frame, text="ロボットact", variable=self.mic_activity_var, value="robot_act", command=self.on_mic_activity_changed, bg="main_card").pack(side="left")

        speaker_row = ui.frame(footer, bg="main_card")
        speaker_row.pack(fill="x", pady=(ui.SPACING["small_gap"], 0))
        ui.label(speaker_row, text="AITalk話者", font="small", bg="main_card").pack(side="left")
        self.speaker_combo = ttk.Combobox(speaker_row, textvariable=self.speaker_var, values=AITALK_SPEAKERS, width=29)
        self.speaker_combo.pack(side="left", padx=ui.SPACING["small_gap"])
        self.speaker_combo.bind("<<ComboboxSelected>>", self.on_speaker_changed)
        self.speaker_combo.bind("<Return>", self.on_speaker_changed)
        self.speaker_combo.bind("<FocusOut>", self.on_speaker_changed)
        ui.variable_label(speaker_row, self.speaker_description_var, font="small", bg="main_card").pack(side="left")
        openai_row = ui.frame(footer, bg="main_card")
        openai_row.pack(fill="x", pady=(ui.SPACING["small_gap"], 0))
        ui.label(openai_row, text="ChatGPT話者", font="small", bg="main_card").pack(side="left")
        self.openai_voice_entry = ttk.Combobox(
            openai_row, textvariable=self.openai_voice_var, values=openai_voice_choices(), width=18, state="readonly"
        )
        self.openai_voice_entry.pack(side="left", padx=ui.SPACING["small_gap"])
        self.openai_voice_entry.bind("<<ComboboxSelected>>", self.on_speaker_changed)
        self.update_speaker_controls()

    def apply_current_tts_settings(self):
        apply_tts_settings(self.plot, self.tts_engine_var.get(), self.speaker_var.get().strip(), self.openai_voice_var.get().strip())
        self.plot["runtime_defaults"]["tts"]["playback_target"] = self.tts_playback_var.get()

    def restore_tts_selection(self):
        settings = self.plot.get("runtime_defaults", {}).get("tts", {})
        self.speaker_var.set(settings.get("speaker", AITALK_SPEAKERS[0]))
        self.openai_voice_var.set(settings.get("openai_voice", os.environ.get("OPENAI_TTS_VOICE", DEFAULT_OPENAI_TTS_VOICE)))
        self.tts_engine_var.set(set_tts_engine(settings.get("engine", "aitalk")))
        self.speaker_description_var.set(speaker_description(self.speaker_var.get()))
        self.update_speaker_controls()
        if self.run_tab is not None:
            self.run_tab.set_tts_engine(self.tts_engine_var.get())

    def update_speaker_controls(self):
        is_openai = self.tts_engine_var.get() == "openai"
        self.speaker_combo.configure(state="disabled" if is_openai else "normal")
        self.openai_voice_entry.configure(state="readonly" if is_openai else "disabled")

    def on_speaker_changed(self, _event=None):
        self.speaker_description_var.set(speaker_description(self.speaker_var.get().strip()))
        self.save_tts_selection()

    def save_tts_selection(self):
        if self.is_generating or (self.run_tab is not None and self.run_tab.run_state in ("running", "preparing")):
            self.restore_tts_selection()
            self.status_var.set("生成・実演が終わってから話者・音声生成先を変更してください")
            return False
        if self.tts_engine_var.get() == "openai" and self.openai_voice_var.get() not in openai_voice_choices():
            messagebox.showerror("話者の選択", "選択中の音声生成モデルに対応するChatGPT話者を一覧から選んでください")
            return False
        self.apply_current_tts_settings()
        if not self.is_generating:
            try:
                self.store.save_plot(self.plot)
            except Exception as exc:
                messagebox.showerror("保存エラー", str(exc))
                return False
        if self.run_tab is not None and self.run_tab.run_state not in ("running", "preparing"):
            self.run_tab.set_turns_override(self.current_runtime_turns(), label="LLM生成対話")
            self.run_tab.prepared_dialogue = None
        self.status_var.set("話者・音声生成先を変更しました。「対話を作成」で音声と動作を再生成してください")
        return True

    def on_tts_playback_changed(self):
        if self.is_generating or (self.run_tab is not None and self.run_tab.run_state in ("running", "preparing")):
            self.tts_playback_var.set(self.plot.get("runtime_defaults", {}).get("tts", {}).get("playback_target", get_tts_playback_target()))
            self.status_var.set("生成・実演が終わってから音声再生先を変更してください")
            return
        target = set_tts_playback_target(self.tts_playback_var.get())
        if target == "robot":
            apply_robot_tts_environment("real")
            apply_robot_command_environment("real")
            if self.run_tab is not None:
                self.run_tab.reset_robot_client()
        self.tts_playback_var.set(target)
        if self.run_tab is not None:
            self.run_tab.set_tts_playback_target(target)
        label = "ニコラ" if target == "robot" else "ノートPC"
        url_note = ""
        if target == "robot":
            tcp = get_robot_tcp_config()
            url_note = f" / {get_robot_tts_play_url()} / cmd {tcp['host']}:{tcp['port']}"
        self.status_var.set(f"音声再生先を{label}にしました{url_note}")

    def on_tts_engine_changed(self):
        engine = set_tts_engine(self.tts_engine_var.get())
        self.tts_engine_var.set(engine)
        if not self.save_tts_selection():
            return
        if self.run_tab is not None:
            self.run_tab.set_tts_engine(engine)
        self.update_speaker_controls()
        label = "ChatGPT (OpenAI TTS)" if engine == "openai" else "AITalk"
        self.status_var.set(f"TTSを{label}にしました")

    def on_mic_activity_changed(self):
        mode = set_mic_activity_mode(self.mic_activity_var.get())
        self.mic_activity_var.set(mode)
        if self.run_tab is not None:
            self.run_tab.refresh_mic_activity_mode()
        label = "Macマイク" if mode == "mic" else "ロボットact"
        self.status_var.set(f"発話検出を{label}にしました")

    def get_mic_silence_hold_sec(self):
        try:
            return float(self.mic_silence_hold_var.get())
        except (tk.TclError, ValueError):
            return float(MIC_SILENCE_HOLD_SEC_DEFAULT)

    def get_tts_engine(self):
        return self.tts_engine_var.get()


def main():
    prepare_data_directory()
    app = LLMDialogueEditorApp()
    app.mainloop()
