import copy

from .interaction_context import normalize_context


BRIEF_FIELDS = (
    ("scene", "シーン"),
    ("task", "タスク内容"),
    ("conversation_content", "会話内容"),
    ("state", "状態"),
)


def normalize_brief(brief):
    if not isinstance(brief, dict):
        raise ValueError("新しい対話の設定はobjectで指定してください")
    result = {}
    for key, label in BRIEF_FIELDS:
        value = brief.get(key, "")
        if not isinstance(value, str):
            raise ValueError(f"{label}は文字列で指定してください")
        result[key] = value.strip()
    return result


def initial_brief(plot, context):
    context = normalize_context(context)
    previous = normalize_brief(plot.get("dialogue_brief") or {})
    return {"scene": context["situation"] or plot.get("project", {}).get("scene_label", ""),
            "task": context["task"], "state": context["state"],
            "conversation_content": previous["conversation_content"]}


def context_with_brief(context, brief):
    result = normalize_context(copy.deepcopy(context))
    brief = normalize_brief(brief)
    result.update(situation=brief["scene"], task=brief["task"], state=brief["state"])
    return result
