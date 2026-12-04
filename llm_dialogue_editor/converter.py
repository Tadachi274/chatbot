import copy

from ..conversation_tool.config import (
    DEFAULT_PAUSE_DURATION,
    DEFAULT_SENTENCE_DURATION,
    voice_params_to_tts_instructions,
)
from .speaker import openai_instructions
from .optional_fields import normalize_optional_plot, optional_behavior, optional_face
from .emotion_catalog import validate_emotion
from .face_adjustment import resolve_face_adjustment
from .nod_motion import nod_parameters, nod_strength
from .voice_parameters import validated_voice_params
from .head_tracking import head_tracking_mode
from .face_return import planned_behaviors




class DialogueConversionError(RuntimeError):
    pass


def plot_to_runtime_turns(plot):
    plot = normalize_optional_plot(plot)
    runtime_turns = []
    runtime_defaults = plot.get("runtime_defaults")
    if not isinstance(runtime_defaults, dict):
        raise DialogueConversionError("plot.runtime_defaults がobjectではありません")
    runtime_default_face = face_spec_to_conversation_face(runtime_defaults.get("default_face"))
    gaze_mode = runtime_defaults.get("gaze_mode", "auto")
    if gaze_mode != "auto":
        raise DialogueConversionError(f"未知の視線モードです: {gaze_mode}")
    default_tracking = head_tracking_mode(runtime_defaults.get("head_tracking", "auto"))
    for turn in plot.get("turns", []):
        tracking = head_tracking_mode(turn.get("head_tracking", default_tracking))
        speaker = turn.get("speaker")
        if speaker == "user":
            runtime_turns.append(
                {
                    "id": turn.get("id"),
                    "role": "customer",
                    "text": turn.get("text", ""),
                    "default_face": copy.deepcopy(runtime_default_face),
                    "gaze_mode": gaze_mode,
                    "head_tracking": tracking,
                }
            )
            continue
        if speaker != "robot":
            continue
        segments = [segment_to_runtime(segment) for segment in turn.get("segments", [])]
        segments = [segment for segment in segments if segment is not None]
        settings = runtime_defaults.get("tts") or {}
        for segment in segments:
            if segment.get("type") != "sentence":
                continue
            voice = segment["voice"]
            instructions = voice["tts_instructions"]
            if settings.get("speaker"):
                instructions["tts_speaker_change"] = settings["speaker"]
            if settings.get("engine") == "openai":
                instructions["openai_instructions"] = openai_instructions(voice["params"])
                if settings.get("openai_voice"):
                    instructions["openai_voice"] = settings["openai_voice"]
        duration = sum(float(segment.get("duration", DEFAULT_PAUSE_DURATION)) for segment in segments)
        behaviors = planned_behaviors(turn, runtime_defaults.get("default_face"))
        events = behaviors_to_events(behaviors)
        after_customer = bool(runtime_turns and runtime_turns[-1]["role"] == "customer")
        acknowledgment = next((event for event in events if event.get("nod_phase") == "acknowledgment"), None) if after_customer else None
        timeline = []
        has_onset_nod = acknowledgment is not None
        for event in events:
            phase = event.get("nod_phase")
            if phase == "acknowledgment" or (phase == "response_onset" and has_onset_nod):
                continue
            timeline.append(event)
            if phase == "response_onset":
                has_onset_nod = True
        runtime_turns.append(
            {
                "id": turn.get("id"),
                "role": "staff",
                "text": robot_turn_text(turn),
                "segments": segments,
                "duration": duration,
                "events": timeline,
                **({"acknowledgment_nod": acknowledgment} if acknowledgment is not None else {}),
                "default_face": copy.deepcopy(runtime_default_face),
                "gaze_mode": gaze_mode,
                "head_tracking": tracking,
                "response_timing": copy.deepcopy(turn.get("response_timing") or {}),
            }
        )
    return runtime_turns


def behaviors_to_events(behaviors):
    events = []
    for behavior in behaviors:
        event = behavior_to_event(behavior)
        if event is not None:
            events.append(event)
    return events


def robot_turn_text(turn):
    texts = []
    for segment in turn.get("segments", []):
        if segment.get("type") == "sentence" and segment.get("text"):
            texts.append(segment.get("text", ""))
    return "".join(texts)


def segment_to_runtime(segment):
    segment_type = segment.get("type")
    if segment_type == "pause":
        return {
            "type": "pause",
            "duration": float(segment.get("duration_sec", DEFAULT_PAUSE_DURATION)),
        }
    if segment_type != "sentence":
        raise DialogueConversionError(f"未知の発話要素です: {segment_type}")
    voice = voice_spec_to_conversation_voice(segment.get("voice") or {})
    return {
        "id": segment.get("id"),
        "type": "sentence",
        "text": segment.get("text", ""),
        "duration": float(segment.get("duration_sec", DEFAULT_SENTENCE_DURATION)),
        "voice": voice,
        "audio": copy.deepcopy(segment.get("audio")),
    }


def voice_spec_to_conversation_voice(voice_spec):
    params = validated_voice_params(voice_spec)
    return {
        "controls": {},
        "params": params,
        "tts_instructions": voice_params_to_tts_instructions(params),
    }


