import re
import os

from .config import OPENAI_TTS_VOICES, OPENAI_LEGACY_TTS_VOICES


def openai_voice_choices():
    model = os.environ.get("OPENAI_TTS_MODEL", "gpt-4o-mini-tts")
    return OPENAI_LEGACY_TTS_VOICES if model in ("tts-1", "tts-1-hd") else OPENAI_TTS_VOICES


def speaker_description(speaker_id):
    age = re.search(r"(?:^|_)(\d+)(?:_|$)", speaker_id)
    name = speaker_id.split("_", 1)[0]
    dialect = "関西弁（京都弁寄り）" if "kansai" in speaker_id else "標準語"
    return f"{name} / {age.group(1) + '歳の声' if age else '年齢指定なし'} / {dialect}"


def apply_tts_settings(plot, engine, speaker, openai_voice):
    settings = plot.setdefault("runtime_defaults", {}).setdefault("tts", {})
    settings.update(engine=engine, speaker=speaker, openai_voice=openai_voice)


def openai_instructions(params):
    # Pass the requested numerical settings without mapping them to social traits.
    return (
        "Read the input text in its original language without translation. "
        "Use these voice settings as targets: "
        + ", ".join(f"{key}={value}" for key, value in params.items())
        + ". rate and pitch are relative to 1.0; joy, anger, sadness are intensities."
    )
