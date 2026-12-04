import copy
import json
from pathlib import Path

from .emotion_catalog import emotion_catalog, validate_emotion


BASE_DIR = Path(__file__).resolve().parent


def actuator_semantics():
    return json.loads((BASE_DIR / "actuator_semantics.json").read_text(encoding="utf-8"))


def head_actuator_semantics():
    axes = actuator_semantics()["axes"]
    return {axis: axes[axis] for axis in ("33", "34", "35")}


def preset_axes(emotion, level):
    validate_emotion(emotion, level)
    data = json.loads((BASE_DIR / "face_presets.json").read_text(encoding="utf-8"))
    try:
        return copy.deepcopy(data["presets"][emotion][str(level)]["axes"])
    except KeyError as exc:
        raise ValueError(f"JSON基準表情がありません: {emotion} {level}") from exc


def resolve_face_adjustment(face):
    base = preset_axes(face["emotion"], face.get("level", 1))
    deltas = face.get("axis_deltas") or {}
    if not isinstance(deltas, dict):
        raise ValueError("axis_deltas は軸番号と整数差分のobjectで指定してください")
    semantics = actuator_semantics()["axes"]
    result = {}
    for axis, value in base.items():
        if axis == "32":
            continue
        if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 255:
            raise ValueError(f"{face['emotion']} {face.get('level', 1)} の基準軸{axis}が不正です: {value}")
        result[axis] = value
    for raw_axis, delta in deltas.items():
        axis = str(raw_axis)
        if axis not in semantics or not semantics[axis]["adjustable"]:
            raise ValueError(f"軸{axis}は未確認、または調整対象外です")
        if not isinstance(delta, int) or isinstance(delta, bool):
            raise ValueError(f"軸{axis}の差分は整数で指定してください: {delta}")
        target = result[axis] + delta
        if not 0 <= target <= 255:
            raise ValueError(f"軸{axis}の基準値{result[axis]}+差分{delta}={target}が0〜255の範囲外です")
        result[axis] = target
    return {"base_axes": base, "resolved_axes": result}


def plot_faces(plot):
    default = (plot.get("runtime_defaults") or {}).get("default_face")
    if isinstance(default, dict):
        yield ("default",), default
    for turn_index, turn in enumerate(plot.get("turns", [])):
        for index, behavior in enumerate(turn.get("behaviors", [])):
            face = behavior.get("face")
            if behavior.get("type") == "face" and isinstance(face, dict):
                yield (turn.get("id") or turn_index, behavior.get("id") or index), face


def preserve_preset_axis_deltas(before, after):
    existing = dict(plot_faces(before))
    for key, face in plot_faces(after):
        original = existing.get(key, {})
        original_deltas = original.get("axis_deltas") or {}
        same_preset = (face.get("type"), face.get("emotion"), str(face.get("level", 1))) == (
            original.get("type"), original.get("emotion"), str(original.get("level", 1)))
        allowed = original_deltas if same_preset else {}
        updated = face.get("axis_deltas")
        if updated and updated != allowed:
            raise ValueError("表情プリセットの選択では、新しい軸差分を追加・変更できません")
        if allowed:
            face["axis_deltas"] = copy.deepcopy(allowed)


def face_adjustment_context(plot):
    selected = {}
    for _, face in plot_faces(plot):
        if face.get("type") != "emotion":
            continue
        emotion, level = face["emotion"], face.get("level", 1)
        selected[f"{emotion}:{level}"] = {
            "base_axes": {axis: value for axis, value in preset_axes(emotion, level).items() if axis != "32"},
            "current_deltas": face.get("axis_deltas") or {},
        }
    stored = json.loads((BASE_DIR / "face_presets.json").read_text(encoding="utf-8"))["presets"]
    # A shared axis order avoids repeating axis keys for every emotion/level.
    axis_order = [str(axis) for axis in range(1, 36) if axis != 32]
    presets = {}
    for emotion, levels in emotion_catalog().items():
        presets[emotion] = {}
        for level in levels:
            try:
                axes = stored[emotion][str(level)]["axes"]
                presets[emotion][str(level)] = [axes[axis] for axis in axis_order]
            except KeyError as exc:
                raise ValueError(f"JSON基準表情がありません: {emotion} {level}") from exc
    return {
        "actuators": actuator_semantics(),
        "current_presets": selected,
        "all_preset_baselines": {"axis_order": axis_order, "presets": presets},
    }
