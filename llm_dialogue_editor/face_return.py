from ..conversation_tool.config import DEFAULT_PAUSE_DURATION, DEFAULT_SENTENCE_DURATION
from .emotion_catalog import emotion_catalog
from .face_adjustment import resolve_face_adjustment
from .optional_fields import optional_face


STEP_SEC = 0.4
MIN_STEP_SEC = 0.3
EXCLUDED_AXES = {"32", "33", "34", "35"}


def face_identity(face):
    face = optional_face(face) or {}
    emotion = "neutral" if face.get("type") == "neutral" else face.get("emotion")
    overlay = face.get("smile_overlay") or {}
    return (emotion, int(face.get("level", 1)), face.get("axis_deltas") or {},
            int(overlay.get("level", 3)) if overlay.get("enabled") else None)


def return_steps(source, default):
    emotion, level, _, overlay = face_identity(source)
    if not emotion or not face_identity(default)[0]:
        return []
    if level - 1 in emotion_catalog().get(emotion, ()):
        lower = optional_face({"type": "emotion", "emotion": emotion, "level": level - 1,
                               "smile_overlay": {"enabled": False}})
        steps = [lower]
        if "smile" in emotion.lower() or overlay is not None:
            steps.append({**default, "smile_overlay": {"enabled": True, "level": 1}})
        return steps

    def axes(face):
        name, level, deltas, _ = face_identity(face)
        return resolve_face_adjustment({"emotion": name, "level": level,
                                        "axis_deltas": deltas})["resolved_axes"]

    before, after = axes(source), axes(default)
    common = [axis for axis in before if axis in after and axis not in EXCLUDED_AXES]
    if not any(before[axis] != after[axis] for axis in common):
        return []
    return [
        {"type": "axis", "axes": {axis: round(before[axis] + (after[axis] - before[axis]) * fraction)
                                   for axis in common},
         "smile_overlay": {"enabled": False}}
        for fraction in (1 / 3, 2 / 3)
    ]


def planned_behaviors(turn, default):
    """Derive face events without writing generated steps into the plot or LLM input."""
    behaviors = turn.get("behaviors", [])
    if turn.get("speaker") != "robot" or not face_identity(default)[0]:
        return behaviors
    end_of_turn = sum(float(item.get("duration_sec", DEFAULT_PAUSE_DURATION if item["type"] == "pause"
                                else DEFAULT_SENTENCE_DURATION)) for item in turn.get("segments", []))
    faces = sorted((b for b in behaviors if b["type"] == "face"), key=lambda b: float(b.get("start_sec", 0)))
    result = [b for b in behaviors if b["type"] != "face"]
    for index, original in enumerate(faces):
        start = float(original.get("start_sec", 0))
        following = faces[index + 1] if index + 1 < len(faces) else None
        deadline = min(end_of_turn, float(following.get("start_sec", 0))) if following else end_of_turn
        duration = float(original.get("duration_sec", 1))
        end = min(start + duration, deadline)
        face = original["face"]
        # Explicit changes own their start time, even when the previous event overlaps.
        result.append({**original, "duration_sec": max(0, round(end - start, 6))})
        if face_identity(face) == face_identity(default) or start >= end:
            continue
        gap = round(deadline - end, 6)
        steps = return_steps(face, default) if gap >= MIN_STEP_SEC else []
        steps = [step for step in steps if face_identity(step) != face_identity(default)
                 or step["type"] == "axis"]
        count = min(len(steps), int((gap + 1e-8) / MIN_STEP_SEC))
        step_sec = min(STEP_SEC, gap / count) if count else 0

        def event(stage, spec, at, length):
            return {"id": f"{original.get('id') or index}:return:{stage}", "type": "face",
                    "face_return": stage, "face": spec, "start_sec": round(at, 6),
                    "duration_sec": round(length, 6)}

        for step in steps[:count]:
            result.append(event("intermediate", step, end, step_sec))
            end += step_sec
        # The next explicit basic face already supplies the return command.
        if deadline - end > 1e-6 or following is None:
            result.append(event("default", default, end, deadline - end))
    return sorted(result, key=lambda b: (float(b.get("start_sec", 0)), b["type"] != "face"))
