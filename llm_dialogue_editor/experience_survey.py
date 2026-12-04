import copy
import json
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from .continuing_requests import resolve_continuing_requests
from .config import SURVEY_RESPONSES_DIR
from .store import safe_name


QUESTIONS = (
    ("request_match", "1. 要望通りに修正されていましたか", "全く要望通りではない", "非常に要望通りだった"),
    ("liking", "2. 今の話し方はどのくらい好みですか", "全く好みではない", "非常に好み"),
    ("naturalness", "3. 会話はどのくらい自然でしたか", "非常に不自然", "非常に自然"),
    ("impression", "4. ロボットの総合的な印象はいかがでしたか", "非常に悪い", "非常に良い"),
)


def new_experience(plot, history, project_id):
    refs, requests = resolve_continuing_requests(plot, history)
    return {
        "id": uuid4().hex,
        "started_at": datetime.now().isoformat(timespec="seconds"),
        "project_id": project_id,
        "project": copy.deepcopy(plot["project"]),
        "request_refs": refs,
        "requests": requests,
        "plot_snapshot": copy.deepcopy(plot),
    }


def save_survey(experience, answers, run_state, directory=None):
    for key, *_ in QUESTIONS:
        answer = answers.get(key, {})
        score = answer.get("score")
        if isinstance(score, bool) or not isinstance(score, int) or not 1 <= score <= 7:
            raise ValueError("すべての項目で1〜7を選択してください")
        if not isinstance(answer.get("reason"), str):
            raise ValueError("理由は文字列で入力してください")
    record = {
        "schema_version": "dialogue_experience_survey.v1",
        "id": uuid4().hex, "answered_at": datetime.now().isoformat(timespec="seconds"),
        "experience": copy.deepcopy(experience), "run_state_at_answer": run_state,
        "questions": [
            {"id": key, "text": text, "scale_min": 1, "scale_max": 7,
             "low_label": low, "high_label": high}
            for key, text, low, high in QUESTIONS
        ],
        "answers": copy.deepcopy(answers),
    }
    project = experience["project"]
    destination = Path(directory or SURVEY_RESPONSES_DIR) / safe_name(project["participant_id"], "user") / safe_name(project["scene_id"], "scene")
    destination.mkdir(parents=True, exist_ok=True)
    path = destination / f"{record['id']}.json"
    with path.open("x", encoding="utf-8") as output:
        json.dump(record, output, ensure_ascii=False, indent=2)
    return path
