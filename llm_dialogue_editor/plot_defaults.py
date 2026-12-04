from datetime import datetime

from ..conversation_tool.config import VOICE_BASE_PARAMS

from .config import (
    DEFAULT_MIC_VOLUME_THRESHOLD,
    DEFAULT_ROBOT_RESPONSE_DELAY_SEC,
    DEFAULT_ROBOT_RESPONSE_SILENCE_HOLD_SEC,
    DEFAULT_SCENE_ID,
    DEFAULT_SCENE_LABEL,
    DEFAULT_SILENCE_HOLD_SEC,
)


BASE_VOICE = dict(VOICE_BASE_PARAMS)


def response_timing(silence_hold=None, delay=None, reason="標準の返答タイミング"):
    return {
        "silence_hold_sec": float(silence_hold if silence_hold is not None else DEFAULT_ROBOT_RESPONSE_SILENCE_HOLD_SEC),
        "additional_delay_sec": float(delay if delay is not None else DEFAULT_ROBOT_RESPONSE_DELAY_SEC),
        "reason": reason,
    }


def sentence(segment_id, text, duration=1.8, voice=None):
    return {
        "id": segment_id,
        "type": "sentence",
        "text": text,
        "duration_sec": float(duration),
        "voice": dict(voice or BASE_VOICE),
    }


def pause(segment_id, duration=0.8):
    return {
        "id": segment_id,
        "type": "pause",
        "duration_sec": float(duration),
    }


def robot_turn(turn_id, text, intention, silence_hold=None, delay=None, voice=None):
    return {
        "id": turn_id,
        "speaker": "robot",
        "intention": intention,
        "response_timing": response_timing(silence_hold, delay, intention),
        "segments": [
            sentence(f"{turn_id}_s001", text, voice=voice),
        ],
        "behaviors": [],
    }


def user_turn(turn_id, text):
    return {
        "id": turn_id,
        "speaker": "user",
        "text": text,
    }


def create_initial_plot(participant_id, scene_id=DEFAULT_SCENE_ID, scene_label=DEFAULT_SCENE_LABEL):
    return {
        "schema_version": "llm_dialogue_plot.v1",
        "request_history_refs": [],
        "project": {
            "participant_id": participant_id,
            "scene_id": scene_id,
            "scene_label": scene_label,
            "created_at": datetime.now().isoformat(timespec="seconds"),
        },
        "runtime_defaults": {
            "gaze_mode": "auto",
            "default_face": {
                "type": "emotion",
                "emotion": "neutral",
                "level": 1,
                "priority": 5,
                "keeptime_ms": 3000,
                "smile_overlay": {
                    "enabled": False,
                    "level": 3,
                },
            },
            "mic": {
                "volume_threshold": DEFAULT_MIC_VOLUME_THRESHOLD,
                "default_silence_hold_sec": DEFAULT_SILENCE_HOLD_SEC,
            },
            "tts": {
                "engine": "aitalk",
                "playback_target": "robot",
            },
        },
        "turns": [],
    }
