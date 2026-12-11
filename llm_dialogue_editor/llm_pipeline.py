import copy
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime

from .config import OPENAI_MODEL_DEFAULT, OPENAI_MODEL_ENV, REQUEST_ANALYSIS_DEFAULT, LLM_TIMEOUT_SEC
from .plot_defaults import create_initial_plot
from .optional_fields import SUPPORTED_BEHAVIOR_TYPES, normalize_optional_plot, optional_face
from .emotion_catalog import validate_emotion
from .face_adjustment import (
    preserve_preset_axis_deltas, resolve_face_adjustment,
)
from .interaction_context import normalize_context
from .nod_motion import nod_parameters
from .motion_coordination import validate_direction_coordination
from .audio_assets import DialogueAudioPreparer, restore_measured_audio, sentence_map
from .continuing_requests import REQUEST_REFS_KEY, resolve_continuing_requests
from .position_judgment import judge_position as analyze_request, position_context as analysis_context, state_from_history
from .head_tracking import head_tracking_mode
from .dialogue_brief import normalize_brief
from .language_guidelines import load_language_guidelines, language_guidelines_prompt, guidelines_metadata
from .openai_http import CHAT_COMPLETIONS_URL, describe_connection_error, describe_http_error
from .scene_presets import scene_preset, effective_scene_context
from .request_routing import ROLE_KEYS, routing_prompt, validate_route, dependency_request
from .element_inputs import element_inputs, CONVERSATION_CAPABILITIES
from .element_prompts import build_prompt
from .element_merge import merge_language, merge_segmentation, merge_element
from .position_tasks import select_position_tasks, merge_task_decisions, format_role_instruction
from .free_inference import infer_preferences, previous_free_state
from .methods import validate_method


ELEMENTS = (
    ("text", "言葉担当LLM"),
    ("voice", "声質担当LLM"),
    ("face", "表情担当LLM"),
    ("motion", "動作担当LLM"),
    ("timing", "タイミング担当LLM"),
)

ELEMENT_LABELS = dict(ELEMENTS)
GENERATION_STEPS = (ELEMENTS[0], ("segmentation", "音声単位分割LLM"), ELEMENTS[1],
                    ("tts", "TTS音声生成・長さ取得")) + ELEMENTS[2:]


class DialogueGenerationError(RuntimeError):
    pass


def validate_element_result(result):
    if (not isinstance(result, dict) or "plot" in result
            or not isinstance(result.get("summary"), str) or not isinstance(result.get("changes"), list)):
        raise ValueError("担当別の部分出力（summary、changes）が必要です。全体plotは受け付けません")


