import copy


REQUEST_REFS_KEY = "request_history_refs"

APPLIED_REQUEST_RULE = (
    "過去の要望とその分析補足は、現在の会話・設定に反映済みの背景条件であり、今回再実行する変更指示ではない。"
    "現在の設定を出発点とし、今回と無関係または矛盾しない部分はそのまま維持する。"
    "同じ対象で矛盾する条件だけ今回の要望を優先する。"
    "過去の『もっと』『もう少し』等を再適用して強さ・速度・間などを累積変更しない。"
    "例えば前回『もう少しゆっくり』でrateが1.0から0.9になり、今回が笑顔の変更ならrate=0.9を維持する。"
    "相対変更は今回の要望に含まれる場合だけ現在の値を基準に行う。"
    "過去の『表情だけ変更』等のその回の操作範囲と、今後も続く明示的な禁止を区別し、過去の操作範囲を今回の禁止にしない。"
    "新規の別対話では現在の会話が存在しないため、引き継いだ好みを一度反映するが、原文の相対語を繰り返し加算しない。"
)


def displayed_requests(plot, history):
    _, requests = resolve_continuing_requests(plot, history)
    return list(reversed(requests))


def validate_refs(refs, entries):
    if not isinstance(refs, list) or any(
        isinstance(ref, bool) or not isinstance(ref, int) or not 0 <= ref < len(entries)
        for ref in refs
    ):
        raise ValueError("継続要望に対応する履歴が見つかりません。会話JSONと履歴ファイルの組を確認してください")
    if refs != sorted(set(refs)):
        raise ValueError("継続要望の履歴番号が重複、または順序が不正です")
    for ref in refs:
        request = entries[ref].get("user_request")
        if not isinstance(request, str) or not request.strip():
            raise ValueError(f"履歴{ref}に継続する要望文がありません")
    return list(refs)


def legacy_request_refs(entries):
    """Replay generation/restore operations without treating abandoned branches as active."""
    states = []
    active = []
    for index, entry in enumerate(entries):
        before = list(active)
        operation = entry.get("operation")
        if operation in ("restore", "undo"):
            target = entry.get("target_entry_index" if operation == "restore" else "reverted_entry_index")
            if isinstance(target, bool) or not isinstance(target, int) or not 0 <= target < index:
                raise ValueError(f"履歴{index}の復元先を確認できません")
            snapshot_key = entry.get("target_snapshot_key", "after_snapshot") if operation == "restore" else "before_snapshot"
            if snapshot_key not in ("before_snapshot", "after_snapshot"):
                raise ValueError(f"履歴{index}の復元対象が不正です")
            active = list(states[target][snapshot_key])
        else:
            snapshot = entry.get("before_snapshot")
            if isinstance(snapshot, dict):
                if REQUEST_REFS_KEY in snapshot:
                    before = validate_refs(snapshot[REQUEST_REFS_KEY], entries)
                elif snapshot.get("turns") == []:
                    before = []
            active = list(before)
            request = entry.get("user_request")
            if isinstance(request, str) and request.strip():
                active.append(index)
        after = entry.get("after_snapshot")
        if isinstance(after, dict) and REQUEST_REFS_KEY in after:
            active = validate_refs(after[REQUEST_REFS_KEY], entries)
        states.append({"before_snapshot": list(before), "after_snapshot": list(active)})
    return active


def resolve_continuing_requests(plot, history):
    entries = history.get("entries", [])
    if not isinstance(entries, list) or any(not isinstance(entry, dict) for entry in entries):
        raise ValueError("要望履歴の形式が不正です")
    if REQUEST_REFS_KEY in plot:
        refs = validate_refs(plot[REQUEST_REFS_KEY], entries)
    elif not plot.get("turns"):
        refs = []
    else:
        refs = validate_refs(legacy_request_refs(entries), entries)
    requests = [
        {
            "history_index": ref,
            "request": entries[ref]["user_request"],
            "scope": copy.deepcopy(entries[ref].get("resolved_scope") or {}),
        }
        for ref in refs
    ]
    for request, ref in zip(requests, refs):
        analysis = entries[ref].get("request_analysis")
        if isinstance(analysis, dict) and analysis.get("enabled") and analysis.get("status") == "完了":
            if analysis.get("kind") in ("position-judgment.v1", "free-inference.v1"):
                request["individual_conditions"] = copy.deepcopy(analysis.get("state", {}).get("conditions", []))
            else:
                request["analysis_additions"] = copy.deepcopy(analysis.get("result") or {})
    return refs, requests
