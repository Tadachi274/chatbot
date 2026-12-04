import json
from datetime import datetime

from .optional_fields import normalize_optional_plot

from .config import (
    DEFAULT_PARTICIPANT_ID,
    DEFAULT_PROJECT_ID,
    DEFAULT_SCENE_ID,
    PROJECTS_DIR,
    SAVE_DIR,
)


class DialogueStorageError(RuntimeError):
    pass


def safe_name(value, fallback):
    value = (value or "").strip()
    if not value:
        return fallback
    return "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in value)


class DialogueProjectStore:
    def __init__(self, participant_id=DEFAULT_PARTICIPANT_ID, scene_id=DEFAULT_SCENE_ID, project_id=DEFAULT_PROJECT_ID):
        self.participant_id = safe_name(participant_id, DEFAULT_PARTICIPANT_ID)
        self.scene_id = safe_name(scene_id, DEFAULT_SCENE_ID)
        self.project_id = safe_name(project_id, DEFAULT_PROJECT_ID)

    @property
    def participant_dir(self):
        return SAVE_DIR / self.participant_id

    @property
    def plot_path(self):
        return self.participant_dir / f"{self.scene_id}.json"

    @property
    def history_path(self):
        return self.participant_dir / f"{self.scene_id}_history.json"

    @property
    def project_dir(self):
        return PROJECTS_DIR / self.project_id

    @property
    def project_plot_path(self):
        return self.project_dir / "plot.json"

    @property
    def project_history_path(self):
        return self.project_dir / "history.json"

    def load_plot(self):
        if not self.plot_path.exists():
            return None
        try:
            return json.loads(self.plot_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise DialogueStorageError(f"保存済み対話JSONを読み込めませんでした: {self.plot_path}: {exc}") from exc

    def save_plot(self, plot):
        plot = normalize_optional_plot(dict(plot or {}))
        plot["updated_at"] = datetime.now().isoformat(timespec="seconds")
        self.participant_dir.mkdir(parents=True, exist_ok=True)
        self.project_dir.mkdir(parents=True, exist_ok=True)
        text = json.dumps(plot, ensure_ascii=False, indent=2)
        self.plot_path.write_text(text, encoding="utf-8")
        self.project_plot_path.write_text(text, encoding="utf-8")
        return self.plot_path

    def load_history(self):
        if not self.history_path.exists():
            return self.empty_history()
        try:
            data = json.loads(self.history_path.read_text(encoding="utf-8"))
            if isinstance(data.get("entries"), list):
                return data
        except Exception as exc:
            raise DialogueStorageError(f"履歴JSONを読み込めませんでした: {self.history_path}: {exc}") from exc
        raise DialogueStorageError(f"履歴JSONの形式が不正です: {self.history_path}")

    def empty_history(self):
        return {
            "schema_version": "llm_dialogue_history.v1",
            "project_id": self.project_id,
            "participant_id": self.participant_id,
            "scene_id": self.scene_id,
            "entries": [],
        }

    def append_history(self, entry):
        history = self.load_history()
        history["entries"].append(entry)
        self.participant_dir.mkdir(parents=True, exist_ok=True)
        self.project_dir.mkdir(parents=True, exist_ok=True)
        text = json.dumps(history, ensure_ascii=False, indent=2)
        self.history_path.write_text(text, encoding="utf-8")
        self.project_history_path.write_text(text, encoding="utf-8")
        return self.history_path