class DialoguePipeline:
    def __init__(self, model=None, audio_preparer=None, position_resolver=None, cancellation_check=None):
        self.model = model or os.environ.get(OPENAI_MODEL_ENV, OPENAI_MODEL_DEFAULT)
        self.audio_preparer = audio_preparer or DialogueAudioPreparer()
        self.position_resolver = position_resolver
        self.api_calls = []
        self.cancellation_check = cancellation_check or (lambda: None)
        if isinstance(self.audio_preparer, DialogueAudioPreparer):
            self.audio_preparer.cancellation_check = self.cancellation_check

    def prepare_audio_and_retime(self, before, progress_callback=None):
        """Prepare existing speech, then re-place existing actions using real lengths."""
        statuses = self.initial_element_statuses({})
        statuses["tts"].update(status="処理中", summary="既存の言葉・声質で音声を生成・計測")
        self.emit_element_status(progress_callback, statuses)
        measured = self.audio_preparer.prepare(before, progress=lambda done, total, message:
            self.print_llm_log("TTS音声生成", f"{done}/{total} {message}"))
        statuses["tts"].update(status="完了", summary="音声の準備・長さ取得が完了しました")
        old_segments, new_segments = sentence_map(before), sentence_map(measured)
        needs_retiming = bool(before.get("research_audio", {}).get("timing_provisional")
                              or before.get("research_audio", {}).get("skipped"))
        needs_retiming = needs_retiming or any(
            old_segments[key].get("duration_sec") != segment["duration_sec"]
            for key, segment in new_segments.items())
        self.emit_element_status(progress_callback, statuses)
        if not needs_retiming:
            return measured, {"summary": "実測長に変化がないため既存の時間配置を維持", "changes": [], "retimed": False}
        instruction = (
            "後から準備した実音声長に合わせ、既存の間と表情・動作の開始位置・保持時間を再配置する。"
            "previous_audio_timelineは準備前の仮時間と配置。現在のturnsのduration_secは実測値である。"
            "以前の配置がどの語句・意味のまとまりを対象にしていたかを読み取り、実測長で同じ対象に合わせ直す。"
            "単純な全体一律倍率ではなく音声単位ごとの長さと目的を使う。動作は対象語句の少し前から始め、後にも余裕を残す既存方針を守る。"
            "言葉・声質・音声単位・表情の種類・強さ・動作内容・ID・基本表情は変更しない。"
            "既存の明示的な間の好み・返答条件は維持し、音声長が変わっただけで発話終了判定や追加待ちを作り直さない。"
            "再配置が必要な既存動作は全件返し、不要な省略で旧時刻を残さない。"
            "間を変更する必要がなければpausesは省略し、末尾に間を追加しない。")
        item = dependency_request("timing", instruction)
        context = normalize_context(before.get("interaction_context"))
        preset = scene_preset(before["project"]["scene_id"])
        decomposition = {
            "element_requests": [item], "generation_mode": "refinement", "generate_audio": True,
            "interaction_context": context, "effective_interaction_context": effective_scene_context(context, preset),
            "scene_preset": preset, "dialogue_brief": copy.deepcopy(before.get("dialogue_brief")),
            "previous_audio_timeline": [
                {"turn_id": turn["id"], "segments": [
                    {key: copy.deepcopy(s[key]) for key in ("id", "type", "text", "duration_sec") if key in s}
                    for s in turn["segments"]], "behaviors": [
                        {key: copy.deepcopy(b[key]) for key in ("id", "start_sec", "duration_sec", "reason") if key in b}
                        for b in turn.get("behaviors", [])]}
                for turn in before["turns"] if turn["speaker"] == "robot"],
        }
        statuses["timing"].update(status="処理中", instruction=instruction, summary="実音声長に合わせて既存動作を再配置しています")
        self.emit_element_status(progress_callback, statuses)
        result = self.call_element_llm(element="timing", label=ELEMENT_LABELS["timing"], instruction=instruction,
                                      request_text="", decomposition=decomposition, plot=measured, source_plot=before)
        try:
            validate_element_result(result)
            supplied = {behavior["id"] for turn in result.get("turns", []) for behavior in turn.get("behaviors", [])}
            required = {behavior["id"] for turn in measured["turns"] if turn["speaker"] == "robot"
                        for behavior in turn.get("behaviors", [])}
            if not required <= supplied:
                raise ValueError("再配置対象の既存動作IDが不足しています: " + ", ".join(sorted(required - supplied)))
            updated = merge_element(measured, "timing", result)
            old_timing = {turn["id"]: turn.get("response_timing") for turn in measured["turns"]}
            if any(turn.get("response_timing") != old_timing[turn["id"]] for turn in updated["turns"]):
                raise ValueError("音声準備だけで発話終了判定・追加待ちを変更できません")
            project = before["project"]
            updated = self.normalize_plot(updated, project["participant_id"], project["scene_id"], project["scene_label"])
            updated = restore_measured_audio(updated, measured)
            updated.pop("research_audio", None)
        except (ValueError, TypeError, KeyError) as exc:
            raise DialogueGenerationError(f"音声準備後のタイミング再配置に失敗しました: {exc}") from exc
        statuses["timing"].update(status="完了", summary=result["summary"])
        self.emit_element_status(progress_callback, statuses)
        return updated, {**result, "retimed": True, "model": self.model, "instruction": instruction}

    def create_dialogue(self, request_text, participant_id, scene_id, scene_label, current_plot=None, progress_callback=None, interaction_context=None, request_history=None, analysis_enabled=REQUEST_ANALYSIS_DEFAULT, new_dialogue_context=None, generate_audio=True, method=None):
        started_at = time.monotonic()
        self.api_calls = []
        request_text = (request_text or "").strip()
        baseline = not request_text and scene_preset(scene_id) is not None
        if not request_text and not baseline:
            raise DialogueGenerationError("参加者の要望を入力してください")
        before_plot = copy.deepcopy(current_plot) if current_plot else None
        context = normalize_context(interaction_context if interaction_context is not None else (current_plot or {}).get("interaction_context"))
        self.emit_progress(progress_callback, "元の要望", "要望と背景情報を受け取りました", {"request": request_text, "interaction_context": context})

        plot, history_entry = self.create_with_openai(
            request_text=request_text,
            participant_id=participant_id,
            scene_id=scene_id,
            scene_label=scene_label,
            current_plot=current_plot,
            progress_callback=progress_callback,
            interaction_context=context,
            request_history=request_history,
            analysis_enabled=analysis_enabled,
            new_dialogue_context=new_dialogue_context,
            generate_audio=generate_audio,
            method=method,
        )

        if isinstance(before_plot, dict) and not baseline:
            before_plot[REQUEST_REFS_KEY] = list(history_entry["prior_request_refs"])
            if method is not None:
                before_plot["project"]["method"] = method
        history_entry.setdefault("before_snapshot", before_plot)
        history_entry.setdefault("after_snapshot", copy.deepcopy(plot))
        history_entry.setdefault("created_at", datetime.now().isoformat(timespec="seconds"))
        history_entry["generation_metrics"] = {
            "duration_sec": round(time.monotonic() - started_at, 3),
            "api_call_count": len(self.api_calls),
            "calls": copy.deepcopy(self.api_calls),
            "total_tokens": sum(call.get("usage", {}).get("total_tokens", 0) for call in self.api_calls),
        }
        history_entry["orchestration_version"] = "comparison_methods.v1"
        self.emit_progress(
            progress_callback,
            "作成完了",
            "会話プロットJSONを作成しました",
            {
                "decomposition": history_entry.get("decomposition"),
                "element_results": history_entry.get("element_results"),
            },
        )
        return plot, history_entry

    def emit_progress(self, callback, stage, message, data=None):
        self.cancellation_check()
        if callback is not None:
            callback({"stage": stage, "message": message, "data": data or {}})
        self.cancellation_check()

    def create_with_openai(self, request_text, participant_id, scene_id, scene_label, current_plot=None, progress_callback=None, interaction_context=None, request_history=None, analysis_enabled=REQUEST_ANALYSIS_DEFAULT, new_dialogue_context=None, generate_audio=True, method=None):
        if type(generate_audio) is not bool:
            raise DialogueGenerationError("音声生成の条件は真偽値で指定してください")
        if not os.environ.get("OPENAI_API_KEY"):
            raise DialogueGenerationError("OPENAI_API_KEY が設定されていません")
        plot = self.normalize_plot(copy.deepcopy(current_plot) if current_plot else
                                   create_initial_plot(participant_id, scene_id, scene_label),
                                   participant_id, scene_id, scene_label)
        preset = scene_preset(scene_id)
        baseline = not request_text and preset is not None
        if baseline:
            defaults = copy.deepcopy(plot["runtime_defaults"])
            plot = create_initial_plot(participant_id, scene_id, scene_label)
            for key in ("tts", "mic"):
                if key in defaults:
                    plot["runtime_defaults"][key] = defaults[key]
        request_history = request_history or {"entries": []}
        if method is not None:
            validate_method(method)
            if plot["project"].get("method", method) != method or request_history.get("method", method) != method:
                raise DialogueGenerationError("別方式の会話・履歴は引き継げません")
            if request_history["entries"] and request_history.get("method") != method:
                raise DialogueGenerationError("方式が記録されていない履歴を自動で引き継ぐことはできません")
            if any(entry.get("method", method) != method for entry in request_history["entries"]):
                raise DialogueGenerationError("履歴に別方式の結果が混在しています")
            plot["project"]["method"] = method
            analysis_enabled = method != "naive"
        prior_refs, continuing = resolve_continuing_requests(plot, request_history)
        context = normalize_context(interaction_context if interaction_context is not None else plot.get("interaction_context"))
        plot["interaction_context"] = copy.deepcopy(context)
        brief = normalize_brief(plot["dialogue_brief"]) if "dialogue_brief" in plot else None
        if brief is not None:
            brief.update(scene=context["situation"], task=context["task"], state=context["state"])
            plot["dialogue_brief"] = brief
        effective = effective_scene_context(context, preset)
        mode = "initial" if not plot["turns"] else "refinement"
        summary = self.plot_summary_for_decomposition(plot)
        if preset:
            summary["scene_preset"] = preset
        if not isinstance(analysis_enabled, bool):
            raise DialogueGenerationError("立場判断の条件は真偽値で指定してください")
        use_analysis = analysis_enabled and not baseline
        analysis = {"enabled": use_analysis, "status": "未使用" if not baseline else "要望未指定"}
        self.emit_progress(progress_callback, "自由推論LLM" if method == "free" else "立場判断LLM", "要望から方針を判断しています" if use_analysis else "立場判断は未使用です",
                           {"request_analysis": analysis})
        if use_analysis and method == "free":
            try:
                analysis = infer_preferences(self.call_openai_json, self.model, request_text, effective, summary,
                    previous_free_state(request_history, prior_refs), self.position_resolver)
            except (ValueError, TypeError, KeyError) as exc:
                raise DialogueGenerationError(f"自由推論に失敗しました（代替生成は行いません）: {exc}") from exc
        elif use_analysis:
            try:
                analysis = analyze_request(self.call_openai_json, self.model, request_text, effective, summary, continuing,
                                           scenario_premise=CONVERSATION_CAPABILITIES,
                                           previous_state=state_from_history(request_history, prior_refs),
                                           resolve_conflict=self.position_resolver)
            except Exception as exc:
                self.emit_progress(progress_callback, "立場判断LLM", f"立場判断エラー: {exc}",
                                   {"request_analysis": {"enabled": True, "status": "エラー"}})
                raise DialogueGenerationError(f"立場判断に失敗しました（代替生成は行いません）: {exc}") from exc
        if not use_analysis:
            analysis["state"] = state_from_history(request_history, prior_refs)
        position_plan = analysis["task_plan"] if method == "free" and use_analysis else select_position_tasks(analysis)
        analysis["task_plan"] = copy.deepcopy(position_plan)
        for transition in analysis.get("transitions", []):
            if transition["action"] in ("new_position", "change_position"):
                transition["global_adjustment"] = "task_selection_complete"
        if use_analysis:
            self.emit_progress(progress_callback, "立場判断結果", "立場判断とシステムによる定型タスク選択が完了しました",
                               {"request_analysis": copy.deepcopy(analysis)})
        self.emit_progress(progress_callback, "要望分解LLM", "要望を担当別に分解しています")
        route_inputs = {
            "request": request_text, "current_dialogue": summary, "continuing_requests": continuing,
            "background": effective, "scene": preset, "dialogue_brief": brief,
            "generation_mode": mode, "request_analysis": analysis_context(analysis),
            "position_tasks": position_plan["tasks"],
            "new_dialogue_context": new_dialogue_context,
            "method": method,
        }
        raw = self.call_openai_json(routing_prompt(route_inputs), timeout=LLM_TIMEOUT_SEC, label="要望分解LLM")
        try:
            decomposition = validate_route(raw, plot, continuing)
            decisions = merge_task_decisions(decomposition, position_plan, ROLE_KEYS,
                                             analysis.get("state", {}).get("conditions", []))
        except ValueError as exc:
            raise DialogueGenerationError(str(exc)) from exc
        decomposition.update(generation_mode=mode, interaction_context=context, effective_interaction_context=effective,
                             scene_preset=preset, baseline_without_request=baseline, dialogue_brief=brief,
                             continuing_requests=continuing, request_analysis=analysis_context(analysis),
                             new_dialogue_context=new_dialogue_context)
        decomposition["generate_audio"] = generate_audio
        decomposition["position_task_plan"] = copy.deepcopy(position_plan)
        analysis["task_decisions"] = decisions
        analysis["global_adjustment_applied"] = False
        analysis["task_status"] = "担当へ指示済み" if any(d["action"] == "apply" for d in decisions) else "適用対象なし"
        requests = self.element_requests_by_name(decomposition)
        if baseline:
            requests = {"text": requests.get("text") or dependency_request("text", "選択シーンに沿う標準の会話を作成する。")}
        elif mode == "initial" and "text" not in requests:
            requests["text"] = dependency_request("text", "初期対話を作成する。場面と明示された言葉の要望を守る。")
        if mode == "initial" and "motion" not in requests:
            requests["motion"] = dependency_request(
                "motion",
                "初期対話のうなづきを計画する。会話の内容と流れに沿い、明確な目的がある箇所だけにnodを追加する。"
                "適切な箇所がなければ追加しない。明示された指定・禁止と継続条件を優先する。"
                "この既定処理で視線・首の向き・自動追従設定は変更しない。",
                decomposition["motion"].get("continuing_conditions", []),
            )
        if "text" in requests:
            requests["segmentation"] = dependency_request("segmentation", "言葉を変えず、意味のまとまりごとに音声単位へ分割する。")
            if not baseline and "voice" not in requests:
                requests["voice"] = dependency_request("voice",
                    "セリフ変更前の声質を引き継ぐ。声質への新規要望がなければ現在値を維持する。"
                    "分割結合で複数の元声質がある場合だけ、意味のまとまりと継続条件に合わせて引き継ぐ値を選ぶ。",
                    decomposition["voice"].get("continuing_conditions", []))
        needs_timing = "motion" in requests or (not baseline and any(
            key in requests for key in ("text", "voice", "face")
        ))
        if needs_timing and "timing" not in requests:
            requests["timing"] = dependency_request("timing", "確定した実音声長と既存設定に合わせ、変更に関係する間と動作だけを再配置する。",
                                                    decomposition["timing"].get("continuing_conditions", []))
        decomposition["element_requests"] = list(requests.values())
        for element, key in ROLE_KEYS.items():
            if element in requests:
                decomposition[key] = {**requests[element], "enabled": True}
        if use_analysis:
            analysis["routing_reason"] = decomposition["reason"]
            self.emit_progress(progress_callback, "立場と個別要望の分析結果", "立場の定型指示と個別の希望・禁止の照合が完了しました",
                               {"request_analysis": copy.deepcopy(analysis)})
        # The router context omits inference details; keep the full record for display.
        self.emit_progress(progress_callback, "分解された要望", "要望分解が完了しました",
                           {**decomposition, "request_analysis": copy.deepcopy(analysis)})
        statuses = self.initial_element_statuses(requests)
        self.emit_element_status(progress_callback, statuses)
        results, changes = [], []
        source_plot = copy.deepcopy(plot)
        measured_plot = None
        for element, label in GENERATION_STEPS:
            if element == "tts":
                if not generate_audio:
                    plot["research_audio"] = {"skipped": True, "timing_provisional": True}
                    statuses[element].update(status="省略", summary="研究者設定によりTTSを省略。秒数・配置は仮の値です")
                    self.emit_element_status(progress_callback, statuses)
                    self.emit_progress(progress_callback, label, "TTSを省略しました。後続の秒数・配置は仮の値を使います")
                    continue
                statuses[element].update(status="処理中", summary="音声の再利用確認・生成・長さ取得")
                self.emit_element_status(progress_callback, statuses)
                self.emit_progress(progress_callback, label, "音声の再利用を確認し、必要な音声を生成しています")
                plot = self.audio_preparer.prepare(plot, progress=lambda completed, total, message:
                                                   self.print_llm_log(label, f"{completed}/{total} {message}"))
                if "timing" in requests or baseline:
                    plot.pop("research_audio", None)
                measured_plot = copy.deepcopy(plot)
                statuses[element].update(status="完了", summary="音声の準備・長さ取得が完了しました")
                self.emit_element_status(progress_callback, statuses)
                continue
            if element not in requests:
                continue
            item = requests[element]
            statuses[element].update(status="処理中", summary="API応答待ち")
            self.emit_element_status(progress_callback, statuses)
            self.emit_progress(progress_callback, label, f"{label}：返信待ち", item)
            result = self.call_element_llm(element=element, label=label, instruction=item["instruction"],
                                           request_text=request_text, decomposition=decomposition, plot=plot,
                                           schema_note=None, source_plot=source_plot)
            try:
                validate_element_result(result)
                if element == "text":
                    source_plot = copy.deepcopy(plot)
                    updated = merge_language(plot, result, allow_structure_change=item.get("allow_structure_change", False))
                elif element == "segmentation":
                    updated = merge_segmentation(source_plot, plot, result)
                else:
                    updated = merge_element(plot, element, result)
                if element == "face" and not item.get("needs_axis_adjustment"):
                    preserve_preset_axis_deltas(plot, updated)
                plot = self.normalize_plot(updated, participant_id, scene_id, scene_label)
                if measured_plot is not None:
                    plot = restore_measured_audio(plot, measured_plot)
            except (ValueError, TypeError, KeyError) as exc:
                raise DialogueGenerationError(f"{label}の出力を統合できません: {exc}") from exc
            element_result = {"element": element, "summary": result["summary"],
                              "target_ids": result.get("target_ids", [])}
            if "language_guidelines" in result:
                element_result["language_guidelines"] = result["language_guidelines"]
            results.append(element_result)
            changes.extend(result["changes"])
            statuses[element].update(status="完了", summary=result["summary"])
            self.emit_element_status(progress_callback, statuses)
            self.emit_progress(progress_callback, label, f"{label}の生成・統合が完了しました", element_result)
        self.emit_progress(progress_callback, "統合・検証", "会話プロットを検証しています")
        analysis["global_adjustment_applied"] = any(d["action"] == "apply" for d in decisions)
        analysis["task_status"] = "生成・統合完了" if analysis["global_adjustment_applied"] else "適用対象なし"
        for transition in analysis.get("transitions", []):
            if transition["action"] in ("new_position", "change_position"):
                transition["global_adjustment"] = "see_task_decisions"
        if use_analysis:
            self.emit_progress(progress_callback, "立場タスク統合", analysis["task_status"], {"request_analysis": analysis})
        plot[REQUEST_REFS_KEY] = prior_refs + ([] if baseline else [len(request_history["entries"])])
        history_entry = {
            "id": f"revision_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
            "pipeline_version": "isolated_elements.v2", "model": self.model,
            "generate_audio": generate_audio,
            "user_request": request_text, "request_analysis": copy.deepcopy(analysis),
            "position_judgment": copy.deepcopy(analysis),
            **({"method": method} if method is not None else {}),
            **({"free_inference": copy.deepcopy(analysis)} if method == "free" else {}),
            "interaction_context": context, "prior_request_refs": list(prior_refs),
            "resolved_scope": decomposition["scope"], "decomposition": decomposition,
            "element_results": results, "changes": changes, "used_for_robot_demo": False,
        }
        if preset:
            history_entry.update(scene_preset=copy.deepcopy(preset), baseline_without_request=baseline)
        return plot, history_entry
    def call_element_llm(self, element, label, instruction, request_text, decomposition, plot, schema_note=None, source_plot=None):
        request = self.element_requests_by_name(decomposition).get(element) or dependency_request(element, instruction)
        inputs = element_inputs(element, request, decomposition, plot, source_plot)
        prompt = build_prompt(element, inputs)
        guidelines = load_language_guidelines() if element == "text" else None
        if guidelines is not None:
            prompt += "\n\n" + language_guidelines_prompt(guidelines)
        result = self.call_openai_json(prompt, timeout=LLM_TIMEOUT_SEC, label=label)
        if guidelines is not None and isinstance(result, dict):
            result["language_guidelines"] = guidelines_metadata(guidelines)
        return result

    def print_llm_log(self, label, event, data=None):
        timestamp = datetime.now().isoformat(timespec="seconds")
        message = f"[LLM][{timestamp}][{label}] {event}"
        if data is not None:
            message += "\n" + (data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, indent=2))
        print(message, flush=True)

    def call_openai_json(self, prompt, timeout=LLM_TIMEOUT_SEC, label="LLM"):
        self.cancellation_check()
        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise DialogueGenerationError("OPENAI_API_KEY が設定されていません")
        payload = {
            "model": self.model,
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                }
            ],
            "response_format": {"type": "json_object"},
        }
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            CHAT_COMPLETIONS_URL,
            data=data,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        self.print_llm_log(label, "送信データ", payload)
        started_at = time.monotonic()
        self.print_llm_log(label, f"送信開始・返信待ち (timeout={timeout}s)")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                self.print_llm_log(label, f"HTTP応答受信 (status={response.status}, 経過={time.monotonic() - started_at:.2f}s)")
                response_body = response.read().decode("utf-8")
                self.print_llm_log(label, f"返信本文の受信完了 (経過={time.monotonic() - started_at:.2f}s)", response_body)
                raw = json.loads(response_body)
            self.api_calls.append({
                "label": label, "model": raw.get("model", self.model),
                "duration_sec": round(time.monotonic() - started_at, 3),
                "usage": raw.get("usage") or {},
            })
            text = self.extract_response_text(raw)
            self.cancellation_check()
            result = json.loads(text)
            self.print_llm_log(label, "返ってきた返信要素 (JSON解析完了)", result)
            return result
        except urllib.error.HTTPError as exc:
            with exc:
                message = describe_http_error(exc)
            self.print_llm_log(label, message)
            raise DialogueGenerationError(f"{label}: {message}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            message = describe_connection_error(exc)
            self.print_llm_log(label, message)
            raise DialogueGenerationError(f"{label}: {message}") from None
        except Exception as exc:
            self.print_llm_log(label, f"応答の受信・解析失敗 (経過={time.monotonic() - started_at:.2f}s): {type(exc).__name__}: {exc}")
            raise

    def extract_response_text(self, response_json):
        choices = response_json.get("choices") or []
        if choices:
            content = (choices[0].get("message") or {}).get("content", "")
            if content:
                return content
        if "output_text" in response_json:
            return response_json["output_text"]
        chunks = []
        for item in response_json.get("output", []):
            for content in item.get("content", []):
                if content.get("type") in ("output_text", "text"):
                    chunks.append(content.get("text", ""))
        text = "".join(chunks).strip()
        if not text:
            raise DialogueGenerationError("OpenAI API の応答からテキストを取得できませんでした")
        return text


    def element_requests_by_name(self, decomposition):
        result = {}
        for item in decomposition.get("element_requests", []) or []:
            element = item.get("element")
            if element in dict(GENERATION_STEPS) and element not in result:
                result[element] = item
        return result

    def initial_element_statuses(self, element_requests):
        statuses = {}
        for element, label in GENERATION_STEPS:
            statuses[element] = {
                "element": element,
                "label": label,
                "status": "処理待ち" if element in element_requests or element == "tts" else "未使用",
                "instruction": "言葉・声質の確定後、音声を生成して実音声長を取得" if element == "tts" else format_role_instruction(element_requests.get(element)),
            }
        return statuses

    def emit_element_status(self, progress_callback, element_statuses):
        self.emit_progress(
            progress_callback,
            "要素担当LLM進捗",
            "各要素担当LLMの状態を更新しました",
            {"element_statuses": copy.deepcopy(list(element_statuses.values()))},
        )

    def plot_summary_for_decomposition(self, plot):
        turns = []
        for turn in plot.get("turns", []):
            speaker = turn.get("speaker")
            item = {
                "turn_id": turn.get("id"),
                "speaker": speaker,
                "text": self.turn_text_for_summary(turn),
                "existing_elements": self.turn_elements_summary(turn),
            }
            item["existing_elements"]["gaze_mode"] = (plot.get("runtime_defaults") or {}).get("gaze_mode", "auto")
            item["existing_elements"]["head_tracking"] = turn.get("head_tracking", (plot.get("runtime_defaults") or {}).get("head_tracking", "auto"))
            turns.append(item)
        return {
            "dialogue_brief": copy.deepcopy(plot.get("dialogue_brief")),
            "project": {
                "participant_id": (plot.get("project") or {}).get("participant_id"),
                "scene_id": (plot.get("project") or {}).get("scene_id"),
                "scene_label": (plot.get("project") or {}).get("scene_label"),
            },
            "turns": turns,
        }

    def turn_text_for_summary(self, turn):
        if turn.get("speaker") == "user":
            return turn.get("text", "")
        texts = []
        for segment in turn.get("segments", []):
            if segment.get("type") == "sentence":
                texts.append(segment.get("text", ""))
            elif segment.get("type") == "pause":
                texts.append(f"[間 {segment.get('duration_sec', '')}s]")
        return "".join(texts)

    def turn_elements_summary(self, turn):
        if turn.get("speaker") != "robot":
            return {}
        segments = turn.get("segments", [])
        behaviors = turn.get("behaviors", [])
        return {
            "sentence_count": sum(1 for segment in segments if segment.get("type") == "sentence"),
            "pause_count": sum(1 for segment in segments if segment.get("type") == "pause"),
            "faces": [
                self.face_summary((behavior.get("face") or {}))
                for behavior in behaviors
                if behavior.get("type") == "face"
            ],
            "gaze_count": sum(1 for behavior in behaviors if behavior.get("type") == "gaze"),
            "nod_count": sum(1 for behavior in behaviors if behavior.get("type") == "nod"),
            "head_motion_count": sum(1 for behavior in behaviors if behavior.get("type") == "head_motion"),
            "response_timing": turn.get("response_timing", {}),
        }

    def face_summary(self, face):
        face_type = face.get("type")
        if face_type == "emotion":
            return {
                "type": "emotion",
                "emotion": face.get("emotion"),
                "level": face.get("level"),
                "smile_overlay": face.get("smile_overlay", {}),
                "axis_deltas": face.get("axis_deltas") or {},
            }
        if face_type == "axis":
            return {
                "type": "axis",
                "axes": face.get("axes", {}),
            }
        return {"type": face_type}

    def normalize_plot(self, plot, participant_id, scene_id, scene_label):
        plot = normalize_optional_plot(plot)
        if not isinstance(plot, dict):
            raise DialogueGenerationError("plot がJSON objectではありません")
        self.require_keys(plot, ("schema_version", "project", "runtime_defaults", "turns"), "plot")
        if plot["schema_version"] != "llm_dialogue_plot.v1":
            raise DialogueGenerationError(f"未知のplot schema_versionです: {plot['schema_version']}")
        if not isinstance(plot["project"], dict):
            raise DialogueGenerationError("plot.project がobjectではありません")
        if not isinstance(plot["runtime_defaults"], dict):
            raise DialogueGenerationError("plot.runtime_defaults がobjectではありません")
        if not isinstance(plot["turns"], list):
            raise DialogueGenerationError("plot.turns がlistではありません")
        project = dict(plot["project"])
        project.update({"participant_id": participant_id, "scene_id": scene_id, "scene_label": scene_label})
        self.require_keys(project, ("participant_id", "scene_id", "scene_label", "created_at"), "plot.project")
        plot = dict(plot)
        plot["project"] = project
        self.validate_plot(plot)
        faces = [(plot.get("runtime_defaults") or {}).get("default_face")]
        faces += [b.get("face") for t in plot.get("turns", []) for b in t.get("behaviors", []) if b.get("type") == "face"]
        for face in faces:
            if isinstance(face, dict) and face.get("type") == "emotion":
                if face.get("axis_deltas"):
                    face.update(resolve_face_adjustment(face))
                else:
                    face.pop("base_axes", None)
                    face.pop("resolved_axes", None)
        return plot

    def require_keys(self, data, keys, label):
        missing = [key for key in keys if key not in data]
        if missing:
            raise DialogueGenerationError(f"{label} に必須キーがありません: {', '.join(missing)}")

    def validate_plot(self, plot):
        plot = normalize_optional_plot(plot)
        head_tracking_mode((plot.get("runtime_defaults") or {}).get("head_tracking", "auto"))
        gaze_mode = (plot.get("runtime_defaults") or {}).get("gaze_mode", "auto")
        if gaze_mode != "auto":
            raise DialogueGenerationError(f"未知の視線モードです: {gaze_mode}")
        default_face = (plot.get("runtime_defaults") or {}).get("default_face")
        if default_face is not None:
            self.validate_face_spec(default_face, "runtime_defaults.default_face")
        for turn_index, turn in enumerate(plot.get("turns", []), start=1):
            if not isinstance(turn, dict):
                raise DialogueGenerationError(f"turns[{turn_index}] がobjectではありません")
            speaker = turn.get("speaker")
            if "head_tracking" in turn:
                head_tracking_mode(turn["head_tracking"])
            if speaker not in ("robot", "user"):
                raise DialogueGenerationError(f"未知のspeakerです: {speaker}")
            if speaker == "robot":
                self.require_keys(turn, ("id", "speaker", "intention", "response_timing", "segments", "behaviors"), f"{turn.get('id', 'robot turn')}")
                for behavior in turn.get("behaviors", []):
                    if not isinstance(behavior, dict):
                        raise DialogueGenerationError("behavior はJSON objectで指定してください")
                    if behavior.get("type") not in SUPPORTED_BEHAVIOR_TYPES:
                        raise DialogueGenerationError(
                            f"{turn.get('id')}.{behavior.get('id', '')}: 未対応の動作要素です: {behavior.get('type')}。"
                            "使用できる種類は face, gaze, nod, head_motion です。"
                        )
                    if behavior.get("type") == "face":
                        self.validate_face_spec(behavior.get("face"), f"{turn.get('id')}.{behavior.get('id', 'face')}")
                    if behavior.get("type") == "nod":
                        try:
                            nod_parameters(behavior)
                        except (ValueError, TypeError) as exc:
                            raise DialogueGenerationError(str(exc)) from exc
                try:
                    validate_direction_coordination(turn.get("behaviors", []))
                except (ValueError, TypeError) as exc:
                    raise DialogueGenerationError(str(exc)) from exc
            else:
                self.require_keys(turn, ("id", "speaker", "text"), f"{turn.get('id', 'user turn')}")

    def validate_face_spec(self, face, label):
        if optional_face(face) is None:
            return
        if not isinstance(face, dict):
            raise DialogueGenerationError(f"{label} のface指定がobjectではありません")
        face_type = face.get("type")
        if face_type == "neutral":
            return
        if face_type == "emotion":
            emotion = face.get("emotion")
            try:
                validate_emotion(emotion, face.get("level", 1))
                if face.get("axis_deltas"):
                    resolve_face_adjustment(face)
            except (ValueError, TypeError) as exc:
                raise DialogueGenerationError(str(exc)) from exc
            return
        if face_type == "axis":
            raise DialogueGenerationError(f"{label}: 顔の軸指定は現在使用しません。表情対応表のemotion名とlevelを指定してください")
        raise DialogueGenerationError(f"未知の表情指定typeです: {face_type}")

    def schema_note(self):
        return (
            "plot: {schema_version, project, runtime_defaults, request_history_refs, turns[]} / "
            "robot turn: {id, speaker='robot', intention, response_timing, segments[], behaviors[]} / "
            "user turn: {id, speaker='user', text} / "
            "segments: sentence={id,type='sentence',text,duration_sec,voice,communicative_function,topic,discourse_group}, pause={id,type='pause',duration_sec} / "
            "voice: {rate,pitch,volume,emphasis,joy,anger,sadness} / "
            "response_timing: {silence_hold_sec,additional_delay_sec,reason} / "
            "behavior共通: {id,type,start_sec,duration_sec,reason} / "
            "face behavior は face を持つ。face は {type='emotion',emotion,level,priority,smile_overlay={enabled,level}} "
            "差分調整時だけ face.axis_deltas={軸番号:基準値からの整数差分} を追加する / "
            "runtime_defaults.default_face も同じface形式。runtime_defaults.gaze_mode は auto のみ。gazeは意図的な視線逸らしに使う。"
            "runtime_defaults.head_tracking および各turn.head_trackingは auto（既定、自動追従）またはfixed（首を定期固定、意図的動作中は中断）。コマンド文字列は保存しない。"
        )
