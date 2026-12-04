from difflib import SequenceMatcher

from .face_return import face_identity
from .voice_parameters import validated_voice_params


def aligned_items(before, after, kind):
    """Match stable IDs first, then pair replacements of the same kind."""
    def keys(items):
        return [(kind(item), item.get("id")) for item in items]

    matcher = SequenceMatcher(a=keys(before), b=keys(after), autojunk=False)
    for operation, a, b, c, d in matcher.get_opcodes():
        if operation == "equal":
            yield from zip(range(a, b), range(c, d))
            continue
        fallback = SequenceMatcher(a=list(map(kind, before[a:b])),
                                   b=list(map(kind, after[c:d])), autojunk=False)
        for tag, i, j, k, l in fallback.get_opcodes():
            if tag == "equal":
                yield from zip(range(a + i, a + j), range(c + k, c + l))
            else:
                yield from ((index, None) for index in range(a + i, a + j))
                yield from ((None, index) for index in range(c + k, c + l))


def segment_starts(segments):
    starts = []
    start = 0.0
    for segment in segments:
        starts.append(round(start, 6))
        start += float(segment.get("duration_sec", 0.8))
    return starts


def behavior_value(behavior):
    kind = behavior["type"]
    if kind == "face":
        face = behavior["face"]
        if face["type"] == "axis":
            return face["axes"]
        return face_identity(face)
    keys = {"gaze": ("direction",), "nod": ("strength",),
            "head_motion": ("axes", "velocity", "priority")}.get(kind, ())
    return tuple(behavior.get(key) for key in keys)


def turn_changes(before, after):
    left, right = before or {}, after or {}
    changes = [{lane: set() for lane in ("segments", "voice", "behaviors")} for _ in range(2)]
    segments = [turn.get("segments", []) for turn in (left, right)]
    starts = list(map(segment_starts, segments))
    for i, j in aligned_items(*segments, kind=lambda value: value["type"]):
        indices = (i, j)
        values = [items[index] if index is not None else None for items, index in zip(segments, indices)]
        timing = [(positions[index], float(value.get("duration_sec", 0.8))) if value else None
                  for positions, index, value in zip(starts, indices, values)]
        if timing[0] != timing[1] or (values[0] or {}).get("text") != (values[1] or {}).get("text"):
            for change, index in zip(changes, indices):
                if index is not None:
                    change["segments"].add(index)
        voices = [validated_voice_params(value.get("voice") or {}) if value and value["type"] == "sentence"
                  else None for value in values]
        if voices[0] != voices[1]:
            for change, index, voice in zip(changes, indices, voices):
                if voice is not None:
                    change["voice"].add(index)
    behaviors = [turn.get("behaviors", []) for turn in (left, right)]
    for i, j in aligned_items(*behaviors, kind=lambda value: (value["type"], value.get("face_return"))):
        def value(items, index):
            if index is not None:
                event = items[index]
                return (float(event.get("start_sec", 0)), float(event.get("duration_sec", 0.8)),
                        behavior_value(event))
        if value(behaviors[0], i) != value(behaviors[1], j):
            for change, index in zip(changes, (i, j)):
                if index is not None:
                    change["behaviors"].add(index)
    return changes
