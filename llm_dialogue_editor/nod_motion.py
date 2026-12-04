from .config import NOD_PRESETS


def nod_strength(behavior):
    strength = behavior.get("strength")
    aliases = {"小": "small", "中": "normal", "大": "large", "medium": "normal"}
    if strength is not None and str(strength).strip():
        key = aliases.get(strength, strength)
        if key not in NOD_PRESETS:
            raise ValueError(f"未知のうなづきの段階です: {strength}")
        return key
    # Historical amplitudes identify presets; saved timing/count never overrides config.
    legacy_strengths = {7: "small", 10: "normal", 15: "large"}
    amplitude = behavior.get("amplitude")
    try:
        key = legacy_strengths.get(float(amplitude))
    except (ValueError, TypeError):
        key = None
    if key is None:
        raise ValueError(f"旧形式のうなづきの振幅を段階に変換できません: {amplitude}。strengthをsmall/small_one/normal/largeで指定してください")
    return key


def normalize_nod(behavior):
    result = dict(behavior)
    result["strength"] = nod_strength(behavior)
    if "phase" in result and result["phase"] not in ("acknowledgment", "response_onset"):
        raise ValueError(f"未知のうなづきのフェーズです: {result['phase']}")
    for field in ("amplitude", "motion_duration_ms", "times", "priority"):
        result.pop(field, None)
    return result


def nod_parameters(behavior):
    return dict(NOD_PRESETS[nod_strength(behavior)])
