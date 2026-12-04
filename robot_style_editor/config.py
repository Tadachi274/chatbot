import os
from pathlib import Path

RUNTIME_ENV_PRESETS = {
    "real": {
        "label": "実環境",
        "TTS_URL": "http://192.168.0.169:15001/synthesize",
        "TTS_PLAYBACK_TARGET": "robot",
        "ROBOT_TTS_PLAY_URL": "http://192.168.0.168:15003/speak",
        "ROBOT_TTS_PREPARE_URL": "http://192.168.0.168:15003/prepare",
        "ROBOT_TTS_PLAY_AUDIO_URL": "http://192.168.0.168:15003/play",
        "ROBOT_TCP_HOST": "192.168.0.168",
        "ROBOT_TCP_PORT": "8078",
        "ROBOT_TCP_EOL": "lf",
        "ROBOT_TCP_TIMEOUT": "1.0",
        "MIC_ACTIVITY_MODE": "mic",
    },
    "mac": {
        "label": "Mac上",
        "TTS_URL": "http://127.0.0.1:15001/synthesize",
        "TTS_PLAYBACK_TARGET": "local",
        "ROBOT_TTS_PLAY_URL": "http://127.0.0.1:15003/speak",
        "ROBOT_TTS_PREPARE_URL": "http://127.0.0.1:15003/prepare",
        "ROBOT_TTS_PLAY_AUDIO_URL": "http://127.0.0.1:15003/play",
        "ROBOT_TCP_HOST": "127.0.0.1",
        "ROBOT_TCP_PORT": "5000",
        "ROBOT_TCP_EOL": "lf",
        "ROBOT_TCP_TIMEOUT": "1.0",
        "MIC_ACTIVITY_MODE": "mic",
    },
}


def normalize_runtime_env(env_name=None):
    env_name = env_name or os.environ.get("ROBOT_STYLE_ENV", "real")
    return env_name if env_name in RUNTIME_ENV_PRESETS else "real"


def apply_runtime_environment(env_name, override=True):
    env_name = normalize_runtime_env(env_name)
    os.environ["ROBOT_STYLE_ENV"] = env_name
    for key, value in RUNTIME_ENV_PRESETS[env_name].items():
        if key == "label":
            continue
        if override or key not in os.environ:
            os.environ[key] = str(value)
    return env_name


def get_runtime_environment():
    return normalize_runtime_env()


def get_tts_url():
    return os.environ.get("TTS_URL", RUNTIME_ENV_PRESETS[get_runtime_environment()]["TTS_URL"])


def get_tts_playback_target():
    return os.environ.get(
        "TTS_PLAYBACK_TARGET",
        RUNTIME_ENV_PRESETS[get_runtime_environment()]["TTS_PLAYBACK_TARGET"],
    )


def get_tts_engine():
    return os.environ.get("TTS_ENGINE", "aitalk")


def set_tts_engine(engine):
    engine = engine if engine in {"aitalk", "openai"} else "aitalk"
    os.environ["TTS_ENGINE"] = engine
    return engine


def set_tts_playback_target(target):
    target = target if target in {"local", "robot"} else "local"
    os.environ["TTS_PLAYBACK_TARGET"] = target
    return target


def apply_robot_tts_environment(env_name="real"):
    env_name = normalize_runtime_env(env_name)
    preset = RUNTIME_ENV_PRESETS[env_name]
    for key in ("ROBOT_TTS_PLAY_URL", "ROBOT_TTS_PREPARE_URL", "ROBOT_TTS_PLAY_AUDIO_URL"):
        os.environ[key] = str(preset[key])


def apply_robot_command_environment(env_name="real"):
    env_name = normalize_runtime_env(env_name)
    preset = RUNTIME_ENV_PRESETS[env_name]
    for key in ("ROBOT_TCP_HOST", "ROBOT_TCP_PORT", "ROBOT_TCP_EOL", "ROBOT_TCP_TIMEOUT"):
        os.environ[key] = str(preset[key])


