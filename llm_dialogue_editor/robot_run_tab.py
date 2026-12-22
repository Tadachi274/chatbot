import threading
import time
import copy
from tkinter import messagebox

from ..conversation_tool.tabs.robot_run_tab import RobotRunTab
from ..conversation_tool import ui_style as ui
from ..conversation_tool.config import face_axis_commands
from ..conversation_tool.config import FACE_AXIS_VELOCITY
from .config import GAZE_PRIORITY, NOD_BLINK_COMMAND, POST_ROBOT_SPEECH_LISTENING_DELAY_SEC
from .config import HEAD_HOLD_AXES, HEAD_HOLD_DURATION_SEC, HEAD_HOLD_PRIORITY, HEAD_HOLD_POLL_SEC
from .head_tracking import HeadHoldSchedule
from .listening_nod import ListeningNodSession
from .face_adjustment import resolve_face_adjustment
from .nod_motion import nod_parameters
from .audio_assets import prepared_runtime_turns, AudioPreparationRequired
from .multi_sentence_mic_panel import MultiSentenceMicPanel
from .speech_endpoint import planned_sentence_count


class DialogueRobotRunTab(RobotRunTab):
    def mic_panel_class(self):
        return MultiSentenceMicPanel

    def advance_robot_run(self):
        turns = self.prepared_dialogue or []
        if self.run_state == "running" and self.run_index < len(turns):
            turn = turns[self.run_index]
            session = self.listening_nods
            if session is not None and not session.ready.is_set():
                self.render_lyrics_view()
                self.status_var.set("音声認識を準備中です。準備ができ次第、実演を進めます")
                self.wait_for_speech_detection(session, self.run_index)
                return
            if turn.get("role") == "customer" and self.mic_panel is not None:
                self.mic_panel.expected_sentence_count = max(1, planned_sentence_count(turn.get("text", "")))
                self.mic_panel.listening_nods = self.listening_nods
                self.mic_panel.listening_nod_turn = self.run_index
                if self.listening_nods is not None:
                    self.listening_nods.open_turn(self.run_index)
        return super().advance_robot_run()

    def wait_for_speech_detection(self, session, index):
        if (self.listening_nods is not session or self.run_state != "running"
                or self.run_index != index or self.customer_end_pending == index):
            return
        if session.ready.is_set():
            self.advance_robot_run()
            return
        if session.finished.is_set():
            if self.prepared_dialogue[index].get("role") == "customer":
                self.status_var.set("音声認識を開始できませんでした。「自分発話完了」で進めます")
            else:
                self.stop_robot_run()
                self.status_var.set("音声認識を開始できませんでした。準備を確認して、再度「実演開始」を押してください")
            return
        self.after(100, self.wait_for_speech_detection, session, index)

    def post_robot_speech_listening_delay_sec(self):
        return POST_ROBOT_SPEECH_LISTENING_DELAY_SEC

    def lyric_text_font(self, turn, is_current):
        if turn.get("role") == "customer":
            return "performance_customer_current" if is_current else "performance_customer"
        return super().lyric_text_font(turn, is_current)

    def __init__(self, *args, get_plot=None, on_audio_required=None, on_experience_start=None, on_survey=None, **kwargs):
        self.on_survey = on_survey
        self.get_plot = get_plot
        self.on_audio_required = on_audio_required
        self.on_experience_start = on_experience_start
        self.prepared_plot_snapshot = None
        self.sent_emotion_state = None
        self.sent_smile_state = None
        self.current_face = None
        self.current_face_axes = None
        self.face_state_revision = 0
        self.head_motion_generation = 0
        self.head_hold_schedule = HeadHoldSchedule()
        self.head_hold_stop = threading.Event()
        self.listening_nods = None
        self.customer_end_pending = None
        self.acknowledgment_until = 0.0
        super().__init__(*args, **kwargs)
        self.bind("<Destroy>", self.on_listening_nod_destroy, add="+")

    def build_run_header(self, parent):
        header = ui.frame(parent, bg="main_card")
        header.pack(fill="x")
        if self.on_survey is not None:
            ui.sub_button(header, text="体験アンケート", command=self.on_survey).pack(side="right", anchor="n")
        ui.label(header, text="ロボットで試す", font="page_title", bg="main_card").pack(side="left", anchor="n")

    def end_listening_nods(self):
        session, self.listening_nods = self.listening_nods, None
        if session is not None:
            session.stop()

    def on_listening_nod_destroy(self, event):
        if event.widget is self:
            self.end_listening_nods()

    def stop_robot_run(self):
        self.end_listening_nods()
        super().stop_robot_run()

    def finish_robot_run(self):
        self.end_listening_nods()
        super().finish_robot_run()

    def handle_run_queue_event(self, event=None):
        super().handle_run_queue_event(event)
        if self.run_state == "stopped":
            self.end_listening_nods()

    def on_run_customer_speech_end(self, at):
        turns = self.prepared_dialogue or []
        if (self.run_state != "running" or self.run_index >= len(turns)
                or turns[self.run_index].get("role") != "customer"
                or self.customer_end_pending == self.run_index):
            return
        self.customer_end_pending = self.run_index
        if self.listening_nods is not None:
            self.listening_nods.close_turn(self.run_index)
        super().on_run_customer_speech_end(at)

    def apply_customer_end_behavior(self, active):
        turns = self.prepared_dialogue or []
        index = self.run_index
        client = self.robot_client
        if client is None or index + 1 >= len(turns):
            return
        event = turns[index + 1].get("acknowledgment_nod")
        if event is None:
            return
        params = nod_parameters({"strength": event["nod_strength"]})

        def admit():
            now = time.monotonic()
            if (not active() or self.prepared_dialogue is not turns or self.nod_in_progress(now)
                    or self.head_hold_schedule.suspended(now)):
                return False
            duration = params["duration"] * params["times"] / 1000
            self.acknowledgment_until = now + duration + 0.05
            self.head_hold_schedule.suspend(now, duration + 0.05)
            return True

        client.try_send_nod(**params, admit=admit)

    def nod_in_progress(self, now):
        session = getattr(self, "listening_nods", None)
        return now < max(
            session.motion_until if session is not None else 0,
            getattr(self, "acknowledgment_until", 0),
        )

    def send_listening_nod(self, session, turn, captured_at, params):
        client = self.robot_client
        if client is None:
            return False

        def admit():
            now = time.monotonic()
            schedule = self.head_hold_schedule
            if (self.listening_nods is not session or self.run_state != "running"
                    or self.run_index != turn or schedule.suspended(now)):
                return False
            duration = params["duration"] * params["times"] / 1000 + 0.05
            if not session.reserve_nod(turn, captured_at, now, duration):
                return False
            schedule.suspend(now, duration)
            return True

        return client.try_send_nod(**params, admit=admit)

    def reset_robot_client(self):
        self.head_hold_stop.set()
        self.sent_emotion_state = None
        self.sent_smile_state = None
        self.current_face = None
        self.current_face_axes = None
        self.face_state_revision += 1
        self.head_motion_generation += 1
        return super().reset_robot_client()

    def start_default_face_keepalive(self):
        self.head_hold_stop.set()
        self.head_hold_stop = threading.Event()
        self.head_hold_schedule = HeadHoldSchedule()
        super().start_default_face_keepalive()
        threading.Thread(target=self.head_hold_worker, args=(self.head_hold_stop, self.head_hold_schedule), daemon=True).start()

    def stop_default_face_keepalive(self):
        self.head_hold_stop.set()
        return super().stop_default_face_keepalive()

    def current_head_tracking_mode(self):
        turns = self.prepared_dialogue or []
        if self.run_state != "running" or not 0 <= self.run_index < len(turns):
            return "auto"
        return turns[self.run_index].get("head_tracking", "auto")

    def head_hold_worker(self, stop, schedule):
        last_hold_until = None
        while not stop.is_set() and self.run_state == "running":
            try:
                now = time.monotonic()
                if self.current_head_tracking_mode() == "fixed":
                    if ((self.current_face or {}).get("face_return") != "intermediate"
                            and schedule.claim(now) and self.send_head_hold(stop, schedule)):
                        last_hold_until = time.monotonic() + HEAD_HOLD_DURATION_SEC
                elif last_hold_until is not None and now >= last_hold_until and not schedule.suspended(now):
                    # Expiring axis commands may have cleared the underlying emotion.
                    last_hold_until = None
                    if self.current_face is not None:
                        face = copy.deepcopy(self.current_face)
                        face.pop("smile_overlay", None)
                        self.sent_emotion_state = None
                        self.send_face_data(face, round(HEAD_HOLD_DURATION_SEC * 1000), label="首固定解除後の表情維持")
            except Exception as exc:
                self.run_queue.put({"type": "error", "message": f"首固定送信エラー: {exc}"})
                self.wake_run_queue()
                return
            if stop.wait(HEAD_HOLD_POLL_SEC):
                return

    def send_head_hold(self, stop, schedule):
        if stop.is_set():
            return
        revision = self.face_state_revision
        current_axes = self.current_face_axes
        if current_axes is None:
            raise ValueError("首固定で維持する表情が未指定です。基本表情または先行する表情を設定してください")
        axes = {axis: value for axis, value in current_axes.items() if axis != "32"}
        axes.update(HEAD_HOLD_AXES)
        client = self.ensure_robot_client()
        for axis, value in axes.items():
            if (stop.is_set() or self.current_head_tracking_mode() != "fixed"
                    or self.face_state_revision != revision or schedule.suspended(time.monotonic())):
                return
            client.send_face_axis(axis=axis, value=value, velocity=FACE_AXIS_VELOCITY,
                                  priority=HEAD_HOLD_PRIORITY, keeptime=round(HEAD_HOLD_DURATION_SEC * 1000))
        print("[HEAD] 自動追従停止: 既定姿勢を維持", flush=True)
        return True

    def reset_face_to_neutral(self):
        try:
            self.send_face_data(
                {"label": "ニュートラル", "command": {"type": "emotion", "emotion": "neutral", "level": 1, "priority": 5}, "smile_overlay": {"enabled": False}},
                3000,
            )
        except Exception as exc:
            self.status_var.set(f"ニュートラル送信エラー: {exc}")

    def prepare_robot_run(self, start_after=False):
        if getattr(self, "listening_nods", None) is not None:
            self.end_listening_nods()
        try:
            if self.get_plot is None:
                raise ValueError("実演する会話が設定されていません")
            plot = self.get_plot()
            client = self.ensure_tts_client()
            client.set_playback_target(plot["runtime_defaults"]["tts"].get("playback_target", "robot"))
            self.prepared_dialogue = prepared_runtime_turns(plot, client)
            self.prepared_plot_snapshot = copy.deepcopy(plot)
            self.run_index = 0
            self.run_state = "ready"
            self.status_var.set("生成済み音声で実演できます")
            self.build_main_view()
            self.render_lyrics_view()
            if start_after:
                self.start_prepared_robot_run()
        except AudioPreparationRequired as exc:
            self.run_state = "idle"
            self.prepared_dialogue = None
            if self.on_audio_required is not None:
                self.on_audio_required(str(exc))
            else:
                messagebox.showerror("音声の準備", str(exc))
        except Exception as exc:
            self.run_state = "idle"
            self.prepared_dialogue = None
            self.status_var.set(f"実演準備エラー: {exc}")
            messagebox.showerror("実演準備エラー", str(exc))

    def start_prepared_robot_run(self):
        if self.prepared_dialogue is None:
            return
        if self.on_experience_start is not None:
            try:
                self.on_experience_start(copy.deepcopy(self.prepared_plot_snapshot))
            except Exception as exc:
                messagebox.showerror("体験記録エラー", str(exc))
                return
        self.end_listening_nods()
        self.customer_end_pending = None
        self.acknowledgment_until = 0.0
        if (self.mic_panel is not None and self.mic_panel.activity_mode == "mic"
                and self.use_mic_detection_for_run()):
            self.listening_nods = ListeningNodSession(self.send_listening_nod)
            self.listening_nods.start()
        try:
            super().start_prepared_robot_run()
        except Exception:
            self.end_listening_nods()
            raise

    def send_face_data(self, face, keeptime, label=None):
        schedule = self.head_hold_schedule
        revision = self.face_state_revision
        schedule.begin_face_update()
        try:
            return self._send_face_data(face, keeptime, label)
        finally:
            schedule.end_face_update(self.face_state_revision != revision)

    def _send_face_data(self, face, keeptime, label=None):
        command = face.get("command", {})
        if command.get("type") == "unspecified":
            return
        client = self.ensure_robot_client()
        overlay = face.get("smile_overlay")
        if command.get("type") == "smile":
            self.send_smile_state(client, {"enabled": True, **command}, keeptime)
            return
        if isinstance(overlay, dict) and "enabled" in overlay:
            self.send_smile_state(client, overlay, keeptime)
        if command.get("type") == "emotion":
            state = (command["emotion"], int(command.get("level", 1)), int(command.get("priority", 3)))
            if state == self.sent_emotion_state:
                if (self.current_face or {}).get("face_return") != face.get("face_return"):
                    self.current_face = copy.deepcopy(face)
                    self.face_state_revision += 1
                return
            axes = resolve_face_adjustment({"emotion": state[0], "level": state[1]})["resolved_axes"]
            text = f"/emotion {state[0]} {state[1]} {state[2]} {keeptime}"
            print(f"[FACE] {face.get('label') or label or '表情'}: {text}", flush=True)
            client.send(text)
            self.sent_emotion_state = state
            self.current_face = copy.deepcopy(face)
            self.current_face_axes = axes
            self.face_state_revision += 1
            return
        axes = face_axis_commands(face, keeptime=keeptime)
        if not axes:
            return
        # Axis commands can expire; a subsequent emotion must be sent again.
        self.sent_emotion_state = None
        summary = ", ".join(f"{axis['axis']}={axis['value']}" for axis in axes)
        print(f"[FACE] {face.get('label') or label or '軸調整'}: /movemulti5 axes({summary})", flush=True)
        for axis in axes:
            client.send_face_axis(
                axis=str(axis["axis"]), value=int(axis["value"]),
                velocity=int(axis.get("velocity", 2000)), priority=int(axis.get("priority", 3)),
                keeptime=int(axis.get("keeptime", keeptime)),
            )
        self.current_face = copy.deepcopy(face)
        self.current_face_axes = {str(axis["axis"]): int(axis["value"]) for axis in axes if str(axis["axis"]) != "32"}
        self.face_state_revision += 1

    def send_smile_state(self, client, overlay, keeptime):
        state = (True, int(overlay.get("level", 3)), int(overlay.get("priority", 3))) if overlay["enabled"] else (False,)
        if state == self.sent_smile_state:
            return
        text = f"/smile start {state[1]} {state[2]} {keeptime}" if state[0] else "/smile end"
        print(f"[FACE] {text}", flush=True)
        client.send(text)
        self.sent_smile_state = state

    def apply_gaze_event(self, event):
        self.head_hold_schedule.suspend(time.monotonic(), max(0.0, float(event.get("duration", 0.8))))
        self.ensure_robot_client().send_lookaway(
            direction=self.gaze_label_to_lookaway(event.get("value", "自分の方")),
            priority=GAZE_PRIORITY,
            keeptime=max(1, round(float(event.get("duration", 0.8)) * 1000)),
        )

    def apply_nod_event(self, event):
        if DialogueRobotRunTab.nod_in_progress(self, time.monotonic()):
            return
        client = self.ensure_robot_client()
        params = nod_parameters({"strength": event["nod_strength"]})
        self.head_hold_schedule.suspend(time.monotonic(), params["duration"] * params["times"] / 1000)
        client.send_nod(**params)
        client.send(NOD_BLINK_COMMAND)

    def apply_face_event(self, event):
        # The same explicit return events are used for the timeline and playback.
        self.send_face_data(event["face"], max(1, round(event["duration"] * 1000)))

    def play_timed_events_worker(self, turn):
        started = time.monotonic()
        generation = self.default_face_keepalive_generation
        index = self.run_index

        def active():
            return (self.run_state == "running" and self.run_index == index
                    and self.default_face_keepalive_generation == generation
                    and index < len(self.prepared_dialogue or ())
                    and self.prepared_dialogue[index] is turn)

        try:
            events = sorted(turn["events"], key=lambda event: event["time"])
            first_face = next((event["time"] for event in events if event["lane"] == "face"), turn["duration"])
            if first_face > 0 and active():
                self.send_face_data(turn["default_face"], max(1, round(first_face * 1000)))
            for event in events:
                if not active():
                    return
                wait = started + event["time"] - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
                if not active():
                    return
                self.apply_timeline_event(event)
        except Exception as exc:
            if active():
                self.run_queue.put({"type": "error", "message": str(exc)})
                self.wake_run_queue()

    def apply_timeline_event(self, event):
        if (event.get("lane") in ("gaze", "head_motion")
                and DialogueRobotRunTab.nod_in_progress(self, time.monotonic())):
            return
        if event.get("lane") == "head_motion":
            self.head_hold_schedule.suspend(time.monotonic(), max(0.0, float(event["duration"])))
            if self.current_face_axes is None:
                raise ValueError("首動作で維持する表情が未指定です。基本表情または先行する表情を設定してください")
            client = self.ensure_robot_client()
            original_face = copy.deepcopy(self.current_face)
            original_axes = dict(self.current_face_axes)
            combined = {axis: value for axis, value in original_axes.items() if axis != "32"}
            combined.update({str(axis): value for axis, value in event["axes"].items()})
            duration = max(0.0, float(event["duration"]))
            for axis, value in combined.items():
                client.send(
                    f"/movemulti5 {axis} {value} {event['velocity']} "
                    f"{event['priority']} {max(1, round(duration * 1000))}"
                )
            self.current_face_axes = combined
            self.head_motion_generation += 1
            generation = self.head_motion_generation
            revision = self.face_state_revision
            run_generation = self.default_face_keepalive_generation
            print(f"[HEAD] 表情維持: {original_face.get('label', '表情')} / 首軸 {event['axes']}", flush=True)
            if original_face.get("face_return") != "intermediate":
                threading.Thread(
                    target=self.restore_face_after_head_motion,
                    args=(duration, generation, revision, run_generation, original_face, original_axes),
                    daemon=True,
                ).start()
            return
        super().apply_timeline_event(event)

    def restore_face_after_head_motion(self, duration, generation, revision, run_generation, face, axes):
        time.sleep(duration)
        if (self.run_state != "running" or self.head_motion_generation != generation
                or self.face_state_revision != revision or self.default_face_keepalive_generation != run_generation):
            return
        try:
            # movemulti5 can clear the underlying emotion even when its name is unchanged.
            self.sent_emotion_state = None
            self.current_face_axes = axes
            restored = copy.deepcopy(face)
            # Smile is independent and may have changed while the head was moving.
            restored.pop("smile_overlay", None)
            self.send_face_data(restored, 1100, label="首動作後の表情維持")
        except Exception as exc:
            self.run_queue.put({"type": "error", "message": f"首動作後の表情維持エラー: {exc}"})
            self.wake_run_queue()
