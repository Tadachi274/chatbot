from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
PARTICIPANTS_DIR = DATA_DIR / "participants"
SAVE_DIR = DATA_DIR / "save_json"
SURVEY_RESPONSES_DIR = DATA_DIR / "survey_responses"
PROJECTS_DIR = BASE_DIR / "projects"
EMOTION_CATALOG_PATH = BASE_DIR.parent / "conversation_tool" / "config-motionpattern_customer.xlsx"
REQUEST_ANALYSIS_PATH = BASE_DIR.parent / "資料" / "要望分析用.xlsx"
REQUEST_ANALYSIS_DEFAULT = False
DEFAULT_TTS_ENGINE = "aitalk"
SMILE_EMOTION_OVERLAY_LEVEL = 1
LLM_TIMEOUT_SEC = 180
REQUEST_ANALYSIS_TIMEOUT_SEC = LLM_TIMEOUT_SEC
REQUIREMENTS_SUMMARY_TIMEOUT_SEC = LLM_TIMEOUT_SEC
SCRIPT_EXPORT_DIR = BASE_DIR / "script_exports"
SCRIPT_ROUTER_TIMEOUT_SEC = LLM_TIMEOUT_SEC
SCRIPT_TEXT_TIMEOUT_SEC = LLM_TIMEOUT_SEC
SCRIPT_DEFAULT_RALLIES = 3
HEAD_HOLD_AXES = {"33": 128, "34": 128, "35": 128}
HEAD_HOLD_INTERVAL_SEC = 3.0
HEAD_HOLD_DURATION_SEC = 4.0
HEAD_HOLD_PRIORITY = 1
HEAD_HOLD_POLL_SEC = 0.1

DEFAULT_PARTICIPANT_ID = "default_user"
DEFAULT_SCENE_ID = "fixed_scene"
DEFAULT_SCENE_LABEL = "対話場面"
DEFAULT_PROJECT_ID = "default_project"

DEFAULT_MIC_VOLUME_THRESHOLD = 0.03
DEFAULT_SILENCE_HOLD_SEC = 0.6
DEFAULT_ROBOT_RESPONSE_SILENCE_HOLD_SEC = 0.4
DEFAULT_ROBOT_RESPONSE_DELAY_SEC = 0.2
POST_ROBOT_SPEECH_LISTENING_DELAY_SEC = 0.2
DEFAULT_TTS_SEGMENT_GAP_SEC = 0.4
USER_SENTENCE_GAP_MIN_SEC = 0.83
USER_SENTENCE_GAP_MAX_SEC = 1.24
GAZE_PRIORITY = 4
NOD_PRESETS = {
    "small": {"amplitude": 7, "duration": 400, "times": 2, "priority": 2},
    "small_one": {"amplitude": 7, "duration": 600, "times": 1, "priority": 2},
    "normal": {"amplitude": 10, "duration": 600, "times": 2, "priority": 2},
    "large": {"amplitude": 15, "duration": 800, "times": 1, "priority": 2},
}
NOD_BLINK_COMMAND = "/blink 720"

# IDs already used by the existing robot console; availability depends on AITalk.
AITALK_SPEAKERS = (
    "nozomi_emo_22_standard",
    "kenta_emo_22_standard",
    "maki_emo_22_standard",
    "shiori_emo_22_standard",
    "yamato_22_kansai",
    "miyabi_22_kansai",
)

# Official TTS guide: https://developers.openai.com/api/docs/guides/text-to-speech
# marin and cedar are the officially recommended quality choices.
OPENAI_TTS_VOICES = (
    "marin", "cedar", "alloy", "ash", "ballad", "coral", "echo",
    "fable", "nova", "onyx", "sage", "shimmer", "verse",
)
OPENAI_LEGACY_TTS_VOICES = (
    "alloy", "ash", "coral", "echo", "fable", "onyx", "nova", "sage", "shimmer",
)

OPENAI_MODEL_ENV = "LLM_DIALOGUE_OPENAI_MODEL"
OPENAI_MODEL_DEFAULT = "gpt-6.1-sol"