def get_robot_tts_play_url():
    return os.environ.get(
        "ROBOT_TTS_PLAY_URL",
        RUNTIME_ENV_PRESETS[get_runtime_environment()]["ROBOT_TTS_PLAY_URL"],
    )


def get_robot_tts_prepare_url():
    return os.environ.get(
        "ROBOT_TTS_PREPARE_URL",
        RUNTIME_ENV_PRESETS[get_runtime_environment()]["ROBOT_TTS_PREPARE_URL"],
    )


def get_robot_tts_play_audio_url():
    return os.environ.get(
        "ROBOT_TTS_PLAY_AUDIO_URL",
        RUNTIME_ENV_PRESETS[get_runtime_environment()]["ROBOT_TTS_PLAY_AUDIO_URL"],
    )


def get_robot_tts_upload_url():
    return os.environ.get(
        "ROBOT_TTS_UPLOAD_URL",
        get_robot_tts_play_audio_url().rsplit("/", 1)[0] + "/upload",
    )


def get_robot_tcp_config():
    preset = RUNTIME_ENV_PRESETS[get_runtime_environment()]
    return {
        "host": os.environ.get("ROBOT_TCP_HOST", preset["ROBOT_TCP_HOST"]),
        "port": int(os.environ.get("ROBOT_TCP_PORT", preset["ROBOT_TCP_PORT"])),
        "eol": os.environ.get("ROBOT_TCP_EOL", preset["ROBOT_TCP_EOL"]),
        "timeout": float(os.environ.get("ROBOT_TCP_TIMEOUT", preset["ROBOT_TCP_TIMEOUT"])),
    }


def get_default_mic_activity_mode():
    return os.environ.get(
        "MIC_ACTIVITY_MODE",
        RUNTIME_ENV_PRESETS[get_runtime_environment()]["MIC_ACTIVITY_MODE"],
    )


def set_mic_activity_mode(mode):
    mode = mode if mode in {"robot_act", "mic"} else "robot_act"
    os.environ["MIC_ACTIVITY_MODE"] = mode
    return mode


apply_runtime_environment(os.environ.get("ROBOT_STYLE_ENV", "real"), override=False)

TTS_URL = get_tts_url()
_ROBOT_TCP_CONFIG = get_robot_tcp_config()
ROBOT_TCP_HOST = _ROBOT_TCP_CONFIG["host"]
ROBOT_TCP_PORT = _ROBOT_TCP_CONFIG["port"]
ROBOT_TCP_EOL = _ROBOT_TCP_CONFIG["eol"]
ROBOT_TCP_TIMEOUT = _ROBOT_TCP_CONFIG["timeout"]

BASE_DIR = Path(__file__).resolve().parent

PROFILE_PATH = BASE_DIR / "robot_speech_profile.json"
SAVE_JSON_DIR = BASE_DIR / "save_json"
TTS_GENERATED_WAV_DIR = BASE_DIR / "sample_audio" / "wav"
DEFAULT_TTS_CACHE_DIR = TTS_GENERATED_WAV_DIR / "default_cache"
STYLE_SAMPLE_TTS_CACHE_DIR = TTS_GENERATED_WAV_DIR / "style_sample_cache"
BACKCHANNEL_TTS_CACHE_DIR = TTS_GENERATED_WAV_DIR / "backchannel_cache"

SPEED_SAMPLE_WAV_PATH = BASE_DIR / "sample_audio" / "speed_sample_ご本人様確認のため、身分証明書を拝見してもよろしいでしょうか.wav"

SENTENCE_PAUSE_DEFAULT = 0.2
SENTENCE_PAUSE_MIN = 0.0
SENTENCE_PAUSE_MAX = 1.0
SENTENCE_PAUSE_SAMPLE_WAV_1 = BASE_DIR / "sample_audio" / "sample_誠にありがとうございます。.wav"
SENTENCE_PAUSE_SAMPLE_WAV_2 = BASE_DIR / "sample_audio" / "sample_確認が取れました。.wav"
SENTENCE_PAUSE_TRIMMED_SAMPLE_WAV_1 = TTS_GENERATED_WAV_DIR / "sentence_pause_sample_1_trimmed.wav"
SENTENCE_PAUSE_TRIMMED_SAMPLE_WAV_2 = TTS_GENERATED_WAV_DIR / "sentence_pause_sample_2_trimmed.wav"

