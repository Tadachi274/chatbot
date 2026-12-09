"""Restore recorded generation explanations without rerunning any LLM."""

import copy

from .continuing_requests import resolve_continuing_requests
from .position_tasks import format_role_instruction


PROGRESS_KEYS = ("user_request", "request_analysis", "position_judgment", "free_inference", "method", "decomposition",
                 "element_results", "interaction_context", "generate_audio", "model")


def progress_record_for_snapshot(history, index, snapshot_key):
    if snapshot_key == "before_snapshot":
        return None
    entries = history.get("entries", [])
    selected = entries[index]
    source = selected
    inherited = None
    if selected.get("operation") in ("repair", "audio_prepare"):
        snapshot = selected.get("after_snapshot", {})
        try:
            refs, _ = resolve_continuing_requests(snapshot, {"entries": entries[:index + 1]})
        except ValueError:
            refs = []
        source = entries[refs[-1]] if refs else {}
        if not refs and isinstance(selected.get("before_snapshot"), dict):
            for previous in range(index - 1, -1, -1):
                if entries[previous].get("after_snapshot") == selected["before_snapshot"]:
                    inherited = progress_record_for_snapshot(history, previous, "after_snapshot")
                    break
    record = copy.deepcopy(inherited) if inherited is not None else {
        key: copy.deepcopy(source[key]) for key in PROGRESS_KEYS if key in source}
    if selected.get("audio_retiming"):
        record["audio_retiming"] = copy.deepcopy(selected["audio_retiming"])
    record["operation"] = selected.get("operation", "generation")
    snapshot = selected.get("after_snapshot") or {}
    record["audio_recorded"] = any(s.get("audio") for t in snapshot.get("turns", [])
                                   for s in t.get("segments", []) if s.get("type") == "sentence")
    record["audio_skipped"] = bool(snapshot.get("research_audio", {}).get("skipped"))
    return record


def restored_progress_events(record, steps):
    record = record or {}
    decomposition = copy.deepcopy(record.get("decomposition")) if isinstance(record.get("decomposition"), dict) else {}
    known = dict(steps)
    requests = {item["element"]: item for item in decomposition.get("element_requests", [])
                if isinstance(item, dict) and item.get("element") in known}
    results = {item["element"]: item for item in (record.get("element_results") or [])
               if isinstance(item, dict) and item.get("element") in known}
    # Compatibility with older keyed router records that lack element_requests.
    for element, role in (("text", "language"), ("voice", "voice"), ("face", "expression"),
                          ("motion", "motion"), ("timing", "timing")):
        item = decomposition.get(role)
        if element not in requests and isinstance(item, dict) and item.get("enabled"):
            requests[element] = {"element": element, **item}
    decomposition["element_requests"] = list(requests.values())
    analysis = record.get("position_judgment") or record.get("request_analysis") or {"status": "未記録", "enabled": False}
    statuses = []
    for element, label in steps:
        request = requests.get(element)
        result = results.get(element)
        state = "完了" if result else "未記録" if request or not record.get("decomposition") else "未使用"
        summary = result.get("summary", "結果の説明は未記録") if result else "この履歴に結果の記録がありません" if state == "未記録" else "この生成では対象外"
        instruction = format_role_instruction(request) or ("この履歴に指示の記録がありません" if state == "未記録" else "対象外")
        if element == "timing" and record.get("audio_retiming", {}).get("retimed"):
            state = "完了"
            summary = record["audio_retiming"].get("summary", "音声準備後に実測長で再配置")
            instruction = record["audio_retiming"].get("instruction", "音声準備後の再配置指示の詳細は未記録")
        if element == "tts":
            if record.get("audio_recorded"):
                state, summary = "完了", "音声生成・長さ取得の記録あり（現在の音声接続は未確認）"
            elif record.get("audio_skipped") or record.get("generate_audio") is False:
                state, summary = "省略", "研究者設定でTTS生成を省略"
            else:
                state, summary = "未記録", "この履歴に音声生成結果の記録がありません"
            instruction = "保存済みの言葉・声質から音声を準備"
        statuses.append({"element": element, "label": label, "status": state,
                         "instruction": instruction, "summary": summary})
    return [
        {"stage": "分解された要望", "message": "履歴の要望分析・担当指示を復元しました",
         "data": {**decomposition, "request_analysis": copy.deepcopy(analysis),
                  "reason": decomposition.get("reason", "この履歴に分解理由の記録がありません")}},
        {"stage": "履歴の生成過程", "message": "保存された生成過程を表示しています（再生成は行っていません）",
         "data": {"element_statuses": statuses, "request_analysis": copy.deepcopy(analysis)}},
    ]
