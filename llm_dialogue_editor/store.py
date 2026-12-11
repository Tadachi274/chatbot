import json
import os
import tempfile
import copy
from uuid import uuid4
from datetime import datetime

from .optional_fields import normalize_optional_plot

from .config import (
    DEFAULT_PARTICIPANT_ID,
    DEFAULT_PROJECT_ID,
    DEFAULT_SCENE_ID,
    PROJECTS_DIR,
    SAVE_DIR,
    PARTICIPANTS_DIR,
)
from .methods import METHODS, validate_method
from . import atomic_generation_store as atomic_store


class DialogueStorageError(RuntimeError):
    pass


def safe_name(value, fallback):
    value = (value or "").strip()
    if not value:
        return fallback
    return "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in value)


class DialogueProjectStore:
    def __init__(self, participant_id=DEFAULT_PARTICIPANT_ID, scene_id=DEFAULT_SCENE_ID, project_id=DEFAULT_PROJECT_ID, method=None):
        self.participant_id = safe_name(participant_id, DEFAULT_PARTICIPANT_ID)
        self.scene_id = safe_name(scene_id, DEFAULT_SCENE_ID)
        self.project_id = safe_name(project_id, DEFAULT_PROJECT_ID)
        self.method = validate_method(method) if method is not None else None

    @property
    def participant_dir(self):
        if self.method is not None:
            return PARTICIPANTS_DIR / self.participant_id
        return SAVE_DIR / self.participant_id

    @property
    def scene_dir(self):
        return self.participant_dir / METHODS[self.method] / self.scene_id

    def initialize_participant(self):
        if self.method is not None:
            for label in METHODS.values():
                (self.participant_dir / label).mkdir(parents=True, exist_ok=True)

    @property
    def plot_path(self):
        if self.method is not None:
            return self.scene_dir / "plot.json"
        return self.participant_dir / f"{self.scene_id}.json"

    @property
    def history_path(self):
        if self.method is not None:
            return self.scene_dir / "history.json"
        return self.participant_dir / f"{self.scene_id}_history.json"

    @property
    def project_dir(self):
        if self.method is not None:
            return self.scene_dir
        return PROJECTS_DIR / self.project_id

    @property
    def project_plot_path(self):
        return self.project_dir / "plot.json"

    @property
    def project_history_path(self):
        return self.project_dir / "history.json"

    def load_plot(self):
        self.recover_generation()
        if not self.plot_path.exists():
            return None
        try:
            plot = json.loads(self.plot_path.read_text(encoding="utf-8"))
            if self.method is not None:
                self.validate_identity(plot.get("project", {}))
            return plot
        except Exception as exc:
            raise DialogueStorageError(f"保存済み対話JSONを読み込めませんでした: {self.plot_path}: {exc}") from exc

    def save_plot(self, plot):
        self.recover_generation()
        plot = normalize_optional_plot(dict(plot or {}))
        if self.method is not None:
            self.validate_identity(plot.get("project", {}))
        plot["updated_at"] = datetime.now().isoformat(timespec="seconds")
        self.participant_dir.mkdir(parents=True, exist_ok=True)
        self.project_dir.mkdir(parents=True, exist_ok=True)
        text = json.dumps(plot, ensure_ascii=False, indent=2)
        self.plot_path.write_text(text, encoding="utf-8")
        if self.project_plot_path != self.plot_path:
            self.project_plot_path.write_text(text, encoding="utf-8")
        return self.plot_path

    def load_history(self):
        self.recover_generation()
        if not self.history_path.exists():
            return self.empty_history()
        try:
            data = json.loads(self.history_path.read_text(encoding="utf-8"))
            if isinstance(data.get("entries"), list):
                if self.method is not None:
                    self.validate_identity(data)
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
            **({"method": self.method} if self.method is not None else {}),
        }

    def append_history(self, entry):
        self.recover_generation()
        if self.method is not None:
            if entry.get("method", self.method) != self.method:
                raise DialogueStorageError("別方式の履歴を保存できません")
            for key in ("before_snapshot", "after_snapshot"):
                if isinstance(entry.get(key), dict):
                    self.validate_identity(entry[key].get("project", {}))
            entry = {**entry, "method": self.method}
        history = self.load_history()
        history["entries"].append(entry)
        self.participant_dir.mkdir(parents=True, exist_ok=True)
        self.project_dir.mkdir(parents=True, exist_ok=True)
        text = json.dumps(history, ensure_ascii=False, indent=2)
        self.history_path.write_text(text, encoding="utf-8")
        if self.project_history_path != self.history_path:
            self.project_history_path.write_text(text, encoding="utf-8")
        return self.history_path

    @property
    def generation_journal(self):
        return self.plot_path.parent / f".{self.plot_path.stem}_generation_transaction.json"

    def generation_targets(self):
        return list(dict.fromkeys((self.plot_path, self.history_path, self.project_plot_path, self.project_history_path)))

    def recover_generation(self):
        with atomic_store.storage_lock(self.generation_journal):
            try:
                atomic_store.recover(self.generation_journal, self.generation_targets())
            except Exception as exc:
                raise DialogueStorageError(f"会話・履歴の復旧に失敗しました。追加保存を中止してください: {exc}") from exc

    def commit_generation(self, plot, entry, expected_history):
        """Adopt a verified candidate and its history together, or restore both."""
        with atomic_store.storage_lock(self.generation_journal):
            self.recover_generation()
            history = self.load_history()
            if history != expected_history:
                raise DialogueStorageError("生成中に履歴が変更されたため、結果を保存しませんでした")
            plot = normalize_optional_plot(copy.deepcopy(plot))
            entry = copy.deepcopy(entry)
            if self.method is not None:
                self.validate_identity(plot.get("project", {}))
                if entry.get("method", self.method) != self.method:
                    raise DialogueStorageError("別方式の履歴を保存できません")
                for key in ("before_snapshot", "after_snapshot"):
                    if isinstance(entry.get(key), dict):
                        self.validate_identity(entry[key].get("project", {}))
                entry["method"] = self.method
            plot["updated_at"] = datetime.now().isoformat(timespec="seconds")
            history["entries"].append(entry)
            plot_data = json.dumps(plot, ensure_ascii=False, indent=2).encode("utf-8")
            history_data = json.dumps(history, ensure_ascii=False, indent=2).encode("utf-8")
            contents = {self.plot_path: plot_data, self.history_path: history_data,
                        self.project_plot_path: plot_data, self.project_history_path: history_data}
            try:
                atomic_store.commit(self.generation_journal, contents)
            except Exception as exc:
                raise DialogueStorageError(f"会話・履歴を確定できませんでした（復旧記録が残る場合は再読込が必要）: {exc}") from exc
            return self.plot_path

    def validate_identity(self, project):
        if (project.get("method") != self.method or safe_name(project.get("participant_id"), "") != self.participant_id
                or safe_name(project.get("scene_id"), "") != self.scene_id):
            raise DialogueStorageError("参加者・方式・シーンが保存先と一致しません")

    @property
    def initial_request_path(self):
        return self.participant_dir / "_initial_requests" / f"{self.scene_id}.json"

    def load_initial_request(self):
        if not self.initial_request_path.exists():
            return None
        data = json.loads(self.initial_request_path.read_text(encoding="utf-8"))
        if data.get("participant_id") != self.participant_id or data.get("scene_id") != self.scene_id:
            raise DialogueStorageError("共通初期要望の参加者・シーンが一致しません")
        if not isinstance(data.get("request"), str) or not data["request"].strip():
            raise DialogueStorageError("共通初期要望が空です")
        return data

    def claim_initial_request(self, request, replace_existing=False):
        if self.method is None or not isinstance(request, str) or not request.strip():
            return None
        existing = self.load_initial_request()
        if existing is not None and (not replace_existing or existing["request"] == request):
            return existing
        self.initialize_participant()
        self.initial_request_path.parent.mkdir(parents=True, exist_ok=True)
        data = {"id": uuid4().hex, "participant_id": self.participant_id, "scene_id": self.scene_id,
                "source_method": self.method, "request": request,
                "created_at": datetime.now().isoformat(timespec="seconds")}
        if existing is not None:
            data["replaces_id"] = existing["id"]
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.initial_request_path.parent,
                                                 prefix=".initial_request_", delete=False) as output:
                    temporary = output.name
                    json.dump(data, output, ensure_ascii=False, indent=2)
                os.replace(temporary, self.initial_request_path)
            finally:
                if temporary is not None and os.path.exists(temporary):
                    os.unlink(temporary)
            return data
        try:
            with self.initial_request_path.open("x", encoding="utf-8") as output:
                json.dump(data, output, ensure_ascii=False, indent=2)
        except FileExistsError:
            return self.load_initial_request()
        return data