# 返答の間
RESPONSE_DELAY_SAMPLE_WAV = BASE_DIR / "sample_audio" / "承知いたしました.wav"

MIC_VOLUME_START_THRESHOLD_DEFAULT = 0.01
MIC_VOLUME_END_THRESHOLD_DEFAULT = 0.01

MIC_SILENCE_HOLD_SEC_DEFAULT = 0.40
MIC_START_HOLD_SEC_DEFAULT = 0.08
MIC_METER_UPDATE_INTERVAL_SEC = 0.05

RESPONSE_DELAY_TOTAL_DEFAULT = 0.40
RESPONSE_DELAY_TOTAL_MIN = MIC_SILENCE_HOLD_SEC_DEFAULT
RESPONSE_DELAY_TOTAL_MAX = 2.00


PERSON = [
    "nozomi_emo_22_standard",
    "kenta_emo_22_standard",
]

DEFAULT_INSTRUCTIONS = {
    "tts_volume": 1.3,
    "tts_rate": 1.0,
    "tts_pitch": 1.0,
    "tts_emphasis": 1.0,
    "tts_emo_joy": 0,
    "tts_emo_angry": 0,
    "tts_emo_sad": 0,
}

POLITENESS_OPTIONS = [
    {
        "id": "very_formal",
        "label": "尊敬語・謙譲語",
        "short": "かなり丁寧",
        "example1": "本日はどのようなご用件でございますか？",
        "example2": "恐れ入りますが、ご本人様確認のため、身分証明書を拝見してもよろしいでしょうか？",
        "prompt": (
            "尊敬語・謙譲語を多く使い、かなり丁寧で改まった話し方にしてください。"
            "例：「本日はどのようなご用件でございますか？」"
            "「恐れ入りますが、ご本人様確認のため、身分証明書を拝見してもよろしいでしょうか？」"
        ),
    },
    {
        "id": "formal",
        "label": "軽い尊敬語",
        "short": "丁寧で自然",
        "example1": "本日はどのようなご用件でしょうか？",
        "example2": "ご本人様確認のため、身分証明書を確認させていただいてもよろしいでしょうか？",
        "prompt": (
            "軽い尊敬語を使い、丁寧だが堅すぎない自然な話し方にしてください。"
            "例：「本日はどのようなご用件でしょうか？」"
            "「ご本人様確認のため、身分証明書を確認させていただいてもよろしいでしょうか？」"
        ),
    },
    {
        "id": "polite",
        "label": "丁寧語",
        "short": "標準的",
        "example1": "今日はどのような用件でしょうか？",
        "example2": "確認のため、身分証明書を見せてもらえますか？",
        "prompt": (
            "です・ますを中心にした標準的な丁寧語で話してください。"
            "尊敬語や謙譲語は必要以上に使わないでください。"
            "例：「今日はどのような用件でしょうか？」"
            "「確認のため、身分証明書を見せてもらえますか？」"
        ),
    },
    {
        "id": "light_casual",
        "label": "軽くカジュアル",
        "short": "丁寧語まじり",
        "example1": "今日はどうしましたか？",
        "example2": "確認したいので、身分証明書を見せてもらってもいいですか？",
        "prompt": (
            "丁寧語とカジュアルな表現を混ぜた、軽くカジュアルな話し方にしてください。"
            "尊敬語や謙譲語は使いすぎず、「です・ます」は必要に応じて残してください。"
            "例：「今日はどうしましたか？」"
            "「確認したいので、身分証明書を見せてもらってもいいですか？」"
        ),
    },
    {
        "id": "casual",
        "label": "カジュアル",
        "short": "丁寧語なし",
        "example1": "今日はどうしたの？",
        "example2": "確認したいから、身分証明書を見せてもらってもいい？",
        "prompt": (
            "カジュアルで親しみやすい話し方にしてください。"
            "丁寧語、尊敬語、謙譲語は使わないでください。"
            "「です」「ます」「ください」「でしょうか」「いただく」「ございます」などの敬語表現は入れず、"
            "友好的で自然な口語にしてください。"
            "例：「今日はどうしたの？」"
            "「確認したいから、身分証明書を見せてもらってもいい？」"
        ),
    },
    {
        "id": "other",
        "label": "その他",
        "short": "自由入力",
        "example1": "",
        "example2": "",
        "prompt": "",
    },
]

