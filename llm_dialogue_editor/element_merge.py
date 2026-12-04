"""Strict, side-effect-free integration of element-owned partial LLM results.

Segmentation takes the plot *before* language editing as its source. Conflicting
voices are exposed as source_voice_context=[{source_segment_id, text, voice}].
Normalization (including nod normalization) and final plot validation belong to
the caller. Summary, changes, and language_guidelines are accepted annotations,
never plot data.
"""

import copy
import math
from uuid import uuid4

from .head_tracking import head_tracking_mode
from .plot_defaults import BASE_VOICE, sentence, pause, robot_turn, user_turn
from .voice_parameters import validated_voice_params


def _object(value, allowed, required=()):
    if not isinstance(value, dict):
        raise ValueError("Expected an object")
    if set(value) - set(allowed) or set(required) - set(value):
        raise ValueError("Unknown or missing fields: " + repr(value.keys()))
    return value


def _list(value):
    if not isinstance(value, list):
        raise ValueError("Expected an array")
    return value


def _id(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected a nonempty ID")
    return value


def _text(value):
    if not isinstance(value, str) or not value:
        raise ValueError("Expected nonempty text")
    return value


def _index(items, key="id"):
    result = {}
    for position, item in enumerate(_list(items)):
        if not isinstance(item, dict):
            raise ValueError("Expected an object with an ID")
        try:
            identifier = _id(item.get(key))
        except ValueError as exc:
            raise ValueError(f"{key}[{position}]が未指定または空です。既存の対象IDを指定してください") from exc
        if identifier in result:
            raise ValueError("Duplicate ID: " + identifier)
        result[identifier] = item
    return result


def _target(index, identifier):
    _id(identifier)
    if identifier not in index:
        raise ValueError("Unknown or wrong-owner ID: " + identifier)
    return index[identifier]


def _turns(plot):
    if not isinstance(plot, dict):
        raise ValueError("Expected a plot")
    turns = _index(plot.get("turns"))
    for turn in turns.values():
        if turn.get("speaker") not in ("robot", "user"):
            raise ValueError("Unknown speaker")
        _index(turn.get("segments", []))
        _index(turn.get("behaviors", []))
    return turns


def _sentences(turn):
    return [s for s in turn.get("segments", []) if s.get("type") == "sentence"]


def _turn_text(turn):
    return "".join(s["text"] for s in _sentences(turn))


def _number(value, positive=False):
    try:
        valid = (not isinstance(value, bool) and isinstance(value, (int, float))
                 and math.isfinite(value) and value >= 0 and (not positive or value > 0))
    except (OverflowError, TypeError, ValueError):
        valid = False
    if not valid:
        raise ValueError("Time/value must be finite and within bounds")
    return value


def _result(result, allowed, required=()):
    return _object(result, set(allowed) | {"summary", "changes", "language_guidelines"}, required)


def merge_language(plot, result, allow_structure_change=False):
    """Patch existing words by ID; structure edits require separate authorization."""
    turns = _turns(plot)
    _result(result, {"turns", "deleted_turn_ids", "turn_order"}, {"turns"})
    updates = _index(result["turns"])
    deleted = result.get("deleted_turn_ids", [])
    if not isinstance(deleted, list) or any(not isinstance(i, str) for i in deleted) or len(deleted) != len(set(deleted)):
        raise ValueError("deleted_turn_ids must contain unique IDs")
    if any(i not in turns for i in deleted) or set(deleted) & set(updates):
        raise ValueError("Deleted IDs must exist and cannot also be updated")
    new_ids = set(updates) - set(turns)
    explicit_order = result.get("turn_order")
    initial = not turns
    if not initial and not allow_structure_change and (deleted or new_ids or explicit_order is not None):
        raise ValueError("通常の修正では追加・削除・並べ替えはできません。明示的な構成変更が必要です")
    if initial:
        if deleted:
            raise ValueError("Initial dialogue cannot delete turns")
        order = list(updates) if explicit_order is None else explicit_order
    else:
        order = [identifier for identifier in turns if identifier not in deleted]
        if new_ids and explicit_order is None:
            raise ValueError("追加発話の位置をturn_orderで明示してください")
        if explicit_order is not None:
            order = explicit_order
    expected = (set(turns) - set(deleted)) | set(updates)
    if (not isinstance(order, list) or any(not isinstance(i, str) for i in order)
            or len(order) != len(set(order)) or set(order) != expected):
        raise ValueError("turn_orderには削除されない全発話と追加発話を過不足なく指定してください")
    merged = copy.deepcopy(plot)
    merged["turns"] = []
    previous_speaker = None
    for identifier in order:
        update = updates.get(identifier)
        if update is None:
            turn = copy.deepcopy(turns[identifier])
            if turn["speaker"] == previous_speaker:
                raise ValueError("Dialogue speakers must alternate")
            previous_speaker = turn["speaker"]
            merged["turns"].append(turn)
            continue
        _object(update, {"id", "speaker", "text"}, {"id", "speaker", "text"})
        text = _text(update["text"])
        speaker = update["speaker"]
        if speaker not in ("robot", "user") or speaker == previous_speaker:
            raise ValueError("Dialogue speakers must be valid and alternate")
        previous_speaker = speaker
        if identifier in turns and speaker != turns[identifier]["speaker"]:
            raise ValueError("Language cannot change a speaker")
        if identifier in turns:
            turn = copy.deepcopy(turns[identifier])
        elif speaker == "robot":
            turn = robot_turn(identifier, text, "")
            turn["segments"][0]["id"] = str(uuid4())
        else:
            turn = user_turn(identifier, text)
        if speaker == "user":
            turn["text"] = text
        elif text != _turn_text(turn):
            prior = _sentences(turn)
            voice = prior[0].get("voice", BASE_VOICE) if prior else BASE_VOICE
            turn["segments"] = [sentence(str(uuid4()), text, voice=copy.deepcopy(voice))]
        merged["turns"].append(turn)
    return merged


def _spans(turn):
    offset = 0
    spans = []
    for segment in _sentences(turn):
        end = offset + len(segment["text"])
        spans.append((offset, end, segment))
        offset = end
    return spans


def merge_segmentation(source_plot, plot, result):
    """Split current words verbatim using lineage from the pre-language plot.

    With unchanged words, source IDs must exactly match character overlaps in
    source order. With edited words, lineage must name known same-turn sources.
    Pauses are reused only between two still-adjacent, unchanged sentences.
    """
    sources, turns = _turns(source_plot), _turns(plot)
    if any(sources[k]["speaker"] != t["speaker"] for k, t in turns.items() if k in sources):
        raise ValueError("Source and language turn identities must match")
    _result(result, {"turns"}, {"turns"})
    updates = _index(result["turns"], "turn_id")
    robots = {key for key, t in turns.items() if t["speaker"] == "robot"}
    if set(updates) != robots:
        raise ValueError("Segmentation must contain exactly all robot turns")
    merged = copy.deepcopy(plot)
    for turn in merged["turns"]:
        if turn["speaker"] != "robot":
            continue
        source = sources.get(turn["id"], {"segments": []})
        update = updates[turn["id"]]
        _object(update, {"turn_id", "segments"}, {"turn_id", "segments"})
        specs = _list(update["segments"])
        spans = _spans(source)
        source_ids = _index(_sentences(source))
        same_text = _turn_text(source) == _turn_text(turn)
        offset, segments, reused_ids = 0, [], set()
        for spec in specs:
            _object(spec, {"text", "source_segment_ids", "communicative_function", "topic", "discourse_group"},
                    {"text", "source_segment_ids", "communicative_function", "topic", "discourse_group"})
            text = _text(spec["text"])
            ids = _list(spec["source_segment_ids"])
            if len({_id(i) for i in ids}) != len(ids):
                raise ValueError("Source IDs must be unique")
            originals = [_target(source_ids, i) for i in ids]
            if source_ids and not originals:
                raise ValueError("Retained turns require known source lineage")
            end = offset + len(text)
            if same_text:
                overlaps = [s["id"] for start, stop, s in spans if start < end and stop > offset]
                if ids != overlaps:
                    raise ValueError("Source IDs must match exact character overlap")
            unchanged = next((s for start, stop, s in spans
                              if (not same_text or (start == offset and stop == end))
                              and s["text"] == text and ids == [s["id"]]), None)
            if unchanged is not None:
                if unchanged["id"] in reused_ids:
                    raise ValueError("Duplicate reused segment ID")
                reused_ids.add(unchanged["id"])
                segment = copy.deepcopy(unchanged)
            else:
                current = _sentences(turn)
                baseline = (originals or current or [{"voice": BASE_VOICE}])[0].get("voice", BASE_VOICE)
                segment = sentence(str(uuid4()), text, voice=copy.deepcopy(baseline))
                if any(s.get("voice", BASE_VOICE) != baseline for s in originals[1:]):
                    segment["source_voice_context"] = [
                        {"source_segment_id": s["id"], "text": s["text"],
                         "voice": copy.deepcopy(s.get("voice", BASE_VOICE))} for s in originals]
            segment["source_segment_ids"] = list(ids)
            for key in ("communicative_function", "topic", "discourse_group"):
                if key in spec:
                    if not isinstance(spec[key], str) or not spec[key].strip():
                        raise ValueError(key + " must be nonblank text")
                    segment[key] = spec[key]
            segments.append(segment)
            offset = end
        if not segments or "".join(s["text"] for s in segments) != _turn_text(turn):
            raise ValueError("Segmentation must preserve current robot text exactly")
        prior_segments = source.get("segments", [])
        gaps = {}
        for left, right in zip(_sentences(source), _sentences(source)[1:]):
            a, b = prior_segments.index(left), prior_segments.index(right)
            gaps[(left["id"], right["id"])] = prior_segments[a + 1:b]
        rebuilt = []
        for segment in segments:
            if rebuilt:
                rebuilt.extend(copy.deepcopy(gaps.get((rebuilt[-1]["id"], segment["id"]), [])))
            rebuilt.append(segment)
        turn["segments"] = rebuilt
    return merged


def _voice(voice):
    _object(voice, BASE_VOICE)
    for key, value in voice.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("Voice values must be numbers: " + key)
    return validated_voice_params(voice)


def _behavior_times(behavior):
    for key in ("start_sec", "duration_sec"):
        if key in behavior:
            _number(behavior[key], positive=key == "duration_sec")


def _replace_behaviors(turn, updates, kinds):
    updates = copy.deepcopy(_list(updates))
    for position, behavior in enumerate(updates):
        if not isinstance(behavior, dict):
            raise ValueError(f"turn_id={turn['id']} behaviors[{position}]はオブジェクトで指定してください")
        # New behaviors have no caller-owned ID; existing supplied IDs stay immutable.
        if behavior.get("id") is None or behavior.get("id") == "":
            behavior["id"] = str(uuid4())
    _index(updates)
    for behavior in updates:
        kind = behavior.get("type")
        common = {"id", "type", "start_sec", "duration_sec", "reason", "label"}
        payload = {
            "face": {"face"}, "gaze": {"direction", "purpose"},
            "nod": {"amplitude", "motion_duration_ms", "times", "strength", "phase"},
            "head_motion": {"axes", "velocity", "priority"},
        }
        if not isinstance(kind, str) or kind not in kinds:
            raise ValueError("Behavior belongs to another element or is unsupported")
        _object(behavior, common | payload[kind], {"id", "type"})
        _behavior_times(behavior)
        # Full face/actuator/nod semantic validation remains the caller's job.
        if kind == "face" and not isinstance(behavior.get("face"), dict):
            raise ValueError("Face behavior requires a face object")
    kept = [b for b in turn.get("behaviors", []) if b.get("type") not in kinds]
    if set(_index(kept)) & set(_index(updates)):
        raise ValueError("Behavior ID belongs to a preserved element")
    turn["behaviors"] = kept + copy.deepcopy(updates)


def _timing(turn, update):
    if "response_timing" in update:
        timing = _object(update["response_timing"], {"silence_hold_sec", "additional_delay_sec", "reason"})
        for key in ("silence_hold_sec", "additional_delay_sec"):
            if key in timing:
                _number(timing[key], positive=key == "silence_hold_sec")
        if "reason" in timing and not isinstance(timing["reason"], str):
            raise ValueError("Timing reason must be text")
        turn.setdefault("response_timing", {}).update(copy.deepcopy(timing))
    if "pauses" in update:
        sentences = _sentences(turn)
        eligible = {s["id"] for s in sentences[:-1]}
        pauses = _index(update["pauses"], "after_segment_id")
        for identifier, spec in pauses.items():
            _object(spec, {"after_segment_id", "duration_sec"}, {"after_segment_id", "duration_sec"})
            if identifier not in eligible:
                raise ValueError("Pause must follow a non-final sentence in this turn")
            _number(spec["duration_sec"])
        rebuilt = []
        for segment in sentences:
            rebuilt.append(segment)
            if segment["id"] in pauses:
                rebuilt.append(pause(str(uuid4()), pauses[segment["id"]]["duration_sec"]))
        turn["segments"] = rebuilt
    if "behaviors" in update:
        existing = _index(turn.get("behaviors", []))
        for identifier, spec in _index(update["behaviors"]).items():
            _object(spec, {"id", "start_sec", "duration_sec"}, {"id"})
            behavior = _target(existing, identifier)
            _behavior_times(spec)
            behavior.update(copy.deepcopy(spec))


def merge_element(plot, element, result):
    """Apply voice, face (alias expression), motion, or timing owned deltas.

    Partial turn/segment lists are allowed; omitted targets are untouched. Voice
    updates require all seven parameters. Changed voice invalidates audio,
    but never the sentence ID. Explicit behavior/pauses lists replace that lane.
    """
    _turns(plot)
    if element == "expression":
        element = "face"
    if element not in ("voice", "face", "motion", "timing"):
        raise ValueError("Unknown element")
    allowed = {"voice": {"segments"}, "face": {"default_face", "turns"},
               "motion": {"head_tracking", "turns"}, "timing": {"turns"}}[element]
    _result(result, allowed, {"segments"} if element == "voice" else ())
    merged = copy.deepcopy(plot)
    targets = _turns(merged)
    if element == "voice":
        seen = set()
        for spec in _list(result["segments"]):
            _object(spec, {"turn_id", "segment_id", "voice"}, {"turn_id", "segment_id", "voice"})
            turn = _target(targets, spec["turn_id"])
            if turn["speaker"] != "robot":
                raise ValueError("Voice target must be robot")
            segment = _target(_index(_sentences(turn)), spec["segment_id"])
            pair = (turn["id"], segment["id"])
            if pair in seen:
                raise ValueError("Duplicate voice target")
            seen.add(pair)
            _object(spec["voice"], BASE_VOICE, BASE_VOICE)
            _voice(spec["voice"])
            voice = _voice({**segment.get("voice", {}), **spec["voice"]})
            if voice != _voice(segment.get("voice", {})):
                segment.pop("audio", None)
            segment["voice"] = voice
            segment.pop("source_voice_context", None)
        return merged
    if "default_face" in result:
        if result["default_face"] is not None and not isinstance(result["default_face"], dict):
            raise ValueError("default_face must be an object or null")
        merged.setdefault("runtime_defaults", {})["default_face"] = copy.deepcopy(result["default_face"])
    if "head_tracking" in result:
        merged.setdefault("runtime_defaults", {})["head_tracking"] = head_tracking_mode(result["head_tracking"])
    for identifier, spec in _index(result.get("turns", []), "turn_id").items():
        turn = _target(targets, identifier)
        fields = {"face": {"behaviors"}, "motion": {"head_tracking", "behaviors"},
                  "timing": {"response_timing", "pauses", "behaviors"}}[element]
        _object(spec, fields | {"turn_id"}, {"turn_id"})
        if turn["speaker"] != "robot" and (element != "motion" or "behaviors" in spec):
            raise ValueError("Element target must be robot")
        if element == "timing":
            _timing(turn, spec)
        else:
            if "head_tracking" in spec:
                turn["head_tracking"] = head_tracking_mode(spec["head_tracking"])
            if "behaviors" in spec:
                _replace_behaviors(turn, spec["behaviors"], {"face"} if element == "face" else {"gaze", "nod", "head_motion"})
    return merged
