import copy
from pathlib import Path

from .face_adjustment import face_adjustment_context
from .emotion_catalog import emotion_catalog
from .generation_references import face_reference_context, head_reference_context, timing_reference_context
from .voice_parameters import voice_reference_context
from .speaker import speaker_description


CONVERSATION_CAPABILITIES = (
    "家庭では掃除・洗濯・片付け・簡単な食事準備・家電操作など家事の一部を実際に手伝える。"
    "場面に応じて具体的な支援を引き受けられる。場面外の万能な能力や未指定の家族役割は追加しない。")


def language_turns(plot):
    return [{"id": turn["id"], "speaker": turn["speaker"],
             "text": turn.get("text", "") if turn["speaker"] == "user" else "".join(
                 segment["text"] for segment in turn.get("segments", []) if segment["type"] == "sentence")}
            for turn in plot["turns"]]


def segmentation_sources(plot):
    return [{"turn_id": turn["id"], "segments": [
        {"id": segment["id"], "text": segment["text"]}
        for segment in turn.get("segments", []) if segment["type"] == "sentence"]}
        for turn in plot["turns"] if turn["speaker"] == "robot"]


def element_inputs(element, request, decomposition, plot, source_plot=None):
    inputs = {
        "request": {key: copy.deepcopy(request[key]) for key in
                    ("instruction", "scope", "needs_axis_adjustment", "allow_structure_change", "position_tasks") if key in request},
        "continuing_conditions": copy.deepcopy(request.get("continuing_conditions", [])),
        "background": copy.deepcopy(decomposition.get("effective_interaction_context", decomposition.get("interaction_context", {}))),
        "scene": copy.deepcopy(decomposition.get("scene_preset")),
        "dialogue_brief": copy.deepcopy(decomposition.get("dialogue_brief")),
        "generation_mode": decomposition.get("generation_mode"),
        "conversation": language_turns(plot),
    }
    if element == "text":
        inputs["conversation_capabilities"] = CONVERSATION_CAPABILITIES
        if decomposition.get("new_dialogue_context"):
            inputs["new_dialogue_context"] = copy.deepcopy(decomposition["new_dialogue_context"])
        return inputs
    if element == "segmentation":
        inputs["source_turns"] = segmentation_sources(source_plot or plot)
        inputs["execution_constraints"] = (
            "一つの音声の途中に後から間や声質切替を挿入できないため、意味のまとまりを保って分ける。"
            "実演機は表情・首・うなづき・視線のみ可能。手足の動作は実演しないが、セリフの支援内容は変えない。")
        return inputs
    turns = []
    for turn in plot["turns"]:
        if turn["speaker"] != "robot":
            continue
        projected = {"turn_id": turn["id"], "segments": []}
        for segment in turn["segments"]:
            fields = ("id", "type", "text", "voice", "communicative_function", "topic", "discourse_group", "source_voice_context") if element == "voice" else (
                "id", "type", "text", "duration_sec", "communicative_function", "topic", "discourse_group")
            projected["segments"].append({key: copy.deepcopy(segment[key]) for key in fields if key in segment})
        if element in ("face", "motion", "timing"):
            kinds = {"face"} if element == "face" else {"gaze", "nod", "head_motion"} if element == "motion" else {"face", "gaze", "nod", "head_motion"}
            projected["behaviors"] = copy.deepcopy([b for b in turn["behaviors"] if b["type"] in kinds])
            for behavior in projected["behaviors"]:
                if behavior["type"] == "face":
                    behavior["face"].pop("base_axes", None)
                    behavior["face"].pop("resolved_axes", None)
        if element == "timing":
            projected["response_timing"] = copy.deepcopy(turn["response_timing"])
        turns.append(projected)
    inputs["turns"] = turns
    if element in ("face", "motion", "timing") and decomposition.get("generate_audio") is False:
        inputs["audio_timing"] = {
            "measured": False,
            "note": "研究者モードでTTSは省略。duration_secは既存値または仮値で、今回の音声計測値ではありません。"
                    "仮値は書き換えず配置の参考にだけ使い、同期済みとは説明しない。",
        }
    defaults = plot["runtime_defaults"]
    if element == "voice":
        inputs["reference"] = voice_reference_context()
        settings = defaults.get("tts") or {}
        inputs["speaker"] = speaker_description(settings["speaker"]) if settings.get("engine") == "aitalk" and settings.get("speaker") else settings.get("openai_voice")
    elif element == "face":
        use_axis = request.get("needs_axis_adjustment") is True
        inputs["reference"] = face_reference_context(axis_adjustment=use_axis)
        inputs["reference"]["available_emotions"] = emotion_catalog()
        inputs["default_face"] = copy.deepcopy(defaults.get("default_face"))
        if isinstance(inputs["default_face"], dict):
            inputs["default_face"].pop("base_axes", None)
            inputs["default_face"].pop("resolved_axes", None)
        if use_axis:
            inputs["axis_reference"] = face_adjustment_context(plot)
    elif element == "motion":
        inputs["reference"] = head_reference_context()
        inputs["reference"]["nod_generation_guidelines"] = (
            (Path(__file__).parent / "markdown" / "NOD_GENERATION_GUIDELINES.md").read_text(encoding="utf-8")
        )
        inputs["head_tracking"] = defaults.get("head_tracking", "auto")
        inputs["turn_head_tracking"] = [
            {"turn_id": turn["id"], "head_tracking": turn.get("head_tracking", defaults.get("head_tracking", "auto"))}
            for turn in plot["turns"]
        ]
    elif element == "timing":
        if decomposition.get("previous_audio_timeline") is not None:
            inputs["previous_audio_timeline"] = copy.deepcopy(decomposition["previous_audio_timeline"])
        inputs["reference"] = timing_reference_context(plot)
        if decomposition.get("generate_audio") is False:
            inputs["reference"]["sentence_duration"] = {
                "source": "provisional", "meaning": inputs["audio_timing"]["note"],
            }
    return inputs