INTIMACY_OPTIONS_BY_PERSON_AND_POLITENESS = {
    "nozomi": {
        "very_formal": [
            {
                "id": "low",
                "label": "低",
                "example1": "本日はどのようなご用件でございますか。",
                "example2": "恐れ入りますが、身分証明書を拝見してもよろしいでしょうか。",
                "prompt": (
                    "親しみは低めにしてください。"
                    "距離感を保ち、落ち着いた丁寧な話し方にしてください。"
                    "語尾を伸ばしたり、砕けた表現は使わないでください。"
                ),
            },
            {
                "id": "middle",
                "label": "中",
                "example1": "本日はどのようなご用件でしょうか？",
                "example2": "よろしければ、身分証明書を確認させていただけますか？",
                "prompt": (
                    "親しみは中程度にしてください。"
                    "丁寧さは保ちながら、少し柔らかく話しかけやすい表現にしてください。"
                ),
            },
            {
                "id": "high",
                "label": "高",
                "example1": "本日はどのようなご用件でしょうかぁ？",
                "example2": "すみませぇん、確認のために身分証明書を見せていただけますかぁ？",
                "prompt": (
                    "親しみは高めにしてください。"
                    "丁寧さは残しつつ、語尾に伸ばし棒などを使い、柔らかく親しげな話し方にしてください。"
                    "話者がのぞみの場合は、少しやわらかく、近い距離感の表現にしてください。"
                    "伸ばし棒の～はttsに反映されないので、ーか小さいぁぃぅぇぉを使ってください"
                    "ーか小さいぁぃぅぇぉを入れる際は後ろが。の場合はぁっやぃっのように伸ばし棒の後に小さいっを絶対に入れください"
                ),
            },
            {
                "id": "other",
                "label": "その他",
                "example1": "",
                "example2": "",
                "prompt": "",
            },
        ],
        "formal": [
            {
                "id": "low",
                "label": "低",
                "example1": "本日はどのようなご用件でしょうか？",
                "example2": "身分証明書を確認させていただいてもよろしいでしょうか？",
                "prompt": (
                    "親しみは低めにしてください。"
                    "丁寧で落ち着いた話し方にし、馴れ馴れしい表現は避けてください。"
                ),
            },
            {
                "id": "middle",
                "label": "中",
                "example1": "今日はどのようなご用件でしょうか？",
                "example2": "確認のため、身分証明書を見せていただけますか？",
                "prompt": (
                    "親しみは中程度にしてください。"
                    "丁寧さを保ちながら、少し話しかけやすい自然な表現にしてください。"
                ),
            },
            {
                "id": "high",
                "label": "高",
                "example1": "今日はどんなご用件ですかぁ？",
                "example2": "確認したいので、身分証明書を見せてもらってもいいですかぁ？",
                "prompt": (
                    "親しみは高めにしてください。"
                    "語尾に伸ばし棒などを使い、柔らかく親しげな話し方にしてください。"
                    "ただし接客として最低限の丁寧さは残してください。"
                    "伸ばし棒の～はttsに反映されないので、ーか小さいぁぃぅぇぉを使ってください"
                    "ーか小さいぁぃぅぇぉを入れる際は後ろが。の場合はぁっやぃっのように伸ばし棒の後に小さいっを絶対に入れください"
                ),
            },
            {
                "id": "other",
                "label": "その他",
                "example1": "",
                "example2": "",
                "prompt": "",
            },
        ],
        "polite": [
            {
                "id": "low",
                "label": "低",
                "example1": "今日はどのような用件でしょうか。",
                "example2": "確認のため、身分証明書を見せてもらえますか。",
                "prompt": (
                    "親しみは低めにしてください。"
                    "です・ます調を中心に、距離感を保った落ち着いた話し方にしてください。"
                ),
            },
            {
                "id": "middle",
                "label": "中",
                "example1": "今日はどうされましたか？",
                "example2": "確認したいので、身分証明書を見せてもらえますか？",
                "prompt": (
                    "親しみは中程度にしてください。"
                    "丁寧語を使いながら、少し柔らかく話しかけやすい表現にしてください。"
                ),
            },
            {
                "id": "high",
                "label": "高",
                "example1": "今日はどうしましたかぁ？",
                "example2": "ちょっと確認したいので、身分証明書を見せてもらってもいいですかぁ？",
                "prompt": (
                    "親しみは高めにしてください。"
                    "語尾に伸ばし棒などを使い、柔らかく親しげな話し方にしてください。"
                    "伸ばし棒の～はttsに反映されないので、ーか小さいぁぃぅぇぉを使ってください"
                    "ーか小さいぁぃぅぇぉを入れる際は後ろが。の場合はぁっやぃっのように伸ばし棒の後に小さいっを絶対に入れください"
                ),
            },
            {
                "id": "other",
                "label": "その他",
                "example1": "",
                "example2": "",
                "prompt": "",
            },
        ],
        "casual": [
            {
                "id": "low",
                "label": "低",
                "example1": "今日はどうした？",
                "example2": "確認したいから、身分証明書を見せてもらえる？",
                "prompt": (
                    "親しみは低めにしてください。"
                    "カジュアルではあるが、過度に馴れ馴れしくせず、落ち着いた話し方にしてください。"
                ),
            },
            {
                "id": "middle",
                "label": "中",
                "example1": "今日はどうしたの？",
                "example2": "確認したいから、身分証明書を見せてもらってもいい？",
                "prompt": (
                    "親しみは中程度にしてください。"
                    "カジュアルで話しかけやすいが、距離が近すぎない表現にしてください。"
                ),
            },
            {
                "id": "high",
                "label": "高",
                "example1": "今日はどうしたのぉ？",
                "example2": "ちょっと確認したいから、身分証明書見せてもらってもいいぃ？",
                "prompt": (
                    "親しみは高めにしてください。"
                    "語尾に伸ばし棒などを使い、かなり親しげで柔らかい話し方にしてください。"
                    "伸ばし棒の～はttsに反映されないので、ーか小さいぁぃぅぇぉを使ってください"
                    "ーか小さいぁぃぅぇぉを入れる際は後ろが。の場合はぁっやぃっのように伸ばし棒の後に小さいっを絶対に入れください"
                ),
            },
            {
                "id": "other",
                "label": "その他",
                "example1": "",
                "example2": "",
                "prompt": "",
            },
        ],
    },

    "kenta": {
        "very_formal": [
            {
                "id": "low",
                "label": "低",
                "example1": "本日はどのようなご用件でございますか。",
                "example2": "恐れ入りますが、身分証明書を拝見してもよろしいでしょうか。",
                "prompt": (
                    "親しみは低めにしてください。"
                    "距離感を保ち、落ち着いた丁寧な話し方にしてください。"
                    "砕けた表現は使わないでください。"
                ),
            },
            {
                "id": "middle",
                "label": "中",
                "example1": "本日はどのようなご用件でしょうか？",
                "example2": "よろしければ、身分証明書を確認させていただけますか？",
                "prompt": (
                    "親しみは中程度にしてください。"
                    "丁寧さを保ちながら、少し話しかけやすい表現にしてください。"
                ),
            },
            {
                "id": "high",
                "label": "高",
                "example1": "本日はどのようなご用件っすかね？",
                "example2": "すみません、確認のために身分証明書を見せていただきたいっす？",
                "prompt": (
                    "親しみは高めにしてください。"
                    "話者がけんたの場合は、「〜っすね」「〜っすか」など、接客場面で許容される範囲の砕けた表現を使ってください。"
                    "ただし乱暴な表現や失礼な表現にはしないでください。"
                ),
            },
            {
                "id": "other",
                "label": "その他",
                "example1": "",
                "example2": "",
                "prompt": "",
            },
        ],
        "formal": [
            {
                "id": "low",
                "label": "低",
                "example1": "本日はどのようなご用件でしょうか。",
                "example2": "身分証明書を確認させていただいてもよろしいでしょうか。",
                "prompt": (
                    "親しみは低めにしてください。"
                    "丁寧で落ち着いた話し方にし、砕けた表現は避けてください。"
                ),
            },
            {
                "id": "middle",
                "label": "中",
                "example1": "今日はどのようなご用件でしょうかね？",
                "example2": "確認のため、身分証明書を見せていただけますかね？",
                "prompt": (
                    "親しみは中程度にしてください。"
                    "丁寧さを保ちながら、少し話しかけやすい表現にしてください。"
                ),
            },
            {
                "id": "high",
                "label": "高",
                "example1": "今日はどんな用件っすか？",
                "example2": "確認したいので、身分証明書を見せてもらってもいいっすか？",
                "prompt": (
                    "親しみは高めにしてください。"
                    "「〜っすね」「〜っすか」など、店員らしく砕けた表現を使ってください。"
                    "ただし接客として最低限の丁寧さは残してください。"
                ),
            },
            {
                "id": "other",
                "label": "その他",
                "example1": "",
                "example2": "",
                "prompt": "",
            },
        ],
        "polite": [
            {
                "id": "low",
                "label": "低",
                "example1": "今日はどのような用件でしょうか。",
                "example2": "確認のため、身分証明書を見せてもらえますか。",
                "prompt": (
                    "親しみは低めにしてください。"
                    "です・ます調を中心に、距離感を保った落ち着いた話し方にしてください。"
                ),
            },
            {
                "id": "middle",
                "label": "中",
                "example1": "今日はどうされましたかね？",
                "example2": "確認したいので、身分証明書を見せてもらえますかね？",
                "prompt": (
                    "親しみは中程度にしてください。"
                    "丁寧語を使いながら、少し話しかけやすい表現にしてください。"
                ),
            },
            {
                "id": "high",
                "label": "高",
                "example1": "今日はどうしたんすか？",
                "example2": "ちょっと確認したいんで、身分証明書見せてもらってもいいっすか？",
                "prompt": (
                    "親しみは高めにしてください。"
                    "「〜っすね」「〜っすか」「〜なんすか」など、店員らしく砕けた表現を使ってください。"
                    "ただし乱暴な表現や失礼な表現にはしないでください。"
                ),
            },
            {
                "id": "other",
                "label": "その他",
                "example1": "",
                "example2": "",
                "prompt": "",
            },
        ],
        "casual": [
            {
                "id": "low",
                "label": "低",
                "example1": "今日はどうした？",
                "example2": "確認したいから、身分証明書を見せてもらえる？",
                "prompt": (
                    "親しみは低めにしてください。"
                    "カジュアルではあるが、距離感を保った落ち着いた話し方にしてください。"
                ),
            },
            {
                "id": "middle",
                "label": "中",
                "example1": "今日はどうしたの？",
                "example2": "確認したいから、身分証明書を見せてもらってもいい？",
                "prompt": (
                    "親しみは中程度にしてください。"
                    "カジュアルで話しかけやすいが、砕けすぎない表現にしてください。"
                ),
            },
            {
                "id": "high",
                "label": "高",
                "example1": "今日はどうしたのぉ？",
                "example2": "確認したいから、身分証明書見せてもらってもいいぃ？",
                "prompt": (
                    "親しみは高めにしてください。"
                    "「〜っすね」「〜っすか」など、店員らしく砕けた表現を使ってください。"
                ),
            },
            {
                "id": "other",
                "label": "その他",
                "example1": "",
                "example2": "",
                "prompt": "",
            },
        ],
    },
}

