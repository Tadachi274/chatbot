"""Deterministic selection and lossless delivery of approved position tasks."""

import copy
import hashlib
import re

from .config import BASE_DIR


TASK_PATH = BASE_DIR / "markdown" / "POSITION_ROLE_TASKS.md"
TASK_VERSION = "position-role-tasks.v1"
ROLES = {"LANGUAGE": "language", "VOICE": "voice", "EXPRESSION": "expression",
         "MOTION": "motion", "TIMING": "timing"}
POSITION_AXIS = {"YES": ("human_likeness", "Yes"), "NO": ("human_likeness", "No"),
                 "PARTNER": ("relationship", "Partner"), "TOOL": ("relationship", "Tool")}
PENDING_TASKS = {
    "NO-EXPRESSION-01": "表情を固定する基本顔が未確定。笑顔のまま維持することも禁止と衝突するため自動適用しない。",
    "NO-MOTION-01": "通常Noの追従抑制方法・送信条件が未確定。",
    "NO-MOTION-02": "強い言及の判定基準、固定する左右方向・AU35の値が未確定。",
}
OPTIONAL_TASKS = {
    "YES-MOTION-01",  # Constraint-only: automatic tracking needs no new command.
    "PARTNER-LANGUAGE-04",  # Explicit request for elderly-oriented collaboration.
}


def load_tasks(path=TASK_PATH):
    payload = path.read_bytes()
    tasks = []
    current = None
    for line in payload.decode("utf-8").splitlines():
        match = re.fullmatch(r"### ((YES|NO|PARTNER|TOOL)-(LANGUAGE|VOICE|EXPRESSION|MOTION|TIMING)-\d{2}) (.+)", line)
        if match:
            task_id, position, role, title = match.groups()
            if any(t["id"] == task_id for t in tasks):
                raise ValueError(f"定型タスクIDが重複しています: {task_id}")
            current = {"id": task_id, "position": position, "role": ROLES[role], "title": title, "lines": []}
            tasks.append(current)
        elif line.startswith("#"):
            current = None
        elif current is not None:
            current["lines"].append(line)
    expected = {"YES": 4, "PARTNER": 7, "NO": 5, "TOOL": 4}
    if any(sum(t["position"] == p for t in tasks) != count for p, count in expected.items()):
        raise ValueError("立場別の定型タスクが不足または増減しています。選択処理と仕様を確認してください")
    for task in tasks:
        task["instruction"] = "\n".join(task.pop("lines")).strip()
        if not task["instruction"]:
            raise ValueError(f"定型タスク本文が空です: {task['id']}")
        if task["id"] in PENDING_TASKS:
            task["pending_reason"] = PENDING_TASKS[task["id"]]
    return {"version": TASK_VERSION, "source": path.name,
            "sha256": hashlib.sha256(payload).hexdigest(), "tasks": tasks}


def eligible(task, positions):
    axis, value = POSITION_AXIS[task["position"]]
    if positions.get(axis) != value:
        return False
    if task["id"] in ("PARTNER-VOICE-01", "PARTNER-EXPRESSION-01"):
        return positions.get("human_likeness") in ("Yes", "Unknown")
    return True


def select_position_tasks(record, roles=None):
    plan = {"version": TASK_VERSION, "tasks": [], "triggered_axes": []}
    if not record.get("enabled"):
        return plan
    changed = {t["axis"] for t in record.get("transitions", [])
               if t["action"] in ("new_position", "change_position")}
    if not changed:
        return plan
    source = load_tasks()
    before = record["previous_state"]["positions"]
    after = record["state"]["positions"]
    plan.update({k: v for k, v in source.items() if k != "tasks"}, triggered_axes=sorted(changed))
    for task in source["tasks"]:
        if not eligible(task, after) or (roles is not None and task["role"] not in roles):
            continue
        axis, _ = POSITION_AXIS[task["position"]]
        dependencies = {axis}
        if task["id"] in ("PARTNER-LANGUAGE-01", "PARTNER-VOICE-01", "PARTNER-EXPRESSION-01", "TOOL-VOICE-01", "TOOL-EXPRESSION-01"):
            dependencies.add("human_likeness")
        if dependencies & changed or not eligible(task, before):
            plan["tasks"].append(copy.deepcopy(task))
    return plan


