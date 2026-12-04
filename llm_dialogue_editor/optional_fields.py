import copy
from .config import SMILE_EMOTION_OVERLAY_LEVEL

from .nod_motion import normalize_nod
from .voice_parameters import validated_voice_params
from .segment_timing import with_default_audio_gaps

SUPPORTED_BEHAVIOR_TYPES = {"face", "gaze", "nod", "head_motion"}
BEHAVIOR_METADATA_FIELDS = {"id", "type", "start_sec", "duration_sec", "reason", "label", "priority", "velocity"}


def has_action_value(value):
    if isinstance(value, dict):
        return any(has_action_value(item) for item in value.values())
    if isinstance(value, list):
        return any(has_action_value(item) for item in value)
    return not is_blank(value)


def is_blank(value):
    return value is None or (isinstance(value, str) and not value.strip()) or value == {} or value == []


def without_blank_fields(data, keys):
    result = dict(data)
    for key in keys:
        if key in result and is_blank(result[key]):
            del result[key]
    return result


def optional_face(face):
    if is_blank(face):
        return None
    if not isinstance(face, dict):
        return face
    face = without_blank_fields(face, ("level", "velocity", "priority", "keeptime_ms", "smile_overlay"))
    face_type = face.get("type")
    if face_type == "emotion" and is_blank(face.get("emotion")):
        return None
    if face_type == "axis" and isinstance(face.get("axes"), dict):
        face["axes"] = {axis: value for axis, value in face["axes"].items() if not is_blank(value)}
        if not face["axes"]:
            return None
    if face_type == "axis" and is_blank(face.get("axes")):
        return None
    if is_blank(face_type) and all(is_blank(face.get(key)) for key in ("emotion", "axes", "smile_overlay")):
        return None
    if isinstance(face.get("smile_overlay"), dict):
        face["smile_overlay"] = without_blank_fields(face["smile_overlay"], ("enabled", "level", "priority", "keeptime_ms"))
    if (face_type == "emotion" and isinstance(face.get("emotion"), str)
            and "smile" in face["emotion"].lower()):
        overlay = face.get("smile_overlay")
        face["smile_overlay"] = {**(overlay if isinstance(overlay, dict) else {}),
                                 "enabled": True, "level": SMILE_EMOTION_OVERLAY_LEVEL}
    return face


def optional_behavior(behavior):
    if is_blank(behavior):
        return None
    if not isinstance(behavior, dict):
        return behavior
    behavior = without_blank_fields(behavior, ("start_sec", "duration_sec", "velocity", "priority"))
    kind = behavior.get("type")
    if not isinstance(kind, str) or kind not in SUPPORTED_BEHAVIOR_TYPES:
        if any(has_action_value(value) for key, value in behavior.items() if key not in BEHAVIOR_METADATA_FIELDS):
            print(f"[LLM][動作除去] 未対応の動作を省略: id={behavior.get('id', '')}, type={kind}", flush=True)
        return None
    if kind == "gaze" and is_blank(behavior.get("direction")):
        return None
    if kind == "gaze" and behavior.get("purpose") == "indicate_direction":
        return None
    if kind == "face":
        behavior["face"] = optional_face(behavior.get("face"))
        if behavior["face"] is None:
            return None
    if kind == "head_motion":
        axes = behavior.get("axes")
        if isinstance(axes, dict):
            behavior["axes"] = {axis: value for axis, value in axes.items() if not is_blank(value)}
        if is_blank(behavior.get("axes")):
            return None
    if kind == "nod":
        # Partially specified commands remain errors; a wholly empty action is absent.
        if all(is_blank(behavior.get(key)) for key in ("amplitude", "motion_duration_ms", "times", "strength")):
            return None
        behavior = normalize_nod(behavior)
    return behavior


def normalize_optional_plot(plot):
    """Remove unspecified optional actions before validation, rendering and playback."""
    plot = copy.deepcopy(plot)
    if not isinstance(plot, dict):
        return plot
    defaults = plot.get("runtime_defaults")
    if isinstance(defaults, dict):
        defaults = without_blank_fields(defaults, ("gaze_mode",))
        if defaults.get("gaze_mode") == "front":
            defaults["gaze_mode"] = "auto"
        defaults["default_face"] = optional_face(defaults.get("default_face"))
        plot["runtime_defaults"] = defaults
    turns = plot.get("turns")
    if not isinstance(turns, list):
        return plot
    for turn in turns:
        if not isinstance(turn, dict) or turn.get("speaker") != "robot":
            continue
        if is_blank(turn.get("intention")):
            turn["intention"] = ""
        if is_blank(turn.get("behaviors")):
            turn["behaviors"] = []
        elif isinstance(turn["behaviors"], list):
            turn["behaviors"] = [value for behavior in turn["behaviors"] if (value := optional_behavior(behavior)) is not None]
        timing = turn.get("response_timing")
        if is_blank(timing):
            turn["response_timing"] = {}
        elif isinstance(timing, dict):
            turn["response_timing"] = without_blank_fields(timing, ("silence_hold_sec", "additional_delay_sec"))
        segments = turn.get("segments")
        if is_blank(segments):
            turn["segments"] = []
            continue
        if isinstance(segments, list):
            normalized = []
            for segment in segments:
                if is_blank(segment):
                    continue
                if not isinstance(segment, dict):
                    normalized.append(segment)
                    continue
                kind = segment.get("type")
                if kind == "pause" and is_blank(segment.get("duration_sec")):
                    continue
                if kind == "sentence" and is_blank(segment.get("text")):
                    continue
                segment = without_blank_fields(segment, ("duration_sec",))
                if kind == "sentence":
                    voice = segment.get("voice")
                    segment["voice"] = validated_voice_params({} if is_blank(voice) else voice)
                normalized.append(segment)
            # The human controls when to speak after the robot; do not delay listening.
            while normalized and isinstance(normalized[-1], dict) and normalized[-1].get("type") == "pause":
                normalized.pop()
            turn["segments"] = with_default_audio_gaps(normalized)
    return plot
