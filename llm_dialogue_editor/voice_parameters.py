import math

from ..conversation_tool.config import (
    VOICE_BASE_PARAMS,
    VOICE_RANGE,
    VOICE_CONTROL_RANGE,
    VOICE_FRIENDLY_MAP,
    VOICE_RELIABLE_MAP,
    VOICE_CALM_MAP,
    VOICE_TENSION_MAP,
    VOICE_IMPATIENCE_MAP,
    VOICE_SORRY_MAP,
    VOICE_ENERGETIC_MAP,
)


def voice_reference_context():
    mappings = {
        "親しみ": VOICE_FRIENDLY_MAP,
        "信頼性": VOICE_RELIABLE_MAP,
        "淡々さ": VOICE_CALM_MAP,
        "テンション": VOICE_TENSION_MAP,
        "焦り": VOICE_IMPATIENCE_MAP,
        "申し訳ない": VOICE_SORRY_MAP,
        "元気": VOICE_ENERGETIC_MAP,
    }
    return {
        "defaults": dict(VOICE_BASE_PARAMS),
        "ranges": dict(VOICE_RANGE),
        "abstract_control_range": VOICE_CONTROL_RANGE,
        "abstract_control_baseline": 1.0,
        "abstract_control_target": 1.5,
        "abstract_mappings": {
            label: {key: {"baseline": base, "target": target} for key, (base, target) in mapping.items()}
            for label, mapping in mappings.items()
        },
        "combination_formula": "default + sum((target - baseline) * (control - 1.0) / 0.5)",
        "perceptual_feedback": {
            "source": "利用者の試聴によるフィードバック",
            "parameters": ["joy", "anger", "sadness"],
            "observation": "0.04等の小数第二位の感情値や、その程度の小さな増減では、変化をほぼ実感できないことがある。小さい数値差を出しただけで、要望どおりの声の変化ができたとは扱わない。",
            "adjustment_guidance": "感情の変化を求められた場合はabstract_mappingsのtargetの大きさを参考に、聞いて比較しやすい変化量を選ぶ。抽象値を基準1.0のごく近くに置いた微小な補間だけで済ませない。明示された微調整の要望や過去の条件は尊重し、不要な感情は0のままでよい。",
            "scope": "全話者共通の検証済み知覚閾値ではなく、この利用者の評価に基づく指針。速度・高さ・抑揚を同じ刻みで丸める指示ではない。",
        },
    }


def validated_voice_params(voice):
    if not isinstance(voice, dict):
        raise ValueError("voiceはJSON objectで指定してください")
    params = dict(VOICE_BASE_PARAMS)
    for key, (minimum, maximum) in VOICE_RANGE.items():
        value = voice.get(key)
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        try:
            number = float(value)
        except (ValueError, TypeError, OverflowError) as exc:
            raise ValueError(f"voice.{key}は数値で指定してください: {value}") from exc
        if isinstance(value, bool) or not math.isfinite(number) or not minimum <= number <= maximum:
            raise ValueError(f"voice.{key}={value}は範囲外です。許容範囲は{minimum}〜{maximum}、基準値は{VOICE_BASE_PARAMS[key]}です")
        params[key] = number
    return params