def merge_task_decisions(route, plan, role_map, individual_conditions=()):
    """Validate router reconciliation; code retains exact approved task bodies."""
    original = route
    route = copy.deepcopy(route)
    tasks = {t["id"]: t for t in plan["tasks"]}
    for role in set(role_map.values()):
        if route.get(role, {}).get("position_tasks"):
            raise ValueError("定型タスク本文はLLMではなくシステムが設定します")
    decisions = route.get("position_task_decisions", [])
    if not isinstance(decisions, list):
        raise ValueError("立場タスクの採否は配列で指定してください")
    seen = set()
    conditions = {c["id"]: c for c in individual_conditions}
    for decision in decisions:
        if (not isinstance(decision, dict) or not {"task_id", "action", "reason"} <= set(decision)
                or set(decision) - {"task_id", "action", "reason", "condition_ids"}):
            raise ValueError("立場タスクの採否形式が不正です")
        task_id = decision["task_id"]
        if not isinstance(task_id, str) or task_id not in tasks or task_id in seen:
            raise ValueError("未選択または重複する立場タスクが指定されました")
        seen.add(task_id)
        if decision["action"] not in ("apply", "exclude") or not isinstance(decision["reason"], str) or not decision["reason"].strip():
            raise ValueError("立場タスクの採否・理由が必要です")
        task = tasks[task_id]
        condition_ids = decision.get("condition_ids", [])
        if not isinstance(condition_ids, list) or any(not isinstance(c, str) or c not in conditions for c in condition_ids):
            raise ValueError(f"立場タスクの例外条件IDが不正です: {task_id}")
        if (decision["action"] == "exclude" and task_id not in OPTIONAL_TASKS
                and not task.get("pending_reason")):
            if not condition_ids or not any(conditions[c]["kind"] in ("prohibition", "limitation") for c in condition_ids):
                raise ValueError(f"立場が確定した回の全体調整タスクは必須です: {task_id}。除外には明示された禁止・限定のcondition_idsが必要です。直接言及されていない担当も対象です")
        if decision["action"] == "apply":
            if task.get("pending_reason"):
                raise ValueError(f"未確定の立場タスクは自動適用できません: {task_id}")
            item = route[task["role"]]
            if not item["enabled"]:
                raise ValueError(f"立場タスクの担当が未使用です: {task_id}")
            item.setdefault("position_tasks", []).append(copy.deepcopy(task))
    if seen != set(tasks):
        raise ValueError("選択された立場タスクすべての採用・除外理由が必要です")
    # The existing normalized element_requests are copies, not views of role fields.
    for item in route.get("element_requests", []):
        role = role_map[item["element"]]
        if route[role].get("position_tasks"):
            item["position_tasks"] = copy.deepcopy(route[role]["position_tasks"])
    original.clear()
    original.update(route)
    return copy.deepcopy(decisions)


