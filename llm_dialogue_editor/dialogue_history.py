import copy
from datetime import datetime
from uuid import uuid4
from .history_progress import progress_record_for_snapshot


def latest_undoable_entry(history):
    stack = []
    for index, entry in enumerate(history.get("entries", [])):
        if entry.get("operation") == "undo":
            if stack and stack[-1][0] == entry.get("reverted_entry_index"):
                stack.pop()
        elif isinstance(entry.get("before_snapshot"), dict):
            stack.append((index, entry))
    return stack[-1] if stack else None


def make_undo_entry(index, revision, current_plot, restored_plot):
    return {
        "id": f"undo_{uuid4().hex}",
        "operation": "undo",
        "reverted_entry_index": index,
        "reverted_entry_id": revision.get("id"),
        "user_request": "",
        "summary": "生成前の対話に戻した",
        "before_snapshot": copy.deepcopy(current_plot),
        "after_snapshot": copy.deepcopy(restored_plot),
        "interaction_context": copy.deepcopy(restored_plot.get("interaction_context", {})),
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }


def history_restore_targets(history):
    revisions = [(i, entry) for i, entry in enumerate(history.get("entries", []))
                 if entry.get("operation") not in ("undo", "restore")]
    targets = []
    for index, entry in reversed(revisions):
        if not isinstance(entry.get("after_snapshot"), dict):
            continue
        targets.append({
            "entry_index": index, "entry_id": entry.get("id"), "snapshot_key": "after_snapshot",
            "snapshot": copy.deepcopy(entry["after_snapshot"]),
            "created_at": entry.get("created_at", ""),
            "request": entry.get("user_request", ""),
            "request_analysis": copy.deepcopy(entry.get("request_analysis")),
            "progress_record": progress_record_for_snapshot(history, index, "after_snapshot"),
            "label": entry.get("user_request") or (entry.get("summary") if entry.get("operation") in ("repair", "audio_prepare") else "要望未記録"),
        })
    if revisions and isinstance(revisions[0][1].get("before_snapshot"), dict):
        index, entry = revisions[0]
        targets.append({
            "entry_index": index, "entry_id": entry.get("id"), "snapshot_key": "before_snapshot",
            "snapshot": copy.deepcopy(entry["before_snapshot"]),
            "created_at": entry.get("created_at", ""), "request": "",
            "label": "最初の生成前",
        })
    return targets


def make_restore_entry(target, current_plot, restored_plot):
    return {
        "id": f"restore_{uuid4().hex}", "operation": "restore",
        "target_entry_index": target["entry_index"], "target_entry_id": target["entry_id"],
        "target_snapshot_key": target["snapshot_key"], "target_request": target["request"],
        "summary": f"選択した履歴へ復元: {target['label']}",
        "before_snapshot": copy.deepcopy(current_plot), "after_snapshot": copy.deepcopy(restored_plot),
        "interaction_context": copy.deepcopy(restored_plot.get("interaction_context", {})),
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