for _person_options in INTIMACY_OPTIONS_BY_PERSON_AND_POLITENESS.values():
    _light_casual_options = []
    for _item in _person_options["polite"]:
        _copy = dict(_item)
        if _copy["id"] != "other":
            _copy["prompt"] = (
                _copy["prompt"]
                + "丁寧語とカジュアルな言い回しを混ぜ、軽くくだけた接客表現にしてください。"
            )
        _light_casual_options.append(_copy)
    _person_options["light_casual"] = _light_casual_options

VOCABULARY_BASE_OPTIONS = [
    {
        "id": "easy",
        "label": "簡単",
        "example1_content": "甘くてふわふわなお菓子",
        "example2_content": "あちらの棚",
        "prompt": (
            "語彙は簡単にしてください。"
            "日常的でわかりやすい言葉を使い、短く直感的に伝えてください。"
        ),
    },
    {
        "id": "middle",
        "label": "中",
        "example1_content": "甘味が強く、口に入れるとふわっと溶けるようなお菓子",
        "example2_content": "入口から見て右側の棚",
        "prompt": (
            "語彙は中程度にしてください。"
            "一般的な接客で自然に使われる、少し具体的な表現にしてください。"
        ),
    },
    {
        "id": "hard",
        "label": "難しい",
        "example1_content": "上品な甘みと、ほどけるような軽い口どけが魅力のお菓子",
        "example2_content": "入口右手の陳列棚、中段の見やすい位置",
        "prompt": (
            "語彙は難しめにしてください。"
            "表現が具体的で、描写が豊かで、少し上品に感じられる言葉を使ってください。"
        ),
    },
    {
        "id": "other",
        "label": "その他",
        "example1_content": "",
        "example2_content": "",
        "prompt": "",
    },
]