def task_routing_rule(include_voice=True, free_inference=False):
    if free_inference:
        return """position_tasksは前段の専用LLMが今回作成した全体調整方針を、システムがそのまま渡したものである。
この方針とrequest_analysis.individual_conditionsの個別希望・禁止・限定・例外を合成して、担当別の最終instructionとscopeを決める。
各タスクを全件一度ずつposition_task_decisionsに返す。形式は[{"task_id":"入力ID","action":"apply または exclude","reason":"合成の理由","condition_ids":[]}]。
採用担当はenabled=true。直接言及されない要素への調整も、前段が要望に基づいて提案したものなら対象になる。
除外は個別の禁止・限定と衝突する場合に限り、根拠の個別条件IDをcondition_idsへ記す。一部だけ衝突するなら採用したままinstructionに例外を明示する。
最終パラメータは生成しない。前段の解釈枠組みを作り直さず、担当間の整合・対象範囲・個別条件を整理する。
採用したタスク本文はシステムが該当担当へ付加するため、要約や全文の重複転記は不要。
入力にないタスクを生成しない。タスクなしならposition_task_decisions=[]とし、新しい個別要望だけを調整する。"""
    voice_rule = """
YES-VOICE-01はYes判明時の全体調整に含まれる基本タスクであり、表情の要望から判明した場合でもvoiceを使って渡す。
「笑顔が欲しい」は「表情だけ変更」の限定ではない。笑顔への言及だけを理由に声質を対象外・変更不要としてexcludeにしない。
YES-VOICE-01をexcludeにできるのは「表情だけ」「声を変更しない」等の明示的な禁止・限定がある場合だけ。その際は該当するindividual_conditionsのIDをcondition_ids配列で返す。
個別の低い声などの希望で一部の基準が衝突するなら、原則applyのままinstructionに優先する個別要望を明記する。applyは担当へのタスク受渡しであり、基準値への固定や個別要望の制限ではない。
""".strip() if include_voice else ""
    return """
position_tasksはシステムが確定した立場と遷移から選んだ、担当別の定型タスクである。
ここにない立場のタスクを追加・推測せず、立場から担当の分解方法を考え直さない。
request_analysis.individual_conditionsには立場に分類できない希望も含まれる。原文・最新の個別希望・禁止・限定・確認済み例外を優先して、担当別instructionへ具体的に分解する。
定型タスクと個別要望を組み合わせ、担当別の最終instructionとscopeを決める。全体タスクがあっても「笑顔だけ」などの限定を破らない。
今回の個別要望は定型タスクより優先する。定型タスクにない要望も担当へ追加し、定型タスクの標準や強さを上限にしない。
「もっと」「もう少し」などは現在の設定からの追加調整として解釈し、初回の全体調整を越える変更も許容範囲内で具体的に指示する。履歴に同じ要望があっても今回の指示を無効にしない。
今回position_tasksが与えられた場合は立場の新規判明または承認された変更による全体調整である。直接言及された要素だけに狭めず、該当する全担当のタスクを適用する。
全体タスクを省略できるのは、明示された禁止・限定による例外、pending_reasonによる未確定、YES-MOTION-01の不要な自動機能介入の回避、PARTNER-LANGUAGE-04の追加条件不成立だけ。
禁止・限定によるexcludeでは根拠のindividual_conditionsのcondition_idsを返す。他の必須タスクを「今回言及なし」「変更は不要そう」「表情の要望だから」だけでexcludeにしない。
position_task_decisionsを追加出力する。形式は[{"task_id":"入力のID","action":"apply または exclude","reason":"個別条件・現在設定・文脈との照合理由"}]。
入力タスク全件について一度ずつ採否を返す。タスクなしなら[]。未入力IDを使わない。
pending_reasonがあるタスクは未確定なので必ずexcludeとし、同じ未確定の制御をinstructionに迂回して指示しない。
条件付きタスクは条件に合う場合だけ適用。高齢者向け協働は年齢情報だけではなく「高齢者に合わせて」等の要望が必要。
applyした担当はenabled=true。YES-MOTION-01だけならexcludeにして自動機能の維持を理由にできる。
採用タスクの原文全文はシステムがその担当だけへ付加するため、instructionで要約・重複転記しない。
instructionには対象範囲、個別要望による例外、衝突する箇所への上書き指示を具体的に記述する。部分的な例外があるならタスク全体を捨てず、その例外をinstructionに明示する。
最終パラメータの生成は各担当の役割。声質タスクは話し方の指示として合成し、数値を推測・追加しない。声質担当が声質参考表に従って調整する。
参加者原文の明示数値は改変せず該当担当へ渡す。履歴と今回の入力を区別し、今回の相対的な要望を現在値からの変更として担当へ渡す。
""".strip() + "\n" + voice_rule


def format_role_instruction(request):
    """Display the same individual instruction and full task bodies sent to a role."""
    if not request:
        return ""
    lines = [request.get("instruction", "")]
    for task in request.get("position_tasks", []):
        lines.append(f"\n立場からの定型指示: {task['id']} {task['title']}\n{task['instruction']}")
    for condition in request.get("continuing_conditions", []):
        lines.append(f"継続条件（履歴{condition['history_index']}）: {condition['instruction']}")
    return "\n".join(lines)
