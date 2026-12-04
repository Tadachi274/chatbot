import copy


DISCOURSE_FIELDS = ("communicative_function", "topic", "discourse_group")


def discourse_boundaries(plot):
    boundaries = []
    for turn in plot.get("turns", []):
        if turn.get("speaker") != "robot":
            continue
        previous = None
        elapsed = 0.0
        pause = 0.0
        for segment in turn.get("segments", []):
            duration = float(segment.get("duration_sec", 0))
            if segment.get("type") == "pause":
                pause += duration
            elif segment.get("type") == "sentence":
                if previous is not None:
                    left, right = previous.get("discourse_group"), segment.get("discourse_group")
                    kind = "unclassified"
                    if left and right:
                        kind = "within_group" if left == right else "group_transition"
                    boundaries.append({"turn_id": turn.get("id"), "left_segment_id": previous.get("id"),
                                       "right_segment_id": segment.get("id"), "kind": kind,
                                       "pause_sec": pause, "right_start_sec": elapsed})
                previous = segment
                pause = 0.0
            elapsed += duration
    return boundaries


def restore_discourse_annotations(plot, previous_plot):
    """Text owns the labels; later elements retain them without reclassification."""
    plot = copy.deepcopy(plot)
    previous = {
        (turn.get("id"), segment.get("id")): segment
        for turn in previous_plot.get("turns", []) if turn.get("speaker") == "robot"
        for segment in turn.get("segments", []) if segment.get("type") == "sentence"
    }
    for turn in plot.get("turns", []):
        for segment in turn.get("segments", []):
            if segment.get("type") != "sentence":
                continue
            original = previous.get((turn.get("id"), segment.get("id")))
            if original is None:
                continue
            for key in DISCOURSE_FIELDS:
                if key in original:
                    segment[key] = copy.deepcopy(original[key])
                else:
                    segment.pop(key, None)
    return plot