def behavior_to_event(behavior):
    behavior = optional_behavior(behavior)
    if behavior is None:
        return None
    if not isinstance(behavior, dict):
        raise DialogueConversionError("動作指定がobjectではありません")
    behavior_type = behavior.get("type")
    if behavior_type == "face":
        if "face" not in behavior:
            raise DialogueConversionError("face behavior に face 指定がありません")
        stage = behavior.get("face_return")
        spec = behavior["face"]
        if stage == "intermediate" and spec.get("type") == "axis":
            face = {"label": "基本表情へ（軸補間）", "axes": spec["axes"],
                    "smile_overlay": {"enabled": False}, "command": {"type": "movemulti5"}}
        else:
            face = face_spec_to_conversation_face(spec)
        if stage:
            face["face_return"] = stage
            face.setdefault("smile_overlay", {"enabled": False})
        return {
            "lane": "face",
            "value": face.get("label", "表情"),
            "time": float(behavior.get("start_sec", 0.0)),
            "duration": float(behavior.get("duration_sec", 1.0)),
            "face": face,
        }
    if behavior_type == "gaze":
        if "direction" not in behavior:
            raise DialogueConversionError("gaze に direction がありません")
        return {
            "lane": "gaze",
            "value": gaze_direction_to_label(behavior["direction"]),
            "time": float(behavior.get("start_sec", 0.0)),
            "duration": float(behavior.get("duration_sec", 1.0)),
        }
    if behavior_type == "nod":
        try:
            params = nod_parameters(behavior)
        except (ValueError, TypeError) as exc:
            raise DialogueConversionError(str(exc)) from exc
        return {
            "lane": "nod",
            "value": behavior.get("label", "うなづき"),
            "time": float(behavior.get("start_sec", 0.0)),
            "duration": float(behavior.get("duration_sec", params["duration"] * params["times"] / 1000)),
            "nod_strength": nod_strength(behavior),
            **({"nod_phase": behavior["phase"]} if "phase" in behavior else {}),
        }
    if behavior_type == "head_motion":
        axes = behavior.get("axes")
        if not isinstance(axes, dict) or not axes:
            raise DialogueConversionError("head_motion に axes がありません")
        axes = {str(axis): int(value) for axis, value in axes.items()}
        if any(axis not in ("33", "34", "35") or value < 0 or value > 255 for axis, value in axes.items()):
            raise DialogueConversionError("head_motion は軸33,34,35の0〜255で指定してください")
        if "velocity" not in behavior or "priority" not in behavior:
            raise DialogueConversionError("head_motion に velocity または priority がありません")
        return {
            "lane": "head_motion",
            "value": behavior.get("label", "頭部動作"),
            "time": float(behavior.get("start_sec", 0.0)),
            "duration": float(behavior.get("duration_sec", 1.0)),
            "axes": axes,
            "velocity": int(behavior["velocity"]),
            "priority": int(behavior["priority"]),
        }
    raise DialogueConversionError(f"未知の動作要素です: {behavior_type}")


def face_spec_to_conversation_face(face_spec):
    face_spec = optional_face(face_spec)
    if face_spec is None:
        return {"id": "unspecified", "label": "未指定", "axes": {}, "command": {"type": "unspecified"}}
    if not isinstance(face_spec, dict):
        raise DialogueConversionError("表情指定がobjectではありません")
    face_type = face_spec.get("type")
    if face_type == "axis":
        raise DialogueConversionError("顔の軸指定は現在使用しません。表情対応表のemotion名とlevelを指定してください")
    if face_type == "emotion":
        emotion = face_spec["emotion"]
        try:
            validate_emotion(emotion, face_spec.get("level", 1))
        except (ValueError, TypeError) as exc:
            raise DialogueConversionError(str(exc)) from exc
        level = int(face_spec.get("level", 1))
        label = "ニュートラル" if emotion == "neutral" else f"{emotion} {level}"
        face = {
            "id": f"llm_emotion_{emotion}_{level}",
            "label": label,
            "groups": [],
            "axes": {},
            "command": {
                "type": "emotion",
                "emotion": emotion,
                "level": level,
                "priority": int(face_spec.get("priority", 5 if emotion == "neutral" else 3)),
                "keeptime": int(face_spec.get("keeptime_ms", 3000)),
            },
        }
        smile_overlay = face_spec.get("smile_overlay")
        if smile_overlay is not None:
            face["smile_overlay"] = {
                "enabled": bool(smile_overlay.get("enabled", False)),
                "level": int(smile_overlay.get("level", 3)),
                "priority": int(smile_overlay.get("priority", 3)),
                "keeptime": int(smile_overlay.get("keeptime_ms", 3000)),
            }
        if face_spec.get("axis_deltas"):
            try:
                resolved = resolve_face_adjustment(face_spec)
            except (ValueError, TypeError) as exc:
                raise DialogueConversionError(str(exc)) from exc
            face["axes"] = resolved["resolved_axes"]
            face["base_axes"] = resolved["base_axes"]
            face["axis_deltas"] = dict(face_spec["axis_deltas"])
            face["label"] += "（差分調整）"
            face["command"] = {"type": "movemulti5", "velocity": int(face_spec.get("velocity", 2000)), "priority": int(face_spec.get("priority", 3)), "keeptime": int(face_spec.get("keeptime_ms", 3000))}
        return face
    if face_type == "neutral":
        return face_spec_to_conversation_face({**face_spec, "type": "emotion", "emotion": "neutral"})
    raise DialogueConversionError(f"未知の表情指定typeです: {face_type}")


def gaze_direction_to_label(direction):
    labels = {
        "front": "自分の方",
        "up": "上",
        "down": "下",
        "right": "右",
        "left": "左",
        "right_up": "右上",
        "left_up": "左上",
        "right_down": "右下",
        "left_down": "左下",
    }
    if not isinstance(direction, str) or direction not in labels:
        raise DialogueConversionError(f"未知の視線方向です: {direction}")
    return labels[direction]
