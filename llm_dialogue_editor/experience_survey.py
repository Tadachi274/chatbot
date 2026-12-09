import copy
import json
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from .continuing_requests import resolve_continuing_requests
from .config import SURVEY_RESPONSES_DIR, PARTICIPANTS_DIR
from .methods import METHODS, validate_method
from .store import safe_name


QUESTIONS = (
    ("liking", "今の話し方はどのくらい好みですか", "全く好ましくない", "非常に好ましい"),
)


def new_experience(plot, history, project_id, researcher_preview=False):
    refs, requests = resolve_continuing_requests(plot, history)
    return {
        "id": uuid4().hex,
        "started_at": None if researcher_preview else datetime.now().isoformat(timespec="seconds"),
        "researcher_preview": researcher_preview,
        "project_id": project_id,
        "project": copy.deepcopy(plot["project"]),
        "request_refs": refs,
        "requests": requests,
        "plot_snapshot": copy.deepcopy(plot),
    }


def survey_mode_experience(experience, researcher):
    if experience.get("researcher_preview") and not researcher:
        raise ValueError("実演前の保存は「研究者用（実演なし）」にチェックしてください。通常の回答は実演後に保存してください")
    result = copy.deepcopy(experience)
    if researcher:
        result["researcher_preview"] = True
        result["started_at"] = None
    return result


def save_survey(experience, answers, run_state, directory=None):
    if not isinstance(answers, dict) or set(answers) != {key for key, *_ in QUESTIONS}:
        raise ValueError("話し方の好みと評価理由を回答してください")
    for key, *_ in QUESTIONS:
        answer = answers.get(key, {})
        score = answer.get("score")
        if isinstance(score, bool) or not isinstance(score, int) or not 1 <= score <= 7:
            raise ValueError("すべての項目で1〜7を選択してください")
        if not isinstance(answer.get("reason"), str) or not answer["reason"].strip():
            raise ValueError("評価の理由を入力してください")
    record = {
        "schema_version": "dialogue_experience_survey.v2",
        "id": uuid4().hex, "answered_at": datetime.now().isoformat(timespec="seconds"),
        "experience": copy.deepcopy(experience), "run_state_at_answer": run_state,
        "response_mode": "researcher_preview" if experience.get("researcher_preview") else "robot_experience",
        "questions": [
            {"id": key, "text": text, "scale_min": 1, "scale_max": 7,
             "low_label": low, "high_label": high}
            for key, text, low, high in QUESTIONS
        ],
        "answers": copy.deepcopy(answers),
    }
    project = experience["project"]
    root = Path(directory or SURVEY_RESPONSES_DIR)
    method = project.get("method")
    if method is not None:
        validate_method(method)
        root = Path(directory or PARTICIPANTS_DIR) / safe_name(project["participant_id"], "user") / METHODS[method] / safe_name(project["scene_id"], "scene")
        destination = root / ("researcher_preview" if experience.get("researcher_preview") else "survey_responses")
        record["method"] = method
    else:
        if experience.get("researcher_preview"):
            root = root / "_researcher_preview"
        destination = root / safe_name(project["participant_id"], "user") / safe_name(project["scene_id"], "scene")
    destination.mkdir(parents=True, exist_ok=True)
    path = destination / f"{record['id']}.json"
    with path.open("x", encoding="utf-8") as output:
        json.dump(record, output, ensure_ascii=False, indent=2)
    return path
