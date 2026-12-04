from .config import DEFAULT_TTS_SEGMENT_GAP_SEC


def with_default_audio_gaps(segments):
    result = []
    used_ids = {segment.get("id") for segment in segments if isinstance(segment, dict)}
    for index, segment in enumerate(segments):
        if (
            result
            and isinstance(result[-1], dict)
            and result[-1].get("type") == "sentence"
            and isinstance(segment, dict)
            and segment.get("type") == "sentence"
        ):
            base_id = f"{result[-1].get('id', index - 1)}_audio_gap_{segment.get('id', index)}"
            gap_id = base_id
            suffix = 1
            while gap_id in used_ids:
                gap_id = f"{base_id}_{suffix}"
                suffix += 1
            used_ids.add(gap_id)
            result.append({"id": gap_id, "type": "pause", "duration_sec": DEFAULT_TTS_SEGMENT_GAP_SEC})
        result.append(segment)
    return result