VOCABULARY_STYLE_TEMPLATES = {
    "nozomi": {
        "very_formal": {
            "low": {
                "example1": "こちらは、{content}でございます。",
                "example2": "{content}にございます。",
            },
            "middle": {
                "example1": "こちらは、{content}でございますよ。",
                "example2": "{content}にございますよ。",
            },
            "high": {
                "example1": "こちらは、{content}でございますぅっ。",
                "example2": "{content}にございますよぉっ。",
            },
        },
        "formal": {
            "low": {
                "example1": "こちらは、{content}です。",
                "example2": "{content}にあります。",
            },
            "middle": {
                "example1": "こちらは、{content}ですよ。",
                "example2": "{content}にありますよ。",
            },
            "high": {
                "example1": "こちら、{content}ですよぉっ。",
                "example2": "{content}にありますよぉっ。",
            },
        },
        "polite": {
            "low": {
                "example1": "こちらは、{content}です。",
                "example2": "{content}にあります。",
            },
            "middle": {
                "example1": "{content}ですよ。",
                "example2": "{content}にありますよ。",
            },
            "high": {
                "example1": "{content}ですよぉっ。",
                "example2": "{content}にありますよぉっ。",
            },
        },
        "casual": {
            "low": {
                "example1": "{content}だよ。",
                "example2": "{content}にあるよ。",
            },
            "middle": {
                "example1": "{content}だよ。",
                "example2": "{content}にあるよ。",
            },
            "high": {
                "example1": "{content}だよぉっ。",
                "example2": "{content}にあるよぉっ。",
            },
        },
    },

    "kenta": {
        "very_formal": {
            "low": {
                "example1": "こちらは、{content}でございます。",
                "example2": "{content}にございます。",
            },
            "middle": {
                "example1": "こちらは、{content}でございますね。",
                "example2": "{content}にございますね。",
            },
            "high": {
                "example1": "こちら、{content}っすね。",
                "example2": "{content}にあるっすね。",
            },
        },
        "formal": {
            "low": {
                "example1": "こちらは、{content}です。",
                "example2": "{content}にあります。",
            },
            "middle": {
                "example1": "こちらは、{content}ですね。",
                "example2": "{content}にありますね。",
            },
            "high": {
                "example1": "こちら、{content}っすね。",
                "example2": "{content}にあるっすね。",
            },
        },
        "polite": {
            "low": {
                "example1": "こちらは、{content}です。",
                "example2": "{content}にあります。",
            },
            "middle": {
                "example1": "{content}ですね。",
                "example2": "{content}にありますね。",
            },
            "high": {
                "example1": "{content}っすね。",
                "example2": "{content}にあるっすね。",
            },
        },
        "casual": {
            "low": {
                "example1": "{content}だよ。",
                "example2": "{content}にあるよ。",
            },
            "middle": {
                "example1": "{content}だよね。",
                "example2": "{content}にあるよね。",
            },
            "high": {
                "example1": "{content}っす。",
                "example2": "{content}にあるっす。",
            },
        },
    },
}

