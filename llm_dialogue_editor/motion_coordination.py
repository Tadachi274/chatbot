def validate_direction_coordination(behaviors):
    """Direction gestures use the neck; no matching gaze event is required."""
    for behavior in behaviors:
        if behavior.get("purpose") != "indicate_direction":
            continue
        if behavior.get("type") != "head_motion":
            raise ValueError("方向提示はhead_motionのAU33〜35で指定してください")
