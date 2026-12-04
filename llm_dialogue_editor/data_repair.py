import copy
from dataclasses import dataclass
from datetime import datetime
from uuid import uuid4

from .converter import behavior_to_event, face_spec_to_conversation_face, DialogueConversionError
from .nod_motion import normalize_nod
from .voice_parameters import validated_voice_params
from .optional_fields import is_blank, SUPPORTED_BEHAVIOR_TYPES


@dataclass
class RepairIssue:
    path: tuple
    label: str
    message: str
    kind: str = "json"


def node_at(plot, path):
    node = plot
    for key in path:
        node = node[key]
    return node


def replace_node(plot, path, value):
    if not path:
        return copy.deepcopy(value)
    result = copy.deepcopy(plot)
    node_at(result, path[:-1])[path[-1]] = copy.deepcopy(value)
    return result


def find_repair_issue(plot, validate):
    faces = []
    if isinstance(plot, dict):
        defaults = plot.get("runtime_defaults")
        if isinstance(defaults, dict):
            faces.append((("runtime_defaults", "default_face"), "基本表情", defaults.get("default_face")))
        turns = plot.get("turns")
        for ti, turn in enumerate(turns if isinstance(turns, list) else []):
            if not isinstance(turn, dict) or turn.get("speaker") != "robot":
                continue
            label = f"ロボ発話 {ti + 1}"
            for si, segment in enumerate(turn.get("segments") or []):
                if not isinstance(segment, dict) or segment.get("type") != "sentence":
                    continue
                path = ("turns", ti, "segments", si, "voice")
                voice = segment.get("voice")
                if is_blank(voice):
                    voice = {}
                if isinstance(voice, dict) and "params" in voice:
                    return RepairIssue(path, f"{label}・音声 {si + 1}の声質", "旧形式の声質データです", "voice")
                try:
                    validated_voice_params(voice)
                except (TypeError, ValueError) as exc:
                    return RepairIssue(path, f"{label}・音声 {si + 1}の声質", str(exc), "voice")
            for bi, behavior in enumerate(turn.get("behaviors") or []):
                if not isinstance(behavior, dict):
                    continue
                path = ("turns", ti, "behaviors", bi)
                kind = behavior.get("type")
                if kind not in SUPPORTED_BEHAVIOR_TYPES:
                    return RepairIssue(path, f"{label}・動作 {bi + 1}", f"未対応の動作要素です: {kind}", "behavior")
                if kind == "nod":
                    if all(is_blank(behavior.get(key)) for key in ("strength", "amplitude", "motion_duration_ms", "times")):
                        continue
                    try:
                        normalize_nod(behavior)
                        if any(key in behavior for key in ("amplitude", "motion_duration_ms", "times")):
                            return RepairIssue(path, f"{label}・うなづき", "数値を直接保存する旧形式です。小・小（ゆっくり1回）・中・大から選んでください", "nod")
                    except (ValueError, TypeError) as exc:
                        return RepairIssue(path, f"{label}・うなづき", str(exc), "nod")
                if kind == "face":
                    faces.append((path + ("face",), f"{label}・表情", behavior.get("face")))
                try:
                    behavior_to_event(behavior)
                except (ValueError, TypeError, KeyError, DialogueConversionError) as exc:
                    if kind != "face":
                        return RepairIssue(path, f"{label}・動作 {bi + 1}", str(exc), "behavior")
        # Use the full validator below for exact emotion and axis validation.
        for path, label, face in faces:
            if isinstance(face, dict) and (face.get("type") == "axis" or "commands" in face or "command" in face):
                return RepairIssue(path, label, "旧形式の表情データです。使用する表情・レベルを指定してください", "face")
            try:
                face_spec_to_conversation_face(face)
            except (ValueError, TypeError, KeyError, DialogueConversionError) as exc:
                return RepairIssue(path, label, str(exc), "face")
    try:
        validate(copy.deepcopy(plot))
    except Exception as exc:
        return RepairIssue((), "会話データ", str(exc))
    return None


def make_repair_entry(before, after, changes):
    return {
        "id": f"repair_{uuid4().hex}", "operation": "repair", "user_request": "",
        "summary": "旧形式・不正な設定を画面で修正", "changes": copy.deepcopy(changes),
        "before_snapshot": copy.deepcopy(before), "after_snapshot": copy.deepcopy(after),
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