for _person_templates in VOCABULARY_STYLE_TEMPLATES.values():
    _person_templates["light_casual"] = {
        _intimacy_id: dict(_templates)
        for _intimacy_id, _templates in _person_templates["polite"].items()
    }

LENGTH_BASE_OPTIONS = [
    {
        "id": "short",
        "label": "短い",
        "example1": "閉店です。",
        "example2": "少々お待ちください。",
        "prompt": (
            "発話は短くしてください。"
            "現在選択されている敬語・親しみ・語彙の方針は維持したまま、"
            "同じ内容をできるだけ短く、必要最小限の言葉で伝えてください。"
            "理由、確認、提案、補足は必要以上に増やさないでください。"
        ),
    },
    {
        "id": "middle",
        "label": "中",
        "example1": "もうすぐ閉店時間です。",
        "example2": "少しだけお待ちいただけますか。",
        "prompt": (
            "発話は中くらいの長さにしてください。"
            "現在選択されている敬語・親しみ・語彙の方針は維持したまま、"
            "短すぎず長すぎない自然な一文で伝えてください。"
            "理由、確認、提案、補足は必要以上に増やさないでください。"
        ),
    },
    {
        "id": "long",
        "label": "長い",
        "example1": "当店はまもなく閉店のお時間となっております。",
        "example2": "恐れ入りますが、少しだけお待ちいただけますでしょうか。",
        "prompt": (
            "発話は長めにしてください。"
            "現在選択されている敬語・親しみ・語彙の方針は維持したまま、"
            "情報量を大きく増やすのではなく、同じ内容をやや余裕のある言い回しにしてください。"
            "ただし、提案・確認・理由説明を過剰に追加しないでください。"
        ),
    },
    {
        "id": "other",
        "label": "その他",
        "example1": "",
        "example2": "",
        "prompt": "",
    },
]

def get_person_key_from_speaker(speaker_id: str) -> str:
    if speaker_id.startswith("kenta"):
        return "kenta"
    if speaker_id.startswith("nozomi"):
        return "nozomi"
    return "nozomi"


def normalize_politeness_id(politeness_id: str) -> str:
    if politeness_id in ("very_formal", "formal", "polite", "light_casual", "casual"):
        return politeness_id
    return "formal"


def normalize_intimacy_id(intimacy_id: str) -> str:
    if intimacy_id in ("low", "middle", "high"):
        return intimacy_id
    return "middle"


def build_vocabulary_examples(person_key: str, politeness_id: str, intimacy_id: str, vocab_option: dict) -> tuple[str, str]:
    politeness_id = normalize_politeness_id(politeness_id)
    intimacy_id = normalize_intimacy_id(intimacy_id)

    templates = VOCABULARY_STYLE_TEMPLATES[person_key][politeness_id][intimacy_id]

    example1 = templates["example1"].format(
        content=vocab_option["example1_content"]
    )

    example2 = templates["example2"].format(
        content=vocab_option["example2_content"]
    )

    return example1, example2
